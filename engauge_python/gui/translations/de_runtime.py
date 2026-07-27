"""Deutsche Übersetzungen für gemeinsame Laufzeitmeldungen."""

CATALOG: dict[str, str] = {
    "Open image...": "Bild öffnen...",
    "Axis points set: {count}": "Gesetzte Achsenpunkte: {count}",
    "Ctrl+Shift+X": "Strg+Umschalt+X",
    "The Windows user interface is unavailable.": (
        "Die Windows-Benutzerschnittstelle ist nicht verfügbar."
    ),
    "The system-wide hotkey is not active.": ("Systemweiter Hotkey ist nicht aktiv."),
    "The system-wide hotkey could not be registered without a running Qt "
    "application.": (
        "Der systemweite Hotkey konnte ohne laufende Qt-Anwendung nicht "
        "registriert werden."
    ),
    "The system-wide hotkey must be started in the GUI main thread.": (
        "Der systemweite Hotkey muss im GUI-Hauptthread gestartet werden."
    ),
    "Windows hotkey interface unavailable: {error}": (
        "Windows-Hotkey-Schnittstelle nicht verfügbar: {error}"
    ),
    "The native event filter could not be installed: {error}": (
        "Der native Ereignisfilter konnte nicht installiert werden: {error}"
    ),
    "The system-wide hotkey could not be registered: {error}. Capture remains "
    "available from File > Capture screen region.": (
        "Der systemweite Hotkey konnte nicht registriert werden: {error}. "
        "Die Aufnahme bleibt über den Menüpunkt Datei > "
        "Bildschirm-Ausschnitt aufnehmen verfügbar."
    ),
    "The keyboard shortcut is already in use by another program or a second "
    "Engauge instance.": (
        "Die Tastenkombination ist bereits durch ein anderes Programm oder "
        "eine zweite Engauge-Instanz belegt."
    ),
    "Windows rejected the registration": ("Windows hat die Registrierung abgelehnt"),
    "{reason} Capture remains available from File > Capture screen region. "
    "The local shortcut {hotkey} remains configured, but another global "
    "assignment may intercept it.": (
        "{reason} Die Aufnahme bleibt über den Menüpunkt Datei > "
        "Bildschirm-Ausschnitt aufnehmen verfügbar. Das lokale Kürzel "
        "{hotkey} bleibt eingerichtet, kann bei einer fremden globalen "
        "Belegung aber abgefangen werden."
    ),
    "System-wide hotkey active: {hotkey}.": ("Systemweiter Hotkey aktiv: {hotkey}."),
    "The system-wide hotkey could not be released outside the GUI main thread.": (
        "Der systemweite Hotkey konnte außerhalb des GUI-Hauptthreads nicht "
        "freigegeben werden."
    ),
    "The system-wide hotkey could not be released: {error}": (
        "Der systemweite Hotkey konnte nicht freigegeben werden: {error}"
    ),
    "The system-wide hotkey could not be released{detail}.": (
        "Der systemweite Hotkey konnte nicht freigegeben werden{detail}."
    ),
    "The system-wide capture hotkey is disabled.": (
        "Systemweiter Aufnahme-Hotkey ist deaktiviert."
    ),
    "Windows error {code}": "Windows-Fehler {code}",
    "The system-wide capture hotkey is not active.": (
        "Systemweiter Aufnahme-Hotkey ist nicht aktiv."
    ),
    "The previous hotkey registration remained active: {error}": (
        "Vorherige Hotkey-Registrierung blieb aktiv: {error}"
    ),
    "The system-wide hotkey requires a running Qt application.": (
        "Der systemweite Hotkey benötigt eine laufende Qt-Anwendung."
    ),
    "The system-wide hotkey could not be started: {error}": (
        "Systemweiter Hotkey konnte nicht gestartet werden: {error}"
    ),
    "Hotkey release failed: {error}": ("Hotkey-Freigabe fehlgeschlagen: {error}"),
    "The system-wide capture hotkey is not yet available in this build on "
    "{platform}; the verified native registration is currently limited to "
    "Windows. {hotkey} still works while the Engauge window is active.": (
        "Der systemweite Aufnahme-Hotkey ist in diesem Build unter {platform} "
        "noch nicht verfügbar; die geprüfte native Registrierung ist derzeit "
        "auf Windows begrenzt. {hotkey} funktioniert weiterhin im aktiven "
        "Engauge-Fenster."
    ),
    "The screen geometry must have a positive size.": (
        "Die Bildschirmgeometrie muss eine positive Größe haben."
    ),
    "The screen image must not be empty.": (
        "Das Bildschirmabbild darf nicht leer sein."
    ),
    "The horizontal screen scaling is invalid.": (
        "Die horizontale Bildschirmskalierung ist ungültig."
    ),
    "The vertical screen scaling is invalid.": (
        "Die vertikale Bildschirmskalierung ist ungültig."
    ),
    "unknown": "unbekannt",
    "Screen capture for '{screen}' failed.": (
        "Bildschirmaufnahme für '{screen}' ist fehlgeschlagen."
    ),
    "No screen is available for capture.": (
        "Es ist kein Bildschirm für die Aufnahme verfügbar."
    ),
    "No screen images are available.": ("Es sind keine Bildschirmabbilder vorhanden."),
    "The selected screen region is empty.": ("Der gewählte Bildausschnitt ist leer."),
    "The selected area does not intersect any screen.": (
        "Der gewählte Bereich liegt auf keinem Bildschirm."
    ),
    "The selected screen region could not be saved.": (
        "Der gewählte Bildausschnitt konnte nicht gespeichert werden."
    ),
    "Not enough memory for the selected screen region.": (
        "Nicht genug Speicher für den gewählten Bildausschnitt."
    ),
    "Not enough memory for the screen preview.": (
        "Nicht genug Speicher für die Bildschirmvorschau."
    ),
    "The minimum selection size must be greater than zero.": (
        "Die Mindestauswahl muss größer als null sein."
    ),
    "Select screen region": "Bildschirmausschnitt wählen",
    "Edit point...": "Punkt bearbeiten...",
    "Delete point": "Punkt löschen",
    "Opened: {path}": "Geöffnet: {path}",
    "Warning: {warnings}": "Warnung: {warnings}",
    "Error": "Fehler",
    "Could not open .dig file: {error}": (
        ".dig-Datei konnte nicht geöffnet werden: {error}"
    ),
    "GUI could not be initialized: {error}": (
        "GUI konnte nicht initialisiert werden: {error}"
    ),
}
