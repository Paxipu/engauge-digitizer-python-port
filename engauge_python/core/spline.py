"""
core/spline.py  –  Engauge Digitizer Python Port
Kubischer Spline-Interpolator

Implementiert den gleichen natürlichen kubischen Spline wie das C++ Original.
Formel:  y(t) = a + b*(t-ti) + c*(t-ti)^2 + d*(t-ti)^3
Randbedingungen: Natürlicher Spline (zweite Ableitung = 0 an Endpunkten)
"""
from __future__ import annotations

from typing import List, Tuple

import numpy as np


class SplineCoeff:
    """Koeffizienten eines Spline-Abschnitts: a, b, c, d für x und y."""
    __slots__ = ("t", "ax", "bx", "cx", "dx", "ay", "by", "cy", "dy")

    def __init__(self, t: float,
                 ax: float, bx: float, cx: float, dx: float,
                 ay: float, by: float, cy: float, dy: float) -> None:
        self.t  = t
        self.ax = ax
        self.bx = bx
        self.cx = cx
        self.dx = dx
        self.ay = ay
        self.by = by
        self.cy = cy
        self.dy = dy

    def eval(self, t: float) -> Tuple[float, float]:
        dt = t - self.t
        x = self.ax + self.bx * dt + self.cx * dt**2 + self.dx * dt**3
        y = self.ay + self.by * dt + self.cy * dt**2 + self.dy * dt**3
        return x, y


class Spline:
    """
    Natürlicher kubischer Spline durch beliebig viele (x,y)-Punkte.

    Verwendung:
        spl = Spline(t_values, xy_values)
        x, y = spl.interpolate(2.5)
    """

    def __init__(self,
                 t: List[float],
                 xy: List[Tuple[float, float]]) -> None:
        if len(t) != len(xy):
            raise ValueError("t und xy müssen gleich lang sein.")
        if len(t) < 2:
            raise ValueError("Mindestens 2 Punkte für Spline benötigt.")

        self._t = np.asarray(t, dtype=float)
        xy_array = np.asarray(xy, dtype=float)
        if self._t.ndim != 1:
            raise ValueError("t muss eine eindimensionale Folge sein.")
        if xy_array.shape != (len(self._t), 2):
            raise ValueError("xy muss genau zwei Koordinaten pro Punkt enthalten.")
        if not np.all(np.isfinite(self._t)) or not np.all(np.isfinite(xy_array)):
            raise ValueError("Spline-Stützstellen müssen endlich sein.")
        if np.any(np.diff(self._t) <= 0):
            raise ValueError("t muss streng monoton steigend und eindeutig sein.")

        self._xy = xy_array
        self._coeffs: List[SplineCoeff] = []
        self._fit()

    # ── Öffentliche API ────────────────────────────────────────────────

    def interpolate(self, t: float) -> Tuple[float, float]:
        """Interpoliert an Parameterstelle t."""
        if not np.isfinite(t):
            raise ValueError("Der Interpolationsparameter muss endlich sein.")
        idx = self._find_interval(t)
        x, y = self._coeffs[idx].eval(float(t))
        if not np.isfinite(x) or not np.isfinite(y):
            raise ValueError("Spline-Interpolation ergab keinen endlichen Wert.")
        return float(x), float(y)

    def interpolate_many(self, ts: List[float]) -> List[Tuple[float, float]]:
        return [self.interpolate(t) for t in ts]

    def t_min(self) -> float:
        return float(self._t[0])

    def t_max(self) -> float:
        return float(self._t[-1])

    # ── Interne Berechnungen ───────────────────────────────────────────

    def _fit(self) -> None:
        """Berechnet die Spline-Koeffizienten (Thomas-Algorithmus)."""
        n  = len(self._t)
        xs = np.array([p[0] for p in self._xy], dtype=float)
        ys = np.array([p[1] for p in self._xy], dtype=float)
        h  = np.diff(self._t)

        cx_vals = self._solve_tridiagonal(h, xs)
        cy_vals = self._solve_tridiagonal(h, ys)

        self._coeffs = []
        for i in range(n - 1):
            dt = h[i]
            ax = xs[i]
            ay = ys[i]
            bx = (xs[i+1] - xs[i]) / dt - dt * (2*cx_vals[i] + cx_vals[i+1]) / 3
            by = (ys[i+1] - ys[i]) / dt - dt * (2*cy_vals[i] + cy_vals[i+1]) / 3
            cx = cx_vals[i]
            cy = cy_vals[i]
            dx = (cx_vals[i+1] - cx_vals[i]) / (3 * dt)
            dy = (cy_vals[i+1] - cy_vals[i]) / (3 * dt)
            self._coeffs.append(SplineCoeff(
                self._t[i],
                ax, bx, cx, dx,
                ay, by, cy, dy
            ))

    @staticmethod
    def _solve_tridiagonal(h: np.ndarray, vals: np.ndarray) -> np.ndarray:
        """
        Löst das Tridiagonalsystem für die zweiten Ableitungen c.
        Natürliche Randbedingungen: c[0] = c[n-1] = 0.
        """
        n = len(vals)
        alpha = np.zeros(n)
        for i in range(1, n - 1):
            alpha[i] = (3 * (vals[i+1] - vals[i]) / h[i]
                        - 3 * (vals[i]   - vals[i-1]) / h[i-1])

        # Thomas-Algorithmus (vorwärts)
        diagonal = np.zeros(n)
        mu = np.zeros(n)
        z = np.zeros(n)
        diagonal[0] = 1.0  # natürliche Randbedingung
        for i in range(1, n - 1):
            diagonal[i] = 2 * (h[i] + h[i-1]) - h[i-1] * mu[i-1]
            # Bei streng positiven Intervallen ist dieses System positiv
            # definit. Eine absolute Untergrenze wuerde gueltige kleine
            # Parameterskalen (z.B. 1e-16) massiv verfaelschen.
            if not np.isfinite(diagonal[i]) or diagonal[i] <= 0.0:
                raise ValueError("Das Spline-System ist numerisch singulaer.")
            mu[i] = h[i] / diagonal[i]
            z[i] = (alpha[i] - h[i-1] * z[i-1]) / diagonal[i]
        diagonal[n-1] = 1.0  # natürliche Randbedingung

        # Thomas-Algorithmus (rückwärts)
        c = np.zeros(n)
        for i in range(n - 2, -1, -1):
            c[i] = z[i] - mu[i] * c[i+1]

        return c

    def _find_interval(self, t: float) -> int:
        """Binärsuche: Findet den Index des Koeffizientenabschnitts für t."""
        t = max(self._t[0], min(t, self._t[-1]))  # Clamp
        lo, hi = 0, len(self._coeffs) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._t[mid] <= t:
                lo = mid
            else:
                hi = mid - 1
        return lo


def make_equidistant_spline(xy_points: List[Tuple[float, float]]) -> Spline:
    """
    Erzeugt einen Spline mit äquidistantem Parameter t = 0, 1, 2, ...
    Das entspricht dem Verhalten der C++ Implementierung.
    """
    t = list(range(len(xy_points)))
    return Spline(t, xy_points)
