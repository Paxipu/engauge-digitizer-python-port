"""Deutsche Übersetzungen für Hauptfenster und Anwendungsmenüs."""

CATALOG: dict[str, str] = {
    # Hauptfenster, Seitenleiste und Menüs
    "Ready": "Bereit",
    "<b>Mode</b>": "<b>Modus</b>",
    "Select / move": "Auswahl / Verschieben",
    "Set axis points": "Achsenpunkte setzen",
    "Set curve points": "Kurven-Punkte setzen",
    "Segment mode": "Segment-Modus",
    "Point match": "Punkt-Abgleich",
    "<b>Curves</b>": "<b>Kurven</b>",
    "+ New curve": "+ Neue Kurve",
    "<b>Status</b>": "<b>Status</b>",
    "<b>Coordinate system:</b> no document": (
        "<b>Koordinatensystem:</b> kein Dokument"
    ),
    "Axis scaling is changed under Settings > Coordinate system.": (
        "Die Achsenskalierung wird unter Einstellungen > Koordinatensystem geändert."
    ),
    "Transformation: not defined": "Transformation: nicht definiert",
    "Filter preview": "Filter-Vorschau",
    "&File": "&Datei",
    "Capture screen region...": "Bildschirm-Ausschnitt aufnehmen...",
    "Open .dig file...": ".dig-Datei öffnen...",
    "Save .dig file...": ".dig speichern...",
    "Export as CSV...": "Als CSV exportieren...",
    "Quit": "Beenden",
    "&Edit": "&Bearbeiten",
    "Undo": "Rückgängig",
    "Paste image": "Bild einfügen",
    "&Settings": "&Einstellungen",
    "Coordinate system...": "Koordinatensystem...",
    "Image filter...": "Bild-Filter...",
    "Segment detection...": "Segment-Erkennung...",
    "Export options...": "Export-Optionen...",
    "Language": "Sprache",
    "Enable system-wide capture hotkey ({shortcut})": (
        "Systemweiten Aufnahme-Hotkey aktivieren ({shortcut})"
    ),
    "Enable system-wide capture hotkey ({shortcut}) [{state}]": (
        "Systemweiten Aufnahme-Hotkey aktivieren ({shortcut}) [{state}]"
    ),
    "active": "aktiv",
    "not active": "nicht aktiv",
    "disabled": "deaktiviert",
    "&Analysis": "&Analyse",
    "Show and copy values...": "Werte anzeigen und kopieren...",
    "Curve analysis / curve fitting...": ("Kurvenanalyse / Funktions-Fit..."),
    "Show extrapolation...": "Extrapolation anzeigen...",
    "Remove extrapolations": "Extrapolationen entfernen",
    "Remove fit curves": "Fit-Kurven entfernen",
    "&Help": "&Hilfe",
    "Program features...": "Programmfunktionen...",
    "Show license...": "Lizenz anzeigen...",
    "About...": "Über...",
    "Tools": "Werkzeuge",
    "Engauge Digitizer – Python Port": "Engauge Digitizer – Python-Portierung",
    # Hotkey und Bildschirmaufnahme
    "The system-wide capture hotkey is disabled in the settings.": (
        "Systemweiter Aufnahme-Hotkey ist in den Einstellungen deaktiviert."
    ),
    "System-wide capture hotkey": "Systemweiter Aufnahme-Hotkey",
    "Screen capture can only be started after the open dialog has been closed.": (
        "Bildschirmaufnahme kann erst nach dem Schließen des geöffneten "
        "Dialogs gestartet werden."
    ),
    "Open image": "Bild öffnen",
    "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.gif);;All files (*)": (
        "Bilder (*.png *.jpg *.jpeg *.bmp *.tiff *.gif);;Alle Dateien (*)"
    ),
    "Screen region: drag out an area with the mouse; Esc or right-click cancels.": (
        "Bildschirm-Ausschnitt: Bereich mit der Maus aufziehen, "
        "Esc oder Rechtsklick bricht ab."
    ),
    "Screen capture failed: {error}": (
        "Die Bildschirmaufnahme ist fehlgeschlagen: {error}"
    ),
    "Screen region": "Bildschirm-Ausschnitt",
    "Screen capture cancelled.": "Bildschirmaufnahme abgebrochen.",
    "Screen region discarded; the document was not changed.": (
        "Bildschirm-Ausschnitt verworfen; Dokument blieb unverändert."
    ),
    "The screen region could not be imported:\n{error}": (
        "Der Bildausschnitt konnte nicht übernommen werden:\n{error}"
    ),
    "Screen capture": "Bildschirm-Ausschnitt",
    "Screen region imported": "Bildschirm-Ausschnitt übernommen",
    # Öffnen, Speichern und Export
    "Open .dig file": ".dig-Datei öffnen",
    ".dig files (*.dig);;All files (*)": (".dig-Dateien (*.dig);;Alle Dateien (*)"),
    "Opened: {name}": "Geöffnet: {name}",
    " | Warning: {warnings}": " | Warnung: {warnings}",
    "Could not read .dig file:\n{error}": ("Konnte .dig-Datei nicht lesen:\n{error}"),
    "No document": "Kein Dokument",
    "No document is open.": "Kein Dokument geöffnet.",
    "Save .dig file": ".dig speichern",
    ".dig files (*.dig)": ".dig-Dateien (*.dig)",
    "Saved: {name}": "Gespeichert: {name}",
    "Save failed:\n{error}": "Speichern fehlgeschlagen:\n{error}",
    "Action unavailable": "Nicht möglich",
    "No document is open or the transformation is not defined.": (
        "Kein Dokument oder Transformation nicht definiert."
    ),
    "The file was only partially imported.": (
        "Die Datei wurde nur teilweise importiert."
    ),
    "Export blocked": "Export gesperrt",
    "Export was blocked to prevent non-imported project content from being "
    "lost:\n{reason}": (
        "Der Export wurde gesperrt, damit keine nicht importierten "
        "Projektteile verloren gehen:\n{reason}"
    ),
    "Export as CSV": "Als CSV exportieren",
    "CSV files (*.csv);;TSV files (*.tsv)": (
        "CSV-Dateien (*.csv);;TSV-Dateien (*.tsv)"
    ),
    "The export file must not overwrite an input file of the current document.": (
        "Die Exportdatei darf keine Eingabedatei des aktuellen Dokuments überschreiben."
    ),
    "Exported: {name}": "Exportiert: {name}",
    "Export failed:\n{error}": "Export fehlgeschlagen:\n{error}",
    # Werte, Fits und Extrapolation
    "Incomplete import.": "Unvollständiger Import.",
    "Value display blocked": "Werteanzeige gesperrt",
    "The value display was blocked to prevent incomplete project data from "
    "being copied:\n{reason}": (
        "Die Werteanzeige wurde gesperrt, damit keine unvollständigen "
        "Projektdaten kopiert werden:\n{reason}"
    ),
    "Analysis blocked": "Analyse gesperrt",
    "Analysis was blocked to prevent incomplete project data from being "
    "evaluated:\n{reason}": (
        "Die Analyse wurde gesperrt, damit keine unvollständigen "
        "Projektdaten ausgewertet werden:\n{reason}"
    ),
    "Active fit curves: {count}.": "Aktive Fit-Kurven: {count}.",
    "At least one fit curve must be calculated first.": (
        "Zuerst muss mindestens eine Fit-Kurve berechnet werden."
    ),
    "Fit curves with extrapolation: {count}.": (
        "Fit-Kurven mit Extrapolation: {count}."
    ),
    "All extrapolations removed.": "Alle Extrapolationen entfernt.",
    "All fit curves removed.": "Alle Fit-Kurven entfernt.",
    "Extrapolation: {fit}": "Extrapolation: {fit}",
    # Digitalisieren und Segmentverfolgung
    "The current calibration mode uses exactly {count} axis points. Edit or "
    "delete an existing axis point before adding another one.": (
        "Der aktuelle Kalibrierungsmodus verwendet genau {count} "
        "Achsenpunkte. Vor einem neuen Punkt bitte einen vorhandenen "
        "Achsenpunkt bearbeiten oder löschen."
    ),
    "Point: Screen({sx:.1f}, {sy:.1f}) -> Graph({gx:.4g}, {gy:.4g})": (
        "Punkt: Screen({sx:.1f}, {sy:.1f}) -> Graph({gx:.4g}, {gy:.4g})"
    ),
    "Segment detection": "Segment-Erkennung",
    "Segment detection is running...": "Segment-Erkennung läuft...",
    "No unambiguous traceable line was found near the clicked point.": (
        "Keine eindeutig verfolgbare Linie nahe dem Klick gefunden."
    ),
    "Support points found: {count}; at least {minimum} are required.": (
        "Gefundene Stützpunkte: {count}; erforderlich sind mindestens {minimum}."
    ),
    " A merge was detected and tracing stopped there.": (
        " Zusammenlauf erkannt und dort beendet."
    ),
    " Tracing stopped at an ambiguous location.": (
        " An einer mehrdeutigen Stelle beendet."
    ),
    "Curve traced: {count} points; automatically detected width approx. "
    "{width:.1f}.{stop_note}": (
        "Kurve verfolgt: {count} Punkte; automatisch erkannte Dicke ca. "
        "{width:.1f}.{stop_note}"
    ),
    "Point moved: Screen({sx:.1f}, {sy:.1f}) -> Graph({gx:.4g}, {gy:.4g})": (
        "Punkt verschoben: Screen({sx:.1f}, {sy:.1f}) -> Graph({gx:.4g}, {gy:.4g})"
    ),
    "Point moved: Screen({sx:.1f}, {sy:.1f})": (
        "Punkt verschoben: Screen({sx:.1f}, {sy:.1f})"
    ),
    "Screen: ({sx:.0f}, {sy:.0f})": "Screen: ({sx:.0f}, {sy:.0f})",
    "Screen ({sx:.0f}, {sy:.0f}) -> Graph ({gx:.4g}, {gy:.4g})": (
        "Screen ({sx:.0f}, {sy:.0f}) -> Graph ({gx:.4g}, {gy:.4g})"
    ),
    # Kurven und Filter
    "New curve": "Neue Kurve",
    "Curve name:": "Kurvenname:",
    "Invalid name": "Ungültiger Name",
    "The curve name must not be 'Axes' and must not contain tabs or control "
    "characters.": (
        "Der Kurvenname darf nicht 'Axes', Tabs oder Steuerzeichen enthalten."
    ),
    "Already exists": "Existiert",
    "Curve '{name}' already exists.": "Kurve '{name}' existiert bereits.",
    "Live filter preview failed: {error}": (
        "Live-Filtervorschau fehlgeschlagen: {error}"
    ),
    "Preview failed:\n{error}": "Vorschau fehlgeschlagen:\n{error}",
    # Lizenz und Programmhinweis
    "License": "Lizenz",
    "The bundled LICENSE file was not found.": (
        "Die mitgelieferte Datei LICENSE wurde nicht gefunden."
    ),
    "The license file could not be read:\n{error}": (
        "Die Lizenzdatei konnte nicht gelesen werden:\n{error}"
    ),
    "About Engauge Digitizer Python Port": ("Über Engauge Digitizer Python-Portierung"),
    (
        "<b>Engauge Digitizer – modified Python port</b><br><br>"
        "This port is based on the original version "
        "<b>Engauge Digitizer 13.0</b> by <b>Mark Mitchell</b> "
        "included in the source tree.<br>"
        "Copyright &copy; Mark Mitchell<br>"
        "Original project: "
        "<a href='https://github.com/markummitchell/engauge-digitizer'>"
        "github.com/markummitchell/engauge-digitizer</a><br><br>"
        "Like the original, this modified version is free software "
        "under the <b>GNU General Public License Version 2</b> or "
        "(at your option) any later version "
        "(<b>GPL-2.0-or-later</b>).<br>"
        "This program is provided without any warranty. The complete "
        "license text is available under "
        "<i>Help → Show license</i> and in the LICENSE file.<br><br>"
        "Dependencies: PyQt6, Pillow, NumPy, SciPy, tzdata"
    ): (
        "<b>Engauge Digitizer – geänderte Python-Portierung</b><br><br>"
        "Diese Portierung basiert auf der im Quellbestand enthaltenen "
        "Originalversion <b>Engauge Digitizer 13.0</b> von "
        "<b>Mark Mitchell</b>.<br>"
        "Copyright &copy; Mark Mitchell<br>"
        "Originalprojekt: "
        "<a href='https://github.com/markummitchell/engauge-digitizer'>"
        "github.com/markummitchell/engauge-digitizer</a><br><br>"
        "Wie das Original ist diese geänderte Fassung freie Software "
        "unter der <b>GNU General Public License Version 2</b> oder "
        "(nach Ihrer Wahl) jeder späteren Version "
        "(<b>GPL-2.0-or-later</b>).<br>"
        "Das Programm wird ohne jegliche Gewährleistung bereitgestellt. "
        "Den vollständigen Text finden Sie unter "
        "<i>Hilfe → Lizenz anzeigen</i> und in der Datei LICENSE.<br><br>"
        "Abhängigkeiten: PyQt6, Pillow, NumPy, SciPy, tzdata"
    ),
    # Verdeckter, intern weiterhin erreichbarer Punkt-Abgleich
    "Point match: calculating FFT correlation...": (
        "Punkt-Abgleich: Berechne FFT-Korrelation..."
    ),
    "Point match: no pattern found at the clicked point.": (
        "Punkt-Abgleich: Kein Muster am Klickpunkt gefunden."
    ),
    "Point match: no matching points found.": (
        "Punkt-Abgleich: Keine passenden Punkte gefunden."
    ),
    "Point match: {count} candidates found. Right arrow = accept, Space = reject.": (
        "Punkt-Abgleich: {count} Kandidaten gefunden. "
        "Pfeil rechts = Annehmen, Leertaste = Ablehnen."
    ),
    "Point match finished: {count} points accepted.": (
        "Punkt-Abgleich fertig: {count} Punkte angenommen."
    ),
    "Candidate {current}/{total} ({remaining} remaining) | "
    "Right arrow = accept, Space = reject, Esc = finish": (
        "Kandidat {current}/{total} ({remaining} verbleibend) | "
        "Pfeil rechts = Annehmen, Leertaste = Ablehnen, Esc = Beenden"
    ),
    "Point match finished.": "Punkt-Abgleich beendet.",
    # Rückgängig, Zwischenablage und Status
    "Undone.": "Rückgängig.",
    " Import warning: {warnings}": (" Warnung beim Import: {warnings}"),
    "No image": "Kein Bild",
    "No image was found on the clipboard.": (
        "Kein Bild in der Zwischenablage gefunden."
    ),
    "Clipboard": "Zwischenablage",
    "Image pasted from clipboard": "Bild aus Zwischenablage eingefügt",
    "Image could not be loaded:\n{error}": (
        "Bild konnte nicht geladen werden:\n{error}"
    ),
    "Image opened: {name}": "Bild geöffnet: {name}",
    "{status} ({width}x{height})": "{status} ({width}x{height})",
    "Embedded image could not be loaded: {error}": (
        "Eingebettetes Bild konnte nicht geladen werden: {error}"
    ),
    # Transformation und Achsstatus
    "Transformation: <font color='red'>invalid ({error})</font>": (
        "Transformation: <font color='red'>ungültig ({error})</font>"
    ),
    "Transformation: <font color='green'>OK</font>": (
        "Transformation: <font color='green'>OK</font>"
    ),
    "Transformation: <font color='red'>{current}/{needed} axis points</font>": (
        "Transformation: <font color='red'>{current}/{needed} Achsenpunkte</font>"
    ),
    "Axis points set: {current}/{needed}": (
        "Gesetzte Achsenpunkte: {current}/{needed}"
    ),
    "<b>Coordinates: Polar</b><br>Theta: {theta_scale} | Radius: {radius_scale}": (
        "<b>Koordinaten: Polar</b><br>Theta: {theta_scale} | Radius: {radius_scale}"
    ),
    "<b>Coordinates: Cartesian</b><br>X axis: {x_scale} | Y axis: {y_scale}": (
        "<b>Koordinaten: Kartesisch</b><br>X-Achse: {x_scale} | Y-Achse: {y_scale}"
    ),
    # Generische Automatisierungsfehler und Dokumentwechsel
    "Unsaved changes": "Ungespeicherte Änderungen",
    "The current document contains unsaved changes.": (
        "Das aktuelle Dokument enthält ungespeicherte Änderungen."
    ),
    "{operation} failed: {error}": ("{operation} fehlgeschlagen: {error}"),
    "{operation} failed:\n{error}": ("{operation} fehlgeschlagen:\n{error}"),
}
