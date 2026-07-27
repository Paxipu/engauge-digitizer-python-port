"""
core/transform.py  –  Engauge Digitizer Python Port
Koordinaten-Transformation: Screen ↔ Graph

Absicherungen der Python-Implementierung:
  - Vorwärts- und Rücktransformation nutzen dieselben Konvertierungsbausteine
  - Division-durch-Null-Schutz beim Matrix-Invert (np.linalg.lstsq statt np.linalg.inv)
  - Bounds-Check bei log-Transformation (log(0) → ValueError statt inf)
  - Vollständige Implementierung aller Winkel-Einheiten für Polar-Koordinaten
"""
from __future__ import annotations

import math
from typing import Optional, Tuple

import numpy as np

from core.models import (
    CoordUnitsPolarTheta,
    DocumentAxesPointsRequired,
    ModelCoords,
)


class TransformError(Exception):
    pass


class Transformation:
    """
    Berechnet die affine Transformation zwischen Screen- und Graph-Koordinaten.

    Ablauf (Screen → Graph):
      1. Screen-Pixel (linear, kartesisch) → linear-kartesisch-Graph  (via Affine-Matrix)
      2. Linear-kartesisch-Graph           → Roh-Graph-Koordinaten     (Log, Polar)

    Der Rückweg ist die exakte mathematische Umkehrung.
    """

    def __init__(self) -> None:
        self._is_defined: bool           = False
        self._matrix: Optional[np.ndarray] = None  # 3×3 Affin-Matrix (Screen→LinearCart)
        self._inverse_matrix: Optional[np.ndarray] = None
        self._model_coords: ModelCoords   = ModelCoords()

    # ── Öffentliche API ────────────────────────────────────────────────

    @property
    def is_defined(self) -> bool:
        return self._is_defined

    @property
    def model_coords(self) -> ModelCoords:
        return self._model_coords

    def update_from_axis_points(self,
                                 axis_points: list,
                                 model_coords: ModelCoords,
                                 axes_required: DocumentAxesPointsRequired) -> None:
        """
        Berechnet die Transformation aus den Achsen-Punkten.
        Benötigt mindestens 3 Punkte für REQUIRED_3/REQUIRED_4 oder 2 für REQUIRED_2.
        """
        self._model_coords = model_coords
        self._clear()

        valid = [p for p in axis_points
                 if p.has_pos_graph()
                 and self._pair_is_finite(p.pos_screen)
                 and self._pair_is_finite(p.pos_graph)]

        if len(valid) < axes_required.value:
            return

        try:
            if axes_required == DocumentAxesPointsRequired.REQUIRED_4:
                screen, graph_x, graph_y = self._build_matrices_4axis(valid)
            elif axes_required == DocumentAxesPointsRequired.REQUIRED_2:
                screen, graph_x, graph_y = self._build_matrices_2axis(valid)
            else:
                screen = np.asarray(
                    [[p.pos_screen[0], p.pos_screen[1], 1.0] for p in valid],
                    dtype=float,
                )
                graph_x = np.asarray([p.pos_graph[0] for p in valid], dtype=float)
                graph_y = np.asarray([p.pos_graph[1] for p in valid], dtype=float)

            linear = np.asarray(
                [self._raw_to_linear_cartesian(gx, gy)
                 for gx, gy in zip(graph_x, graph_y)],
                dtype=float,
            )
            if (not np.all(np.isfinite(screen))
                    or not np.all(np.isfinite(linear))
                    or np.linalg.matrix_rank(screen) < 3):
                return

            m_x = np.linalg.lstsq(screen, linear[:, 0], rcond=None)[0]
            m_y = np.linalg.lstsq(screen, linear[:, 1], rcond=None)[0]
            matrix = np.asarray([m_x, m_y, [0.0, 0.0, 1.0]], dtype=float)
            inverse = np.linalg.inv(matrix)
            if not np.all(np.isfinite(matrix)) or not np.all(np.isfinite(inverse)):
                return
        except TransformError:
            self._clear()
            raise
        except (ArithmeticError, ValueError, np.linalg.LinAlgError) as exc:
            self._clear()
            raise TransformError(f"Ungültige Achsenkalibrierung: {exc}") from exc

        self._matrix = matrix
        self._inverse_matrix = inverse
        self._is_defined = True

    def screen_to_graph(self, sx: float, sy: float) -> Tuple[float, float]:
        """Wandelt Screen-Pixel in Roh-Graph-Koordinaten um."""
        if not self._is_defined or self._matrix is None:
            raise TransformError("Transformation ist nicht definiert.")
        if not self._pair_is_finite((sx, sy)):
            raise TransformError('Screen-Koordinaten müssen endlich sein.')
        try:
            vec = np.array([sx, sy, 1.0])
            lc = self._matrix @ vec          # linear-kartesisch
            result = self._linear_cartesian_to_raw(lc[0], lc[1])
        except TransformError:
            raise
        except (ArithmeticError, TypeError, ValueError, np.linalg.LinAlgError) as exc:
            raise TransformError(f"Screen-zu-Graph-Transformation fehlgeschlagen: {exc}") from exc
        if not self._pair_is_finite(result):
            raise TransformError('Transformation ergab keine endlichen Graph-Koordinaten.')
        return result

    def graph_to_screen(self, gx: float, gy: float) -> Tuple[float, float]:
        """Wandelt Roh-Graph-Koordinaten in Screen-Pixel um."""
        if not self._is_defined or self._inverse_matrix is None:
            raise TransformError("Transformation ist nicht definiert.")
        if not self._pair_is_finite((gx, gy)):
            raise TransformError('Graph-Koordinaten müssen endlich sein.')
        try:
            lc_x, lc_y = self._raw_to_linear_cartesian(gx, gy)
            vec = self._inverse_matrix @ np.array([lc_x, lc_y, 1.0])
            result = (float(vec[0]), float(vec[1]))
        except TransformError:
            raise
        except (ArithmeticError, TypeError, ValueError, np.linalg.LinAlgError) as exc:
            raise TransformError(f"Graph-zu-Screen-Transformation fehlgeschlagen: {exc}") from exc
        if not self._pair_is_finite(result):
            raise TransformError('Transformation ergab keine endlichen Screen-Koordinaten.')
        return result

    def screen_axis_directions(self) -> Tuple[Tuple[float, float],
                                               Tuple[float, float]]:
        """Liefert die beiden kalibrierten Achsenrichtungen im Bild.

        Die Segmentverfolgung nutzt sie nur als weiche Kreuzungsheuristik.
        Bei polaren oder noch nicht definierten Koordinaten sind die
        Bildschirmrichtungen die sichere, deterministische Naeherung.
        """
        if (not self._is_defined or self._inverse_matrix is None
                or self._model_coords.is_polar()):
            return ((1.0, 0.0), (0.0, 1.0))

        result = []
        for column in (0, 1):
            vector = np.asarray(self._inverse_matrix[:2, column], dtype=float)
            length = float(np.linalg.norm(vector))
            if not math.isfinite(length) or length <= 1e-12:
                return ((1.0, 0.0), (0.0, 1.0))
            vector /= length
            result.append((float(vector[0]), float(vector[1])))
        return result[0], result[1]

    def _clear(self) -> None:
        self._is_defined = False
        self._matrix = None
        self._inverse_matrix = None

    @staticmethod
    def _pair_is_finite(pair) -> bool:
        try:
            return len(pair) == 2 and all(math.isfinite(float(v)) for v in pair)
        except (TypeError, ValueError):
            return False

    # ── 2-Achsen-Modus ─────────────────────────────────────────────────

    @staticmethod
    def _build_matrices_2axis(valid_points: list):
        p0, p1 = valid_points[:2]
        sx0, sy0 = p0.pos_screen
        sx1, sy1 = p1.pos_screen
        gx0, gy0 = p0.pos_graph
        gx1, gy1 = p1.pos_graph

        dsx, dsy = sx1 - sx0, sy1 - sy0
        dgx, dgy = gx1 - gx0, gy1 - gy0
        if math.hypot(dsx, dsy) <= 1e-12 or math.hypot(dgx, dgy) <= 1e-15:
            raise TransformError('Die beiden Achsenpunkte müssen verschieden sein.')

        screen = np.asarray([
            [sx0, sy0, 1.0],
            [sx1, sy1, 1.0],
            [sx0 + dsy, sy0 - dsx, 1.0],
        ], dtype=float)
        graph_x = np.asarray([gx0, gx1, gx0 - dgy], dtype=float)
        graph_y = np.asarray([gy0, gy1, gy0 + dgx], dtype=float)
        return screen, graph_x, graph_y

    # ── 4-Achsen-Modus ─────────────────────────────────────────────────

    def _build_matrices_4axis(self, valid_points: list):
        """
        4-Achsen-Modus: Je 2 X-only und 2 Y-only Punkte.
        Berechnet virtuellen Ursprung als Schnitt der Achsengeraden.
        """
        x_only = [p for p in valid_points if p.is_x_only][:2]
        y_only = [p for p in valid_points if not p.is_x_only][:2]

        if len(x_only) < 2 or len(y_only) < 2:
            raise TransformError("Nicht genug X-only/Y-only Punkte für 4-Achsen-Modus.")

        return self._build_matrices_4axis_from_groups(x_only, y_only)

    def _build_matrices_4axis_from_groups(self, x_only: list, y_only: list):
        px0 = np.asarray(x_only[0].pos_screen, dtype=float)
        px1 = np.asarray(x_only[1].pos_screen, dtype=float)
        py0 = np.asarray(y_only[0].pos_screen, dtype=float)
        py1 = np.asarray(y_only[1].pos_screen, dtype=float)
        dx = px1 - px0
        dy = py1 - py0

        coefficients = np.column_stack((dx, -dy))
        if abs(float(np.linalg.det(coefficients))) <= 1e-12:
            raise TransformError('Achsengeraden sind parallel – keine Transformation möglich.')
        tx, ty = np.linalg.solve(coefficients, py0 - px0)
        intersection = px0 + tx * dx

        gx_intersection = self._interpolate_axis_value(
            x_only[0].pos_graph[0], x_only[1].pos_graph[0], float(tx),
            self._model_coords.is_log_x(), 'X',
        )
        gy_intersection = self._interpolate_axis_value(
            y_only[0].pos_graph[1], y_only[1].pos_graph[1], float(ty),
            self._model_coords.is_log_y(), 'Y',
        )

        x_far = max(x_only, key=lambda p: math.dist(p.pos_screen, intersection))
        y_far = max(y_only, key=lambda p: math.dist(p.pos_screen, intersection))
        screen = np.asarray([
            [intersection[0], intersection[1], 1.0],
            [x_far.pos_screen[0], x_far.pos_screen[1], 1.0],
            [y_far.pos_screen[0], y_far.pos_screen[1], 1.0],
        ], dtype=float)
        graph_x = np.asarray([
            gx_intersection, x_far.pos_graph[0], gx_intersection,
        ], dtype=float)
        graph_y = np.asarray([
            gy_intersection, gy_intersection, y_far.pos_graph[1],
        ], dtype=float)
        return screen, graph_x, graph_y

    @staticmethod
    def _interpolate_axis_value(start: float, stop: float, fraction: float,
                                logarithmic: bool, axis_name: str) -> float:
        if logarithmic:
            if start <= 0 or stop <= 0:
                raise TransformError(
                    f'Log-Skalierung: {axis_name}-Achsenwerte müssen positiv sein.'
                )
            return math.exp(
                math.log(start) + fraction * (math.log(stop) - math.log(start))
            )
        return start + fraction * (stop - start)

    # ── Koordinaten-Konvertierung ───────────────────────────────────────

    def _raw_to_linear_cartesian(self, raw_x: float, raw_y: float) -> Tuple[float, float]:
        """Roh-Graph → linear-kartesisch (Anwendung von Log, Polar-Umrechnung)."""
        if not self._pair_is_finite((raw_x, raw_y)):
            raise TransformError("Graph-Koordinaten müssen endlich sein.")
        x, y = float(raw_x), float(raw_y)

        # Polar-Radius-Offset entfernen
        if self._model_coords.is_polar() and not self._model_coords.is_log_y():
            y -= self._model_coords.origin_radius

        # Log-Skalierung X
        if self._model_coords.is_log_x():
            if x <= 0:
                raise TransformError(f"Log-Skalierung: X-Wert {x} ≤ 0 ist ungültig.")
            x = math.log(x)

        # Log-Skalierung Y / Radius
        if self._model_coords.is_log_y():
            offset = (self._model_coords.origin_radius
                      if self._model_coords.is_polar()
                      else 1.0)
            if not math.isfinite(offset) or offset <= 0:
                raise TransformError("Der Radius-Ursprung muss bei Log-Skalierung positiv sein.")
            if y <= 0:
                raise TransformError(f"Log-Skalierung: Y-Wert {y} ≤ 0 ist ungültig.")
            y = math.log(y) - math.log(offset)

        # Polar → Kartesisch
        if self._model_coords.is_polar():
            angle_rad = self._theta_to_radians(x)
            cx = y * math.cos(angle_rad)
            cy = y * math.sin(angle_rad)
            return cx, cy

        return x, y

    def _raw_to_linear_cartesian_scalar(self, raw_x: float, raw_y: float,
                                        component: str) -> float:
        lc_x, lc_y = self._raw_to_linear_cartesian(raw_x, raw_y)
        return lc_x if component == 'x' else lc_y

    def _linear_cartesian_to_raw(self, lc_x: float, lc_y: float) -> Tuple[float, float]:
        """Linear-kartesisch → Roh-Graph-Koordinaten (Umkehrung)."""
        if not self._pair_is_finite((lc_x, lc_y)):
            raise TransformError("Lineare Koordinaten müssen endlich sein.")
        x, y = float(lc_x), float(lc_y)

        # Kartesisch → Polar
        if self._model_coords.is_polar():
            angle_rad = math.atan2(y, x)
            radius    = math.sqrt(x * x + y * y)
            x = self._radians_to_theta(angle_rad)
            y = radius

        # Inverse Log Y
        if self._model_coords.is_log_y():
            offset = (self._model_coords.origin_radius
                      if self._model_coords.is_polar()
                      else 1.0)
            if not math.isfinite(offset) or offset <= 0:
                raise TransformError("Der Radius-Ursprung muss bei Log-Skalierung positiv sein.")
            y = math.exp(y + math.log(offset))

        # Inverse Log X
        if self._model_coords.is_log_x():
            x = math.exp(x)

        # Polar-Radius-Offset wiederherstellen
        if self._model_coords.is_polar() and not self._model_coords.is_log_y():
            y += self._model_coords.origin_radius

        return x, y

    # ── Winkel-Einheiten ────────────────────────────────────────────────

    def _theta_to_radians(self, theta: float) -> float:
        units = self._model_coords.units_theta
        match units:
            case CoordUnitsPolarTheta.DEGREES | \
                 CoordUnitsPolarTheta.DEGREES_MINUTES | \
                 CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS:
                return math.radians(theta)
            case CoordUnitsPolarTheta.GRADIANS:
                return theta * math.pi / 200.0
            case CoordUnitsPolarTheta.RADIANS:
                return theta
            case CoordUnitsPolarTheta.TURNS:
                return theta * 2.0 * math.pi
            case _:
                return math.radians(theta)

    def _radians_to_theta(self, rad: float) -> float:
        units = self._model_coords.units_theta
        match units:
            case CoordUnitsPolarTheta.DEGREES | \
                 CoordUnitsPolarTheta.DEGREES_MINUTES | \
                 CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS:
                return math.degrees(rad)
            case CoordUnitsPolarTheta.GRADIANS:
                return rad * 200.0 / math.pi
            case CoordUnitsPolarTheta.RADIANS:
                return rad
            case CoordUnitsPolarTheta.TURNS:
                return rad / (2.0 * math.pi)
            case _:
                return math.degrees(rad)
