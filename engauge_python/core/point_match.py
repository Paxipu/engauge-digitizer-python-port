"""
core/point_match.py  --  Engauge Digitizer Python Port
FFT-basierte Punkt-Erkennung (Point Match)

Port des C++ PointMatchAlgorithm:
  1. User klickt auf einen repraesentativen Punkt im gefilterten Bild
  2. Algorithmus extrahiert das Muster (Sample) um den Klick
  3. FFT-Kreuzkorrelation findet alle aehnlichen Muster im Bild
  4. Ergebnisse werden nach Korrelation sortiert (beste zuerst)
  5. User kann Kandidaten annehmen oder ablehnen

Abhaengigkeiten: numpy, scipy
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
from scipy.ndimage import label, maximum_filter
from scipy.signal import fftconvolve


# Pixel-Werte fuer die Korrelation (wie im C++ Original)
PIXEL_ON = 1.0
PIXEL_OFF = -1.0

# Schwellwert fuer log10(Korrelation) -- filtert Rauschen
CORRELATION_THRESHOLD = 1.0

# Rand um das Sample (verhindert Randeffekte)
SAMPLE_BORDER = 1

# Standard-Einstellungen
DEFAULT_MAX_POINT_SIZE = 48   # Max. Durchmesser des Suchbereichs in Pixeln


def _round_half_up(value: float) -> int:
    """Pixel-Rundung wie im C++-Original (floor(x + 0.5))."""
    return math.floor(value + 0.5)


def _point_size_pixels(value: float) -> int:
    """Konvertiert die native double-Einstellung wie C++ in ganze Pixel."""
    if isinstance(value, bool):
        raise ValueError("Die maximale Punktgröße muss numerisch sein.")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Die maximale Punktgröße muss numerisch sein.") from exc
    if not math.isfinite(numeric) or not 1.0 <= numeric <= 1024.0:
        raise ValueError(
            "Die maximale Punktgröße muss zwischen 1 und 1024 Pixeln liegen."
        )
    return math.floor(numeric)


def extract_sample(mask: np.ndarray,
                   click_x: int, click_y: int,
                   max_point_size: float = DEFAULT_MAX_POINT_SIZE
                   ) -> Optional[Tuple[np.ndarray, int, int]]:
    """
    Extrahiert das Muster um die Klickposition aus dem gefilterten Bild.

    Args:
        mask:           2D bool/int Array (True = Pixel gehoert zur Kurve)
        click_x, click_y: Klickposition in Bild-Pixeln
        max_point_size: Maximaler Durchmesser des Suchbereichs

    Returns:
        (sample_array, com_x, com_y) oder None wenn kein ON-Pixel im Bereich.
        sample_array: 2D float Array mit PIXEL_ON/PIXEL_OFF Werten
        com_x, com_y: Center-of-Mass der ON-Pixel (relativ zum Sample-Array)
    """
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2:
        raise ValueError("Die Punktmaske muss zweidimensional sein.")
    point_size = _point_size_pixels(max_point_size)
    h, w = mask.shape
    radius = point_size // 2

    # Alle Pixel im kreisfoermigen Bereich sammeln. Auch Offsets ausserhalb
    # des Bildes bleiben als OFF-Pixel Bestandteil der Vorlage. Andernfalls
    # schrumpft das Sample bei einem Klick am Bildrand, wodurch sich sein
    # Schwerpunkt und damit alle gefundenen Positionen verschieben.
    pixels = []  # (dx, dy, is_on)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            # Das Original prueft floor(sqrt(dx^2 + dy^2)) <= radius.
            # Insbesondere bei kleinen Vorlagen gehoeren dadurch auch die
            # diagonalen Randpixel zum Suchmuster.
            if math.floor(math.sqrt(dx * dx + dy * dy)) > radius:
                continue
            px = click_x + dx
            py = click_y + dy
            is_on = 0 <= px < w and 0 <= py < h and bool(mask[py, px])
            pixels.append((dx, dy, is_on))

    if not pixels:
        return None

    # Bounding Box der Offsets
    x_offsets = [p[0] for p in pixels]
    y_offsets = [p[1] for p in pixels]
    x_min = min(x_offsets) - SAMPLE_BORDER
    y_min = min(y_offsets) - SAMPLE_BORDER
    x_max = max(x_offsets) + SAMPLE_BORDER
    y_max = max(y_offsets) + SAMPLE_BORDER

    sw = x_max - x_min + 1
    sh = y_max - y_min + 1

    # Sample-Array initialisieren (alles OFF)
    sample = np.full((sh, sw), PIXEL_OFF, dtype=np.float64)

    # Pixel eintragen und Center-of-Mass berechnen (nur ON-Pixel)
    com_x_sum = 0.0
    com_y_sum = 0.0
    com_count = 0

    for dx, dy, is_on in pixels:
        sx = dx - x_min
        sy = dy - y_min
        if is_on:
            sample[sy, sx] = PIXEL_ON
            com_x_sum += sx
            com_y_sum += sy
            com_count += 1
        # OFF-Pixel bleiben bei PIXEL_OFF (bereits initialisiert)

    if com_count == 0:
        return None  # Kein ON-Pixel im Bereich

    com_x = _round_half_up(com_x_sum / com_count)
    com_y = _round_half_up(com_y_sum / com_count)

    return sample, com_x, com_y


def find_points(sample: np.ndarray,
                com_x: int, com_y: int,
                mask: np.ndarray,
                existing_points: List[Tuple[float, float]],
                max_point_size: float = DEFAULT_MAX_POINT_SIZE
                ) -> List[Tuple[float, float]]:
    """
    Findet alle Punkte im Bild, die dem Sample aehneln.

    Args:
        sample:          2D float Array (aus extract_sample)
        com_x, com_y:    Center-of-Mass des Samples
        mask:            2D bool/int Array (gefiltertes Bild)
        existing_points: Liste von (x, y) Positionen bereits vorhandener Punkte
        max_point_size:  Max. Punkt-Durchmesser (fuer Ausschlusszone)

    Returns:
        Liste von (x, y) Screen-Koordinaten, sortiert nach Korrelation (beste zuerst)
    """
    mask = np.asarray(mask, dtype=bool)
    sample = np.asarray(sample, dtype=float)
    if mask.ndim != 2 or sample.ndim != 2:
        raise ValueError("Bildmaske und Sample müssen zweidimensional sein.")
    if sample.size == 0 or not np.all(np.isfinite(sample)):
        raise ValueError("Das Sample muss endlich und nicht leer sein.")
    point_size = _point_size_pixels(max_point_size)
    h, w = mask.shape
    sh, sw = sample.shape
    if not (0 <= com_x < sw and 0 <= com_y < sh):
        raise ValueError("Der Sample-Schwerpunkt liegt außerhalb des Samples.")
    if h == 0 or w == 0:
        return []

    # -- Bild-Array aufbauen (ON/OFF) --
    image = np.where(mask, PIXEL_ON, PIXEL_OFF).astype(np.float64)

    # -- Bestehende Punkte ausmaskieren (kreisfoermige Ausschlusszonen) --
    separation = point_size
    for ex, ey in existing_points:
        if math.isfinite(ex) and math.isfinite(ey):
            _mask_circle(
                image, _round_half_up(ex), _round_half_up(ey), separation
            )

    # Lineare (nicht zirkuläre) FFT-Korrelation. Die asymmetrische OFF-Padding-
    # Breite richtet den Sample-Schwerpunkt exakt auf jedes Bildpixel aus. Das
    # funktioniert auch, wenn das Sample größer als das Bild ist.
    padded_image = np.pad(
        image,
        ((com_y, sh - 1 - com_y), (com_x, sw - 1 - com_x)),
        mode="constant",
        constant_values=PIXEL_OFF,
    )
    conv = fftconvolve(padded_image, sample[::-1, ::-1], mode="valid")

    # -- Lokale Maxima finden --
    with np.errstate(divide='ignore', invalid='ignore'):
        log_conv = np.log10(np.maximum(conv, 1e-30))

    # Maximum-Filter: jeder Pixel wird durch das Maximum seiner 3x3-Umgebung ersetzt
    local_max = maximum_filter(log_conv, size=3)

    # Ein Pixel ist ein lokales Maximum wenn er gleich dem Maximum seiner Umgebung ist
    # UND ueber dem Schwellwert liegt
    is_peak = (log_conv >= local_max) & (log_conv > CORRELATION_THRESHOLD)

    # -- Kandidaten extrahieren und sortieren --
    peak_labels, peak_count = label(is_peak, structure=np.ones((3, 3), dtype=int))
    if peak_count == 0:
        return []

    # Ein flaches Maximum ist ein Kandidat, nicht ein Kandidat pro Pixel. Bei
    # exakten Gleichständen gewinnt deterministisch die kleinste Zeile/Spalte.
    candidates: List[Tuple[float, int, int]] = []
    for component in range(1, peak_count + 1):
        coordinates = np.argwhere(peak_labels == component)
        values = conv[coordinates[:, 0], coordinates[:, 1]]
        best_value = float(np.max(values))
        best_coordinates = coordinates[values == best_value]
        best_y, best_x = best_coordinates[0]
        candidates.append((best_value, int(best_y), int(best_x)))

    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    # Die aufwendige FFT-, Komponenten- und Sortierarbeit ist an dieser Stelle
    # bereits abgeschlossen. Ein nachtraeglicher harter 500er-Schnitt verlor
    # daher lediglich gueltige Treffer, ohne Rechenzeit oder Speicher zu sparen.
    return [(float(x), float(y)) for _, y, x in candidates]


def _mask_circle(image: np.ndarray,
                 cx: int, cy: int, radius: int) -> None:
    """Setzt alle Pixel in einem Kreis auf PIXEL_OFF."""
    h, w = image.shape
    y_lo = max(0, cy - radius)
    y_hi = min(h, cy + radius + 1)

    for y in range(y_lo, y_hi):
        dy = y - cy
        rad_sq = radius * radius - dy * dy
        if rad_sq >= 0:
            x_dist = int(math.sqrt(rad_sq))
            x_lo = max(0, cx - x_dist)
            x_hi = min(w, cx + x_dist + 1)
            image[y, x_lo:x_hi] = PIXEL_OFF
