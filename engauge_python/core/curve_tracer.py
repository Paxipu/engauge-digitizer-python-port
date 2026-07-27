"""Gezielte, klickbasierte Verfolgung einer einzelnen Bildkurve.

Der historische :mod:`core.segment`-Algorithmus zerlegt ein Bild in
x-monotone Segmente.  Das ist fuer die native Dateikompatibilitaet nuetzlich,
reicht aber nicht aus, um eine Kurve ueber Achsen und Gitternetzlinien hinweg
zu verfolgen.  Dieses Modul baut deshalb aus der lokal passenden Farbe eine
rotationsunabhaengige Mittellinie auf und verfolgt deren Graph vom Klick aus.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional, Sequence

import numpy as np
from PIL import Image
from scipy import ndimage

from core.filter_image import detect_background_color
from core.models import ModelSegments


class TraceStopReason(str, Enum):
    """Grund, aus dem eine Verfolgungsrichtung beendet wurde."""

    ENDPOINT = "Linienende"
    IMAGE_BORDER = "Bildrand"
    GAP = "Unterbrechung"
    AMBIGUOUS = "mehrdeutige Verzweigung"
    MERGE = "Zusammenlauf"
    LOOP = "geschlossene Kurve"
    NO_SEED = "keine Linie am Klick"


@dataclass
class TraceResult:
    """Ergebnis einer gezielten Linienverfolgung in Bildschirmkoordinaten."""

    centerline: list[tuple[float, float]]
    estimated_width: float
    target_color: tuple[int, int, int]
    stop_backward: TraceStopReason
    stop_forward: TraceStopReason
    confidence: float = 1.0

    def all_points(self) -> list[tuple[float, float]]:
        return list(self.centerline)

    def length(self) -> float:
        return _polyline_length(self.centerline)

    def fill_points(self, model: ModelSegments) -> list[tuple[int, int]]:
        """Erzeugt Stuetzpunkte mit dem im Segmentdialog gewaehlten Abstand."""
        if len(self.centerline) < 2:
            return []

        sampled = _resample_polyline(
            self.centerline, max(1.0, float(model.point_separation))
        )
        if model.fill_corners:
            corners = _rdp(self.centerline, tolerance=1.0)[1:-1]
            sampled = _merge_points_along_polyline(
                self.centerline, sampled, corners
            )

        result: list[tuple[int, int]] = []
        for x, y in sampled:
            point = (_round_half_up(x), _round_half_up(y))
            if not result or point != result[-1]:
                result.append(point)
        return result


@dataclass
class _Edge:
    identifier: int
    points: np.ndarray  # (N, 2), Spalten: x, y
    node_start: Optional[int]
    node_end: Optional[int]
    width: float
    color: np.ndarray
    color_direction: np.ndarray
    axis_score: float = 0.0

    @property
    def length(self) -> float:
        if len(self.points) < 2:
            return 0.0
        return float(np.linalg.norm(np.diff(self.points, axis=0), axis=1).sum())

    def node_at(self, end_index: int) -> Optional[int]:
        return self.node_start if end_index == 0 else self.node_end

    def point_at(self, end_index: int) -> np.ndarray:
        return self.points[0] if end_index == 0 else self.points[-1]

    def outward_tangent(self, end_index: int) -> np.ndarray:
        """Tangente vom Knoten/Endpunkt weg in die Kante hinein."""
        if len(self.points) < 2:
            return np.array([1.0, 0.0])
        span = max(4.0, min(18.0, 2.0 * self.width))
        if end_index == 0:
            origin = self.points[0]
            candidates = self.points[1:]
        else:
            origin = self.points[-1]
            candidates = self.points[-2::-1]

        target = candidates[-1]
        for point in candidates:
            target = point
            if np.linalg.norm(point - origin) >= span:
                break
        return _normalized(target - origin)


class ClickLineTracer:
    """Verfolgt die am Klick ausgewaehlte Linie in beide Richtungen."""

    def __init__(
        self,
        axis_directions: Optional[Sequence[Sequence[float]]] = None,
        snap_radius: int = 8,
    ) -> None:
        self._axis_directions = _normalise_axes(axis_directions)
        self._snap_radius = max(2, int(snap_radius))

    def trace(
        self,
        image: Image.Image,
        mask: np.ndarray,
        click: tuple[float, float],
    ) -> Optional[TraceResult]:
        """Verfolgt die Linie nahe ``click`` oder gibt ``None`` zurueck."""
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        base_mask = np.asarray(mask, dtype=bool)
        if base_mask.ndim != 2 or base_mask.shape != rgb.shape[:2]:
            raise ValueError("Bild und Segmentmaske muessen dieselbe Groesse haben.")
        if not np.all(np.isfinite(click)):
            raise ValueError("Der Segment-Klick muss endliche Koordinaten haben.")

        height, width = base_mask.shape
        if height == 0 or width == 0:
            return None
        click_x, click_y = float(click[0]), float(click[1])
        if not (0 <= click_x < width and 0 <= click_y < height):
            return None

        prepared = self._prepare_mask(rgb, base_mask, click_x, click_y)
        if prepared is None:
            return None
        working_mask, seed, background, target_color, target_direction = prepared

        distance = ndimage.distance_transform_edt(working_mask)
        local_width = self._estimate_local_width(distance, working_mask, seed)
        skeleton = _zhang_suen_thinning(working_mask)
        if not np.any(skeleton):
            return None

        edges, junction_edges = self._build_graph(
            skeleton, distance, rgb, background, local_width
        )
        if not edges:
            return None
        for edge in edges.values():
            edge.axis_score = self._axis_score(edge)

        seed_edge = self._choose_seed_edge(
            edges, seed, target_direction, local_width
        )
        if seed_edge is None:
            return None

        reference_width = max(1.0, seed_edge.width)
        reference_color = target_direction
        visited = {seed_edge.identifier}

        left, stop_left = self._trace_from_end(
            seed_edge,
            0,
            edges,
            junction_edges,
            visited,
            reference_width,
            reference_color,
            width,
            height,
        )
        right, stop_right = self._trace_from_end(
            seed_edge,
            1,
            edges,
            junction_edges,
            visited,
            reference_width,
            reference_color,
            width,
            height,
        )

        combined: list[tuple[float, float]] = [
            (float(point[0]), float(point[1])) for point in reversed(left)
        ]
        combined.extend(
            (float(point[0]), float(point[1])) for point in seed_edge.points
        )
        combined.extend((float(point[0]), float(point[1])) for point in right)
        combined = _remove_consecutive_duplicates(combined)
        combined = _rdp(combined, tolerance=0.65)

        if len(combined) < 2:
            return None
        # Deterministische Reihenfolge: normalerweise von links nach rechts,
        # bei praktisch vertikalen Linien von oben nach unten.
        first, last = combined[0], combined[-1]
        if ((abs(last[0] - first[0]) >= abs(last[1] - first[1])
             and first[0] > last[0])
                or (abs(last[0] - first[0]) < abs(last[1] - first[1])
                    and first[1] > last[1])):
            combined.reverse()
            stop_left, stop_right = stop_right, stop_left

        confidence = self._confidence(seed_edge, target_direction)
        return TraceResult(
            centerline=combined,
            estimated_width=reference_width,
            target_color=tuple(int(value) for value in target_color),
            stop_backward=stop_left,
            stop_forward=stop_right,
            confidence=confidence,
        )

    def _prepare_mask(
        self,
        rgb: np.ndarray,
        base_mask: np.ndarray,
        click_x: float,
        click_y: float,
    ) -> Optional[tuple[np.ndarray, tuple[int, int], np.ndarray, np.ndarray,
                        np.ndarray]]:
        background = np.asarray(detect_background_color(rgb), dtype=np.float32)
        colors = rgb.astype(np.float32)
        residual = colors - background
        contrast = np.linalg.norm(residual, axis=2)

        height, width = base_mask.shape
        radius = self._snap_radius
        x0 = max(0, int(math.floor(click_x)) - radius)
        x1 = min(width, int(math.floor(click_x)) + radius + 1)
        y0 = max(0, int(math.floor(click_y)) - radius)
        y1 = min(height, int(math.floor(click_y)) + radius + 1)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        local_contrast = contrast[y0:y1, x0:x1]
        candidate = local_contrast >= 12.0
        if not np.any(candidate):
            return None

        # Naehe ist entscheidend; staerkerer Kontrast hilft nur beim
        # Einrasten von einem antialiasierten Rand auf den Linienkern.
        score = ((xx - click_x) ** 2 + (yy - click_y) ** 2
                 - np.minimum(local_contrast, 160.0) / 80.0)
        score = np.where(candidate, score, np.inf)
        local_index = int(np.argmin(score))
        local_y, local_x = np.unravel_index(local_index, score.shape)
        seed = (x0 + int(local_x), y0 + int(local_y))
        target_color = colors[seed[1], seed[0]]
        target_delta = target_color - background
        target_direction = _normalized(target_delta)

        residual_norm = np.linalg.norm(residual, axis=2)
        dot = np.einsum("ijk,k->ij", residual, target_direction)
        similarity = dot / np.maximum(residual_norm, 1e-6)
        chromatic = float(np.std(target_direction)) >= 0.075

        if chromatic:
            # Ein Farbvektor relativ zum Hintergrund bleibt auch an
            # antialiasierten Raendern nahezu parallel. So werden schwarze
            # Achsen und andersfarbige Kurven ohne Benutzereinstellung entfernt.
            working = (residual_norm >= 9.0) & (similarity >= 0.972)
        else:
            working = base_mask.copy()
            # Falls der eingestellte Filter eine helle Linie nicht erfasst,
            # wird nur die zum angeklickten Grauton passende Vordergrundklasse
            # automatisch ergaenzt.
            if not working[seed[1], seed[0]]:
                working |= (residual_norm >= 12.0) & (similarity >= 0.992)

        if not working[seed[1], seed[0]]:
            nearest = _nearest_true_pixel(working, seed, radius)
            if nearest is None:
                return None
            seed = nearest
        return working, seed, background, target_color, target_direction

    @staticmethod
    def _estimate_local_width(
        distance: np.ndarray,
        mask: np.ndarray,
        seed: tuple[int, int],
    ) -> float:
        x, y = seed
        radius = 6
        y0, y1 = max(0, y - radius), min(mask.shape[0], y + radius + 1)
        x0, x1 = max(0, x - radius), min(mask.shape[1], x + radius + 1)
        values = distance[y0:y1, x0:x1][mask[y0:y1, x0:x1]]
        if values.size == 0:
            return 1.0
        # Ein oberes, aber nicht maximales Quantil ist an Kreuzungen robuster.
        return max(1.0, 2.0 * float(np.percentile(values, 75)))

    def _build_graph(
        self,
        skeleton: np.ndarray,
        distance: np.ndarray,
        rgb: np.ndarray,
        background: np.ndarray,
        local_width: float,
    ) -> tuple[dict[int, _Edge], dict[int, list[int]]]:
        structure = np.ones((3, 3), dtype=np.uint8)
        # Die reine Anzahl der 8-Nachbarn ist fuer flache Rasterdiagonalen
        # ungeeignet: deren notwendige kleine Pixeldreiecke haben Grad 3,
        # obwohl topologisch keine Verzweigung vorliegt. Die Kreuzungszahl
        # zaehlt stattdessen getrennte Vordergrundarme im Nachbarschaftsring.
        junction_seed = skeleton & (_crossing_number(skeleton) >= 3)
        dilation_steps = max(1, min(8, int(math.ceil(local_width * 0.65))))
        junction_region = junction_seed.copy()
        if np.any(junction_seed):
            junction_region = (
                ndimage.binary_dilation(junction_seed, iterations=dilation_steps)
                & skeleton
            )

        junction_labels, junction_count = ndimage.label(
            junction_region, structure=structure
        )
        edge_mask = skeleton & ~junction_region
        edge_labels, edge_count = ndimage.label(edge_mask, structure=structure)
        objects = ndimage.find_objects(edge_labels)

        edges: dict[int, _Edge] = {}
        junction_edges: dict[int, list[int]] = {
            node: [] for node in range(1, junction_count + 1)
        }
        for label_id in range(1, edge_count + 1):
            region = objects[label_id - 1]
            if region is None:
                continue
            local = edge_labels[region] == label_id
            if int(local.sum()) < 2:
                continue
            ordered = _order_component(local)
            if len(ordered) < 2:
                continue
            y_offset = region[0].start or 0
            x_offset = region[1].start or 0
            points = np.column_stack((
                ordered[:, 1] + x_offset,
                ordered[:, 0] + y_offset,
            )).astype(float)

            contact_radius = max(2, dilation_steps + 1)
            node_start = _touching_junction(
                junction_labels, points[0], search_radius=contact_radius
            )
            node_end = _touching_junction(
                junction_labels, points[-1], search_radius=contact_radius
            )
            coords_x = np.clip(
                np.rint(points[:, 0]).astype(int), 0, rgb.shape[1] - 1
            )
            coords_y = np.clip(
                np.rint(points[:, 1]).astype(int), 0, rgb.shape[0] - 1
            )
            radii = distance[coords_y, coords_x]
            edge_width = max(1.0, 2.0 * float(np.median(radii)))
            color = np.median(rgb[coords_y, coords_x].astype(float), axis=0)
            color_direction = _normalized(color - background)
            edge = _Edge(
                identifier=label_id,
                points=points,
                node_start=node_start,
                node_end=node_end,
                width=edge_width,
                color=color,
                color_direction=color_direction,
            )
            edges[label_id] = edge
            for node in {node_start, node_end} - {None}:
                junction_edges.setdefault(int(node), []).append(label_id)
        return edges, junction_edges

    def _choose_seed_edge(
        self,
        edges: dict[int, _Edge],
        seed: tuple[int, int],
        target_direction: np.ndarray,
        local_width: float,
    ) -> Optional[_Edge]:
        seed_point = np.asarray(seed, dtype=float)
        search_radius = max(
            float(self._snap_radius), min(24.0, 2.0 * local_width + 5.0)
        )
        best: Optional[_Edge] = None
        best_score = float("inf")
        for edge in edges.values():
            min_corner = edge.points.min(axis=0) - search_radius
            max_corner = edge.points.max(axis=0) + search_radius
            if np.any(seed_point < min_corner) or np.any(seed_point > max_corner):
                continue
            distance = _point_to_polyline_distance(seed_point, edge.points)
            if distance > search_radius:
                continue
            color_cost = 5.0 * (1.0 - _direction_similarity(
                target_direction, edge.color_direction
            ))
            width_cost = 0.9 * abs(math.log(
                max(edge.width, 0.5) / max(local_width, 0.5)
            ))
            # Nur bei praktisch gleichem Abstand entscheidet die leichte
            # Praeferenz zugunsten einer schraegen Linie.
            score = (distance + color_cost + width_cost
                     + 1.35 * edge.axis_score)
            if score < best_score:
                best_score = score
                best = edge
        return best

    def _trace_from_end(
        self,
        seed_edge: _Edge,
        seed_end: int,
        edges: dict[int, _Edge],
        junction_edges: dict[int, list[int]],
        visited: set[int],
        reference_width: float,
        reference_color: np.ndarray,
        image_width: int,
        image_height: int,
    ) -> tuple[list[np.ndarray], TraceStopReason]:
        output: list[np.ndarray] = []
        current = seed_edge
        current_end = seed_end
        direction_memory = -current.outward_tangent(current_end)

        for _ in range(len(edges) + 1):
            endpoint = current.point_at(current_end)
            geometric_incoming = -current.outward_tangent(current_end)
            if current.length < max(8.0, 2.2 * reference_width):
                incoming = direction_memory
            else:
                incoming = _normalized(
                    0.65 * geometric_incoming + 0.35 * direction_memory
                )
            node = current.node_at(current_end)

            if node is None:
                gap_choice, gap_reason = self._choose_gap_edge(
                    endpoint,
                    incoming,
                    current.identifier,
                    edges,
                    visited,
                    reference_width,
                    reference_color,
                )
                if gap_choice is None:
                    border_margin = max(1.5, reference_width / 2.0)
                    at_border = (
                        endpoint[0] <= border_margin
                        or endpoint[1] <= border_margin
                        or endpoint[0] >= image_width - 1 - border_margin
                        or endpoint[1] >= image_height - 1 - border_margin
                    )
                    reason = (TraceStopReason.IMAGE_BORDER if at_border
                              else gap_reason)
                    return output, reason
                next_edge, next_end = gap_choice
            else:
                next_choice, reason = self._choose_junction_edge(
                    node,
                    current,
                    current_end,
                    incoming,
                    edges,
                    junction_edges,
                    visited,
                    reference_width,
                    reference_color,
                )
                if next_choice is None:
                    return output, reason
                next_edge, next_end = next_choice

            if next_edge.identifier in visited:
                return output, TraceStopReason.LOOP
            visited.add(next_edge.identifier)
            oriented = (next_edge.points if next_end == 0
                        else next_edge.points[::-1])
            output.extend(oriented)
            travel = _normalized(oriented[-1] - oriented[0])
            if next_edge.length >= max(8.0, 2.2 * reference_width):
                direction_memory = _normalized(
                    0.55 * direction_memory + 0.45 * travel
                )
            current = next_edge
            current_end = 1 - next_end

        return output, TraceStopReason.LOOP

    def _choose_junction_edge(
        self,
        node: int,
        current: _Edge,
        current_end: int,
        incoming: np.ndarray,
        edges: dict[int, _Edge],
        junction_edges: dict[int, list[int]],
        visited: set[int],
        reference_width: float,
        reference_color: np.ndarray,
    ) -> tuple[Optional[tuple[_Edge, int]], TraceStopReason]:
        candidates: list[tuple[float, float, _Edge, int, np.ndarray]] = []
        all_arms: list[tuple[_Edge, int, np.ndarray]] = []
        for edge_id in junction_edges.get(node, []):
            edge = edges.get(edge_id)
            if edge is None:
                continue
            for end_index in (0, 1):
                if edge.node_at(end_index) != node:
                    continue
                tangent = edge.outward_tangent(end_index)
                all_arms.append((edge, end_index, tangent))
                if edge_id == current.identifier or edge_id in visited:
                    continue
                angle = _angle_between(incoming, tangent)
                color_difference = 1.0 - _direction_similarity(
                    reference_color, edge.color_direction
                )
                width_difference = abs(math.log(max(edge.width, 0.5)
                                                / max(reference_width, 0.5)))
                axis_switch = 0.0
                incoming_axis = self._vector_axis_alignment(incoming)
                if incoming_axis < 0.985 and edge.axis_score > 0.65:
                    axis_switch = math.radians(30.0) * edge.axis_score
                useful_length = max(3.0, reference_width)
                short_edge = 0.35 * max(
                    0.0, (useful_length - edge.length) / useful_length
                )
                score = (angle + 0.75 * color_difference
                         + 0.75 * width_difference + axis_switch + short_edge)
                candidates.append((score, angle, edge, end_index, tangent))

        if not candidates:
            return None, TraceStopReason.ENDPOINT
        candidates.sort(key=lambda item: item[0])
        best_score, best_angle, best_edge, best_end, _ = candidates[0]
        if best_angle > math.radians(38.0):
            return None, TraceStopReason.AMBIGUOUS
        best_width_ratio = max(best_edge.width, reference_width) / max(
            min(best_edge.width, reference_width), 0.5
        )
        if (best_width_ratio > 2.35
                and best_edge.axis_score > 0.65
                and best_edge.length >= max(8.0, 2.0 * reference_width)):
            return None, TraceStopReason.ENDPOINT

        if len(candidates) > 1:
            second_score, second_angle = candidates[1][:2]
            if (second_angle <= math.radians(38.0)
                    and second_score - best_score < math.radians(12.0)):
                return None, TraceStopReason.AMBIGUOUS

        substantial_arms = [
            tangent for edge, _end_index, tangent in all_arms
            if (edge.identifier in {current.identifier, best_edge.identifier}
                or edge.length >= max(4.0, 2.0 * reference_width))
        ]
        if _arms_form_crossing(substantial_arms):
            return (best_edge, best_end), TraceStopReason.ENDPOINT

        # Ein weiterer, aehnlich rueckwaerts gerichteter Arm kennzeichnet
        # zusammenlaufende Kurven. Kardinale Gitterarme werden bei einer
        # schraegen Zielkurve nicht als Merge gewertet.
        backward = -incoming
        entering_oblique = self._vector_axis_alignment(backward) < 0.985
        for edge, end_index, tangent in all_arms:
            if edge.identifier in {current.identifier, best_edge.identifier}:
                continue
            if edge.length < max(2.5, 0.5 * reference_width):
                continue
            if _angle_between(backward, tangent) > math.radians(40.0):
                continue
            short_axis_arm = edge.length < max(12.0, 4.0 * reference_width)
            if (entering_oblique
                    and (best_angle <= math.radians(15.0) or short_axis_arm)
                    and edge.axis_score > 0.70):
                continue
            color_similarity = _direction_similarity(
                reference_color, edge.color_direction
            )
            width_ratio = max(edge.width, reference_width) / max(
                min(edge.width, reference_width), 0.5
            )
            if color_similarity >= 0.94 and width_ratio <= 2.2:
                return None, TraceStopReason.MERGE

        return (best_edge, best_end), TraceStopReason.ENDPOINT

    def _choose_gap_edge(
        self,
        endpoint: np.ndarray,
        incoming: np.ndarray,
        current_id: int,
        edges: dict[int, _Edge],
        visited: set[int],
        reference_width: float,
        reference_color: np.ndarray,
    ) -> tuple[Optional[tuple[_Edge, int]], TraceStopReason]:
        max_gap = max(3.5, min(16.0, 1.8 * reference_width + 2.0))
        choices: list[tuple[float, _Edge, int]] = []
        for edge in edges.values():
            if edge.identifier == current_id or edge.identifier in visited:
                continue
            for end_index in (0, 1):
                target = edge.point_at(end_index)
                delta = target - endpoint
                gap = float(np.linalg.norm(delta))
                if gap <= 1e-6 or gap > max_gap:
                    continue
                bridge_direction = delta / gap
                bridge_angle = _angle_between(incoming, bridge_direction)
                tangent_angle = _angle_between(
                    incoming, edge.outward_tangent(end_index)
                )
                if (bridge_angle > math.radians(28.0)
                        or tangent_angle > math.radians(32.0)):
                    continue
                color_cost = 1.0 - _direction_similarity(
                    reference_color, edge.color_direction
                )
                width_cost = abs(math.log(max(edge.width, 0.5)
                                          / max(reference_width, 0.5)))
                score = (gap / max_gap + bridge_angle + tangent_angle
                         + 0.8 * color_cost + 0.2 * width_cost)
                choices.append((score, edge, end_index))

        if not choices:
            return None, TraceStopReason.ENDPOINT
        choices.sort(key=lambda item: item[0])
        if len(choices) > 1 and choices[1][0] - choices[0][0] < math.radians(10.0):
            return None, TraceStopReason.AMBIGUOUS
        _, edge, end_index = choices[0]
        return (edge, end_index), TraceStopReason.GAP

    def _axis_score(self, edge: _Edge) -> float:
        if len(edge.points) < 2 or edge.length <= 1e-9:
            return 0.0
        displacement = edge.points[-1] - edge.points[0]
        straightness = min(1.0, float(np.linalg.norm(displacement)) / edge.length)
        tangent = _normalized(displacement)
        alignment = self._vector_axis_alignment(tangent)
        # Erst die letzten 15 Grad vor einer Achsenrichtung erhalten Gewicht.
        threshold = math.cos(math.radians(15.0))
        aligned = max(0.0, (alignment - threshold) / (1.0 - threshold))
        return aligned * straightness

    def _vector_axis_alignment(self, vector: np.ndarray) -> float:
        return max(abs(float(np.dot(vector, axis)))
                   for axis in self._axis_directions)

    @staticmethod
    def _confidence(edge: _Edge, target_direction: np.ndarray) -> float:
        color = _direction_similarity(target_direction, edge.color_direction)
        length_factor = min(1.0, edge.length / max(8.0, 3.0 * edge.width))
        return max(0.0, min(1.0, 0.65 * color + 0.35 * length_factor))


def _zhang_suen_thinning(mask: np.ndarray) -> np.ndarray:
    """Vektorisiertes Zhang-Suen-Ausduennen eines binaeren Bildes."""
    image = np.pad(np.asarray(mask, dtype=bool), 1, mode="constant")
    if not np.any(image):
        return image[1:-1, 1:-1]

    max_iterations = max(32, min(512, max(mask.shape)))
    for _ in range(max_iterations):
        changed = False
        for first_step in (True, False):
            center = image[1:-1, 1:-1]
            p2 = image[:-2, 1:-1]
            p3 = image[:-2, 2:]
            p4 = image[1:-1, 2:]
            p5 = image[2:, 2:]
            p6 = image[2:, 1:-1]
            p7 = image[2:, :-2]
            p8 = image[1:-1, :-2]
            p9 = image[:-2, :-2]
            neighbours = (p2.astype(np.uint8) + p3 + p4 + p5
                          + p6 + p7 + p8 + p9)
            transitions = (
                (~p2 & p3).astype(np.uint8)
                + (~p3 & p4)
                + (~p4 & p5)
                + (~p5 & p6)
                + (~p6 & p7)
                + (~p7 & p8)
                + (~p8 & p9)
                + (~p9 & p2)
            )
            remove = center & (neighbours >= 2) & (neighbours <= 6)
            remove &= transitions == 1
            if first_step:
                remove &= ~(p2 & p4 & p6)
                remove &= ~(p4 & p6 & p8)
            else:
                remove &= ~(p2 & p4 & p8)
                remove &= ~(p2 & p6 & p8)
            if np.any(remove):
                center[remove] = False
                changed = True
        if not changed:
            break
    return image[1:-1, 1:-1]


def _crossing_number(skeleton: np.ndarray) -> np.ndarray:
    """Anzahl getrennter Vordergrundarme um jedes Skelettpixel."""
    image = np.pad(np.asarray(skeleton, dtype=bool), 1, mode="constant")
    p2 = image[:-2, 1:-1]
    p3 = image[:-2, 2:]
    p4 = image[1:-1, 2:]
    p5 = image[2:, 2:]
    p6 = image[2:, 1:-1]
    p7 = image[2:, :-2]
    p8 = image[1:-1, :-2]
    p9 = image[:-2, :-2]
    return (
        (~p2 & p3).astype(np.uint8)
        + (~p3 & p4)
        + (~p4 & p5)
        + (~p5 & p6)
        + (~p6 & p7)
        + (~p7 & p8)
        + (~p8 & p9)
        + (~p9 & p2)
    )


def _order_component(component: np.ndarray) -> np.ndarray:
    """Ordnet die wesentliche Pixelkette einer Skelett-Komponente."""
    coords = np.argwhere(component)
    if len(coords) < 2:
        return coords
    pixels = {tuple(int(value) for value in point) for point in coords}

    def neighbours(point: tuple[int, int]) -> Iterable[tuple[int, int]]:
        y, x = point
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                candidate = (y + dy, x + dx)
                if candidate in pixels:
                    yield candidate

    endpoints = [point for point in pixels
                 if sum(1 for _ in neighbours(point)) <= 1]
    start = endpoints[0] if endpoints else min(pixels)
    first_dist, _ = _component_bfs(start, neighbours)
    if len(endpoints) >= 2:
        start = max(endpoints, key=lambda point: first_dist.get(point, -1))
    else:
        start = max(first_dist, key=first_dist.get)
    distances, predecessors = _component_bfs(start, neighbours)
    destinations = endpoints if len(endpoints) >= 2 else list(distances)
    stop = max(destinations, key=lambda point: distances.get(point, -1))

    path = [stop]
    while path[-1] != start:
        previous = predecessors.get(path[-1])
        if previous is None:
            break
        path.append(previous)
    path.reverse()
    return np.asarray(path, dtype=int)


def _component_bfs(start, neighbours):
    queue = deque([start])
    distances = {start: 0}
    predecessors = {}
    while queue:
        current = queue.popleft()
        for neighbour in neighbours(current):
            if neighbour in distances:
                continue
            distances[neighbour] = distances[current] + 1
            predecessors[neighbour] = current
            queue.append(neighbour)
    return distances, predecessors


def _touching_junction(
    labels: np.ndarray,
    point: np.ndarray,
    search_radius: int,
) -> Optional[int]:
    x, y = (int(round(point[0])), int(round(point[1])))
    y0, y1 = max(0, y - search_radius), min(labels.shape[0], y + search_radius + 1)
    x0, x1 = max(0, x - search_radius), min(labels.shape[1], x + search_radius + 1)
    values = labels[y0:y1, x0:x1]
    positive = values[values > 0]
    if positive.size == 0:
        return None
    counts = np.bincount(positive)
    return int(np.argmax(counts))


def _nearest_true_pixel(
    mask: np.ndarray,
    seed: tuple[int, int],
    radius: int,
) -> Optional[tuple[int, int]]:
    x, y = seed
    y0, y1 = max(0, y - radius), min(mask.shape[0], y + radius + 1)
    x0, x1 = max(0, x - radius), min(mask.shape[1], x + radius + 1)
    coords = np.argwhere(mask[y0:y1, x0:x1])
    if coords.size == 0:
        return None
    absolute = np.column_stack((coords[:, 1] + x0, coords[:, 0] + y0))
    index = int(np.argmin(np.linalg.norm(absolute - np.asarray(seed), axis=1)))
    return int(absolute[index, 0]), int(absolute[index, 1])


def _normalise_axes(
    axes: Optional[Sequence[Sequence[float]]],
) -> tuple[np.ndarray, ...]:
    if axes is None:
        axes = ((1.0, 0.0), (0.0, 1.0))
    result = tuple(_normalized(np.asarray(axis, dtype=float)) for axis in axes)
    valid = tuple(axis for axis in result if np.linalg.norm(axis) > 0.5)
    return valid or (np.array([1.0, 0.0]), np.array([0.0, 1.0]))


def _normalized(vector: np.ndarray) -> np.ndarray:
    vector = np.asarray(vector, dtype=float)
    norm = float(np.linalg.norm(vector))
    if norm <= 1e-12 or not math.isfinite(norm):
        return np.zeros_like(vector, dtype=float)
    return vector / norm


def _direction_similarity(first: np.ndarray, second: np.ndarray) -> float:
    if np.linalg.norm(first) <= 1e-12 or np.linalg.norm(second) <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, float(np.dot(first, second))))


def _angle_between(first: np.ndarray, second: np.ndarray) -> float:
    cosine = _direction_similarity(first, second)
    return math.acos(max(-1.0, min(1.0, cosine)))


def _arms_form_crossing(arms: Sequence[np.ndarray]) -> bool:
    """True, wenn alle vier Arme zwei gegenueberliegende Paare bilden."""
    if len(arms) != 4:
        return False
    unused = set(range(4))
    while unused:
        first = unused.pop()
        best = None
        best_error = float("inf")
        for second in unused:
            error = abs(math.pi - _angle_between(arms[first], arms[second]))
            if error < best_error:
                best_error = error
                best = second
        if best is None or best_error > math.radians(32.0):
            return False
        unused.remove(best)
    return True


def _point_to_polyline_distance(point: np.ndarray, points: np.ndarray) -> float:
    if len(points) == 0:
        return float("inf")
    if len(points) == 1:
        return float(np.linalg.norm(point - points[0]))
    start = points[:-1]
    delta = points[1:] - start
    length_sq = np.einsum("ij,ij->i", delta, delta)
    projection = np.einsum("ij,ij->i", point - start, delta)
    t = np.divide(projection, length_sq, out=np.zeros_like(projection),
                  where=length_sq > 1e-12)
    t = np.clip(t, 0.0, 1.0)
    nearest = start + t[:, None] * delta
    return float(np.linalg.norm(nearest - point, axis=1).min())


def _polyline_length(points: Sequence[tuple[float, float]]) -> float:
    if len(points) < 2:
        return 0.0
    array = np.asarray(points, dtype=float)
    return float(np.linalg.norm(np.diff(array, axis=0), axis=1).sum())


def _resample_polyline(
    points: Sequence[tuple[float, float]],
    separation: float,
) -> list[tuple[float, float]]:
    array = np.asarray(points, dtype=float)
    segment_lengths = np.linalg.norm(np.diff(array, axis=0), axis=1)
    cumulative = np.concatenate(([0.0], np.cumsum(segment_lengths)))
    total = float(cumulative[-1])
    if total <= 1e-12:
        return [tuple(array[0])]
    targets = np.arange(0.0, total + 1e-9, separation)
    result: list[tuple[float, float]] = []
    segment_index = 0
    for target in targets:
        while (segment_index + 1 < len(cumulative) - 1
               and cumulative[segment_index + 1] < target):
            segment_index += 1
        length = segment_lengths[segment_index]
        fraction = (0.0 if length <= 1e-12 else
                    (target - cumulative[segment_index]) / length)
        point = ((1.0 - fraction) * array[segment_index]
                 + fraction * array[segment_index + 1])
        result.append((float(point[0]), float(point[1])))
    return result


def _rdp(
    points: Sequence[tuple[float, float]] | np.ndarray,
    tolerance: float,
) -> list[tuple[float, float]]:
    array = np.asarray(points, dtype=float)
    if len(array) <= 2:
        return [(float(point[0]), float(point[1])) for point in array]
    keep = {0, len(array) - 1}
    stack = [(0, len(array) - 1)]
    while stack:
        start_index, stop_index = stack.pop()
        start, stop = array[start_index], array[stop_index]
        delta = stop - start
        length_sq = float(np.dot(delta, delta))
        middle = array[start_index + 1:stop_index]
        if middle.size == 0:
            continue
        if length_sq <= 1e-12:
            distances = np.linalg.norm(middle - start, axis=1)
        else:
            projection = np.clip(
                ((middle - start) @ delta) / length_sq, 0.0, 1.0
            )
            nearest = start + projection[:, None] * delta
            distances = np.linalg.norm(middle - nearest, axis=1)
        local_index = int(np.argmax(distances))
        if float(distances[local_index]) > tolerance:
            index = start_index + 1 + local_index
            keep.add(index)
            stack.append((start_index, index))
            stack.append((index, stop_index))
    return [tuple(array[index]) for index in sorted(keep)]


def _merge_points_along_polyline(
    polyline: Sequence[tuple[float, float]],
    regular: Sequence[tuple[float, float]],
    extra: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    if not extra:
        return list(regular)
    array = np.asarray(polyline, dtype=float)
    lengths = np.linalg.norm(np.diff(array, axis=0), axis=1)
    cumulative = np.concatenate(([0.0], np.cumsum(lengths)))

    def position(point: tuple[float, float]) -> float:
        target = np.asarray(point, dtype=float)
        best_distance = float("inf")
        best_position = 0.0
        for index, (start, stop) in enumerate(zip(array, array[1:])):
            delta = stop - start
            length_sq = float(np.dot(delta, delta))
            fraction = (0.0 if length_sq <= 1e-12 else
                        float(np.clip(np.dot(target - start, delta)
                                      / length_sq, 0.0, 1.0)))
            nearest = start + fraction * delta
            distance = float(np.linalg.norm(target - nearest))
            if distance < best_distance:
                best_distance = distance
                best_position = cumulative[index] + fraction * lengths[index]
        return best_position

    points = list(regular) + list(extra)
    points.sort(key=position)
    return _remove_consecutive_duplicates(points)


def _remove_consecutive_duplicates(points):
    result = []
    for point in points:
        value = (float(point[0]), float(point[1]))
        if not result or value != result[-1]:
            result.append(value)
    return result


def _round_half_up(value: float) -> int:
    return math.floor(float(value) + 0.5)
