"""
contrib/dump_coordinates.py  –  Verbesserter DumpGraphAndScreenCoordinates

Bugfixes:
  - Kommentierter Code entfernt (Original: Zeile 32 war dead code)
  - Korrekter Exit-Code bei Fehler (Original: sys.exit(0) bei Fehler → falsch)
  - f-Strings statt .format() mit ungewöhnlichem Abstand
"""
from __future__ import annotations

import os
import sys

from .parse_dig import ParseDig


def main() -> None:
    if len(sys.argv) != 2:
        print("Verwendung: python -m contrib.dump_coordinates <dig-datei>")
        sys.exit(1)

    dig_file = sys.argv[1]
    if not os.path.exists(dig_file):
        print(f"Fehler: Datei '{dig_file}' nicht gefunden.", file=sys.stderr)
        sys.exit(2)   # Bugfix: Exit-Code 2 statt 0 bei Fehler

    try:
        parse_dig = ParseDig(dig_file)
    except Exception as exc:
        print(f"Fehler beim Laden: {exc}", file=sys.stderr)
        sys.exit(2)

    delimiter = parse_dig.export_delimiter()
    for curve_name in parse_dig.curve_names():
        print(f"# {curve_name}")
        for row in parse_dig.curve(curve_name):
            print(delimiter.join(
                parse_dig.format_export_number(value) for value in row
            ))


if __name__ == "__main__":
    main()
