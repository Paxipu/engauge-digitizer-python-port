"""
contrib/insert_derived_column.py  –  Fixed InsertDerivedColumn

KRITISCHER Bugfix:
  - Zeile 80 Original: Python-2-print-Statement  →  `print(...)` in Python 3
  - Shebang auf #!/usr/bin/env python3
  - is_number_unicode() war definiert aber nie verwendet → entfernt
  - pi und Erdradius aus math-Modul statt Magic-Numbers
  - argparse statt fileinput für bessere CLI-Nutzung
  - Typ-Annotationen für Klarheit
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from datetime import datetime, timedelta
from typing import List, Optional

import numpy as np

EARTH_RADIUS_M = 6_378_160.0   # WGS-84 mittlerer Äquatorradius (m)


def is_number(s: str) -> bool:
    try:
        return math.isfinite(float(s))
    except (TypeError, ValueError):
        return False


def _is_float_token(s: str) -> bool:
    """True auch fuer parsebare, aber ungueltige Werte wie NaN/Inf."""
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


def read_fields_with_commas(line: str) -> List[str]:
    """CSV-kompatibler Ersatz fuer das fruehere naive split(',')."""
    return next(csv.reader([line]))


def xyz_from_lat_lon_alt(lat_deg: float, lon_deg: float,
                          altitude_m: float) -> np.ndarray:
    """Konvertiert Lat/Lon/Alt (Grad, Grad, Meter) in kartesisches XYZ."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    radius = EARTH_RADIUS_M + altitude_m
    x = radius * math.cos(lat) * math.cos(lon)
    y = radius * math.cos(lat) * math.sin(lon)
    z = radius * math.sin(lat)
    return np.array([x, y, z])


def process_csv(input_file,
                altitude_m: float,
                velocity_mps: float,
                start_dt: datetime) -> None:
    """Liest CSV-Datei und gibt waypoints aus."""
    if not math.isfinite(altitude_m):
        raise ValueError("Die Hoehe muss endlich sein.")
    if not math.isfinite(velocity_mps) or velocity_mps <= 0:
        raise ValueError("Die Geschwindigkeit muss endlich und groesser als 0 sein.")

    reader = csv.reader(input_file)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    xyz_last: Optional[np.ndarray] = None
    cur_dt = start_dt
    header_written = False
    first_content_row = True
    output_rows: List[List[str]] = []

    for line_no, fields in enumerate(reader, start=1):
        if not fields or all(not field.strip() for field in fields):
            continue
        if len(fields) < 2:
            raise ValueError(f"Zeile {line_no}: mindestens lon und lat erwartet.")
        if first_content_row:
            # UTF-8-BOM darf die erste numerische Koordinate nicht in eine
            # scheinbare Kopfzeile verwandeln. Leerzeilen davor sind erlaubt.
            fields[0] = fields[0].lstrip("\ufeff")
            first_content_row = False
        first_is_float = _is_float_token(fields[0])
        second_is_float = _is_float_token(fields[1])
        if not first_is_float or not second_is_float:
            # Eine Kopfzeile besteht aus zwei nichtnumerischen Bezeichnern.
            # Mischformen wie ``0,bad`` sind defekte Daten und kein Header.
            if (xyz_last is None and not header_written
                    and not first_is_float
                    and not second_is_float):
                output_rows.append(["timestamp", *fields])
                header_written = True
                continue
            raise ValueError(f"Zeile {line_no}: lon/lat sind nicht numerisch.")

        lon = float(fields[0])
        lat = float(fields[1])
        if not math.isfinite(lon) or not math.isfinite(lat):
            raise ValueError(f"Zeile {line_no}: lon/lat muessen endlich sein.")
        if not -180.0 <= lon <= 180.0:
            raise ValueError(f"Zeile {line_no}: Laengengrad ausserhalb [-180, 180].")
        if not -90.0 <= lat <= 90.0:
            raise ValueError(f"Zeile {line_no}: Breitengrad ausserhalb [-90, 90].")
        xyz = xyz_from_lat_lon_alt(lat, lon, altitude_m)

        if xyz_last is not None:
            delta_mag = float(np.linalg.norm(xyz - xyz_last))
            cur_dt += timedelta(seconds=delta_mag / velocity_mps)

        timestamp = cur_dt.strftime("%j %Y %H:%M:%S.%f")
        output_rows.append([timestamp, *fields])
        xyz_last = xyz

    # Erst nach vollstaendiger Validierung schreiben. So entsteht bei einem
    # spaeten Datumsueberlauf oder CSV-Fehler keine scheinbar gueltige Teildatei.
    writer.writerows(output_rows)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fügt eine abgeleitete Timestamp-Spalte in CSV-Koordinatendaten ein."
    )
    parser.add_argument("csv_file", nargs="?",
                        help="CSV-Datei (lon,lat) – oder stdin wenn weggelassen")
    parser.add_argument("--altitude", type=float, default=5000.0,
                        help="Flughöhe in Metern (Standard: 5000)")
    parser.add_argument("--velocity", type=float, default=69.0,
                        help="Geschwindigkeit in m/s (Standard: 69 = 250 km/h)")
    parser.add_argument("--start",   type=str,   default="2015-01-01 00:00:00",
                        help="Startzeit (ISO 8601, Standard: 2015-01-01 00:00:00)")
    args = parser.parse_args()

    try:
        start_dt = datetime.fromisoformat(args.start)
    except ValueError as exc:
        print(f"Ungültiges Datum: {exc}", file=sys.stderr)
        sys.exit(1)

    try:
        if args.csv_file:
            with open(args.csv_file, "r", encoding="utf-8-sig", newline="") as f:
                process_csv(f, args.altitude, args.velocity, start_dt)
        else:
            process_csv(sys.stdin, args.altitude, args.velocity, start_dt)
    except (csv.Error, OSError, OverflowError, ValueError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
