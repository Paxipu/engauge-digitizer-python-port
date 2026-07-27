"""
core/models.py  –  Engauge Digitizer Python Port
Datenmodelle: Point, Curve, CoordSystem, Document
Absicherungen der Python-Implementierung:
  - Thread-sicherer Identifier-Zähler via threading.Lock
  - Klare Trennung von Achsen- und Kurven-Punkten
  - Enum-Typen statt Magic-Strings
"""
from __future__ import annotations

import math
import threading
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Tuple


# ──────────────────────────────────────────────
# Enumerationen
# ──────────────────────────────────────────────

class CoordsType(Enum):
    CARTESIAN = "Cartesian"
    POLAR     = "Polar"


class CoordScale(Enum):
    LINEAR = "Linear"
    LOG    = "Log"


class CoordUnitsPolarTheta(Enum):
    DEGREES                    = "Degrees"
    DEGREES_MINUTES            = "DegreesMinutes"
    DEGREES_MINUTES_SECONDS    = "DegreesMinutesSeconds"
    DEGREES_MINUTES_SECONDS_NSEW = "DegreesMinutesSecondsNSEW"
    GRADIANS                   = "Gradians"
    RADIANS                    = "Radians"
    TURNS                      = "Turns"


class DocumentAxesPointsRequired(Enum):
    """Achsenmodus mit Punktanzahl und explizitem .dig-Dateiwert."""

    # Diese Werte bleiben die Punktanzahlen, damit bestehender GUI- und
    # Transformationscode kompatibel bleibt. Das Dateiformat verwendet
    # historisch dagegen 0=3, 1=4 und 2=2 Achsenpunkte.
    REQUIRED_3 = 3
    REQUIRED_4 = 4
    REQUIRED_2 = 2

    @property
    def point_count(self) -> int:
        return self.value

    @property
    def serialized_value(self) -> int:
        return {
            DocumentAxesPointsRequired.REQUIRED_3: 0,
            DocumentAxesPointsRequired.REQUIRED_4: 1,
            DocumentAxesPointsRequired.REQUIRED_2: 2,
        }[self]

    @classmethod
    def from_serialized_value(cls, value: int) -> "DocumentAxesPointsRequired":
        # 3 und 4 stammen aus älteren Dateien dieses Python-Ports.
        mapping = {
            0: cls.REQUIRED_3,
            1: cls.REQUIRED_4,
            2: cls.REQUIRED_2,
            3: cls.REQUIRED_3,
            4: cls.REQUIRED_4,
        }
        if value not in mapping:
            raise ValueError(f"Unbekannter Achsenmodus: {value}")
        return mapping[value]


class ExportDelimiter(Enum):
    COMMA     = ","
    SPACE     = " "
    TAB       = "\t"
    SEMICOLON = ";"

    @staticmethod
    def from_enum_int(n: int) -> "ExportDelimiter":
        mapping = {0: ExportDelimiter.COMMA, 1: ExportDelimiter.SPACE,
                   2: ExportDelimiter.TAB,   3: ExportDelimiter.SEMICOLON}
        return mapping.get(n, ExportDelimiter.COMMA)


class ExportDecimalSeparator(Enum):
    """Dezimalzeichen fuer exportierte Zahlenwerte."""

    POINT = "."
    COMMA = ","


class ExportInterpolationMethod(Enum):
    """Verfahren zum Berechnen fehlender y-Zwischenwerte."""

    LINEAR = "linear"
    FIT = "fit"


class ColorFilterMode(Enum):
    FOREGROUND  = "Foreground"
    HUE         = "Hue"
    INTENSITY   = "Intensity"
    SATURATION  = "Saturation"
    VALUE       = "Value"


# ──────────────────────────────────────────────
# Konstanten
# ──────────────────────────────────────────────

AXIS_CURVE_NAME          = "Axes"
DEFAULT_GRAPH_CURVE_NAME = "Curve1"
POINT_IDENTIFIER_DELIMITER = "\t"


# ──────────────────────────────────────────────
# Thread-sicherer Identifier-Zähler
# ──────────────────────────────────────────────

class _IdentifierCounter:
    """Thread-sicherer globaler Zähler für Punkt-Identifier."""
    def __init__(self) -> None:
        self._value = 0
        self._lock = threading.Lock()

    def next(self) -> int:
        with self._lock:
            val = self._value
            self._value += 1
            return val

    def reset(self, value: int = 0) -> None:
        with self._lock:
            self._value = value

    @property
    def value(self) -> int:
        with self._lock:
            return self._value


_identifier_counter = _IdentifierCounter()


def make_identifier(curve_name: str) -> str:
    """Erzeugt einen Engauge-Identifier wie ``Curve1\tpoint\t42``."""
    return (f"{curve_name}{POINT_IDENTIFIER_DELIMITER}point"
            f"{POINT_IDENTIFIER_DELIMITER}{_identifier_counter.next()}")


def reset_identifier_counter(value: int = 0) -> None:
    """Setzt den Zähler zurück (für Undo/Redo oder Tests)."""
    _identifier_counter.reset(value)


# ──────────────────────────────────────────────
# Koordinaten-Modell
# ──────────────────────────────────────────────

@dataclass
class ModelCoords:
    coords_type:       CoordsType           = CoordsType.CARTESIAN
    scale_x_theta:     CoordScale           = CoordScale.LINEAR
    scale_y_radius:    CoordScale           = CoordScale.LINEAR
    origin_radius:     float                = 0.0
    units_theta:       CoordUnitsPolarTheta = CoordUnitsPolarTheta.DEGREES
    # Originaler Anzeigetext aus UnitsThetaString. Der Parser bewahrt damit
    # auch ältere Engauge-Schreibweisen (beispielsweise mit Gradzeichen) auf;
    # bei einer geänderten Einheit erzeugt der Writer wieder den kanonischen
    # C++-Text.
    units_theta_string: str                 = "Degrees (DDD.DDDDD)"
    # Native Engauge-Enumwerte plus Anzeigetext. Unbekannte künftige Werte
    # können damit ohne Bedeutungsverlust wieder geschrieben werden.
    units_x:           int = 0
    units_x_string:    str = "Number"
    units_y:           int = 0
    units_y_string:    str = "Number"
    units_radius:      int = 0
    units_radius_string: str = "Number"
    units_date:        int = 3
    units_date_string: str = "YYYY/MM/DD"
    units_time:        int = 2
    units_time_string: str = "HH:MM:SS"
    raw_attributes: dict[str, str] = field(default_factory=dict)

    def is_log_x(self) -> bool:
        return self.scale_x_theta == CoordScale.LOG

    def is_log_y(self) -> bool:
        return self.scale_y_radius == CoordScale.LOG

    def is_polar(self) -> bool:
        return self.coords_type == CoordsType.POLAR


@dataclass
class ModelGeneral:
    """Allgemeine Anzeige- und Ausgabepräzision."""
    cursor_size: int = 3
    extra_precision: int = 1
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelSegments:
    """Parameter für die Segment-Erkennung."""
    min_length:       float = 2.0    # Minimum Segment-Länge in Pixeln
    point_separation: float = 25.0   # Abstand zwischen automatisch erzeugten Punkten
    fill_corners:     bool  = False
    line_width_active: float = 6.0
    line_width_inactive: float = 4.0
    line_color:       int   = 4      # Engauge ColorPalette: Grün
    inactive_opacity: int   = 4      # Engauge InactiveOpacity: 128
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelPointMatch:
    """Parameter fuer den FFT-basierten Punktabgleich."""
    max_point_size: float = 48.0
    color_accepted: int = 4       # Green
    color_candidate: int = 7      # Yellow
    color_rejected: int = 6       # Red
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelColorFilter:
    mode:         ColorFilterMode = ColorFilterMode.INTENSITY
    low:          float           = 0.0
    high:         float           = 0.5
    # Für Foreground-Modus
    foreground_r: int = 0
    foreground_g: int = 0
    foreground_b: int = 0
    # Overlay für inaktive Grenzwerte und unbekannte native Attribute.
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelGridRemoval:
    """Parameter für die Gitternetz-Entfernung."""
    remove_grid:  bool  = False
    start_x:      float = 0.0
    start_y:      float = 0.0
    step_x:       float = 10.0
    step_y:       float = 10.0
    count_x:      int   = 0
    count_y:      int   = 0
    stable:       bool  = False
    close_distance: float = 10.0
    coord_disable_x: int = 0
    coord_disable_y: int = 0
    stop_x:       Optional[float] = None
    stop_y:       Optional[float] = None
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelExport:
    # Neue Projekte starten mit dem fuer deutschsprachiges Excel sicheren
    # Format. Beim Laden alter .dig-Dateien setzt der Parser aus
    # Rueckwaertskompatibilitaet explizit wieder den historischen Punkt.
    delimiter:          ExportDelimiter = ExportDelimiter.SEMICOLON
    decimal_separator:  ExportDecimalSeparator = ExportDecimalSeparator.COMMA
    header:             bool            = True
    # Zusätzliche Python-Interpolation. Die native Engauge-Auswahl wird
    # unabhängig davon in ``points_selection_functions`` aufbewahrt.
    interpolate_on:     bool            = False
    interpolate_count:  int             = 100
    interpolation_method: ExportInterpolationMethod = (
        ExportInterpolationMethod.LINEAR
    )
    # Ergaenzt die Ziel-x-Werte um alle gemessenen x-Werte der gemeinsam
    # exportierten Funktionskurven. Fehlende y-Werte werden nur innerhalb des
    # jeweiligen Kurvenbereichs mit ``interpolation_method`` berechnet.
    interpolate_across_curves: bool     = False
    # Kurvenanalyse / Fit-Export
    fit_on:             bool            = False
    fit_strategy_value: str             = "auto"   # FitStrategy.value – Late-Import vermeidet Zirkelbezug
    fit_include_residuals: bool         = True
    fit_eval_count:     int             = 0        # 0 = nur gemessene x-Werte; >0 = N gleichmäßige x-Werte
    # Original-Engauge-Optionen für einen möglichst verlustarmen Roundtrip.
    points_selection_functions: int     = 3        # Raw
    points_interval_functions: float    = 10.0
    points_interval_units_functions: int = 1       # Screen
    points_selection_relations: int     = 0        # Interpolate
    points_interval_relations: float    = 10.0
    points_interval_units_relations: int = 1       # Screen
    layout_functions: int               = 0        # AllPerLine
    override_csv_tsv: bool              = False
    extrapolate_outside_endpoints: bool = True
    header_style: int                   = 1        # Simple
    x_label: str                        = "x"
    curve_names_not_exported: List[str] = field(default_factory=list)
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class RawXmlChild:
    """Direktes XML-Kindelement samt ursprünglicher Einfügeposition."""

    index: int
    xml: str


@dataclass
class ModelCurveStyle:
    """Native CurveStyle-Daten, einschließlich ConnectAs-Erweiterungen."""

    attributes: dict[str, str] = field(default_factory=dict)
    line_style_attributes: Optional[dict[str, str]] = None
    point_style_attributes: Optional[dict[str, str]] = None
    extra_children: List[RawXmlChild] = field(default_factory=list)


# ──────────────────────────────────────────────
# Punkte
# ──────────────────────────────────────────────

@dataclass
class Point:
    """Repräsentiert einen digitalisierten Punkt (Achse oder Kurve)."""
    curve_name:   str
    pos_screen:   Tuple[float, float]
    identifier:   str = field(default="", init=True)
    pos_graph:    Optional[Tuple[float, float]] = None  # Graph-Koordinaten (Achsen: manuell, Kurven: berechnet)
    ordinal:      Optional[float] = None
    # Version-6-Dateien dürfen Ordinal auslassen. Der intern ergänzte Wert
    # dient dann nur der stabilen Reihenfolge und wird nicht ungefragt
    # persistent gemacht.
    ordinal_explicit: bool = True
    is_axis:      bool = False
    is_x_only:    bool = False   # Für 4-Achsen-Modus: nur X-Koordinate definiert

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = make_identifier(self.curve_name)

    @staticmethod
    def make_axis_point(curve_name: str,
                        pos_screen: Tuple[float, float],
                        pos_graph: Tuple[float, float],
                        ordinal: float,
                        is_x_only: bool = False) -> "Point":
        p = Point(curve_name=curve_name,
                  pos_screen=pos_screen,
                  pos_graph=pos_graph,
                  ordinal=ordinal,
                  is_axis=True,
                  is_x_only=is_x_only)
        return p

    @staticmethod
    def make_graph_point(curve_name: str,
                         pos_screen: Tuple[float, float],
                         ordinal: float) -> "Point":
        p = Point(curve_name=curve_name,
                  pos_screen=pos_screen,
                  ordinal=ordinal,
                  is_axis=False)
        return p

    def has_pos_graph(self) -> bool:
        return self.pos_graph is not None

    def __repr__(self) -> str:
        return (f"Point(id={self.identifier!r}, screen={self.pos_screen}, "
                f"graph={self.pos_graph}, axis={self.is_axis})")


# ──────────────────────────────────────────────
# Kurven
# ──────────────────────────────────────────────

class Curve:
    """Enthält geordnete Liste von Punkten einer Kurve."""

    def __init__(self, name: str) -> None:
        self.name: str = name
        self._points: List[Point] = []
        self.color_filter: ModelColorFilter = ModelColorFilter()
        self.curve_style: Optional[ModelCurveStyle] = None
        self.extra_attributes: dict[str, str] = {}
        self.extra_xml_children: List[RawXmlChild] = []

    def add_point(self, p: Point) -> None:
        if not p.identifier:
            raise ValueError("Ein Punkt benötigt einen Identifier")
        if any(existing.identifier == p.identifier for existing in self._points):
            raise ValueError(f"Doppelter Punkt-Identifier: {p.identifier!r}")
        self._points.append(p)

    def remove_point(self, identifier: str) -> bool:
        for i, p in enumerate(self._points):
            if p.identifier == identifier:
                del self._points[i]
                return True
        return False

    def points(self) -> List[Point]:
        return list(self._points)

    def points_sorted_by_ordinal(self) -> List[Point]:
        return sorted(self._points, key=lambda p: p.ordinal or 0.0)

    def point_count(self) -> int:
        return len(self._points)

    def next_ordinal(self) -> float:
        """Liefert eine freie Ordinalzahl, auch nach Löschungen in der Mitte."""
        ordinals = [float(p.ordinal) for p in self._points
                    if p.ordinal is not None and math.isfinite(float(p.ordinal))]
        return max(ordinals, default=-1.0) + 1.0

    def clear(self) -> None:
        self._points.clear()

    def __repr__(self) -> str:
        return f"Curve(name={self.name!r}, points={len(self._points)})"


# ──────────────────────────────────────────────
# Koordinaten-System
# ──────────────────────────────────────────────

class CoordSystem:
    """
    Ein Koordinatensystem mit Achsen-Kurve, Graph-Kurven und allen Modell-Einstellungen.
    Entspricht dem C++ CoordSystem.
    """

    def __init__(self) -> None:
        self.axes_curve:  Curve             = Curve(AXIS_CURVE_NAME)
        self.graph_curves: OrderedDict      = OrderedDict()  # name → Curve
        self.model_general: ModelGeneral    = ModelGeneral()
        self.model_coords: ModelCoords      = ModelCoords()
        self.model_segments: ModelSegments  = ModelSegments()
        self.model_point_match: ModelPointMatch = ModelPointMatch()
        self._legacy_model_color_filter: ModelColorFilter = ModelColorFilter()
        self.model_grid_removal: ModelGridRemoval = ModelGridRemoval()
        self.model_export: ModelExport      = ModelExport()
        self.selected_curve_name: str       = DEFAULT_GRAPH_CURVE_NAME
        self.axes_points_required: DocumentAxesPointsRequired = DocumentAxesPointsRequired.REQUIRED_3
        self.extra_attributes: dict[str, str] = {}
        self.extra_xml_children: List[RawXmlChild] = []
        self.curves_graphs_attributes: dict[str, str] = {}
        self.curves_graphs_extra_children: List[RawXmlChild] = []

        # Erste Standard-Kurve anlegen
        self.add_graph_curve(DEFAULT_GRAPH_CURVE_NAME)

    def add_graph_curve(self, name: str) -> Curve:
        self.validate_graph_curve_name(name)
        if name not in self.graph_curves:
            curve = Curve(name)
            if not self.graph_curves:
                curve.color_filter = deepcopy(self._legacy_model_color_filter)
            self.graph_curves[name] = curve
        return self.graph_curves[name]

    @staticmethod
    def validate_graph_curve_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Kurvenname darf nicht leer sein")
        if name.casefold() == AXIS_CURVE_NAME.casefold():
            raise ValueError(f"Reservierter Kurvenname: {name!r}")
        if any(ord(character) < 32 for character in name):
            raise ValueError("Kurvenname darf keine Steuerzeichen enthalten")

    def validate_serializable(self) -> None:
        """Prüft Invarianten, deren Verletzung kein stabiler Roundtrip wäre."""
        if self.axes_curve.name != AXIS_CURVE_NAME:
            raise ValueError(
                f"Achsenkurve muss {AXIS_CURVE_NAME!r} heißen, nicht "
                f"{self.axes_curve.name!r}"
            )

        curve_names: set[str] = set()
        seen_identifiers: set[str] = set()
        for mapping_name, curve in self.graph_curves.items():
            self.validate_graph_curve_name(curve.name)
            if mapping_name != curve.name:
                raise ValueError(
                    f"Kurvenschlüssel {mapping_name!r} stimmt nicht mit "
                    f"Curve.name {curve.name!r} überein"
                )
            if curve.name in curve_names:
                raise ValueError(f"Doppelter Kurvenname: {curve.name!r}")
            curve_names.add(curve.name)

        curves_and_axis_flags = [
            (self.axes_curve, True),
            *((curve, False) for curve in self.graph_curves.values()),
        ]
        for curve, expected_axis in curves_and_axis_flags:
            for point in curve.points():
                if not point.identifier:
                    raise ValueError("Punkt-Identifier darf nicht leer sein")
                if point.identifier in seen_identifiers:
                    raise ValueError(
                        f"Doppelter Punkt-Identifier: {point.identifier!r}"
                    )
                seen_identifiers.add(point.identifier)
                if point.is_axis != expected_axis:
                    raise ValueError(
                        f"Punkt {point.identifier!r} besitzt einen "
                        "widersprüchlichen Achsenstatus"
                    )

    @property
    def model_color_filter(self) -> ModelColorFilter:
        """Legacy-API: Filter der aktuell ausgewählten Graphkurve."""
        curve = self.selected_curve()
        if curve is not None:
            self._legacy_model_color_filter = curve.color_filter
            return curve.color_filter
        return self._legacy_model_color_filter

    @model_color_filter.setter
    def model_color_filter(self, model: ModelColorFilter) -> None:
        self._legacy_model_color_filter = model
        curve = self.selected_curve()
        if curve is not None:
            curve.color_filter = model

    def remove_graph_curve(self, name: str) -> bool:
        if name in self.graph_curves and name != DEFAULT_GRAPH_CURVE_NAME:
            del self.graph_curves[name]
            if self.selected_curve_name == name:
                self.selected_curve_name = DEFAULT_GRAPH_CURVE_NAME
            return True
        return False

    def curve_names(self) -> List[str]:
        return list(self.graph_curves.keys())

    def selected_curve(self) -> Optional[Curve]:
        return self.graph_curves.get(self.selected_curve_name)

    def all_axis_points(self) -> List[Point]:
        return self.axes_curve.points()

    def all_graph_points(self, curve_name: Optional[str] = None) -> List[Point]:
        if curve_name:
            c = self.graph_curves.get(curve_name)
            return c.points() if c else []
        result = []
        for c in self.graph_curves.values():
            result.extend(c.points())
        return result

    def axis_point_count(self) -> int:
        return self.axes_curve.point_count()

    def __repr__(self) -> str:
        return (f"CoordSystem(axes={self.axis_point_count()} pts, "
                f"curves={list(self.graph_curves.keys())})")


# ──────────────────────────────────────────────
# Dokument
# ──────────────────────────────────────────────

class Document:
    """
    Hauptdokument, entspricht dem C++ Document.
    Hält das Bild, ein oder mehrere Koordinatensysteme und Metadaten.
    """

    def __init__(self) -> None:
        self.name:         str               = ""
        # Nur Laufzeit-Metadatum, nicht Teil des XML. Es verhindert, dass ein
        # CSV-Export versehentlich die geoeffnete .dig-Quelle ueberschreibt.
        self.source_path:  Optional[str]     = None
        # Native XML-Dateien verwenden üblicherweise <!DOCTYPE engauge>.
        self.xml_doctype:  Optional[str]     = None
        self.image_data:   Optional[bytes]   = None   # JPEG/PNG als Bytes (Base64 decoded)
        self.image_width:  int               = 0
        self.image_height: int               = 0
        self.coord_system: CoordSystem       = CoordSystem()
        self.successful_read: bool           = True
        self.read_error:   str               = ""
        self.read_warnings: List[str]        = []
        # Globaler Engauge-Identifier-Floor kann größer als alle aktuell
        # sichtbaren Suffixe sein (z. B. nach zuvor gelöschten Punkten).
        self.identifier_index_floor: int     = 0
        self.extra_root_attributes: dict[str, str] = {}
        self.extra_root_children: List[RawXmlChild] = []

    @property
    def model_coords(self) -> ModelCoords:
        return self.coord_system.model_coords

    @property
    def model_general(self) -> ModelGeneral:
        return self.coord_system.model_general

    @property
    def model_segments(self) -> ModelSegments:
        return self.coord_system.model_segments

    @property
    def model_point_match(self) -> ModelPointMatch:
        return self.coord_system.model_point_match

    @property
    def model_color_filter(self) -> ModelColorFilter:
        return self.coord_system.model_color_filter

    @property
    def model_grid_removal(self) -> ModelGridRemoval:
        return self.coord_system.model_grid_removal

    @property
    def model_export(self) -> ModelExport:
        return self.coord_system.model_export

    def curve_names(self) -> List[str]:
        return self.coord_system.curve_names()

    def __repr__(self) -> str:
        return f"Document(name={self.name!r}, {self.coord_system})"
