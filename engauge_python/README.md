# Engauge Digitizer – Python-Portierung

Dies ist eine geänderte Python-Portierung von Engauge Digitizer. Sie basiert
auf der im Quellbestand enthaltenen C++-Originalversion Engauge Digitizer 13.0
von Mark Mitchell, liest und schreibt das XML-basierte `.dig`-Format,
digitalisiert Kurven, transformiert Koordinaten und exportiert CSV-Dateien.
Das C++-Original bleibt die Referenz für bislang nicht portierte Spezialfälle.

> **KI-Hinweis:** Dieses Repository enthält eine vollständige Portierung von
> Engauge Digitizer nach Python, die mithilfe künstlicher Intelligenz erstellt,
> geprüft und weiterentwickelt wurde.

## Herkunft und Lizenz

Das Original Engauge Digitizer stammt von **Mark Mitchell**
([Originalprojekt](https://github.com/markummitchell/engauge-digitizer),
Copyright © Mark Mitchell). Diese darauf basierende, geänderte
Python-Portierung wird unter denselben Bedingungen weitergegeben: **GNU General
Public License, Version 2, oder – nach Ihrer Wahl – jeder späteren Version**
([GPL-2.0-or-later](../LICENSE)).

Das Programm wird in der Hoffnung bereitgestellt, dass es nützlich ist, jedoch
ohne jegliche Gewährleistung; insbesondere ohne die stillschweigende
Gewährleistung der Marktgängigkeit oder Eignung für einen bestimmten Zweck. Der
vollständige Lizenztext steht in der Root-Datei [`LICENSE`](../LICENSE), ist in
beide Standalone-Programme eingebettet und wird von `build.bat` zusätzlich
byteidentisch als `dist/LICENSE` ausgeliefert. Der geprüfte Build legt außerdem
den vollständigen korrespondierenden Python-Quellstand einschließlich Tests,
Abhängigkeiten und Buildanweisungen als
`dist/EngaugeDigitizer-Python-Port-13.0-Source.zip` daneben. In der Anwendung
ist die Lizenz unter **Hilfe → Lizenz anzeigen...** vollständig les- und
kopierbar.

## Installation

```bash
cd engauge_python
pip install -r requirements.txt
```

**Abhängigkeiten:**

| Paket | Zweck |
|-------|-------|
| PyQt6 | GUI-Framework |
| Pillow | Bild-Laden und -Verarbeitung |
| NumPy | Matrizenrechnung, Transformation |
| SciPy | Spline, interne Punktabgleich-Kompatibilität und nichtlineare Fits |
| tzdata | Plattformunabhängige Datums-/Zeitzonenexporte |

## Verwendung

### GUI-Modus
```bash
python main.py                          # Leere Anwendung
python main.py meine_kurve.dig          # Direkt mit .dig Datei öffnen
```

### CLI-Modus – CSV-Export
```bash
python main.py --cli datei.dig --export ausgabe.csv
```

### Koordinaten ausgeben
```bash
python main.py --dump datei.dig
```

### Polynom-Fit
```bash
python main.py --fit datei.dig --order 5
```

Ein Standalone-Build erzeugt zwei Programme: `EngaugeDigitizer.exe` für die
grafische Oberfläche und `EngaugeDigitizerCLI.exe` für `--cli`, `--dump` und
`--fit`. Nur die CLI-EXE besitzt unter Windows eine sichtbare Konsole. Der
geprüfte Build ergänzt beide Programme um `LICENSE` und das zugehörige
Quellarchiv; diese vier Dateien bilden einen zusammengehörigen Release-Satz.

## Workflow

1. **Bild bereitstellen** – Datei → Bild öffnen (PNG, JPG, GIF, BMP, TIFF),
   aus der Zwischenablage einfügen oder direkt einen Bildschirm-Ausschnitt
   aufnehmen
2. **Koordinatensystem konfigurieren** – Einstellungen → Koordinatensystem
3. **Achsenpunkte setzen** – 2 Punkte für eine winkeltreue Kalibrierung mit
   einheitlichem Maßstab, 3 für eine allgemeine affine oder 4 für getrennte
   X-/Y-Achsen kalibrieren
4. **Kurvenpunkte digitalisieren** – manuell oder per Segment-Erkennung
5. **Werte prüfen** – Analyse → Werte anzeigen und kopieren (ohne Datei)
6. **Analysieren** – automatische oder gezielte Funktions-Fits einschließlich
   Plateau-Modellen und robuster Theil–Sen-Gerade
7. **Optional extrapolieren** – getrennte gestrichelte Fortsetzung eines Fits
   bis zu frei gewählten, auf das Bild begrenzten x-Grenzen
8. **Exportieren** – Datei → Als CSV exportieren

Die Export-Optionen sind standardmäßig auf deutsches Excel abgestimmt:
Dezimalkomma und Semikolon als CSV-Feldtrenner. Bei aktivem Dezimalkomma wird
ein ausgewählter Komma-Feldtrenner sofort auf Semikolon umgestellt und die
Komma-Auswahl gesperrt; mit Dezimalpunkt steht sie wieder zur Verfügung.

Das Wertefenster verwendet dieselben Export-Optionen und erzeugt dieselbe
Tabelle wie die CSV-Ausgabe. Es zeigt alle gewählten Kurven in Spalten
nebeneinander. Optional lässt sich ein gleichmäßiges gemeinsames x-Raster
erzeugen; fehlende y-Werte werden wahlweise linear zwischen den Messpunkten
oder mit dem gewählten Fit-Verfahren berechnet. Bei einer logarithmischen
X-Achse ist das Raster im Logarithmus von x gleichmäßig verteilt.

Unabhängig davon kann der X-Abgleich die Vereinigungsmenge aller tatsächlich
gemessenen x-Werte der ausgewählten Funktionskurven als zusätzliche
Tabellenzeilen verwenden. Raster und X-Abgleich lassen sich einzeln oder
gemeinsam aktivieren. Original-y-Werte bleiben unverändert; interpoliert wird
für jede Kurve ausschließlich zwischen ihrem ersten und letzten Punkt.
Außerhalb dieses eigenen Messbereichs bleiben die Zellen leer, eine
Extrapolation findet nicht statt. Durch Anklicken einer Spaltenüberschrift
lässt sich abwechselnd auf- und absteigend sortieren. Beim Kopieren bleiben
sichtbare Reihenfolge, Dezimalzeichen und Feldtrennzeichen erhalten, sodass
die Tabelle direkt in Excel oder LibreOffice eingefügt werden kann.

Im Segment-Modus markiert ein Fadenkreuz die gewählte Startposition. Die
klickbasierte Verfolgung schätzt Linienfarbe und -dicke im lokalen Umfeld
automatisch und setzt Punkte weiterhin im konfigurierten Punktabstand. An
Kreuzungen berücksichtigt sie vor allem die bisherige Richtung, sodass eine
kontinuierliche Kurve Achsen oder Rasterlinien häufig überqueren kann. Bei
Zusammenläufen oder mehreren ähnlich plausiblen Fortsetzungen stoppt sie
bewusst am letzten eindeutigen Abschnitt; das Ergebnis sollte anschließend
visuell geprüft werden.

Akzeptierte Segmentpunkte erscheinen sofort blau und werden wie manuelle
Punkte unmittelbar in Wertetabelle, Export und Kurvenanalyse verwendet. Die
vollständige integrierte Bedienhilfe ist jederzeit über **Hilfe →
Programmfunktionen** oder `F1` erreichbar. Der noch nicht ausreichend
alltagstaugliche Punkt-Abgleich ist derzeit in der Oberfläche ausgeblendet;
Implementierung und Dateiformat-Kompatibilität bleiben für eine spätere
gezielte Weiterentwicklung erhalten.

## Komfort bei Bild, Kalibrierung und Neustart

- **Bildschirm-Ausschnitt:** **Datei → Bildschirm-Ausschnitt aufnehmen...**
  blendet das Programm für die Auswahl aus. Der auf dem Bildschirm aufgezogene
  Bereich steht anschließend sofort als neues Bild im Programm bereit. Esc
  oder Rechtsklick bricht ab, ohne das aktuelle Dokument zu verändern.
- **Systemweiter Aufnahme-Hotkey:** Unter Windows startet
  `Strg+Umschalt+X` die Bereichsauswahl auch aus einem PDF, Browser oder
  anderen Vordergrundprogramm, solange Engauge noch läuft. Die Registrierung
  kann unter **Einstellungen → Systemweiten Aufnahme-Hotkey aktivieren**
  abgeschaltet werden. Ist die Kombination bereits durch ein anderes Programm
  oder eine zweite Engauge-Instanz belegt, meldet die Statusleiste den
  Konflikt. Die Aufnahme bleibt über das Datei-Menü erreichbar; das weiterhin
  eingerichtete lokale Kürzel kann in diesem Fall vom anderen Programm
  abgefangen werden.
- **Live-Bildfilter:** In **Einstellungen → Bild-Filter...** wirken die
  Regler und Filtermodi unmittelbar auf die Bildvorschau. Dadurch lassen sich
  Kurvenfarben erhalten und störende Rasterlinien gezielt ausblenden, bevor der
  Segment-Modus verwendet wird. Abbrechen verwirft die vorläufige Einstellung.
- **Mauszentrierter Zoom:** Beim Zoomen mit dem Mausrad bleibt der Bildpunkt
  unter dem Fadenkreuz fest. Das gilt auch beim Übergang von einer vollständig
  eingepassten, kleineren Bildansicht zu einer vergrößerten Ansicht; der
  gewünschte Punkt springt nicht mehr zur Bildmitte.
- **Sichtbarer Achsenstatus:** Das Statusfeld rechts zeigt dauerhaft den
  Koordinatentyp und für X/Y beziehungsweise Theta/Radius jeweils
  **Linear** oder **Logarithmisch**. Vor dem Setzen der Achsenpunkte sollte diese
  Zusammenfassung kontrolliert werden.
- **Wissenschaftliche Notation:** Graphwerte von Achsenpunkten können kompakt
  eingegeben werden, zum Beispiel `1e-12`, `2.5e3` oder `-4,2E-6`.
- **Gespeicherte Arbeitsumgebung:** Zuletzt verwendete Verzeichnisse und die
  Einstellungen, die als Standard für neue Dokumente dienen, werden
  automatisch benutzerbezogen gespeichert und beim nächsten Programmstart
  wiederhergestellt. Einstellungen eines geöffneten `.dig`-Projekts bleiben
  weiterhin Bestandteil dieses Projekts.
- **Sprache:** Unter **Einstellungen → Sprache** kann die gesamte Oberfläche
  unmittelbar zwischen **Deutsch** und **English** umgeschaltet werden. Die
  Auswahl bleibt nach einem Neustart erhalten. Weitere Sprachen lassen sich
  über ein zusätzliches Übersetzungskatalog-Modul und einen Registry-Eintrag
  ergänzen, ohne die Dialoglogik zu verändern. Ein im Registry-Eintrag
  angegebener Qt-Basiskatalog wird beim Standalone-Build automatisch geprüft
  und mit eingepackt. Bis eigene Hilfetexte und technische Diagnoseübersetzungen
  ergänzt sind, dienen die vollständigen englischen Fassungen als sicherer
  Fallback. Für eine vollständig lokalisierte weitere Sprache kommen ein
  Hilfetext-Satz sowie ein gleichnamiger Diagnosekatalog unter
  `gui/diagnostic_translations/` hinzu.

## Verzeichnisstruktur

```
engauge_python/
├── main.py                    # Einstiegspunkt (GUI + CLI)
├── requirements.txt
├── requirements-dev.txt
├── build.bat / *.spec         # Geprüfter, gestufter Standalone-Build
├── core/
│   ├── models.py              # Datenmodelle (Point, Curve, Document)
│   ├── transform.py           # Koordinaten-Transformation (Screen↔Graph)
│   ├── spline.py              # Kubischer Spline-Interpolator
│   ├── filter_image.py        # Bild-Filter (Farbe, Grid-Removal)
│   ├── segment.py             # Automatische Segment-Erkennung
│   ├── curve_tracer.py        # Klickbasierte Verfolgung einer einzelnen Linie
│   ├── point_match.py         # Ausgeblendete FFT-Kompatibilitätsfunktion
│   ├── curve_analyzer.py      # Funktions-Fits und Qualitätsmetriken
│   └── export.py              # CSV/TSV-Export
├── fileio/
│   └── dig_parser.py          # .dig XML-Format Lesen/Schreiben
├── gui/
│   ├── main_window.py         # Haupt-Fenster
│   ├── canvas.py              # Bild-Canvas (Zoom, Pan, Punkte)
│   ├── dialogs.py             # Einstellungs-Dialoge
│   ├── help_content.py        # Deutsche und englische Bedienhilfe
│   ├── i18n.py                # Laufzeit-Sprachumschaltung und Registry
│   ├── diagnostics.py         # Sichere Lokalisierung von Kern-Fehlerdetails
│   ├── translations/          # Erweiterbare Oberflächenkataloge
│   └── diagnostic_translations/ # Technische Diagnosekataloge
└── contrib/
    ├── parse_dig.py           # Verbesserter ParseDig-Wrapper
    ├── curve_fitting.py       # Polynom-Fit auf .dig Dateien
    ├── dump_coordinates.py    # Koordinaten-Ausgabe
    └── insert_derived_column.py  # CSV-Timestamp-Spalte
```

## Tests und Build

```bash
pip install -r requirements-dev.txt
python -m ruff check main.py core fileio gui contrib tests
python -m pytest -q tests
build.bat --ci
```

`build.bat` führt Syntax-, statische und Regressionstests aus, bevor
PyInstaller gestartet wird. Danach prüft es die gepackte CLI mit Hilfe,
Koordinaten-Dump, Polynom-Fit und einem bytegenauen Referenzexport. Im selben
Staging entsteht `EngaugeDigitizer-Python-Port-13.0-Source.zip`: Es enthält den
vollständigen Python-Quellstand, Tests, `requirements*.txt`, `build.bat`, die
PyInstaller-Spezifikation, README, Anleitung und die byteidentische
Root-Lizenz. Die nativen `.dig`-/XML-Testprojekte und Referenzexporte aus
`test/` werden ebenfalls mitgeliefert, sodass sich die vollständige
Regression aus dem entpackten Archiv reproduzieren lässt. Generierte
Verzeichnisse (`build`, `dist`), Caches, virtuelle Umgebungen, Bytecode,
frühere ZIP-Dateien und EXE-Dateien werden bewusst nicht archiviert. Der Build
gleicht alle ZIP-Einträge mit dem Quell-Staging ab und bricht bei fehlenden
Pflichtdateien oder unzulässigen Inhalten ab.

GUI, CLI, Lizenz und Quellarchiv werden erst nach allen Prüfungen gemeinsam per
Backup-/Rollback-Transaktion in `dist` veröffentlicht. Ohne `--ci` pausiert das
Fenster auch nach dem Build. Das vollständige Ergebnis ist:

- `dist/EngaugeDigitizer.exe`
- `dist/EngaugeDigitizerCLI.exe`
- `dist/LICENSE`
- `dist/EngaugeDigitizer-Python-Port-13.0-Source.zip`

Bei jeder Weitergabe ist das `dist`-Ergebnis als dieser zusammengehörige Satz
aus Binärprogrammen, Lizenz und korrespondierendem Quellarchiv weiterzugeben.
Ein direkter manueller PyInstaller-Aufruf erzeugt nur die Programme und ersetzt
daher nicht den geprüften Release-Build mit `build.bat`.

## Formatgrenzen

- XML-`.dig`-Dateien der Engauge-Versionen 6 bis 13 werden validiert.
  QImage-Daten, kurvenspezifische Filter, Kurvenstile, Einheiten sowie die
  unterstützten nativen Modelle bleiben beim Roundtrip erhalten. Bekannte
  Erweiterungsebenen werden roh bewahrt; nicht sicher interpretierbare
  Erweiterungen sperren das erneute Speichern. Gespeichert wird atomisch im
  Version-13-Format.
- Enthält eine Datei mehrere Koordinatensysteme, wird derzeit nur das erste
  zur Ansicht importiert. Speichern, GUI-Export und sämtliche
  CLI-Auswertungen werden anschließend bewusst verweigert, damit die übrigen
  Systeme nicht verloren gehen.
- Auch semantisch reparierte Warnfälle werden nicht als verlustfrei
  überschrieben. Neuere Versionen als 13 werden abgelehnt.
- Binäre Altformate vor Version 6 werden erkannt, aber nicht dekodiert. Sie
  müssen zuerst mit dem C++-Original in ein aktuelles XML-Format konvertiert
  werden.
- Nicht gespeicherte GUI-Änderungen werden vor Dokumentwechsel oder Beenden
  abgefragt. Berechnete Fit-Ergebnisse bleiben sitzungsbezogen und müssen
  nach dem erneuten Laden neu berechnet werden.
- Der native systemweite Aufnahme-Hotkey ist im derzeit geprüften Release
  Windows-spezifisch. macOS und Linux/X11 benötigen eigene native Backends;
  unter Wayland sind zusätzlich die Global-Shortcuts- und Screenshot-Portale
  des jeweiligen Desktops erforderlich. Auf diesen Plattformen bleibt
  `Strg+Umschalt+X` bis dahin ein lokales Engauge-Kürzel.

## Zusätzliche Absicherungen des Python-Ports

- Transformationen prüfen degenerierte, nicht endliche und für
  Logarithmen unzulässige Kalibrierwerte explizit.
- `.dig`-Dateien werden erst nach vollständiger Validierung atomisch ersetzt;
  unvollständige Importe können nicht versehentlich überschrieben werden.
- CSV-Ausgabe verwendet korrektes Quoting, verhindert eine Kollision zwischen
  Dezimal- und Feldtrennzeichen, bleibt bei unterschiedlich langen Kurven
  konsistent und ersetzt vorhandene Zieldateien erst nach einem vollständigen
  Export. Die geöffnete `.dig`-Quelldatei ist als Exportziel gesperrt.
- CLI-Werkzeuge melden Parse-, Transformations- und Fitfehler mit einem
  von null verschiedenen Prozessstatus.
- Bildfilter, Segmenterkennung und das intern erhaltene Punktabgleich-Modul
  begrenzen alle Zugriffe auf die tatsächlichen Bildabmessungen.
- Rasterlinien werden entlang der gespeicherten Graphachsen entfernt und
  unterbrochene Kurven anschließend mit der nativen Grid-Healing-Logik
  automatisch rekonstruiert.
- Der in der Oberfläche ausgeblendete Punktabgleich bleibt für bestehende
  `.dig`-Daten und eine spätere Weiterentwicklung vollständig im Quellcode
  erhalten.
- Export-Sampling, Spline-Interpolation, Winkel-/Zeitformatierung und
  pixelabhängige Genauigkeit sind gegen 30 Referenzexporte des C++-Originals
  abgesichert.
