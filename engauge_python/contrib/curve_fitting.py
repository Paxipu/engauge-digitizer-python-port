"""
contrib/curve_fitting.py  –  Verbesserter CurveFitting

Bugfixes gegenüber Original (contrib/python/CurveFitting.py):
  - Typfehler bei print(): int + str → f-String behoben (Original: Zeile 21 crashte in Python 3)
  - try/except für int()-Konvertierung von sys.argv[2]
  - f-Strings statt String-Konkatenation
  - RMS-Fehler als echte Wurzel berechnet (Original gab Summe der Quadrate zurück, nicht RMS)
"""
from __future__ import annotations

import sys
import warnings
from typing import List

import numpy as np

from core.transform import TransformError
from fileio.dig_parser import DigParseError


def fit_polynomial(x_vals: List[float],
                   y_vals: List[float],
                   max_order: int) -> None:
    """Passt Polynome bis zum angegebenen Grad an und druckt den RMS-Fehler."""
    if max_order < 0:
        raise ValueError("Die Polynomordnung muss groesser oder gleich 0 sein.")
    if len(x_vals) != len(y_vals) or not x_vals:
        raise ValueError("X- und Y-Daten muessen gleich lang und nicht leer sein.")
    xv = np.asarray(x_vals, dtype=float)
    yv = np.asarray(y_vals, dtype=float)
    if not np.all(np.isfinite(xv)) or not np.all(np.isfinite(yv)):
        raise ValueError("Fit-Daten muessen endlich sein.")
    # Mehrfach vorkommende X-Werte tragen keine zusaetzlichen unabhaengigen
    # Polynomkoeffizienten. Der Grenzwert verhindert Rank-defiziente Fits.
    max_no_overfit = len(np.unique(xv)) - 1

    for order in range(0, min(max_order, max_no_overfit) + 1):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                coeffs = np.polyfit(xv, yv, order)
        except (ArithmeticError, ValueError, np.linalg.LinAlgError, Warning) as exc:
            raise ValueError(
                f"Polynom-Fit der Ordnung {order} ist numerisch ungueltig: {exc}"
            ) from exc
        poly   = np.poly1d(coeffs)
        residuals = yv - poly(xv)
        # Bugfix: echtes RMS (Wurzel aus Mittelwert der Quadrate)
        rms = float(np.sqrt(np.mean(residuals ** 2)))
        print(f"  Ordnung {order:2d}: RMS-Fehler = {rms:.6g}  (Koeffizienten: {coeffs})")


def main() -> None:
    default_order = 3

    if len(sys.argv) < 2:
        print("Verwendung: python -m contrib.curve_fitting <dig-datei> [<höchste Ordnung>]")
        print(f"  <höchste Ordnung>  Standard: {default_order}")  # Bugfix: f-String statt int+str
        print("  Beispiel: python -m contrib.curve_fitting samples/CurveFitting.dig")
        sys.exit(1)

    try:
        from .parse_dig import ParseDig
        parse_dig = ParseDig(sys.argv[1])

        max_order = default_order
        if len(sys.argv) >= 3:
            max_order = int(sys.argv[2])
        if max_order < 0:
            raise ValueError("Die Polynomordnung muss groesser oder gleich 0 sein.")

        for curve_name in parse_dig.curve_names():
            print(f"\nKurve '{curve_name}':")
            curve = parse_dig.curve(curve_name)
            if len(curve) < 2:
                print("  Zu wenige Punkte für Fit.")
                continue
            x_vals = [row[0] for row in curve]
            y_vals = [row[1] for row in curve]
            fit_polynomial(x_vals, y_vals, max_order)
    except (DigParseError, OSError, RuntimeError, TransformError,
            ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
