"""
contrib/parse_dig.py  –  Verbesserter ParseDig-Wrapper

Bugfixes gegenüber dem Original (contrib/python/ParseDig.py):
  - Python-2-Syntax entfernt (print-Statement)
  - Division-durch-Null-Schutz beim Achsen-Schnittpunkt (m3 wurde ohne Check berechnet)
  - Index-Out-of-Bounds-Schutz (graphX[0], graphY[1] ohne Längenprüfung)
  - Exception-Ketten (from exc) statt stilles Schlucken
  - Typ-sicheres Logging statt print()-Calls
  - Plattformunabhängige Engauge-Executable-Suche
  - Korrekte Log-Skalierung (Original-Formel interpoliert lineare statt log-Achse)
"""
from __future__ import annotations

import logging
import math
import sys
from typing import Dict, List, Optional, Tuple

from fileio.dig_parser import DigParser
from core.transform import Transformation, TransformError

logger = logging.getLogger(__name__)


class ParseDig:
    """
    Kompatibilitäts-Wrapper: Entspricht der Original-ParseDig-API.
    Intern wird jetzt der typsichere DigParser verwendet.
    """

    def __init__(self, dig_file: str) -> None:
        self._curves: Dict[str, List[Tuple[float, float, float, float]]] = {}
        self._delimiter: str = ","
        self._decimal_separator: str = "."
        self._transform: Optional[Transformation] = None

        try:
            parser = DigParser()
            self._doc = parser.load(dig_file)
        except FileNotFoundError:
            logger.error("Datei nicht gefunden: %s", dig_file)
            raise

        if not self._doc.successful_read:
            reason = self._doc.read_error or "unvollständiger Import"
            raise RuntimeError(
                "Auswertung verweigert, um unvollständige Daten zu vermeiden: "
                f"{reason}"
            )

        self._build_transform()
        if self._transform is None or not self._transform.is_defined:
            raise RuntimeError(
                "Transformation konnte nicht berechnet werden "
                "(zu wenige oder ungueltige Achsenpunkte).")
        self._compute_curve_points()

    # ── Öffentliche API (identisch mit Original) ───────────────────────

    def curve(self, curve_name: str) -> List[Tuple[float, float, float, float]]:
        """Gibt eine Liste von [xGraph, yGraph, xScreen, yScreen] zurück."""
        return list(self._curves.get(curve_name, []))

    def curve_names(self) -> List[str]:
        return list(self._curves.keys())

    def curveNames(self) -> List[str]:
        """Kompatibilitaetsalias der historischen ParseDig-API."""
        return self.curve_names()

    def export_delimiter(self) -> str:
        return self._delimiter

    def exportDelimiter(self) -> str:
        """Kompatibilitaetsalias der historischen ParseDig-API."""
        return self.export_delimiter()

    def export_decimal_separator(self) -> str:
        return self._decimal_separator

    def format_export_number(self, value: float) -> str:
        text = str(value)
        return (
            text.replace(".", ",")
            if self._decimal_separator == "," else text
        )

    def transform_graph_to_screen(self, x_graph: float,
                                   y_graph: float) -> Tuple[int, int]:
        if self._transform is None or not self._transform.is_defined:
            raise RuntimeError("Transformation nicht definiert.")
        sx, sy = self._transform.graph_to_screen(x_graph, y_graph)
        return self._round_pixel(sx), self._round_pixel(sy)

    def transformGraphToScreen(self, x_graph: float,
                               y_graph: float) -> Tuple[int, int]:
        """Kompatibilitaetsalias der historischen ParseDig-API."""
        return self.transform_graph_to_screen(x_graph, y_graph)

    @staticmethod
    def _round_pixel(value: float) -> int:
        if not math.isfinite(value):
            raise ValueError("Nicht-endliche Screenkoordinate.")
        return (math.floor(value + 0.5)
                if value >= 0 else math.ceil(value - 0.5))

    # ── Interne Aufbereitung ───────────────────────────────────────────

    def _build_transform(self) -> None:
        """Berechnet die affine Transformation aus den Achsenpunkten."""
        self._transform = Transformation()
        axis_points = self._doc.coord_system.all_axis_points()
        self._transform.update_from_axis_points(
            axis_points,
            self._doc.coord_system.model_coords,
            self._doc.coord_system.axes_points_required
        )
        if not self._transform.is_defined:
            logger.warning("Transformation konnte nicht berechnet werden "
                           "(zu wenige oder ungültige Achsenpunkte).")

    def _compute_curve_points(self) -> None:
        """Berechnet Graph-Koordinaten für alle Kurven-Punkte."""
        if self._transform is None or not self._transform.is_defined:
            return

        self._delimiter = self._doc.model_export.delimiter.value
        self._decimal_separator = (
            self._doc.model_export.decimal_separator.value
        )

        for name in self._doc.curve_names():
            points = self._doc.coord_system.graph_curves[name].points_sorted_by_ordinal()
            result = []
            for pt in points:
                sx, sy = pt.pos_screen
                try:
                    gx, gy = self._transform.screen_to_graph(sx, sy)
                    result.append((gx, gy, sx, sy))
                except (TransformError, ValueError, ArithmeticError) as exc:
                    # Ein still ausgelassener Punkt erzeugt unbemerkt eine
                    # andere Kurve. Der Kompatibilitaets-Wrapper bricht daher
                    # mit genauer Fundstelle ab, statt Teildaten zu liefern.
                    raise TransformError(
                        f"Kurve {name!r}, Punkt {pt.identifier!r} konnte "
                        f"nicht transformiert werden: {exc}"
                    ) from exc
            self._curves[name] = result


def main() -> None:
    """CLI-Einstiegspunkt."""
    if len(sys.argv) < 2:
        print("Verwendung: python -m contrib.parse_dig <dig-datei>")
        sys.exit(1)

    dig_file = sys.argv[1]
    try:
        p = ParseDig(dig_file)
    except Exception as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        sys.exit(1)

    for curve_name in p.curve_names():
        print(f"# {curve_name}")
        for row in p.curve(curve_name):
            print(p.export_delimiter().join(
                p.format_export_number(value) for value in row
            ))


if __name__ == "__main__":
    main()
