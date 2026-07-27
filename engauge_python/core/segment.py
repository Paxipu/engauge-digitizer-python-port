"""
core/segment.py  –  Engauge Digitizer Python Port
Segment-Erkennung: automatisches Verfolgen von Kurven im gefilterten Bild

Algorithmus (entspricht C++ SegmentFactory::makeSegments):
  Spalten-für-Spalten-Scan des binären Masken-Bildes.
  Ein "Run" = zusammenhängende On-Pixel in einer Spalte.
  Ein "Segment" = Kette von Runs über mehrere Spalten.

Eigenschaften der Python-Implementierung:
  - Keine raw-Pointer, kein manuelles Memory-Management
  - Bounds-Checks eingebaut (keine Array-Überläufe möglich)
  - adjacentRuns() und adjacentSegments() erzeugen keine Doppelzählungen
    bei breiten Runs durch explizites "inRun"-Flag
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from core.models import ModelSegments


# ── Datenstruktur ──────────────────────────────────────────────────────

@dataclass
class SegmentLine:
    """Eine Linie zwischen zwei benachbarten Spalten-Mittelpunkten."""
    x1: float
    y1: float
    x2: float
    y2: float

    def length(self) -> float:
        dx = self.x2 - self.x1
        dy = self.y2 - self.y1
        return math.sqrt(dx * dx + dy * dy)


class Segment:
    """
    Ein zusammenhängendes Kurvensegment aus mehreren SegmentLines.
    Entspricht dem C++ Segment-Objekt.
    """

    def __init__(self, x: int, y_mid: int) -> None:
        self._lines: List[SegmentLine] = []
        self._last_x: int   = x
        self._last_y: float = float(y_mid)
        self._total_length: float = 0.0

    def append_column(self, x: int, y_mid: int,
                      model: ModelSegments) -> None:
        """Fügt einen neuen Spalten-Mittelpunkt an und erzeugt eine Linie."""
        line = SegmentLine(float(self._last_x), self._last_y,
                           float(x),             float(y_mid))
        self._total_length += line.length()
        self._lines.append(line)
        self._last_x = x
        self._last_y = float(y_mid)

    def length(self) -> float:
        return self._total_length

    def line_count(self) -> int:
        return len(self._lines)

    def remove_unneeded_lines(self) -> int:
        """
        Komprimiert die gesamte Punktfolge mit Ramer-Douglas-Peucker.

        Anders als wiederholtes lokales Zusammenlegen garantiert das Verfahren,
        dass jeder entfernte Punkt höchstens 0.5 Pixel von der vereinfachten
        Polylinie entfernt ist.
        Gibt die Anzahl entfernter Linien zurück.
        """
        points = self.all_points()
        if len(points) <= 2:
            return 0

        keep = {0, len(points) - 1}
        stack = [(0, len(points) - 1)]
        tolerance = 0.5
        while stack:
            start, stop = stack.pop()
            x1, y1 = points[start]
            x2, y2 = points[stop]
            farthest_index = -1
            farthest_distance = -1.0
            for index in range(start + 1, stop):
                px, py = points[index]
                distance = self._point_to_line_distance(px, py, x1, y1, x2, y2)
                if distance > farthest_distance:
                    farthest_distance = distance
                    farthest_index = index
            if farthest_index >= 0 and farthest_distance > tolerance:
                keep.add(farthest_index)
                stack.append((start, farthest_index))
                stack.append((farthest_index, stop))

        simplified = [points[index] for index in sorted(keep)]
        old_count = len(self._lines)
        self._lines = [
            SegmentLine(*start, *stop)
            for start, stop in zip(simplified, simplified[1:])
        ]
        self._total_length = sum(line.length() for line in self._lines)
        if self._lines:
            self._last_x = int(self._lines[-1].x2)
            self._last_y = self._lines[-1].y2
        return old_count - len(self._lines)

    def fill_points(self, model: ModelSegments,
                    fill_corners: Optional[bool] = None) -> List[Tuple[int, int]]:
        """
        Erzeugt eine Liste gleichmäßig verteilter Punkte entlang des Segments.
        fill_corners = True: Zusätzliche Punkte an Ecken wo die Richtung wechselt.
        """
        if fill_corners is None:
            fill_corners = model.fill_corners

        points: List[Tuple[int, int]] = []
        sep  = max(1.0, model.point_separation)
        dist = 0.0

        for i, line in enumerate(self._lines):
            seg_len = line.length()
            if seg_len < 1e-10:
                continue

            # Prüfen ob Ecke (Richtungswechsel Y)
            is_corner = False
            if fill_corners and i > 0:
                prev = self._lines[i - 1]
                dy_prev = line.y1 - prev.y1
                dy_curr = line.y2 - line.y1
                is_corner = ((dy_prev > 0 and dy_curr <= 0)
                             or (dy_prev < 0 and dy_curr >= 0))

            if is_corner:
                pt = (_round_half_up(line.x1), _round_half_up(line.y1))
                if not points or pt != points[-1]:
                    points.append(pt)
                dist = 0.0

            while dist <= seg_len:
                s  = dist / seg_len
                px = (1 - s) * line.x1 + s * line.x2
                py = (1 - s) * line.y1 + s * line.y2
                pt = (_round_half_up(px), _round_half_up(py))
                if not points or pt != points[-1]:
                    points.append(pt)
                dist += sep

            dist -= seg_len

        return points

    def all_points(self) -> List[Tuple[float, float]]:
        """Gibt alle Linienpunkte als (x, y) zurück."""
        if not self._lines:
            return []
        pts = [(self._lines[0].x1, self._lines[0].y1)]
        for line in self._lines:
            pts.append((line.x2, line.y2))
        return pts

    @staticmethod
    def _point_to_line_distance(px: float, py: float,
                                 x1: float, y1: float,
                                 x2: float, y2: float) -> float:
        """Senkrechter Abstand von Punkt P zur Linie P1→P2."""
        dx = x2 - x1
        dy = y2 - y1
        len_sq = dx * dx + dy * dy
        if len_sq < 1e-15:
            return math.sqrt((px - x1)**2 + (py - y1)**2)
        t = ((px - x1) * dx + (py - y1) * dy) / len_sq
        t = max(0.0, min(1.0, t))
        nearest_x = x1 + t * dx
        nearest_y = y1 + t * dy
        return math.sqrt((px - nearest_x)**2 + (py - nearest_y)**2)


# ── Segment-Fabrik ─────────────────────────────────────────────────────

class SegmentFactory:
    """
    Erstellt Segmente aus einem binären Masken-Array.
    Entspricht dem C++ SegmentFactory::makeSegments.
    """

    def make_segments(self,
                      mask: np.ndarray,
                      model: ModelSegments,
                      progress_callback=None) -> List[Segment]:
        """
        Scannt das binäre Masken-Array spaltenweise und erzeugt Segmente.

        mask: 2D-Boolean-Array, True = Kurven-Pixel
        """
        mask = np.asarray(mask, dtype=bool)
        if mask.ndim != 2:
            raise ValueError("Die Segmentmaske muss zweidimensional sein.")
        height, width = mask.shape
        segments: List[Segment] = []

        # Drei Spalten-Arrays: last, curr, next
        last_col = np.zeros(height, dtype=bool)
        curr_col = mask[:, 0].copy() if width > 0 else np.zeros(height, dtype=bool)
        next_col = mask[:, 1].copy() if width > 1 else np.zeros(height, dtype=bool)

        # Segment-Zeiger für letzte und aktuelle Spalte
        last_segs: List[Optional[Segment]] = [None] * height
        curr_segs: List[Optional[Segment]] = [None] * height

        made_lines  = 0
        short_lines = 0
        folded_lines = 0

        for x in range(width):
            if progress_callback:
                progress_callback(x, width)

            curr_segs = self._match_runs_to_segments(
                x, height, last_col, last_segs,
                curr_col, next_col, model,
                segments, made_lines, folded_lines, short_lines
            )

            # Für nächste Iteration verschieben
            last_col = curr_col.copy()
            last_segs = curr_segs
            curr_col = next_col.copy()
            if x + 2 < width:
                next_col = mask[:, x + 2].copy()
            else:
                next_col = np.zeros(height, dtype=bool)

        # Segmente, die bis in die letzte Bildspalte reichen, werden in der
        # normalen Übergangslogik nicht mehr als beendet gesehen.
        self._finalize_segments(last_segs, model, segments)

        # Leere Segmente entfernen
        segments = [s for s in segments if s.line_count() > 0]
        return segments

    def _match_runs_to_segments(self,
                                 x: int, height: int,
                                 last_col: np.ndarray,
                                 last_segs: list,
                                 curr_col: np.ndarray,
                                 next_col: np.ndarray,
                                 model: ModelSegments,
                                 segments: List[Segment],
                                 made_lines: int,
                                 folded_lines: int,
                                 short_lines: int) -> list:
        curr_segs: List[Optional[Segment]] = [None] * height
        runs = self._find_runs(curr_col, height)

        for y_start, y_stop in runs:
            adj_left  = self._count_adjacent_runs(last_col, y_start, y_stop, height)
            adj_right = self._count_adjacent_runs(next_col, y_start, y_stop, height)

            # Verzweigungspunkt → ignorieren
            if adj_left > 1 or adj_right > 1:
                continue

            y_mid = _round_half_up((y_start + y_stop) / 2.0)
            adj_seg_count = self._count_adjacent_segments(last_segs, y_start, y_stop, height)

            if adj_seg_count == 0:
                # Neues Segment beginnen
                seg = Segment(x, y_mid)
            else:
                # Vorhandenes Segment fortsetzen
                seg = self._get_adjacent_segment(last_segs, y_start, y_stop, height)
                if seg is None:
                    seg = Segment(x, y_mid)
                else:
                    seg.append_column(x, y_mid, model)
                    made_lines += 1

            for y in range(y_start, y_stop + 1):
                curr_segs[y] = seg

        # Abgeschlossene Segmente prüfen
        seen: set = set()
        for y in range(height):
            seg = last_segs[y]
            if seg is None or id(seg) in seen:
                continue
            seen.add(id(seg))

            # Noch aktiv?
            still_active = any(curr_segs[yk] is seg for yk in range(height))
            if still_active:
                continue

            min_len = (model.min_length - 1) * model.point_separation
            if seg.length() < min_len:
                short_lines += seg.line_count()
            else:
                folded_lines += seg.remove_unneeded_lines()
                segments.append(seg)

        return curr_segs

    @staticmethod
    def _finalize_segments(last_segs: list, model: ModelSegments,
                           segments: List[Segment]) -> None:
        existing = {id(segment) for segment in segments}
        seen: set[int] = set()
        min_len = (model.min_length - 1) * model.point_separation
        for segment in last_segs:
            if segment is None or id(segment) in seen or id(segment) in existing:
                continue
            seen.add(id(segment))
            if segment.length() >= min_len:
                segment.remove_unneeded_lines()
                segments.append(segment)

    @staticmethod
    def _find_runs(col: np.ndarray, height: int) -> List[Tuple[int, int]]:
        """Findet zusammenhängende True-Bereiche (runs) in einer Spalte.
        Bugfix: Ursprüngliche Logik prüfte col[y+1] für Endedetektion aber col[y] für Append
        → letzter On-Pixel eines Runs wurde übersprungen. Jetzt korrekte separate Prüfung."""
        runs: List[Tuple[int, int]] = []
        in_run = False
        y_start = 0
        for y in range(height):
            if col[y]:
                if not in_run:
                    in_run = True
                    y_start = y
            else:
                if in_run:
                    runs.append((y_start, y - 1))
                    in_run = False
        if in_run:                          # Letzter Run endet am Bildrand
            runs.append((y_start, height - 1))
        return runs

    @staticmethod
    def _count_adjacent_runs(col: np.ndarray,
                              y_start: int, y_stop: int,
                              height: int) -> int:
        """Zählt Runs in col die y_start-1 bis y_stop+1 berühren."""
        runs = 0
        in_run = False
        for y in range(max(0, y_start - 1), min(height, y_stop + 2)):
            if not in_run and col[y]:
                in_run = True
                runs += 1
            elif in_run and not col[y]:
                in_run = False
        return runs

    @staticmethod
    def _count_adjacent_segments(segs: list,
                                  y_start: int, y_stop: int,
                                  height: int) -> int:
        count = 0
        last_seg = None
        for y in range(max(0, y_start - 1), min(height, y_stop + 2)):
            s = segs[y]
            if s is not None and s is not last_seg:
                count += 1
                last_seg = s
        return count

    @staticmethod
    def _get_adjacent_segment(segs: list,
                               y_start: int, y_stop: int,
                               height: int) -> Optional[Segment]:
        for y in range(max(0, y_start - 1), min(height, y_stop + 2)):
            if segs[y] is not None:
                return segs[y]
        return None


def _round_half_up(value: float) -> int:
    """Entspricht dem Pixel-Runden des C++-Originals (floor(x + 0.5))."""
    return math.floor(value + 0.5)
