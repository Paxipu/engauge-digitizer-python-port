"""
core/filter_image.py  –  Engauge Digitizer Python Port
Bild-Filterung: Color-Filter und Grid-Removal

Absicherungen der Python-Implementierung:
  - Bounds-Checking bei Grid-Removal
  - Margin-Color-Erkennung über alle Randpixel mit Toleranz-Clustering
  - Alpha-Kanal wird korrekt behandelt (RGBA-Unterstützung)
  - Modular aufgebaut: jeder Filter-Modus als separate Funktion
"""
from __future__ import annotations

import math
from collections import deque
from typing import Tuple

import numpy as np
from PIL import Image

from core.models import ColorFilterMode, ModelColorFilter, ModelGridRemoval
from core.transform import TransformError


# ── Hilfsfunktionen ────────────────────────────────────────────────────

def rgb_to_hsv(r: int, g: int, b: int) -> Tuple[float, float, float]:
    """RGB (0-255) → HSV (H: 0-1, S: 0-1, V: 0-1)."""
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    cmax = max(rf, gf, bf)
    cmin = min(rf, gf, bf)
    delta = cmax - cmin

    v = cmax
    s = (delta / cmax) if cmax > 0 else 0.0

    if delta < 1e-10:
        h = 0.0
    elif cmax == rf:
        h = ((gf - bf) / delta) % 6.0
    elif cmax == gf:
        h = ((bf - rf) / delta) + 2.0
    else:
        h = ((rf - gf) / delta) + 4.0
    h /= 6.0

    return h, s, v


def get_intensity(r: int, g: int, b: int) -> float:
    """RGB-Vektorlänge (0-1), entsprechend ColorFilterStrategyIntensity."""
    return math.sqrt(r * r + g * g + b * b) / (255.0 * math.sqrt(3.0))


def colors_similar(rgb1: Tuple[int, int, int],
                   rgb2: Tuple[int, int, int],
                   tolerance_bits: int = 4) -> bool:
    """
    Vergleicht zwei RGB-Farben mit 4-Bit-Toleranz (wie C++ MASK=0xf0f0f0f0).
    """
    mask = (0xFF >> tolerance_bits) << tolerance_bits
    return ((rgb1[0] & mask) == (rgb2[0] & mask) and
            (rgb1[1] & mask) == (rgb2[1] & mask) and
            (rgb1[2] & mask) == (rgb2[2] & mask))


def detect_background_color(img_array: np.ndarray) -> Tuple[int, int, int]:
    """
    Erkennt die Hintergrundfarbe anhand der Bildränder.
    Zählt alle Randpixel und nimmt den häufigsten Farbcluster.
    """
    img_array = np.asarray(img_array)
    if img_array.ndim != 3 or img_array.shape[2] < 3:
        raise ValueError("Das Bildarray muss mindestens drei Farbkanäle besitzen.")
    rows, cols = img_array.shape[:2]
    if rows == 0 or cols == 0:
        raise ValueError("Aus einem leeren Bild kann kein Hintergrund bestimmt werden.")

    # Reihenfolge wie im C++-Original: obere/untere Pixel spaltenweise,
    # danach linke/rechte Pixel zeilenweise. Sie entscheidet bei exakt gleich
    # grossen Farbclustern deterministisch ueber den Gewinner.
    border_pixels: list = []
    for column in range(cols):
        border_pixels.append(tuple(img_array[0, column, :3]))
        border_pixels.append(tuple(img_array[rows - 1, column, :3]))
    for row in range(rows):
        border_pixels.append(tuple(img_array[row, 0, :3]))
        border_pixels.append(tuple(img_array[row, cols - 1, :3]))

    # Häufigste Farbe mit Toleranz-Clustering. Wie im C++-Original bleibt als
    # Hintergrundwert die erste echte Farbe des Gewinner-Clusters erhalten.
    from collections import Counter
    quantized = [tuple(int(channel) & 0xF0 for channel in pixel)
                 for pixel in border_pixels]
    winning_cluster = Counter(quantized).most_common(1)[0][0]
    representative = border_pixels[quantized.index(winning_cluster)]
    return tuple(int(channel) for channel in representative)


# ── Pixel-Filter-Funktionen ────────────────────────────────────────────

def _in_range(value: float, low: float, high: float) -> bool:
    """
    Prüft ob value in [low, high] liegt, mit Wraparound-Unterstützung (z.B. Hue 350°-10°).
    """
    if low <= high:
        return low <= value <= high
    else:
        # Wraparound (z.B. Hue: low=0.9, high=0.1 umschließt 0.0)
        return value >= low or value <= high


def pixel_is_on_foreground(r: int, g: int, b: int,
                           bg_r: int, bg_g: int, bg_b: int) -> bool:
    return not colors_similar((r, g, b), (bg_r, bg_g, bg_b))


def pixel_is_on_hue(r: int, g: int, b: int, low: float, high: float) -> bool:
    h, s, v = rgb_to_hsv(r, g, b)
    # QColor::hueF() liefert nur fuer exakt achromatische Farben -1. Auch
    # schwach gesaettigte Pixel besitzen daher im Original einen gueltigen Hue.
    return s > 0.0 and _in_range(h, low, high)


def pixel_is_on_saturation(r: int, g: int, b: int, low: float, high: float) -> bool:
    _, s, _ = rgb_to_hsv(r, g, b)
    return _in_range(s, low, high)


def pixel_is_on_value(r: int, g: int, b: int, low: float, high: float) -> bool:
    _, _, v = rgb_to_hsv(r, g, b)
    return _in_range(v, low, high)


def pixel_is_on_intensity(r: int, g: int, b: int, low: float, high: float) -> bool:
    intensity = get_intensity(r, g, b)
    return _in_range(intensity, low, high)


# ── Haupt-Filter-Klasse ────────────────────────────────────────────────

class ColorFilter:
    """
    Filtert ein PIL-Bild auf ein binäres Schwarz/Weiß-Bild.
    Schwarz = aktive Pixel (entspricht den gefilterten Kurven-Pixeln).
    """

    def __init__(self, model: ModelColorFilter) -> None:
        self._model = model

    def apply(self, image: Image.Image) -> np.ndarray:
        """
        Gibt ein boolesches NumPy-Array zurück (True = aktiver Pixel).
        Shape: (H, W)
        """
        img = image.convert("RGBA")
        arr = np.array(img, dtype=np.uint8)   # (H, W, 4)
        H, W = arr.shape[:2]
        if H == 0 or W == 0:
            return np.zeros((H, W), dtype=bool)

        r = arr[:, :, 0].astype(np.float32)
        g = arr[:, :, 1].astype(np.float32)
        b = arr[:, :, 2].astype(np.float32)

        model = self._model
        mode  = model.mode
        if not math.isfinite(model.low) or not math.isfinite(model.high):
            raise ValueError("Filtergrenzen müssen endlich sein.")
        bg = detect_background_color(arr)
        # Die 4-Bit-Clusterung dient nur zur Wahl der repraesentativen
        # Randfarbe. Anschliessend vergleicht Engauge jedes Pixel exakt mit
        # dieser RGB-Farbe; aehnliche, aber echte Kurvenfarben duerfen nicht
        # zusammen mit dem Hintergrund verschwinden.
        background_mask = (
            (arr[:, :, 0] == bg[0])
            & (arr[:, :, 1] == bg[1])
            & (arr[:, :, 2] == bg[2])
        )

        if mode == ColorFilterMode.FOREGROUND:
            distance = np.sqrt(
                (r - bg[0]) ** 2 + (g - bg[1]) ** 2 + (b - bg[2]) ** 2
            ) / (255.0 * math.sqrt(3.0))
            result = self._range_mask(distance, model.low, model.high)

        elif mode == ColorFilterMode.HUE:
            h_arr, s_arr, _ = self._rgb_to_hsv_arrays(r, g, b)
            achromatic_mask = s_arr <= 0.0
            result = self._range_mask(h_arr, model.low, model.high)
            result = result & ~achromatic_mask

        elif mode == ColorFilterMode.SATURATION:
            _, s_arr, _ = self._rgb_to_hsv_arrays(r, g, b)
            result = self._range_mask(s_arr, model.low, model.high)

        elif mode == ColorFilterMode.VALUE:
            _, _, v_arr = self._rgb_to_hsv_arrays(r, g, b)
            result = self._range_mask(v_arr, model.low, model.high)

        elif mode == ColorFilterMode.INTENSITY:
            intensity = np.sqrt(r * r + g * g + b * b) / (
                255.0 * math.sqrt(3.0)
            )
            result = self._range_mask(intensity, model.low, model.high)

        else:
            result = np.zeros((H, W), dtype=bool)

        return (result & ~background_mask).astype(bool)

    @staticmethod
    def _range_mask(values: np.ndarray, low: float, high: float) -> np.ndarray:
        """Bereichsmaske mit dem vom Original unterstützten Wraparound."""
        if low <= high:
            return (values >= low) & (values <= high)
        return (values >= low) | (values <= high)

    @staticmethod
    def _rgb_to_hsv_arrays(r: np.ndarray, g: np.ndarray,
                            b: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Vektorisierte RGB→HSV Konvertierung."""
        rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
        cmax = np.maximum(np.maximum(rf, gf), bf)
        cmin = np.minimum(np.minimum(rf, gf), bf)
        delta = cmax - cmin

        v = cmax
        s = np.zeros_like(delta)
        np.divide(delta, cmax, out=s, where=cmax > 0)

        # Hue
        h = np.zeros_like(rf)
        mask_r = (cmax == rf) & (delta > 0)
        mask_g = (cmax == gf) & (delta > 0)
        mask_b = (cmax == bf) & (delta > 0)
        h[mask_r] = ((gf[mask_r] - bf[mask_r]) / delta[mask_r]) % 6.0
        h[mask_g] = ((bf[mask_g] - rf[mask_g]) / delta[mask_g]) + 2.0
        h[mask_b] = ((rf[mask_b] - gf[mask_b]) / delta[mask_b]) + 4.0
        h /= 6.0
        h = np.clip(h, 0.0, 1.0)

        return h, s, v

    def pixel_is_on(self, r: int, g: int, b: int) -> bool:
        """Einzelner Pixel-Test ohne bildabhängige Hintergrundserkennung."""
        model = self._model
        if model.mode == ColorFilterMode.FOREGROUND:
            distance = math.sqrt(
                (r - model.foreground_r) ** 2
                + (g - model.foreground_g) ** 2
                + (b - model.foreground_b) ** 2
            ) / (255.0 * math.sqrt(3.0))
            return _in_range(distance, model.low, model.high)
        if model.mode == ColorFilterMode.HUE:
            return pixel_is_on_hue(r, g, b, model.low, model.high)
        if model.mode == ColorFilterMode.SATURATION:
            return pixel_is_on_saturation(r, g, b, model.low, model.high)
        if model.mode == ColorFilterMode.VALUE:
            return pixel_is_on_value(r, g, b, model.low, model.high)
        if model.mode == ColorFilterMode.INTENSITY:
            return pixel_is_on_intensity(r, g, b, model.low, model.high)
        return False


# ── Grid-Removal ───────────────────────────────────────────────────────

class _GridTriangleFill:
    """Scanline-Füllung entsprechend ``GridTriangleFill`` im Original."""

    @staticmethod
    def _draw_line(mask: np.ndarray, x0: int, x1: int, y: int) -> None:
        if x0 > x1:
            x0, x1 = x1, x0
        height, width = mask.shape
        if not 0 <= y < height:
            return
        x0 = max(0, x0)
        x1 = min(width - 1, x1)
        if x0 <= x1:
            mask[y, x0:x1 + 1] = True

    @classmethod
    def fill(cls, mask: np.ndarray,
             p0: Tuple[int, int],
             p1: Tuple[int, int],
             p2: Tuple[int, int]) -> None:
        # Das native GridTriangleFill behandelt Koordinate null als
        # undefinierten Eckpunkt. Dieses Verhalten verhindert auch, dass eine
        # Heilstrecke unkontrolliert über den Bildrand hinaus gezogen wird.
        if not all(x > 0 and y > 0 for x, y in (p0, p1, p2)):
            return

        p0, p1, p2 = sorted((p0, p1, p2), key=lambda point: (point[1], point[0]))
        if p1[1] == p2[1]:
            cls._flat_bottom(mask, p0, p1, p2)
        elif p0[1] == p1[1]:
            cls._flat_top(mask, p0, p1, p2)
        else:
            fraction = (p1[1] - p0[1]) / (p2[1] - p0[1])
            p3 = (
                math.floor(p0[0] + fraction * (p2[0] - p0[0])),
                p1[1],
            )
            cls._flat_bottom(mask, p0, p1, p3)
            cls._flat_top(mask, p1, p3, p2)

    @classmethod
    def _flat_bottom(cls, mask: np.ndarray,
                     p0: Tuple[int, int],
                     p1: Tuple[int, int],
                     p2: Tuple[int, int]) -> None:
        denominator0 = p1[1] - p0[1]
        denominator1 = p2[1] - p0[1]
        if denominator0 == 0 or denominator1 == 0:
            cls._draw_line(mask, p0[0], p2[0], p0[1])
            return

        inverse_slope0 = (p1[0] - p0[0]) / denominator0
        inverse_slope1 = (p2[0] - p0[0]) / denominator1
        if inverse_slope0 > inverse_slope1:
            inverse_slope0, inverse_slope1 = inverse_slope1, inverse_slope0

        x0 = float(p0[0])
        x1 = float(p0[0])
        for y in range(p0[1], p1[1] + 1):
            cls._draw_line(mask, math.floor(x0), math.floor(x1), y)
            x0 += inverse_slope0
            x1 += inverse_slope1

    @classmethod
    def _flat_top(cls, mask: np.ndarray,
                  p0: Tuple[int, int],
                  p1: Tuple[int, int],
                  p2: Tuple[int, int]) -> None:
        denominator0 = p2[1] - p0[1]
        denominator1 = p2[1] - p1[1]
        if denominator0 == 0 or denominator1 == 0:
            cls._draw_line(mask, p0[0], p2[0], p0[1])
            return

        inverse_slope0 = (p2[0] - p0[0]) / denominator0
        inverse_slope1 = (p2[0] - p1[0]) / denominator1
        if inverse_slope1 > inverse_slope0:
            inverse_slope0, inverse_slope1 = inverse_slope1, inverse_slope0

        x0 = float(p2[0])
        x1 = float(p2[0])
        for y in range(p2[1], p0[1] - 1, -1):
            cls._draw_line(mask, math.floor(x0), math.floor(x1), y)
            x0 -= inverse_slope0
            x1 -= inverse_slope1


class _GridHealer:
    """Referenznaher Port der horizontalen und vertikalen GridHealer."""

    def __init__(self, close_distance: float, *, horizontal: bool) -> None:
        self._close_distance = close_distance
        self._horizontal = horizontal
        self._pairs_below: list[Tuple[int, int]] = []
        self._pairs_above: list[Tuple[int, int]] = []
        self._black_below: dict[int, int] = {}
        self._black_above: dict[int, int] = {}
        self._max_point_separation = -1

    def add_mutual_pair(self, p0: Tuple[int, int],
                        p1: Tuple[int, int]) -> None:
        self._pairs_below.append(p0)
        self._pairs_above.append(p1)

    @staticmethod
    def _pixel_is_on(mask: np.ndarray, point: Tuple[int, int]) -> bool:
        x, y = point
        height, width = mask.shape
        return 0 <= x < width and 0 <= y < height and bool(mask[y, x])

    def _save_gap_separation(self, gap_separation: int) -> None:
        # Bei close_distance < Breite des gelöschten Bandes existiert keine
        # geometrisch zulässige Verbindung. Das native Quadratwurzelmodell
        # ist dann außerhalb seines Definitionsbereichs.
        if (
            not math.isfinite(self._close_distance)
            or self._close_distance < gap_separation
        ):
            self._max_point_separation = -1
            return
        if self._close_distance == 0:
            self._max_point_separation = 0
            return
        ratio = gap_separation / self._close_distance
        horizontal_distance = self._close_distance * math.sqrt(
            max(0.0, 1.0 - ratio * ratio)
        )
        self._max_point_separation = math.floor(horizontal_distance)

    def _apply_mutual_pairs(self, mask: np.ndarray) -> None:
        for p0, p1 in zip(self._pairs_below, self._pairs_above):
            if self._horizontal:
                independent0, dependent0 = p0
                independent1, dependent1 = p1
                gap_separation = abs(p1[1] - p0[1])
            else:
                independent0, dependent0 = p0[1], p0[0]
                independent1, dependent1 = p1[1], p1[0]
                gap_separation = abs(p1[0] - p0[0])

            if self._pixel_is_on(mask, p0):
                self._black_below[independent0] = dependent0
            if self._pixel_is_on(mask, p1):
                self._black_above[independent1] = dependent1
            self._save_gap_separation(gap_separation)

    @staticmethod
    def _component_reaches_threshold(mask: np.ndarray,
                                     start: Tuple[int, int],
                                     threshold: int) -> bool:
        if threshold <= 0:
            return True
        if not _GridHealer._pixel_is_on(mask, start):
            return False

        height, width = mask.shape
        queue = deque([start])
        visited = {start}
        count = 0
        while queue:
            x, y = queue.popleft()
            if not mask[y, x]:
                continue
            count += 1
            if count >= threshold:
                return True
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    point = (x + dx, y + dy)
                    if (
                        point not in visited
                        and 0 <= point[0] < width
                        and 0 <= point[1] < height
                    ):
                        visited.add(point)
                        if mask[point[1], point[0]]:
                            queue.append(point)
        return False

    def _points_are_good(self, mask: np.ndarray,
                         p0: Tuple[int, int],
                         p1: Tuple[int, int]) -> bool:
        threshold = math.floor(self._close_distance)
        return (
            self._component_reaches_threshold(mask, p0, threshold)
            and self._component_reaches_threshold(mask, p1, threshold)
        )

    def _point(self, independent: int, dependent: int) -> Tuple[int, int]:
        if self._horizontal:
            return independent, dependent
        return dependent, independent

    def _heal_range_pair(self, mask: np.ndarray,
                         below_start: int,
                         below_end: int,
                         above_start: int,
                         above_end: int) -> None:
        p0 = self._point(below_start, self._black_below[below_start])
        p1 = self._point(below_end, self._black_below[below_end])
        p2 = self._point(above_end, self._black_above[above_end])
        p3 = self._point(above_start, self._black_above[above_start])
        if not self._points_are_good(mask, p0, p2):
            return

        # Ein Viereck wird wie im Original als Vereinigung zweier Dreiecke
        # gefüllt. Das erhält auch schräge und unterschiedlich breite
        # Kurvenbereiche, statt nur deren zwei nächste Pixel zu verbinden.
        _GridTriangleFill.fill(mask, p0, p1, p2)
        _GridTriangleFill.fill(mask, p0, p3, p2)

    def _heal_below_range(self, mask: np.ndarray,
                          below_start: int,
                          below_end_exclusive: int,
                          max_separation: int) -> None:
        above_out_of_bounds = below_end_exclusive + max_separation + 1
        above_end = 0
        for above_start in range(
            below_start - max_separation,
            above_out_of_bounds + 1,
        ):
            if not (
                above_end < above_start
                and above_start in self._black_above
                and above_start < above_out_of_bounds
            ):
                continue

            for above_end in range(above_start + 1, above_out_of_bounds + 1):
                if (
                    above_end not in self._black_above
                    or above_end == above_out_of_bounds
                ):
                    below_start_near = max(
                        below_start,
                        above_start - max_separation,
                    )
                    below_end_near = min(
                        below_end_exclusive - 1,
                        above_end + max_separation,
                    )
                    if below_start_near <= below_end_near:
                        self._heal_range_pair(
                            mask,
                            below_start_near,
                            below_end_near,
                            above_start,
                            above_end - 1,
                        )
                        break

    def heal(self, mask: np.ndarray) -> None:
        self._apply_mutual_pairs(mask)
        if (
            not self._black_below
            or not self._black_above
            or self._max_point_separation < 0
        ):
            return

        # Eine größere unabhängige Verschiebung als die Bildausdehnung
        # kann keine zusätzlichen Gegenpixel finden, begrenzt aber manipulierte
        # oder defekte Eingabewerte auf endliche Laufzeit.
        max_separation = min(
            self._max_point_separation,
            max(mask.shape),
        )
        first = min(min(self._black_below), min(self._black_above))
        last = max(max(self._black_below), max(self._black_above))
        below_end = 0
        for below_start in range(first, last + 1):
            if not (
                below_end < below_start
                and below_start in self._black_below
            ):
                continue

            below_out_of_bounds = last + 1
            for below_end in range(below_start + 1, below_out_of_bounds + 1):
                if (
                    below_end not in self._black_below
                    or below_end == below_out_of_bounds
                ):
                    self._heal_below_range(
                        mask,
                        below_start,
                        below_end,
                        max_separation,
                    )
                    break


class GridRemoval:
    """
    Entfernt Gitternetz-Linien aus einem gefilterten Bild.
    Bugfix: Vollständiger Bounds-Check vor setPixel-Operationen.
    """
    HALF_WIDTH = 1   # Linienbreite = 2*HALF_WIDTH+1 Pixel

    def __init__(self, model: ModelGridRemoval) -> None:
        self._model = model

    def apply(self, binary_mask: np.ndarray,
              transform,  # Transformation-Objekt
              image_width: int,
              image_height: int) -> np.ndarray:
        """
        Entfernt Gitternetz-Linien aus dem binären Masken-Array.
        transform wird benötigt, um Graph-Koordinaten → Screen umzurechnen.
        """
        if not self._model.remove_grid or not transform.is_defined:
            return binary_mask

        if binary_mask.ndim != 2:
            raise ValueError("Die Gittermaske muss zweidimensional sein.")
        result = binary_mask.copy()
        model  = self._model
        height, width = result.shape
        width = min(width, max(0, image_width))
        height = min(height, max(0, image_height))
        if width == 0 or height == 0:
            return result
        healers: list[_GridHealer] = []

        # Engauge begrenzt jede zu entfernende Linie auf den im Modell
        # gespeicherten Start-/Stopbereich. Die zuvor verwendeten sichtbaren
        # Bildecken verlängerten kurze Gittersegmente bis zum Bildrand und
        # konnten dadurch echte Kurvenpixel außerhalb des Gitters löschen.
        visible_x: Tuple[float, float] | None = None
        visible_y: Tuple[float, float] | None = None
        if model.stop_x is None or model.stop_y is None:
            graph_corners: list[Tuple[float, float]] = []
            for screen_corner in (
                (0.0, 0.0),
                (float(width - 1), 0.0),
                (0.0, float(height - 1)),
                (float(width - 1), float(height - 1)),
            ):
                try:
                    graph_corners.append(transform.screen_to_graph(*screen_corner))
                except TransformError:
                    continue
            if graph_corners:
                visible_x = (
                    min(point[0] for point in graph_corners),
                    max(point[0] for point in graph_corners),
                )
                visible_y = (
                    min(point[1] for point in graph_corners),
                    max(point[1] for point in graph_corners),
                )

        # Konstantes Graph-X beziehungsweise Graph-Y ist auch bei gedrehten,
        # gescherten und logarithmischen kartesischen Achsen eine Screen-Gerade.
        for i in range(model.count_x):
            x_graph = model.start_x + i * model.step_x
            if model.stop_y is None:
                if visible_y is None:
                    continue
                y_start, y_stop = visible_y
            else:
                y_start, y_stop = model.start_y, model.stop_y
            try:
                start = transform.graph_to_screen(x_graph, y_start)
                stop = transform.graph_to_screen(x_graph, y_stop)
            except TransformError:
                continue
            healer = self._remove_screen_line(
                result, start, stop, width, height
            )
            if healer is not None:
                healers.append(healer)

        for i in range(model.count_y):
            y_graph = model.start_y + i * model.step_y
            if model.stop_x is None:
                if visible_x is None:
                    continue
                x_start, x_stop = visible_x
            else:
                x_start, x_stop = model.start_x, model.stop_x
            try:
                start = transform.graph_to_screen(x_start, y_graph)
                stop = transform.graph_to_screen(x_stop, y_graph)
            except TransformError:
                continue
            healer = self._remove_screen_line(
                result, start, stop, width, height
            )
            if healer is not None:
                healers.append(healer)

        # Erst nach dem Entfernen aller Rasterlinien ist das Bild stabil.
        # Anschließend werden die gespeicherten Gegenpixel je Linie in der
        # nativen Reihenfolge verarbeitet.
        visible_result = result[:height, :width]
        for healer in healers:
            healer.heal(visible_result)

        return result

    def _remove_screen_line(self, mask: np.ndarray,
                            start: Tuple[float, float],
                            stop: Tuple[float, float],
                            width: int,
                            height: int) -> _GridHealer | None:
        clipped = self._clip_line(start, stop, width, height)
        if clipped is None:
            return None
        (x0, y0), (x1, y1) = clipped
        if abs(x1 - x0) > abs(y1 - y0):
            healer = _GridHealer(
                self._model.close_distance,
                horizontal=True,
            )
            # Bei einer vorwiegend horizontalen Linie verbreitert Engauge nur
            # in Y-Richtung. Ein quadratischer 3x3-Pinsel wuerde das Segment an
            # beiden Enden ungewollt um je einen Pixel verlaengern.
            x_min = min(self._floor_screen(x0), self._floor_screen(x1))
            x_max = max(self._floor_screen(x0), self._floor_screen(x1))
            y_at_min = self._floor_screen(y0 if x0 < x1 else y1)
            y_at_max = self._floor_screen(y1 if x0 < x1 else y0)
            span = x_max - x_min
            for x in range(x_min, x_max + 1):
                fraction = (x - x_min) / span if span else 0.0
                y = math.floor(
                    0.5 + (1.0 - fraction) * y_at_min + fraction * y_at_max
                )
                if 0 <= x < width:
                    y_lo = max(0, y - self.HALF_WIDTH)
                    y_hi = min(height, y + self.HALF_WIDTH + 1)
                    mask[y_lo:y_hi, x] = False
                healer.add_mutual_pair(
                    (x, y - self.HALF_WIDTH - 1),
                    (x, y + self.HALF_WIDTH + 1),
                )
        else:
            healer = _GridHealer(
                self._model.close_distance,
                horizontal=False,
            )
            y_min = min(self._floor_screen(y0), self._floor_screen(y1))
            y_max = max(self._floor_screen(y0), self._floor_screen(y1))
            x_at_min = self._floor_screen(x0 if y0 < y1 else x1)
            x_at_max = self._floor_screen(x1 if y0 < y1 else x0)
            span = y_max - y_min
            for y in range(y_min, y_max + 1):
                fraction = (y - y_min) / span if span else 0.0
                x = math.floor(
                    0.5 + (1.0 - fraction) * x_at_min + fraction * x_at_max
                )
                if 0 <= y < height:
                    x_lo = max(0, x - self.HALF_WIDTH)
                    x_hi = min(width, x + self.HALF_WIDTH + 1)
                    mask[y, x_lo:x_hi] = False
                healer.add_mutual_pair(
                    (x - self.HALF_WIDTH - 1, y),
                    (x + self.HALF_WIDTH + 1, y),
                )
        return healer

    @staticmethod
    def _floor_screen(value: float) -> int:
        """Floor ohne Pixelversatz durch winziges Matrix-Rundungsrauschen."""
        nearest_integer = round(value)
        if abs(value - nearest_integer) <= 1e-9:
            return int(nearest_integer)
        return math.floor(value)

    @staticmethod
    def _clip_line(start: Tuple[float, float], stop: Tuple[float, float],
                   width: int, height: int):
        """Liang-Barsky-Clipping gegen das sichtbare Bildrechteck."""
        x0, y0 = start
        x1, y1 = stop
        if not all(math.isfinite(value) for value in (x0, y0, x1, y1)):
            return None
        dx, dy = x1 - x0, y1 - y0
        lower, upper = 0.0, 1.0
        for direction, distance in (
            (-dx, x0),
            (dx, width - 1 - x0),
            (-dy, y0),
            (dy, height - 1 - y0),
        ):
            if abs(direction) <= 1e-15:
                if distance < 0:
                    return None
                continue
            ratio = distance / direction
            if direction < 0:
                lower = max(lower, ratio)
            else:
                upper = min(upper, ratio)
            if lower > upper:
                return None
        return (
            (x0 + lower * dx, y0 + lower * dy),
            (x0 + upper * dx, y0 + upper * dy),
        )

    def _remove_vertical_line(self, mask: np.ndarray, x_screen: int,
                               width: int, height: int) -> None:
        for dx in range(-self.HALF_WIDTH, self.HALF_WIDTH + 1):
            xi = x_screen + dx
            if 0 <= xi < width:             # Bugfix: Bounds-Check
                mask[:, xi] = False

    def _remove_horizontal_line(self, mask: np.ndarray, y_screen: int,
                                  width: int, height: int) -> None:
        for dy in range(-self.HALF_WIDTH, self.HALF_WIDTH + 1):
            yi = y_screen + dy
            if 0 <= yi < height:            # Bugfix: Bounds-Check
                mask[yi, :] = False


# ── Kombinierter Filter ────────────────────────────────────────────────

def apply_image_filter(image: Image.Image,
                       model_filter: ModelColorFilter,
                       model_grid: ModelGridRemoval,
                       transform=None) -> np.ndarray:
    """
    Wendet Farb-Filter und Grid-Removal auf ein Bild an.
    Gibt ein boolesches Array zurück (True = Kurven-Pixel).
    """
    color_filter = ColorFilter(model_filter)
    mask = color_filter.apply(image)

    if model_grid.remove_grid and transform is not None and transform.is_defined:
        grid_removal = GridRemoval(model_grid)
        mask = grid_removal.apply(mask, transform,
                                  image.width, image.height)
    return mask
