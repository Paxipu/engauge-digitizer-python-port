"""Deutsche Übersetzungen für Dialoge und Tabellen."""

CATALOG: dict[str, str] = {
    # Standard-Schaltflächen
    "OK": "OK",
    "Cancel": "Abbrechen",
    "Close": "Schließen",
    # Gemeinsame Auswahlwerte
    "Foreground color": "Vordergrundfarbe",
    "Hue": "Farbton",
    "Intensity": "Intensität",
    "Saturation": "Sättigung",
    "Brightness (value)": "Helligkeit",
    "Automatic (AIC-optimal)": "Auto (AIC-optimal)",
    "Polynomial degree 1 (linear)": "Polynom Grad 1 (linear)",
    "Polynomial degree 2 (quadratic)": "Polynom Grad 2 (quadratisch)",
    "Polynomial degree 3 (cubic)": "Polynom Grad 3 (kubisch)",
    "Polynomial degree 4": "Polynom Grad 4",
    "Polynomial degree 5": "Polynom Grad 5",
    "Polynomial degree 6": "Polynom Grad 6",
    "Polynomial degree 7": "Polynom Grad 7",
    "Exponential (a*e^(bx))": "Exponential (a*e^(bx))",
    "Exponential with asymptote": "Exponential mit Grenzwert",
    "Hyperbolic saturation": "Hyperbolische Sättigung",
    "Robust line (Theil–Sen)": "Robuste Gerade (Theil–Sen)",
    "Power law (a*x^b)": "Potenz (a*x^b)",
    "Logarithmic (a*ln(x)+b)": "Logarithmisch (a*ln(x)+b)",
    "Sigmoid / logistic": "Sigmoid / Logistisch",
    "Sine (a*sin(bx+c)+d)": "Sinus (a*sin(bx+c)+d)",
    "Gaussian bell curve": "Gauß-Glocke",
    "Spline (non-parametric)": "Spline (nicht parametrisch)",
    # Zahlen- und Punktdialoge
    "Scientific notation is supported, for example 1e-12 or -2.5e3.": (
        "Wissenschaftliche Schreibweise ist erlaubt, zum Beispiel 1e-12 oder -2,5e3."
    ),
    "Axis point coordinates": "Achsenpunkt-Koordinaten",
    "Screen: ({screen_x:.1f}, {screen_y:.1f})": (
        "Bildschirm: ({screen_x:.1f}, {screen_y:.1f})"
    ),
    "Position:": "Position:",
    "Graph X:": "Graph X:",
    "Graph Y:": "Graph Y:",
    "Only the X coordinate is defined (four-axis-point mode)": (
        "Nur die X-Koordinate ist definiert (Kalibrierung mit vier Achsenpunkten)"
    ),
    "Edit point": "Punkt bearbeiten",
    "Identifier:": "Kennung:",
    "Screen X:": "Bildschirm X:",
    "Screen Y:": "Bildschirm Y:",
    "Delete point": "Punkt löschen",
    # Koordinatensystem
    "Coordinate system": "Koordinatensystem",
    "2 points (angle-preserving, one scale)": ("2 Punkte (winkeltreu, ein Maßstab)"),
    "3 points (affine)": "3 Punkte (affin)",
    "4 points (separate X and Y axes)": ("4 Punkte (getrennte X-/Y-Achsen)"),
    "Axis calibration:": "Achsen-Kalibrierung:",
    "Cartesian": "Kartesisch",
    "Polar": "Polar",
    "Type:": "Typ:",
    "Linear": "Linear",
    "Logarithmic": "Logarithmisch",
    "X / theta scale:": "X-/Theta-Skala:",
    "Y / radius scale:": "Y-/Radius-Skala:",
    "Polar origin radius:": "Radius des Polar-Ursprungs:",
    "Degrees (decimal)": "Grad (dezimal)",
    "Degrees / minutes": "Grad / Minuten",
    "Degrees / minutes / seconds": "Grad / Minuten / Sekunden",
    "Degrees / minutes / seconds (NSEW)": ("Grad / Minuten / Sekunden (NSEW)"),
    "Gradians": "Gon",
    "Radians": "Radiant",
    "Turns": "Umdrehungen",
    "Theta unit:": "Theta-Einheit:",
    # Bildfilter
    "Image filter": "Bildfilter",
    "Filter mode": "Filtermodus",
    "Mode:": "Modus:",
    "Range": "Bereich",
    "Lower limit:": "Untere Grenze:",
    "Upper limit:": "Obere Grenze:",
    # Export
    "Export settings": "Export-Optionen",
    "Comma (,) — German number format": ("Komma (,) – deutsches Zahlenformat"),
    "Point (.) — international number format": (
        "Punkt (.) – internationales Zahlenformat"
    ),
    (
        "When the decimal separator is a comma, the comma field delimiter "
        "is disabled automatically so Excel can identify the columns "
        "unambiguously."
    ): (
        "Mit Dezimalkomma wird der Komma-Feldtrenner automatisch gesperrt, "
        "damit Excel die Spalten eindeutig erkennt."
    ),
    "Decimal separator:": "Dezimaltrennzeichen:",
    "Comma  (,)": "Komma  (,)",
    "Semicolon (;)": "Semikolon (;)",
    "Tab  (\\t)": "Tab  (\\t)",
    "Space": "Leerzeichen",
    "Field delimiter:": "Feldtrenner:",
    "Write header row": "Kopfzeile schreiben",
    "Generate an evenly spaced X grid with intermediate values": (
        "Gleichmäßiges X-Raster mit Zwischenwerten erzeugen"
    ),
    "Points in X grid:": "Punkte im X-Raster:",
    "Align the existing X values of all curves": (
        "Vorhandene X-Werte aller Kurven gemeinsam abgleichen"
    ),
    (
        "Fills in the other curves' Y values for every measured X value "
        "when X lies within each curve's measured range."
    ): (
        "Ergänzt für jeden gemessenen X-Wert die Y-Werte der anderen Kurven, "
        "soweit X innerhalb ihres eigenen Messbereichs liegt."
    ),
    "Linear between adjacent measured points": (
        "Linear zwischen benachbarten Messpunkten"
    ),
    "Using a fitted curve": "Anhand einer Fit-Kurve",
    "Missing Y values:": "Fehlende Y-Werte:",
    "The fit is calculated separately from each curve's data points.": (
        "Der Fit wird für jede Kurve aus ihren Messpunkten berechnet."
    ),
    "Fit method:": "Fit-Verfahren:",
    (
        "At existing X values, the measured Y value is preserved. "
        "Intermediate values are calculated only within each curve's range; "
        "fields outside that range remain empty."
    ): (
        "An vorhandenen X-Werten bleibt das gemessene Y erhalten. "
        "Zwischenwerte werden nur innerhalb des jeweiligen Kurvenbereichs "
        "berechnet; außerhalb bleiben die Felder leer."
    ),
    "Unavailable when the decimal separator is a comma.": (
        "Bei Dezimalkomma nicht verfügbar."
    ),
    # Segmenterkennung
    "Segment detection": "Segment-Erkennung",
    "Minimum number of points:": "Mindestanzahl an Punkten:",
    "Distance between generated support points along the traced curve.": (
        "Abstand der erzeugten Stützpunkte entlang der verfolgten Kurve."
    ),
    "Point spacing:": "Punktabstand:",
    "detected automatically from the clicked line": (
        "automatisch aus der angeklickten Linie"
    ),
    ("Color and thickness are determined locally from the image for every click."): (
        "Farbe und Dicke werden bei jedem Klick lokal aus dem Bild bestimmt."
    ),
    "Curve thickness:": "Kurvendicke:",
    # Wertetabelle
    "Digitized values": "Digitalisierte Werte",
    "Show:": "Anzeigen:",
    "All curves": "Alle Kurven",
    "Copy selected rows": "Markierte Zeilen kopieren",
    "Copy all displayed values": "Alle angezeigten Werte kopieren",
    "The values could not be generated: {error}": (
        "Die Werte konnten nicht erzeugt werden: {error}"
    ),
    "{count} row": "{count} Zeile",
    "{count} rows": "{count} Zeilen",
    "{count} column": "{count} Spalte",
    "{count} columns": "{count} Spalten",
    "{rows}, {columns} displayed": "{rows}, {columns} angezeigt",
    "comma": "Komma",
    "point": "Punkt",
    "semicolon": "Semikolon",
    "tab": "Tabulator",
    "space": "Leerzeichen",
    "evenly spaced X grid with {count} points": (
        "gleichmäßiges X-Raster mit {count} Punkten"
    ),
    "alignment of all measured curve X values": (
        "Abgleich aller gemessenen Kurven-x-Werte"
    ),
    "linear": "linear",
    "using fit ({strategy})": "per Fit ({strategy})",
    "{first} plus {second}": "{first} plus {second}",
    "{method}: {targets}; no extrapolation": (
        "{method}: {targets}; keine Extrapolation"
    ),
    "Point selection as in CSV export": "Punktauswahl wie im CSV-Export",
    (
        "Applied export settings: decimal {decimal}, field delimiter "
        "{delimiter}, {interpolation}. Click a column header to sort "
        "ascending or descending."
    ): (
        "Übernommene Exportoptionen: Dezimal-{decimal}, Feldtrenner "
        "{delimiter}, {interpolation}. Spaltenkopf anklicken: auf- oder "
        "absteigend."
    ),
    "{count} selected row copied to the clipboard": (
        "{count} markierte Zeile in die Zwischenablage kopiert"
    ),
    "{count} selected rows copied to the clipboard": (
        "{count} markierte Zeilen in die Zwischenablage kopiert"
    ),
    "{count} row copied to the clipboard": (
        "{count} Zeile in die Zwischenablage kopiert"
    ),
    "{count} rows copied to the clipboard": (
        "{count} Zeilen in die Zwischenablage kopiert"
    ),
    # Extrapolation
    "Display extrapolation": "Extrapolation anzeigen",
    (
        "Extrapolation only extends the formula that has already been "
        "determined. It creates no measured points, changes neither the fit "
        "nor the export, and is drawn as a dashed line only within the image."
    ): (
        "Die Extrapolation setzt nur die bereits ermittelte Formel fort. Sie "
        "erzeugt keine Messpunkte, ändert weder Fit noch Export und wird "
        "gestrichelt nur innerhalb des Bildes dargestellt."
    ),
    "Fit curve:": "Fit-Kurve:",
    "Determined formula:": "Ermittelte Formel:",
    "Available range:": "Verfügbarer Bereich:",
    "to the left up to X =": "nach links bis X =",
    "Left side:": "Linke Seite:",
    "to the right up to X =": "nach rechts bis X =",
    "Right side:": "Rechte Seite:",
    "Apply to this fit": "Für diesen Fit übernehmen",
    "Remove from this fit": "Extrapolation für diesen Fit entfernen",
    "Fit curve": "Fit-Kurve",
    "Left extrapolation up to": "Extrapolation links bis",
    "Right extrapolation up to": "Extrapolation rechts bis",
    "The fit curve has no valid measured values.": (
        "Die Fit-Kurve besitzt keine gültigen Messwerte."
    ),
    "The image's X range could not be determined.": (
        "Der X-Bereich des Bildes konnte nicht bestimmt werden."
    ),
    (
        "Measured values: {measured_min} to {measured_max}; "
        "image: {visible_min} to {visible_max}"
    ): (
        "Messwerte: {measured_min} bis {measured_max}; "
        "Bild: {visible_min} bis {visible_max}"
    ),
    "The left limit must lie to the left of the smallest measured value.": (
        "Die linke Grenze muss links vom kleinsten Messwert liegen."
    ),
    "The right limit must lie to the right of the largest measured value.": (
        "Die rechte Grenze muss rechts vom größten Messwert liegen."
    ),
    # Hilfe, Lizenz und Analyse
    "GNU General Public License": "GNU General Public License",
    "Help for program features": "Hilfe zu den Programmfunktionen",
    "Curve analysis / curve fitting": "Kurvenanalyse / Funktions-Fit",
    "Calculate a new fit": "Neuen Fit berechnen",
    "Curve:": "Kurve:",
    "Strategy:": "Strategie:",
    "Calculate and add": "Berechnen und hinzufügen",
    "Latest result": "Letztes Ergebnis",
    "Copy formula": "Formel kopieren",
    "R²:": "R²:",
    "Metric": "Metrik",
    "Value": "Wert",
    "RMSE": "RMSE",
    "AIC": "AIC",
    "Points": "Punkte",
    "Parameters": "Parameter",
    "All calculated fit curves": "Alle berechneten Fit-Kurven",
    "Curve": "Kurve",
    "Strategy": "Strategie",
    "R²": "R²",
    "Formula": "Formel",
    "Remove selected fit": "Markierten Fit entfernen",
    "Remove all": "Alle entfernen",
    "Export options": "Export-Optionen",
    "Export fit values as columns": "Fit-Werte als Spalten exportieren",
    "Export residuals": "Residuen exportieren",
    "N evenly spaced X values for the fit:": ("N gleichmäßige X-Werte für den Fit:"),
    "Too few points: {count} (at least 2 required)": (
        "Zu wenige Punkte: {count} (mindestens 2 erforderlich)"
    ),
    "Error: {error}": "Fehler: {error}",
    "automatic: {strategy}": "automatisch: {strategy}",
}
