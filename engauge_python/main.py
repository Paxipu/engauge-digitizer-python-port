#!/usr/bin/env python3
"""
main.py  –  Engauge Digitizer Python Port
Einstiegspunkt für GUI und CLI-Modus

Verwendung:
  GUI:     python main.py
  CLI:     python main.py --cli <dig-datei> --export output.csv
  Filter:  python main.py --dump <dig-datei>
  Fit:     python main.py --fit <dig-datei> [--order 3]
"""

from __future__ import annotations

import argparse
import os
import sys


def paths_refer_to_same_file(first: str, second: str) -> bool:
    """Vergleicht auch Hardlinks, Symlinks und noch nicht existierende Ziele."""
    try:
        if os.path.exists(first) and os.path.exists(second):
            return os.path.samefile(first, second)
    except OSError:
        pass
    return os.path.normcase(
        os.path.realpath(os.path.abspath(first))
    ) == os.path.normcase(os.path.realpath(os.path.abspath(second)))


def run_gui(dig_file: str | None = None) -> int:
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError as exc:
        print(
            f"PyQt6 nicht gefunden: {exc}\nInstallation: pip install PyQt6",
            file=sys.stderr,
        )
        return 1
    app = QApplication(sys.argv)
    app.setApplicationName("Engauge Digitizer Python Port")
    app.setOrganizationName("Engauge")

    try:
        from gui.app_preferences import AppPreferences
        from gui.diagnostics import DiagnosticDomain, localize_diagnostic
        from gui.i18n import LanguageController, tr
    except ImportError as exc:
        print(f"GUI konnte nicht initialisiert werden: {exc}", file=sys.stderr)
        return 1

    preferences = AppPreferences()
    language_controller = LanguageController(preferences.ui_language())
    try:
        from gui.main_window import MainWindow
    except ImportError as exc:
        print(
            tr("GUI could not be initialized: {error}", error=exc),
            file=sys.stderr,
        )
        return 1

    window = MainWindow(
        preferences=preferences,
        language_controller=language_controller,
    )
    window.show()
    window.start_global_capture_hotkey()
    app.aboutToQuit.connect(window.stop_global_capture_hotkey)

    if dig_file:
        # Datei beim Start direkt öffnen
        from fileio.dig_parser import DigParser, DigParseError

        try:
            parser = DigParser()
            window._document = parser.load(dig_file)
            window._rebuild_from_document()
            window._remember_source_path(dig_file)
            window._preferences.remember_file("dig_open", dig_file)
            window._set_dirty(False)
            warnings = getattr(window._document, "read_warnings", [])
            message = tr("Opened: {path}", path=dig_file)
            if warnings:
                message += " | " + tr(
                    "Warning: {warnings}",
                    warnings="; ".join(
                        localize_diagnostic(
                            warning,
                            DiagnosticDomain.DIG_PARSER,
                        )
                        for warning in warnings
                    ),
                )
            window._status_bar.showMessage(message)
        except (DigParseError, OSError, ValueError) as exc:
            from PyQt6.QtWidgets import QMessageBox

            QMessageBox.critical(
                window,
                tr("Error"),
                tr(
                    "Could not open .dig file: {error}",
                    error=localize_diagnostic(
                        exc,
                        DiagnosticDomain.DIG_PARSER,
                    ),
                ),
            )

    try:
        return app.exec()
    finally:
        # Doppelt abgesichert und idempotent: Auch ungewoehnliche Wege aus der
        # Qt-Ereignisschleife duerfen die OS-Registrierung nicht behalten.
        window.stop_global_capture_hotkey()


def run_cli_export(dig_file: str, output: str) -> int:
    from fileio.dig_parser import DigParser, DigParseError
    from core.transform import Transformation, TransformError
    from core.export import Exporter

    if paths_refer_to_same_file(dig_file, output):
        print(
            "Fehler: Eingabe- und Exportdatei duerfen nicht identisch sein.",
            file=sys.stderr,
        )
        return 1

    try:
        parser = DigParser()
        doc = parser.load(dig_file)
    except (DigParseError, OSError, ValueError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1

    if not doc.successful_read:
        reason = doc.read_error or "Die Datei wurde nur teilweise importiert."
        print(
            "Fehler: Export verweigert, um unvollstaendige Daten zu vermeiden: "
            f"{reason}",
            file=sys.stderr,
        )
        return 1

    transform = Transformation()
    try:
        transform.update_from_axis_points(
            doc.coord_system.all_axis_points(),
            doc.coord_system.model_coords,
            doc.coord_system.axes_points_required,
        )
    except (TransformError, ValueError) as exc:
        print(f"Fehler: Transformation ungueltig: {exc}", file=sys.stderr)
        return 1

    if not transform.is_defined:
        print(
            "Fehler: Transformation nicht definiert (fehlende Achsenpunkte).",
            file=sys.stderr,
        )
        return 1

    try:
        exp = Exporter(doc, transform)
        exp.to_file(output)
    except Exception as exc:
        print(f"Fehler: Export fehlgeschlagen: {exc}", file=sys.stderr)
        return 1
    print(f"Exportiert nach: {output}")
    return 0


def run_dump(dig_file: str) -> int:
    from contrib.dump_coordinates import main as dump_main

    previous_argv = sys.argv
    try:
        sys.argv = ["dump_coordinates", dig_file]
        dump_main()
        return 0
    finally:
        sys.argv = previous_argv


def run_fit(dig_file: str, order: int) -> int:
    from contrib.curve_fitting import main as fit_main

    previous_argv = sys.argv
    try:
        sys.argv = ["curve_fitting", dig_file, str(order)]
        fit_main()
        return 0
    finally:
        sys.argv = previous_argv


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Engauge Digitizer – Python Port",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "dig_file", nargs="?", help="Zu öffnende .dig Datei (für GUI oder CLI)"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--cli", metavar="DIG", help="CLI-Modus: .dig Datei angeben")
    parser.add_argument("--export", metavar="CSV", help="Export-Zieldatei (bei --cli)")
    modes.add_argument(
        "--dump", metavar="DIG", help="Graph- und Screen-Koordinaten ausgeben"
    )
    modes.add_argument(
        "--fit", metavar="DIG", help="Polynom-Fit auf .dig Datei anwenden"
    )
    parser.add_argument(
        "--order", type=int, help="Höchste Polynomordnung für --fit (Standard: 3)"
    )

    args = parser.parse_args()

    if args.export and not args.cli:
        parser.error("--export ist nur zusammen mit --cli zulaessig")
    if args.order is not None and not args.fit:
        parser.error("--order ist nur zusammen mit --fit zulaessig")
    if args.order is not None and args.order < 0:
        parser.error("--order muss groesser oder gleich 0 sein")
    if args.dig_file and (args.cli or args.dump or args.fit):
        parser.error(
            "die positionale DIG-Datei darf nicht mit einem CLI-Modus kombiniert werden"
        )

    if args.cli:
        if not args.export:
            parser.error("--export muss bei --cli angegeben werden")
        return run_cli_export(args.cli, args.export)
    elif args.dump:
        return run_dump(args.dump)
    elif args.fit:
        return run_fit(args.fit, args.order if args.order is not None else 3)
    else:
        # GUI-Modus
        return run_gui(args.dig_file)


if __name__ == "__main__":
    raise SystemExit(main())
