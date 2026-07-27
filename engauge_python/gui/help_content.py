"""Localized, structured content for the integrated program help."""

from __future__ import annotations

from textwrap import dedent

from .i18n import current_language, normalize_language_code


HelpTab = tuple[str, str]


def _tab(title: str, html: str) -> HelpTab:
    return title, dedent(html).strip()


_ENGLISH_TABS: tuple[HelpTab, ...] = (
    _tab(
        "Getting started and files",
        """
        <h2>Getting started, images and project files</h2>
        <p><b>Open image</b> loads PNG, JPEG, BMP, TIFF or GIF files.
        <b>Paste image</b> takes an image directly from the clipboard. Use
        the mouse wheel to zoom and the middle or right mouse button to pan
        the visible area.</p>
        <p><b>File → Capture screen region</b> briefly hides the program and
        then displays a crosshair across all screens. Hold the left mouse
        button and drag over the desired area. Esc or a right click cancels
        without changing the current document. After a selection, the
        captured region is immediately available just like an opened
        image.</p>
        <p><b>System-wide capture hotkey:</b> On Windows,
        <b>Ctrl+Shift+X</b> can start the selection while a PDF, browser or
        another program is in the foreground. Engauge must still be running,
        but it may be minimized or in the background. Enable or disable this
        under <b>Settings → Enable system-wide capture hotkey</b>. If another
        application already uses the key combination, the status bar reports
        the conflict and capture remains available from the File menu. The
        local shortcut remains assigned, but the other application may
        intercept it. On other operating systems this build uses the local
        fallback.</p>
        <p>When zooming with the mouse wheel, the image point under the
        pointer stays fixed even when the image is smaller than the workspace.
        The program remembers the window layout, recently used load and save
        folders, and settings for newly created images between sessions.</p>
        <p><b>Open/save .dig</b> preserves the image, calibration, curves,
        points, and supported filter and export settings. <b>Export CSV</b>
        writes the calculated graph coordinates. To inspect data without
        saving a file, use <i>Analysis → Show and copy values</i>.</p>
        <p><b>Undo</b> reverses the most recent point or settings change. An
        asterisk in the window title marks unsaved changes. Before replacing
        the document or closing the program, you can save, discard or cancel
        those changes.</p>
        """,
    ),
    _tab(
        "Calibration and points",
        """
        <h2>Coordinate system and manual points</h2>
        <p>First select a Cartesian or polar coordinate system with linear
        or logarithmic scales under <b>Settings → Coordinate system</b>.
        Two-point calibration preserves angles and uses one common scale,
        three points allow a general affine transformation, and four points
        provide two references each for the X and Y axes. Then use the
        <b>axis-point mode</b> to enter the known reference values. Image
        positions can be converted reliably to graph values only after
        “Transformation: OK” is shown.</p>
        <p>The selected axis types remain visible in the sidebar, for example
        “X axis: Logarithmic | Y axis: Linear”. Axis values also accept
        scientific notation such as <b>1e-12</b>, <b>2.5e6</b> or
        <b>2,5e6</b>. This is particularly useful for very small time and
        voltage values in oscilloscope screenshots.</p>
        <p>Polar coordinates support degrees, degrees/minutes/seconds,
        compass directions, gradians, radians and turns. Logarithmic axes
        may be calibrated and evaluated only with positive values.</p>
        <p>In <b>curve-point mode</b>, every click adds a blue point to the
        active curve. Curves can be created and selected in the sidebar. In
        <b>selection mode</b>, points can be dragged, edited with a double
        click and deleted from the context menu opened with a right click.</p>
        <p><b>Red</b> marks axis points and <b>blue</b> marks all accepted
        curve points.</p>
        """,
    ),
    _tab(
        "Automatic detection",
        """
        <h2>Segment mode</h2>
        <p>A click with the crosshair selects a continuous line. Color,
        thickness and direction are estimated locally. Detection favors a
        continuous diagonal continuation, can cross axes and grid lines, and
        stops cautiously at ambiguous junctions. Set the point spacing under
        <b>Settings → Segment detection</b>. All detected points immediately
        become regular blue points on the active curve and are available for
        the values table, export and analysis.</p>
        <p>In a family of curves, tracing attempts to stop at ambiguous
        branches before switching to a neighboring curve. Very short traces
        are discarded. Results at crossings should still be checked visually
        and, if necessary, reverted with Ctrl+Z.</p>
        """,
    ),
    _tab(
        "Filters and grid",
        """
        <h2>Image filter</h2>
        <p>The filter creates the foreground mask used by segment mode.
        Available modes include foreground color, hue, saturation, brightness
        (value) and intensity. The preview directly shows which parts of the
        image will be detected. While a slider is moved or the mode is changed,
        an opaque black-and-white mask replaces the image display. This makes
        it immediately clear at which value grid lines disappear while the
        desired curve remains. Cancel restores the previous view and filter
        values.</p>
        <h2>Grid removal</h2>
        <p>Grid settings stored in loaded projects can remove horizontal,
        vertical or calibrated grid lines. Small gaps created in the process
        are reconnected when the continuation is unambiguous. For colored
        curves, segment mode additionally uses the color of the clicked
        line.</p>
        """,
    ),
    _tab(
        "Values and analysis",
        """
        <h2>Show and copy values</h2>
        <p><b>Analysis → Show and copy values</b> uses the same table
        generation as CSV export. With “All curves”, function curves appear
        side by side with a shared X column; relation curves retain their own
        X/Y column pairs. The evenly spaced grid, linear or fit-based
        intermediate values, and optional alignment of existing curve X
        values come from the export settings.</p>
        <p>For X alignment, the measured X values of all displayed function
        curves are combined. At an X value belonging to another curve, a
        missing Y value is calculated linearly or with the selected fit
        method. A curve's own measurements are never replaced. Cells before
        its first and after its last measured value always remain empty; this
        interpolation never extrapolates.</p>
        <p>Click a column header to sort ascending, then click it again to
        sort descending. Selected rows or the complete visible, sorted table
        are copied using the configured field and decimal separators and can
        be pasted directly into a spreadsheet.</p>
        <h2>Curve analysis</h2>
        <p>Analysis fits a mathematical model to all accepted points of the
        selected curve, whether they were entered manually or found in segment
        mode. The dialog starts with the currently active curve. Automatic
        mode compares suitable models using AIC. Available models include
        polynomials, exponential, power-law, logarithmic, sigmoid, sine,
        Gaussian and spline models. Specialized choices include
        <b>exponential with asymptote</b> for charging or decay curves with a
        plateau, <b>hyperbolic saturation</b> for non-negative X values and
        characteristic curves, and the <b>robust Theil–Sen line</b>, which
        gives individual outliers much less weight. R² describes the explained
        proportion, RMSE the average error, and AIC compares model quality
        while accounting for the number of parameters.</p>
        <p>A good metric does not replace visual inspection: high polynomial
        degrees and nonlinear models can quickly become implausible outside
        the measured data.</p>
        """,
    ),
    _tab(
        "Export and controls",
        """
        <h2>Export options</h2>
        <p><b>Settings → Export options</b> controls the field delimiter,
        decimal separator, header row and interpolation. Intermediate values
        can be generated on an evenly spaced X grid. They are calculated
        either strictly linearly between measured points or with a selectable
        fit method. Existing X values of all function curves can also be
        aligned, and both X sources can be enabled at the same time.</p>
        <p>New projects default to <b>decimal comma and semicolon</b>, a format
        suitable for German Excel. When decimal comma is selected, a comma
        field delimiter immediately changes to semicolon and the comma option
        remains disabled, preventing ambiguous CSV files.</p>
        <p>Calculated fits and residuals can optionally be exported as
        additional columns. The values window adopts the field delimiter,
        decimal separator, header, point selection and interpolation settings,
        but writes no file and does not modify the document.</p>
        <p>An opened .dig source file cannot accidentally be overwritten by
        CSV export. Projects containing multiple coordinate systems that
        could not be read completely and without loss remain blocked from
        saving and analysis, protecting the original data.</p>
        <h2>Language</h2>
        <p>Select <b>Settings → Language</b> to switch between German and
        English immediately. Changing the interface language does not alter
        the current document, undo history, calculated fits, curve selection
        or image view. The selection is saved as an application setting and
        restored automatically the next time the program starts.</p>
        <h2>Mouse and keyboard</h2>
        <ul>
        <li><b>Ctrl+O</b>: open image; <b>Ctrl+S</b>: save .dig</li>
        <li><b>Ctrl+V</b>: paste image; <b>Ctrl+Z</b>: undo</li>
        <li><b>Ctrl+Shift+X</b>: capture a screen region; global on Windows
        when enabled</li>
        <li><b>F1</b>: open this help; <b>mouse wheel</b>: zoom</li>
        <li><b>Middle mouse button</b>, or right-drag on empty image space:
        pan the image</li>
        <li><b>Double click</b> a point: edit; <b>right click</b> a point:
        context menu</li>
        </ul>
        <h2>Common causes of empty results</h2>
        <p>If “Transformation: OK” is missing, not all axis points have been
        set or their values are unsuitable. If automatic detection finds too
        much or too little, first check the filter preview, active curve and
        the portion of the line that was clicked. Power-law and logarithmic
        models require positive X values; individual models have further
        mathematical requirements that are reported in the analysis
        dialog.</p>
        """,
    ),
    _tab(
        "Extrapolation",
        """
        <h2>Optional extrapolation</h2>
        <p>Normal fit curves are drawn only over the measured X range. Under
        <b>Analysis → Show extrapolation</b>, an existing formula can be
        extended to the left or right on request. Extrapolations are dashed
        and remain separate from both the fit and measured values.</p>
        <p>The desired X limits can be specified but are restricted to the
        range reachable within the image. Drawing stops when the function
        leaves the image or its mathematical domain. Extrapolation is an
        estimate, not a new measurement, and becomes less reliable farther
        away from the data.</p>
        """,
    ),
    _tab(
        "Origin and license",
        """
        <h2>Original project and license</h2>
        <p>This modified Python port is based on the original
        <b>Engauge Digitizer 13.0</b> version by <b>Mark Mitchell</b> contained
        in the source tree. The original project is available at
        <a href="https://github.com/markummitchell/engauge-digitizer">
        github.com/markummitchell/engauge-digitizer</a>.</p>
        <p>Like the original, this version is distributed under the
        <b>GNU General Public License version 2</b> or, at your option, any
        later version (<b>GPL-2.0-or-later</b>). There is no warranty. The full
        license text is available under <b>Help → Show license</b> and in the
        supplied LICENSE file. The verified Windows build also places the
        corresponding Python source archive beside the programs. Programs,
        license and source archive belong together when redistributed.</p>
        """,
    ),
)


_GERMAN_TABS: tuple[HelpTab, ...] = (
    _tab(
        "Start und Dateien",
        """
        <h2>Start, Bilder und Projektdateien</h2>
        <p><b>Bild öffnen</b> lädt PNG-, JPEG-, BMP-, TIFF- oder GIF-Dateien.
        <b>Bild einfügen</b> übernimmt ein Bild direkt aus der Zwischenablage.
        Zoomen erfolgt mit dem Mausrad; mit mittlerer oder rechter Maustaste
        kann der sichtbare Ausschnitt verschoben werden.</p>
        <p><b>Datei → Bildschirm-Ausschnitt aufnehmen</b> blendet das Programm
        kurz aus und zeigt dann ein Fadenkreuz über allen Bildschirmen. Den
        gewünschten Bereich mit gedrückter linker Maustaste aufziehen. Esc oder
        Rechtsklick bricht ab, ohne das aktuelle Dokument zu verändern. Nach
        einer Auswahl steht der Ausschnitt sofort wie ein geöffnetes Bild zur
        Verfügung.</p>
        <p><b>Systemweiter Aufnahme-Hotkey:</b> Unter Windows kann
        <b>Strg+Umschalt+X</b> die Auswahl auch dann starten, wenn gerade ein
        PDF, Browser oder anderes Programm im Vordergrund ist. Engauge muss
        dafür noch laufen, darf aber minimiert oder im Hintergrund sein. Ein-
        und ausgeschaltet wird dies unter <b>Einstellungen → Systemweiten
        Aufnahme-Hotkey aktivieren</b>. Ist die Kombination bereits belegt,
        nennt die Statusleiste den Konflikt; die Aufnahme bleibt über das
        Datei-Menü erreichbar. Das lokale Kürzel bleibt eingerichtet, kann dann
        aber vom anderen Programm abgefangen werden. Andere Betriebssysteme
        verwenden in diesem Build den lokalen Fallback.</p>
        <p>Beim Mausrad-Zoom bleibt der Bildpunkt unter dem Mauszeiger auch dann
        stehen, wenn das Bild kleiner als die Arbeitsfläche ist. Das Programm
        merkt sich Fensteraufteilung, zuletzt verwendete Lade- und
        Speicherordner sowie die Einstellungen für neu angelegte Bilder
        automatisch bis zum nächsten Start.</p>
        <p><b>.dig öffnen/speichern</b> bewahrt Bild, Kalibrierung, Kurven,
        Punkte sowie unterstützte Filter- und Exporteinstellungen.
        <b>CSV exportieren</b> schreibt die berechneten Graphkoordinaten. Wer
        nichts speichern möchte, verwendet <i>Analyse → Werte anzeigen und
        kopieren</i>.</p>
        <p><b>Rückgängig</b> nimmt die letzte Punkt- oder Einstellungsänderung
        zurück. Ein Stern im Fenstertitel kennzeichnet noch nicht gespeicherte
        Änderungen. Vor Dokumentwechsel oder Programmende wird dann nach
        Speichern, Verwerfen oder Abbrechen gefragt.</p>
        """,
    ),
    _tab(
        "Kalibrierung und Punkte",
        """
        <h2>Koordinatensystem und manuelle Punkte</h2>
        <p>Zuerst wird unter <b>Einstellungen → Koordinatensystem</b> ein
        kartesisches oder polares System mit linearer oder logarithmischer
        Skalierung gewählt. Die 2-Punkt-Kalibrierung erhält Winkel und
        verwendet einen einheitlichen Maßstab, 3 Punkte erlauben eine
        allgemeine affine Abbildung, und bei 4 Punkten werden je zwei
        Referenzen für die X- und Y-Achse gesetzt. Danach trägt der
        <b>Achsenpunkte-Modus</b> die bekannten Referenzwerte ein. Erst wenn
        „Transformation: OK“ erscheint, können Bildpositionen zuverlässig in
        Graphwerte umgerechnet werden.</p>
        <p>Die gewählte Achsenart bleibt rechts dauerhaft sichtbar, zum
        Beispiel „X-Achse: Logarithmisch | Y-Achse: Linear“. Achsenwerte dürfen
        auch in wissenschaftlicher Schreibweise eingegeben werden, etwa
        <b>1e-12</b>, <b>2.5e6</b> oder <b>2,5e6</b>. Dies eignet sich besonders
        für sehr kleine Zeit- und Spannungswerte aus Oszilloskopbildern.</p>
        <p>Polar stehen Grad, Grad/Minuten/Sekunden, Himmelsrichtungen, Gon,
        Radiant und Umdrehungen zur Verfügung. Logarithmische Achsen dürfen nur
        mit positiven Werten kalibriert und ausgewertet werden.</p>
        <p>Im <b>Kurvenpunkte-Modus</b> setzt jeder Klick einen blauen Punkt in
        die aktive Kurve. Kurven können in der rechten Seitenleiste angelegt und
        ausgewählt werden. Im <b>Auswahlmodus</b> lassen sich Punkte ziehen, per
        Doppelklick bearbeiten und per Rechtsklick über das Kontextmenü
        löschen.</p>
        <p><b>Rot</b> kennzeichnet Achsenpunkte und <b>Blau</b> alle bereits
        übernommenen Kurvenpunkte.</p>
        """,
    ),
    _tab(
        "Automatische Erkennung",
        """
        <h2>Segmentmodus</h2>
        <p>Ein Klick mit dem Fadenkreuz wählt eine durchgehende Linie. Farbe,
        Dicke und Richtung werden lokal geschätzt. Die Erkennung bevorzugt eine
        kontinuierliche schräge Fortsetzung, kann Achsen und Raster überqueren
        und beendet sich vorsorglich an unklaren Zusammenläufen. Der
        Punktabstand wird unter <b>Einstellungen → Segment-Erkennung</b>
        festgelegt. Alle gefundenen Punkte werden sofort blau als reguläre
        Punkte der aktiven Kurve übernommen und stehen unmittelbar für
        Wertetabelle, Export und Analyse zur Verfügung.</p>
        <p>Bei einer Kurvenschar stoppt die Verfolgung an mehrdeutigen
        Verzweigungen möglichst vor dem Wechsel auf die Nachbarkurve. Ein sehr
        kurzer Treffer wird verworfen; das Ergebnis sollte bei Kreuzungen
        trotzdem visuell geprüft und bei Bedarf mit Strg+Z zurückgenommen
        werden.</p>
        """,
    ),
    _tab(
        "Filter und Raster",
        """
        <h2>Bildfilter</h2>
        <p>Der Filter erzeugt die Vordergrundmaske für den Segmentmodus. Zur
        Verfügung stehen Vordergrundfarbe, Farbton, Sättigung, Helligkeit und
        Intensität. Die Vorschau zeigt direkt, welche Bildteile erkannt werden.
        Schon während ein Schieberegler bewegt oder der Modus gewechselt wird,
        ersetzt eine deckende Schwarzweiß-Maske die Bildanzeige. So ist sofort
        sichtbar, bei welchem Wert Rasterlinien verschwinden und die gesuchte
        Kurve erhalten bleibt. Abbrechen stellt die vorherige Ansicht und die
        alten Filterwerte wieder her.</p>
        <h2>Rasterentfernung</h2>
        <p>In geladenen Projekten gespeicherte Rastereinstellungen können
        horizontale, vertikale oder kalibrierte Rasterlinien entfernen. Kleine
        dadurch entstehende Unterbrechungen werden, soweit eindeutig, wieder
        geschlossen. Bei farbigen Kurven nutzt der Segmentmodus zusätzlich die
        angeklickte Linienfarbe.</p>
        """,
    ),
    _tab(
        "Werte und Analyse",
        """
        <h2>Werte anzeigen und kopieren</h2>
        <p><b>Analyse → Werte anzeigen und kopieren</b> verwendet dieselbe
        Tabellenbildung wie der CSV-Export. Funktionskurven stehen bei „Alle
        Kurven“ mit gemeinsamer X-Spalte nebeneinander; Relationskurven behalten
        je ein X/Y-Spaltenpaar. Gleichmäßiges Raster, lineare oder Fit-basierte
        Zwischenwerte und der optionale Abgleich vorhandener Kurven-X-Werte
        werden aus den Export-Optionen übernommen.</p>
        <p>Beim X-Abgleich werden die gemessenen X-Werte aller angezeigten
        Funktionskurven vereinigt. An einem X-Wert einer anderen Kurve wird ein
        fehlendes Y linear oder mit dem gewählten Fit-Verfahren ergänzt. Eigene
        Messwerte werden nie ersetzt. Vor dem ersten und nach dem letzten
        Messwert einer Kurve bleibt die Zelle stets leer; diese Interpolation
        extrapoliert nicht.</p>
        <p>Ein Klick auf eine Spaltenüberschrift sortiert beim ersten Mal
        aufsteigend, beim nächsten Klick absteigend. Markierte Zeilen oder die
        gesamte sichtbare, sortierte Tabelle werden mit dem eingestellten Feld-
        und Dezimaltrennzeichen in die Zwischenablage kopiert und können direkt
        in Tabellenkalkulationen eingefügt werden.</p>
        <h2>Kurvenanalyse</h2>
        <p>Die Analyse passt ein mathematisches Modell an alle übernommenen
        manuellen und im Segmentmodus erkannten Punkte der gewählten Kurve an.
        Der Dialog startet mit der aktuell aktiven Kurve. Auto vergleicht
        geeignete Modelle anhand des AIC. Zusätzlich stehen Polynome,
        Exponential-, Potenz-, Logarithmus-, Sigmoid-, Sinus-, Gauß-, Spline-
        und weitere Spezialmodelle bereit. <b>Exponential mit Grenzwert</b>
        eignet sich für Lade-/Abklingkurven mit Plateau, <b>hyperbolische
        Sättigung</b> für nichtnegative X-Werte und Kennlinien sowie die
        <b>robuste Gerade nach Theil–Sen</b> für Daten mit einzelnen Ausreißern.
        R² beschreibt den erklärten Anteil, RMSE den mittleren Fehler und AIC
        vergleicht Modellgüte unter Berücksichtigung der Parameterzahl.</p>
        <p>Eine gute Kennzahl ersetzt nicht die Sichtprüfung: hohe Polynomgrade
        und nichtlineare Modelle können außerhalb der Messdaten schnell
        unplausibel werden.</p>
        """,
    ),
    _tab(
        "Export und Bedienung",
        """
        <h2>Export-Optionen</h2>
        <p>Unter <b>Einstellungen → Export-Optionen</b> werden Feldtrenner,
        Dezimaltrennzeichen, Kopfzeilen und Interpolation festgelegt. Für
        Zwischenwerte kann ein gleichmäßiges X-Raster gewählt werden. Die
        Berechnung erfolgt wahlweise streng linear zwischen Messpunkten oder
        über ein auswählbares Fit-Verfahren. Zusätzlich lassen sich die
        vorhandenen X-Werte aller Funktionskurven gemeinsam abgleichen; beide
        X-Quellen können gleichzeitig aktiv sein.</p>
        <p>Neue Projekte verwenden als Excel-taugliche deutsche
        Grundeinstellung <b>Dezimalkomma und Semikolon</b>. Bei Dezimalkomma
        springt ein zuvor gewählter Komma-Feldtrenner sofort auf Semikolon und
        die Komma-Auswahl bleibt gesperrt, damit keine mehrdeutige CSV-Datei
        entsteht.</p>
        <p>Optional können berechnete Fits und Residuen als zusätzliche Spalten
        ausgegeben werden. Das Wertefenster übernimmt Feldtrenner,
        Dezimalzeichen, Kopfzeile, Punktauswahl und Interpolation, schreibt aber
        keine Datei und verändert das Dokument nicht.</p>
        <p>Eine geöffnete .dig-Quelldatei wird nicht versehentlich durch einen
        CSV-Export überschrieben. Projekte mit mehreren Koordinatensystemen,
        die nicht vollständig und verlustfrei eingelesen werden konnten,
        bleiben zum Schutz der Originaldaten für das Speichern und die
        Auswertung gesperrt.</p>
        <h2>Sprache</h2>
        <p>Unter <b>Einstellungen → Sprache</b> kann die Oberfläche sofort
        zwischen Deutsch und Englisch umgeschaltet werden. Der Sprachwechsel
        verändert weder das aktuelle Dokument noch Rückgängig-Verlauf,
        berechnete Fits, Kurvenauswahl oder Bildansicht. Die Auswahl wird als
        Programmeinstellung gespeichert und beim nächsten Start automatisch
        wiederhergestellt.</p>
        <h2>Maus und Tastatur</h2>
        <ul>
        <li><b>Strg+O</b>: Bild öffnen; <b>Strg+S</b>: .dig speichern</li>
        <li><b>Strg+V</b>: Bild einfügen; <b>Strg+Z</b>: rückgängig</li>
        <li><b>Strg+Umschalt+X</b>: Bildschirm-Ausschnitt aufnehmen; unter
        Windows bei aktivierter Einstellung systemweit</li>
        <li><b>F1</b>: diese Hilfe öffnen; <b>Mausrad</b>: zoomen</li>
        <li><b>Mittlere Maustaste</b> oder Rechtsziehen im freien Bild:
        Bildausschnitt verschieben</li>
        <li><b>Doppelklick</b> auf Punkt: bearbeiten; <b>Rechtsklick</b> auf
        Punkt: Kontextmenü</li>
        </ul>
        <h2>Typische Ursachen für leere Ergebnisse</h2>
        <p>Fehlt „Transformation: OK“, sind noch nicht alle Achsenpunkte gesetzt
        oder ihre Werte sind ungeeignet. Erkennt die Automatik zu viel oder zu
        wenig, zuerst Filter-Vorschau, aktive Kurve und den angeklickten
        Linienabschnitt prüfen. Potenz- und Logarithmusmodelle benötigen
        positive X-Werte; einzelne Modelle haben weitere mathematische
        Voraussetzungen und melden diese im Analysedialog.</p>
        """,
    ),
    _tab(
        "Extrapolation",
        """
        <h2>Optionale Extrapolation</h2>
        <p>Normale Fit-Kurven werden nur im gemessenen X-Bereich gezeichnet.
        Unter <b>Analyse → Extrapolation anzeigen</b> kann eine bereits
        ermittelte Formel auf Wunsch links oder rechts darüber hinaus
        dargestellt werden. Extrapolationen erscheinen gestrichelt und bleiben
        von Fit und Messwerten getrennt.</p>
        <p>Die gewünschten X-Grenzen lassen sich festlegen, werden aber auf den
        im Bild erreichbaren Bereich begrenzt. Verlässt die Funktion den
        Bildrand oder ihren mathematischen Definitionsbereich, endet die
        Darstellung dort. Extrapolation ist eine Abschätzung, keine neue
        Messung; ihre Verlässlichkeit nimmt mit dem Abstand zu den Daten ab.</p>
        """,
    ),
    _tab(
        "Herkunft und Lizenz",
        """
        <h2>Originalprojekt und Lizenz</h2>
        <p>Diese geänderte Python-Portierung basiert auf der im Quellbestand
        enthaltenen Originalversion <b>Engauge Digitizer 13.0</b> von
        <b>Mark Mitchell</b>. Das Originalprojekt ist unter
        <a href="https://github.com/markummitchell/engauge-digitizer">
        github.com/markummitchell/engauge-digitizer</a> zu finden.</p>
        <p>Wie das Original wird diese Fassung unter der <b>GNU General Public
        License Version 2</b> oder (nach Ihrer Wahl) jeder späteren Version
        weitergeführt (<b>GPL-2.0-or-later</b>). Es besteht keinerlei
        Gewährleistung. Der vollständige Lizenztext ist unter <b>Hilfe → Lizenz
        anzeigen</b> und in der mitgelieferten Datei LICENSE verfügbar. Der
        geprüfte Windows-Build legt außerdem das korrespondierende
        Python-Quellarchiv neben die Programme; bei einer Weitergabe gehören
        Programme, Lizenz und Quellarchiv zusammen.</p>
        """,
    ),
)


_TABS_BY_LANGUAGE = {
    "de": _GERMAN_TABS,
    "en": _ENGLISH_TABS,
}


def help_tabs(language: str | None = None) -> tuple[HelpTab, ...]:
    """Returns the complete help tabs in the requested or active language."""

    requested = current_language() if language is None else language
    canonical = normalize_language_code(requested)
    if canonical is None:
        raise ValueError(f"Unsupported help language: {language!r}")
    # Ein neuer Oberflächenkatalog darf die Hilfe nicht unbenutzbar machen,
    # wenn sein vollständig übersetzter Hilfesatz noch nicht vorliegt.
    return _TABS_BY_LANGUAGE.get(canonical, _ENGLISH_TABS)


__all__ = ["HelpTab", "help_tabs"]
