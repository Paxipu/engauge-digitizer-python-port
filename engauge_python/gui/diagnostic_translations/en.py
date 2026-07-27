"""English translations for German diagnostics emitted below the GUI layer.

Every source entry is a complete message template.  The optional third tuple
item declares dynamic fields that contain another structured diagnostic:

``{"error": ("transformation", False)}``
    Translate one nested diagnostic in the declared domain. Nested
    diagnostics are required to match by default; otherwise the complete
    outer message remains unchanged.

``{"reason": ("dig_parser", True)}``
    Translate a newline-separated list while preserving its exact separators.

An optional third nested value disables the required-match behavior for
wrappers around external library errors. An optional fourth rule item assigns
constrained field patterns, for example
``{"curve_name": "python_string_repr"}``. This prevents delimiter-like text
inside a user-controlled ``repr(str)`` value from impersonating rule syntax.
"""

from __future__ import annotations


RULES = {
    "curve_analyzer": (
        (
            "x und y müssen eindimensionale Folgen sein.",
            "x and y must be one-dimensional sequences.",
        ),
        (
            "x und y müssen gleich lang sein ({x_count} != {y_count}).",
            "x and y must have the same length ({x_count} != {y_count}).",
        ),
        (
            "Mindestens 2 Punkte erforderlich, 1 gegeben.",
            "At least 2 points are required; 1 was provided.",
        ),
        (
            "Mindestens 2 Punkte erforderlich, {count} gegeben.",
            "At least 2 points are required; received {count}.",
        ),
        (
            "Fit-Daten dürfen weder NaN noch unendliche Werte enthalten.",
            "Fit data must not contain NaN or infinite values.",
        ),
        (
            "Mindestens zwei verschiedene x-Werte sind erforderlich.",
            "At least two distinct x values are required.",
        ),
        (
            "Unbekannte Strategie: {strategy}",
            "Unknown fit strategy: {strategy}",
        ),
        (
            "Polynomgrad {degree} braucht mindestens {count} Punkte.",
            "Polynomial degree {degree} requires at least {count} points.",
        ),
        (
            "Polynomgrad {degree} braucht mindestens {count} verschiedene x-Werte.",
            "Polynomial degree {degree} requires at least {count} distinct x values.",
        ),
        (
            "Die x-Werte lassen sich nicht stabil skalieren.",
            "The x values cannot be scaled reliably.",
        ),
        (
            "Polynomgrad {degree} ist fuer diese x-Werte numerisch singulaer.",
            "Polynomial degree {degree} is numerically singular for these x values.",
        ),
        (
            "Der Polynom-Fit ergab keine endlichen Werte.",
            "The polynomial fit produced no finite values.",
        ),
        (
            "Die Polynomkoeffizienten liegen ausserhalb des darstellbaren "
            "Zahlenbereichs.",
            "The polynomial coefficients are outside the representable numeric range.",
        ),
        (
            "Spline braucht mindestens {minimum} Punkte, {count} gegeben.",
            "Spline fitting requires at least {minimum} points; received {count}.",
        ),
        (
            "Spline-Fit braucht eindeutige x-Werte.",
            "Spline fitting requires unique x values.",
        ),
        (
            "Exponential-Fit braucht positive y-Werte.",
            "Exponential fitting requires positive y values.",
        ),
        (
            "Exponential-Fit mit Grenzwert braucht mindestens 3 Punkte.",
            "Exponential fitting with a limit requires at least 3 points.",
        ),
        (
            "Exponential-Fit mit Grenzwert braucht veränderliche y-Werte.",
            "Exponential fitting with a limit requires varying y values.",
        ),
        (
            "Hyperbolische Sättigung braucht mindestens 3 Punkte.",
            "Hyperbolic saturation fitting requires at least 3 points.",
        ),
        (
            "Hyperbolische Sättigung braucht nichtnegative x-Werte.",
            "Hyperbolic saturation fitting requires non-negative x values.",
        ),
        (
            "Hyperbolische Sättigung braucht mindestens einen positiven x-Wert.",
            "Hyperbolic saturation fitting requires at least one positive x value.",
        ),
        (
            "Hyperbolische Sättigung braucht veränderliche y-Werte.",
            "Hyperbolic saturation fitting requires varying y values.",
        ),
        (
            "Die hyperbolische Sättigung ergab keine gültige Sättigungskonstante.",
            "Hyperbolic saturation fitting did not produce a valid "
            "saturation constant.",
        ),
        (
            "Die hyperbolische Sättigung ist bei x = −K nicht definiert.",
            "The hyperbolic saturation function is undefined at x = −K.",
        ),
        (
            "Theil–Sen ergab keine endliche Gerade.",
            "The Theil–Sen fit did not produce a finite line.",
        ),
        (
            "Potenz-Fit braucht positive x- und y-Werte.",
            "Power-law fitting requires positive x and y values.",
        ),
        (
            "Logarithmischer Fit braucht positive x-Werte.",
            "Logarithmic fitting requires positive x values.",
        ),
        (
            "Sinus-Fit braucht mindestens 4 Punkte.",
            "Sinusoidal fitting requires at least 4 points.",
        ),
        (
            "Gauss-Fit ergab eine ungültige Standardabweichung.",
            "Gaussian fitting produced an invalid standard deviation.",
        ),
        (
            "Mess- und Fit-Werte müssen gleich lange Vektoren sein.",
            "Measured and fitted values must be vectors of the same length.",
        ),
        (
            "Die Fit-Auswertung ergab NaN oder unendliche Werte.",
            "Fit evaluation produced NaN or infinite values.",
        ),
        (
            "Für Gütemetriken ist mindestens ein Punkt erforderlich.",
            "At least one point is required to calculate quality metrics.",
        ),
        (
            "Die Parameteranzahl muss positiv sein.",
            "The number of parameters must be positive.",
        ),
        (
            "Die Residuen sind numerisch nicht endlich.",
            "The residuals are not numerically finite.",
        ),
    ),
    "curve_tracer": (
        (
            "Bild und Segmentmaske muessen dieselbe Groesse haben.",
            "The image and segment mask must have the same dimensions.",
        ),
        (
            "Der Segment-Klick muss endliche Koordinaten haben.",
            "The segment click must have finite coordinates.",
        ),
    ),
    "segment": (
        (
            "Die Segmentmaske muss zweidimensional sein.",
            "The segment mask must be two-dimensional.",
        ),
    ),
    "image_filter": (
        (
            "Das Bildarray muss mindestens drei Farbkanäle besitzen.",
            "The image array must have at least three color channels.",
        ),
        (
            "Aus einem leeren Bild kann kein Hintergrund bestimmt werden.",
            "A background cannot be determined from an empty image.",
        ),
        (
            "Filtergrenzen müssen endlich sein.",
            "Filter limits must be finite.",
        ),
        (
            "Die Gittermaske muss zweidimensional sein.",
            "The grid mask must be two-dimensional.",
        ),
    ),
    "transformation": (
        (
            "Ungültige Achsenkalibrierung: {error}",
            "Invalid axis calibration: {error}",
            {"error": ("transformation", False, False)},
        ),
        (
            "Transformation ist nicht definiert.",
            "The transformation is not defined.",
        ),
        (
            "Screen-Koordinaten müssen endlich sein.",
            "Screen coordinates must be finite.",
        ),
        (
            "Screen-zu-Graph-Transformation fehlgeschlagen: {error}",
            "Screen-to-graph transformation failed: {error}",
            {"error": ("transformation", False, False)},
        ),
        (
            "Transformation ergab keine endlichen Graph-Koordinaten.",
            "The transformation produced no finite graph coordinates.",
        ),
        (
            "Graph-Koordinaten müssen endlich sein.",
            "Graph coordinates must be finite.",
        ),
        (
            "Graph-zu-Screen-Transformation fehlgeschlagen: {error}",
            "Graph-to-screen transformation failed: {error}",
            {"error": ("transformation", False, False)},
        ),
        (
            "Transformation ergab keine endlichen Screen-Koordinaten.",
            "The transformation produced no finite screen coordinates.",
        ),
        (
            "Die beiden Achsenpunkte müssen verschieden sein.",
            "The two axis points must be distinct.",
        ),
        (
            "Nicht genug X-only/Y-only Punkte für 4-Achsen-Modus.",
            "There are not enough X-only/Y-only points for four-axis mode.",
        ),
        (
            "Achsengeraden sind parallel – keine Transformation möglich.",
            "The axis lines are parallel; no transformation is possible.",
        ),
        (
            "Log-Skalierung: {axis}-Achsenwerte müssen positiv sein.",
            "Log scaling: {axis}-axis values must be positive.",
        ),
        (
            "Log-Skalierung: X-Wert {value} ≤ 0 ist ungültig.",
            "Log scaling: X value {value} ≤ 0 is invalid.",
        ),
        (
            "Log-Skalierung: Y-Wert {value} ≤ 0 ist ungültig.",
            "Log scaling: Y value {value} ≤ 0 is invalid.",
        ),
        (
            "Der Radius-Ursprung muss bei Log-Skalierung positiv sein.",
            "The radius origin must be positive when using log scaling.",
        ),
        (
            "Lineare Koordinaten müssen endlich sein.",
            "Linear coordinates must be finite.",
        ),
    ),
    "export": (
        (
            "Export wurde verweigert, um unvollstaendige Daten zu vermeiden: {reason}",
            "Export was refused to prevent incomplete data: {reason}",
            {"reason": ("dig_parser", True, False)},
        ),
        (
            "Das Exportziel darf nicht mit der geoeffneten .dig-Datei identisch sein.",
            "The export destination must not be the open .dig file.",
        ),
        (
            "Unbekanntes Dezimaltrennzeichen.",
            "Unknown decimal separator.",
        ),
        (
            "Dezimaltrennzeichen und CSV-Feldtrenner duerfen nicht identisch "
            "sein. Bitte Semikolon als Feldtrenner waehlen.",
            "The decimal separator and CSV field delimiter must be different. "
            "Please select a semicolon as the field delimiter.",
        ),
        (
            "Unbekanntes Interpolationsverfahren.",
            "Unknown interpolation method.",
        ),
        (
            "Die Interpolationsanzahl muss mindestens 2 sein.",
            "The interpolation count must be at least 2.",
        ),
        (
            "Unbekanntes Fit-Verfahren fuer die Interpolation: {strategy}.",
            "Unknown fit method for interpolation: {strategy}.",
            {},
            {"strategy": "python_string_repr"},
        ),
        (
            "Die Fit-Auswertungsanzahl muss 0 oder mindestens 2 sein.",
            "The fit evaluation count must be 0 or at least 2.",
        ),
        (
            "Das Export-Layout muss AllPerLine oder OnePerLine sein.",
            "The export layout must be AllPerLine or OnePerLine.",
        ),
        (
            "Der Header-Stil muss None, Simple oder Gnuplot sein.",
            "The header style must be None, Simple, or Gnuplot.",
        ),
        (
            "Ein gleichmaessiges Raster auf logarithmischer x-Achse benoetigt "
            "positive x-Werte.",
            "A uniform grid on a logarithmic x-axis requires positive x values.",
        ),
        (
            "Fit-Interpolation fuer Kurve {curve_name} fehlgeschlagen: {error}",
            "Fit interpolation for curve {curve_name} failed: {error}",
            {"error": ("curve_analyzer", False, False)},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Kurve {curve_name} kann ohne definierte Transformation nicht "
            "exportiert werden.",
            "Curve {curve_name} cannot be exported without a defined transformation.",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Kurve {curve_name}, Punkt {point_identifier} konnte nicht "
            "transformiert werden: {error}",
            "Curve {curve_name}, point {point_identifier} could not be "
            "transformed: {error}",
            {"error": ("transformation", False, False)},
            {
                "curve_name": "python_string_repr",
                "point_identifier": "python_string_repr",
            },
        ),
        (
            "Exportwert ist nicht endlich",
            "The export value is not finite",
        ),
    ),
    "dig_parser": (
        (
            "Datei nicht gefunden: {path}",
            "File not found: {path}",
        ),
        (
            "Binäres Engauge-.dig-Altformat vor Version 6 wird vom Python-Port "
            "nicht unterstützt. Bitte die Datei zuerst mit Engauge Digitizer "
            "in ein aktuelles XML-.dig-Format konvertieren.",
            "The Python port does not support the legacy binary Engauge .dig "
            "format from before version 6. First convert the file to a current "
            "XML .dig format with Engauge Digitizer.",
        ),
        (
            "Binäres Engauge-.dig-Altformat vor Version 6 wird vom Python-Port "
            "nicht unterstützt.",
            "The Python port does not support the legacy binary Engauge .dig "
            "format from before version 6.",
        ),
        (
            "XML-Parse-Fehler in '{path}': {error}",
            "XML parse error in '{path}': {error}",
        ),
        (
            "XML-Parse-Fehler: {error}",
            "XML parse error: {error}",
        ),
        (
            "Speichern wurde verweigert, um Datenverlust zu vermeiden: {reason}",
            "Saving was refused to prevent data loss: {reason}",
            {"reason": ("dig_parser", True, False)},
        ),
        (
            "Der Import war nicht verlustfrei.",
            "The import was not lossless.",
        ),
        (
            "Nur die native Deklaration <!DOCTYPE engauge> wird unterstützt; "
            "externe oder fremde Dokumenttypen sind nicht zulässig.",
            "Only the native <!DOCTYPE engauge> declaration is supported; "
            "external or foreign document types are not permitted.",
        ),
        (
            "Kommentare oder Verarbeitungsanweisungen außerhalb des "
            "<Document>-Elements können nicht verlustfrei gespeichert werden.",
            "Comments or processing instructions outside the <Document> "
            "element cannot be saved losslessly.",
        ),
        (
            "Unerwartetes Wurzelelement <{actual}>; erwartet wurde <{expected}>",
            "Unexpected root element <{actual}>; expected <{expected}>.",
        ),
        (
            "<ErrorReport> enthält kein direktes <Document>-Element",
            "<ErrorReport> does not contain a direct <Document> element.",
        ),
        (
            "<ErrorReport> enthält mehrere direkte <Document>-Elemente",
            "<ErrorReport> contains multiple direct <Document> elements.",
        ),
        (
            "Dateiversion {version} ist neuer als die unterstützte Version 13; "
            "ein verlustfreier Import ist nicht garantiert.",
            "File version {version} is newer than supported version 13; a "
            "lossless import is not guaranteed.",
        ),
        (
            "Dateiversion {version} wird nicht unterstützt; erwartet wird das "
            "XML-Format der Versionen 6 bis 13.",
            "File version {version} is not supported; the expected XML format "
            "version is between 6 and 13.",
        ),
        (
            "Doppelter Kurvenname {curve_name} in der .dig-Datei",
            "Duplicate curve name {curve_name} in the .dig file.",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Ungültiger Kurvenname {curve_name}: {error}",
            "Invalid curve name {curve_name}: {error}",
            {"error": ("dig_parser", False, False)},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Kurvenname darf nicht leer sein",
            "The curve name must not be empty.",
        ),
        (
            "Reservierter Kurvenname: {curve_name}",
            "Reserved curve name: {curve_name}",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Kurvenname darf keine Steuerzeichen enthalten",
            "The curve name must not contain control characters.",
        ),
        (
            "Achsenkurve muss {expected} heißen, nicht {actual}",
            "The axis curve must be named {expected}, not {actual}.",
            {},
            {
                "expected": "python_string_repr",
                "actual": "python_string_repr",
            },
        ),
        (
            "Kurvenschlüssel {mapping_name} stimmt nicht mit Curve.name "
            "{curve_name} überein",
            "Curve key {mapping_name} does not match Curve.name {curve_name}.",
            {},
            {
                "mapping_name": "python_string_repr",
                "curve_name": "python_string_repr",
            },
        ),
        (
            "Doppelter Kurvenname: {curve_name}",
            "Duplicate curve name: {curve_name}.",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Punkt-Identifier darf nicht leer sein",
            "The point identifier must not be empty.",
        ),
        (
            "Doppelter Punkt-Identifier: {identifier}",
            "Duplicate point identifier: {identifier}.",
            {},
            {"identifier": "python_string_repr"},
        ),
        (
            "Punkt {identifier} besitzt einen widersprüchlichen Achsenstatus",
            "Point {identifier} has a conflicting axis status.",
            {},
            {"identifier": "python_string_repr"},
        ),
        (
            "Ungültige Base64-Bilddaten im <Image>-Element",
            "Invalid Base64 image data in the <Image> element.",
        ),
        (
            "Das <Image>-Element enthält keine Bilddaten",
            "The <Image> element does not contain image data.",
        ),
        (
            "PointMatch.PointSize muss zwischen 1 und 1024 liegen",
            "PointMatch.PointSize must be between 1 and 1024.",
        ),
        (
            "Farbfiltergrenzen müssen zwischen 0 und 1 liegen",
            "Color filter limits must be between 0 and 1.",
        ),
        (
            "Punkt in Kurve {curve_name} hat keine PositionScreen",
            "A point in curve {curve_name} has no PositionScreen.",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Nicht unterstützter DOCTYPE: {doctype}",
            "Unsupported DOCTYPE: {doctype}",
        ),
        (
            "XML-Deklaration wurde nicht erzeugt",
            "The XML declaration was not generated.",
        ),
        (
            "CDATA-Platzhalter ging bei XML-Ausgabe verloren",
            "A CDATA placeholder was lost while writing XML.",
        ),
        (
            "PointSize muss zwischen 1 und 1024 liegen",
            "PointSize must be between 1 and 1024.",
        ),
        (
            "Gespeichertes XML-Erweiterungselement ist ungültig",
            "The stored XML extension element is invalid.",
        ),
        (
            "Gespeichertes XML-Erweiterungselement muss genau ein Kindelement "
            "enthalten",
            "The stored XML extension element must contain exactly one child element.",
        ),
        (
            "Pflichtattribut {attribute} fehlt",
            "Required attribute {attribute} is missing.",
        ),
        (
            "Ungültige Zahl in {context}: {value}",
            "Invalid number in {context}: {value}",
        ),
        (
            "Nicht-endliche Zahl in {context}: {value}",
            "Non-finite number in {context}: {value}",
        ),
        (
            "{context} muss mindestens {minimum} sein",
            "{context} must be at least {minimum}.",
        ),
        (
            "{context} darf höchstens {maximum} sein",
            "{context} must not exceed {maximum}.",
        ),
        (
            "Ungültige Ganzzahl in {context}: {value}",
            "Invalid integer in {context}: {value}",
        ),
        (
            "Ungültiger Bool-Wert in {context}: {value}",
            "Invalid Boolean value in {context}: {value}",
        ),
        (
            "Ungültige Zahl für {context}: {value}",
            "Invalid number for {context}: {value}",
        ),
        (
            "Nicht-endliche Zahl für {context}: {value}",
            "Non-finite number for {context}: {value}",
        ),
        (
            "Ungültige Ganzzahl für {context}: {value}",
            "Invalid integer for {context}: {value}",
        ),
        (
            "{context} muss zwischen 0 und 1 liegen",
            "{context} must be between 0 and 1.",
        ),
        (
            "XML-Namensräume an bekannten Engauge-Elementen werden nicht "
            "verlustfrei unterstützt: {elements}",
            "XML namespaces on known Engauge elements are not supported "
            "losslessly: {elements}",
        ),
        (
            "Die Datei enthält {count} Koordinatensysteme; der Python-Port "
            "lädt derzeit nur das erste.",
            "The file contains {count} coordinate systems; the Python port "
            "currently loads only the first one.",
        ),
        (
            "Kein <CoordSystem>-Element gefunden; Dokumentinhalt wurde direkt "
            "aus dem Wurzelelement gelesen.",
            "No <CoordSystem> element was found; document content was read "
            "directly from the root element.",
        ),
        (
            "{count} Kurve(n) in einer unbekannten XML-Struktur wurden nicht "
            "importiert.",
            "Curves not imported from an unknown XML structure: {count}.",
        ),
        (
            "Kurve ohne CurveName wurde übersprungen.",
            "A curve without CurveName was skipped.",
        ),
        (
            "Unbekannter Achsenmodus {value}; es werden drei Achsenpunkte angenommen.",
            "Unknown axis mode {value}; three axis points will be assumed.",
        ),
        (
            "Unbekannter Koordinatentyp {value}; Cartesian.",
            "Unknown coordinate type {value}; Cartesian will be used.",
        ),
        (
            "Unbekannte Polar-Winkeleinheit {value}; Grad.",
            "Unknown polar angle unit {value}; degrees will be used.",
        ),
        (
            "Unbekannter Text für Polar-Winkeleinheit {value}; Grad.",
            "Unknown polar angle unit text {value}; degrees will be used.",
        ),
        (
            "Unbekannter Skalenwert {value}; Linear.",
            "Unknown scale value {value}; linear scaling will be used.",
        ),
        (
            "Unbekanntes PythonDecimalSeparator {value}; Dezimalpunkt wird verwendet.",
            "Unknown PythonDecimalSeparator {value}; a decimal point will be used.",
        ),
        (
            "Dezimalkomma und Komma-Feldtrenner kollidieren; der Feldtrenner "
            "wurde auf Semikolon gesetzt.",
            "The decimal comma conflicts with the comma field delimiter; the "
            "field delimiter was changed to a semicolon.",
        ),
        (
            "Unbekannte PythonInterpolationMethod {value}; lineare "
            "Interpolation wird verwendet.",
            "Unknown PythonInterpolationMethod {value}; linear interpolation "
            "will be used.",
        ),
        (
            "Unbekannter Farbfiltermodus {value}.",
            "Unknown color filter mode {value}.",
        ),
        (
            "Nicht unterstützte XML-Erweiterung in <{element}> ({details}).",
            "Unsupported XML extension in <{element}> ({details}).",
        ),
        (
            "<{element}> enthält {count} direkte <{child}>-Elemente; erwartet "
            "wird höchstens eines.",
            "<{element}> contains {count} direct <{child}> elements; at most "
            "one was expected.",
        ),
        (
            "<{element}> verweist auf Kurve {actual} statt {expected}.",
            "<{element}> refers to curve {actual} instead of {expected}.",
            {},
            {
                "actual": "python_string_repr",
                "expected": "python_string_repr",
            },
        ),
        (
            "Unbekannter Enumwert {value} in {context}; {default} wird verwendet.",
            "Unknown enum value {value} in {context}; {default} will be used.",
        ),
        (
            "Punkt-Index ist als globaler Zähler nicht in allen Punkten "
            "gleich: {indices}.",
            "The point index used as a global counter is not identical in all "
            "points: {indices}.",
        ),
        (
            "Globaler Punkt-Index {index} liegt unter dem benötigten nächsten "
            "Identifier {minimum}.",
            "Global point index {index} is below the required next identifier "
            "{minimum}.",
        ),
        (
            "Doppelter Punkt-Identifier {identifier} wurde ersetzt.",
            "Duplicate point identifier {identifier} was replaced.",
            {},
            {"identifier": "python_string_repr"},
        ),
        (
            "Achsenpunkt in {curve_name} besitzt keine PositionGraph.",
            "An axis point in {curve_name} has no PositionGraph.",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Kurvenpunkt in {curve_name} enthält eine PositionGraph, die "
            "bewusst nicht gespeichert wird.",
            "A curve point in {curve_name} contains a PositionGraph that is "
            "intentionally not saved.",
            {},
            {"curve_name": "python_string_repr"},
        ),
        (
            "Punkt {identifier} widerspricht mit IsAxisPoint={axis_value} "
            "seiner Kurve.",
            "Point {identifier} conflicts with its curve through "
            "IsAxisPoint={axis_value}.",
            {},
            {
                "identifier": "python_string_repr",
                "axis_value": "python_string_repr",
            },
        ),
        (
            "{context} darf nicht negativ sein.",
            "{context} must not be negative.",
        ),
    ),
}
