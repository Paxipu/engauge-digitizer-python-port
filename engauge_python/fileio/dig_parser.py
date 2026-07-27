"""
Lesen und Schreiben des Engauge-.dig-XML-Formats (Versionen 6 bis 13).

Die Binärdaten des Bildes werden von Engauge als QDataStream-serialisiertes
QImage in einem CDATA-Block gespeichert. Das Python-Modell hält dagegen nur
die eigentlichen PNG/JPEG-Bytes; der Stream-Präfix wird an der Dateigrenze
entfernt beziehungsweise ergänzt.
"""
from __future__ import annotations

import base64
import binascii
import math
import os
import re
import tempfile
import uuid
from copy import deepcopy
from typing import Iterable, Optional
from xml.etree import ElementTree as ET

from core.models import (
    AXIS_CURVE_NAME,
    DEFAULT_GRAPH_CURVE_NAME,
    ColorFilterMode,
    CoordScale,
    CoordsType,
    CoordUnitsPolarTheta,
    Curve,
    Document,
    DocumentAxesPointsRequired,
    ExportDecimalSeparator,
    ExportDelimiter,
    ExportInterpolationMethod,
    ModelColorFilter,
    ModelCoords,
    ModelCurveStyle,
    ModelExport,
    ModelGeneral,
    ModelGridRemoval,
    ModelPointMatch,
    ModelSegments,
    Point,
    RawXmlChild,
    make_identifier,
    reset_identifier_counter,
)


# XML-Tags und Attribute aus DocumentSerialize.cpp
TAG_DOCUMENT = "Document"
TAG_ERROR_REPORT = "ErrorReport"
TAG_IMAGE = "Image"
TAG_COORD_SYSTEM = "CoordSystem"
TAG_CURVE = "Curve"
TAG_CURVE_NAME = "CurveName"
TAG_CURVE_POINTS = "CurvePoints"
TAG_CURVES_GRAPHS = "CurvesGraphs"
TAG_POINT = "Point"
TAG_POS_SCREEN = "PositionScreen"
TAG_POS_GRAPH = "PositionGraph"
TAG_ORDINAL = "Ordinal"
TAG_IDENTIFIER = "Identifier"
TAG_IDENTIFIER_INDEX = "Index"
TAG_IS_AXIS_POINT = "IsAxisPoint"
TAG_IS_X_ONLY = "IsXOnly"
TAG_COORDS = "Coords"
TAG_GENERAL = "General"
TAG_EXPORT = "Export"
TAG_CURVE_NAMES_NOT_EXPORTED = "CurveNamesNotExported"
TAG_CURVE_NAME_NOT_EXPORTED = "CurveNameNotExported"
TAG_SEGMENTS = "Segments"
TAG_POINT_MATCH = "PointMatch"
TAG_COLOR_FILTER = "ColorFilter"
TAG_GRID_REMOVAL = "GridRemoval"
TAG_CURVE_STYLE = "CurveStyle"
TAG_LINE_STYLE = "LineStyle"
TAG_POINT_STYLE = "PointStyle"

# Falsche Attributnamen, die frühere Versionen dieses Python-Ports schrieben.
LEGACY_ORDINAL = "PointOrdinal"
LEGACY_IDENTIFIER = "PointIdentifier"
LEGACY_IS_AXIS_POINT = "PointIsAxisPoint"
LEGACY_IS_X_ONLY = "PointIsXOnly"

ATTR_VERSION = "VersionNumber"
ATTR_AXES_REQUIRED = "AxesPointsRequired"
ATTR_X = "X"
ATTR_Y = "Y"
ATTR_DELIMITER = "Delimiter"
ATTR_WIDTH = "Width"
ATTR_HEIGHT = "Height"

QIMAGE_STREAM_PREFIX = b"\x00\x00\x00\x01"
PRE_VERSION_6_MAGIC = b"\x00\x00\xca\xfe"
_CDATA_SENTINEL = "__ENGAUGE_PYTHON_IMAGE_CDATA__"
_IDENTIFIER_SUFFIX = re.compile(r"(?:\tpoint\t|\t|_point_)(\d+)$")
_XML_FLOAT = re.compile(
    r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$"
)
_XML_INTEGER = re.compile(r"^[+-]?[0-9]+$")

_THETA_BY_NUMBER = {
    0: CoordUnitsPolarTheta.DEGREES,
    1: CoordUnitsPolarTheta.DEGREES_MINUTES,
    2: CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS,
    3: CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS_NSEW,
    4: CoordUnitsPolarTheta.GRADIANS,
    5: CoordUnitsPolarTheta.RADIANS,
    6: CoordUnitsPolarTheta.TURNS,
}
_THETA_VALUES = {unit: number for number, unit in _THETA_BY_NUMBER.items()}
_THETA_CANONICAL_STRINGS = {
    CoordUnitsPolarTheta.DEGREES: "Degrees (DDD.DDDDD)",
    CoordUnitsPolarTheta.DEGREES_MINUTES:
        "Degrees Minutes (DDD\N{DEGREE SIGN} MM.MMM\N{PRIME})",
    CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS:
        "Degrees Minutes Seconds (DDD\N{DEGREE SIGN} MM\N{PRIME} "
        "SS.S\N{DOUBLE PRIME})",
    CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS_NSEW:
        "Degrees Minutes Seconds (DDD\N{DEGREE SIGN} MM\N{PRIME} "
        "SS.S\N{DOUBLE PRIME} NSEW)",
    CoordUnitsPolarTheta.GRADIANS: "Gradians",
    CoordUnitsPolarTheta.RADIANS: "Radians",
    CoordUnitsPolarTheta.TURNS: "Turns",
}

_IMAGE_ATTRIBUTES = {ATTR_WIDTH, ATTR_HEIGHT}
_COORDS_ATTRIBUTES = {
    "Type", "TypeString", "Coords", "OriginRadius",
    "ScaleXTheta", "ScaleXThetaString", "ScaleYRadius",
    "ScaleYRadiusString", "UnitsX", "UnitsXString", "UnitsY",
    "UnitsYString", "UnitsTheta", "UnitsThetaString", "UnitsRadius",
    "UnitsRadiusString", "UnitsDate", "UnitsDateString", "UnitsTime",
    "UnitsTimeString",
}
_COLOR_FILTER_ATTRIBUTES = {
    TAG_CURVE_NAME, "Mode", "ModeString", "ForegroundLow",
    "ForegroundHigh", "HueLow", "HueHigh", "IntensityLow",
    "IntensityHigh", "SaturationLow", "SaturationHigh", "ValueLow",
    "ValueHigh", "PythonLow", "PythonHigh", "PythonForegroundR",
    "PythonForegroundG", "PythonForegroundB",
}
_LINE_STYLE_ATTRIBUTES = {
    TAG_CURVE_NAME, "Width", "Color", "ColorString", "ConnectAs",
    "ConnectAsString",
}
_POINT_STYLE_ATTRIBUTES = {
    TAG_CURVE_NAME, "Radius", "LineWidth", "Color", "ColorString",
    "Shape", "ShapeString",
}
_POINT_ATTRIBUTES = {
    TAG_IDENTIFIER, TAG_IDENTIFIER_INDEX, TAG_IS_AXIS_POINT, TAG_IS_X_ONLY,
    TAG_ORDINAL, LEGACY_IDENTIFIER, LEGACY_IS_AXIS_POINT, LEGACY_IS_X_ONLY,
    LEGACY_ORDINAL,
}
_POSITION_ATTRIBUTES = {ATTR_X, ATTR_Y}
_KNOWN_SEMANTIC_TAGS = {
    TAG_DOCUMENT, TAG_ERROR_REPORT, TAG_IMAGE, TAG_COORD_SYSTEM, TAG_CURVE,
    TAG_CURVE_POINTS, TAG_CURVES_GRAPHS, TAG_POINT, TAG_POS_SCREEN,
    TAG_POS_GRAPH, TAG_GENERAL, TAG_COORDS, TAG_EXPORT,
    TAG_CURVE_NAMES_NOT_EXPORTED,
    TAG_CURVE_NAME_NOT_EXPORTED, TAG_SEGMENTS, TAG_COLOR_FILTER,
    TAG_POINT_MATCH, TAG_GRID_REMOVAL, TAG_CURVE_STYLE, TAG_LINE_STYLE,
    TAG_POINT_STYLE,
}


class _DigTreeBuilder(ET.TreeBuilder):
    """Behält XML-Kommentare/PIs und meldet nicht serialisierbaren Prolog."""

    def __init__(self) -> None:
        super().__init__(insert_comments=True, insert_pis=True)
        self.depth = 0
        self.doctype_seen = False
        self.doctype_name: Optional[str] = None
        self.doctype_pubid: Optional[str] = None
        self.doctype_system: Optional[str] = None
        self.outside_root_markup = False

    def start(self, tag, attrs):
        result = super().start(tag, attrs)
        self.depth += 1
        return result

    def end(self, tag):
        result = super().end(tag)
        self.depth -= 1
        return result

    def comment(self, text):
        if self.depth == 0:
            self.outside_root_markup = True
        return super().comment(text)

    def pi(self, target, text=None):
        if self.depth == 0:
            self.outside_root_markup = True
        return super().pi(target, text)

    def doctype(self, name, pubid, system) -> None:
        self.doctype_seen = True
        self.doctype_name = name
        self.doctype_pubid = pubid
        self.doctype_system = system


class DigParseError(Exception):
    """Eine strukturell oder numerisch ungültige .dig-Datei."""


class DigParser:
    """Parser und kompatibler Writer für Engauge-.dig-Dateien."""

    def load(self, filepath: str | os.PathLike[str]) -> Document:
        path = os.fspath(filepath)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Datei nicht gefunden: {path}")
        with open(path, "rb") as stream:
            signature = stream.read(len(PRE_VERSION_6_MAGIC))
        if signature == PRE_VERSION_6_MAGIC:
            raise DigParseError(
                "Binäres Engauge-.dig-Altformat vor Version 6 wird vom "
                "Python-Port nicht unterstützt. Bitte die Datei zuerst mit "
                "Engauge Digitizer in ein aktuelles XML-.dig-Format konvertieren."
            )
        builder = _DigTreeBuilder()
        try:
            tree = ET.parse(
                path,
                parser=ET.XMLParser(target=builder),
            )
        except ET.ParseError as exc:
            raise DigParseError(f"XML-Parse-Fehler in '{path}': {exc}") from exc
        self._validate_xml_envelope(builder)

        doc = Document()
        doc.name = os.path.splitext(os.path.basename(path))[0]
        doc.xml_doctype = builder.doctype_name
        self._parse_tree(tree, doc)
        doc.source_path = os.path.realpath(os.path.abspath(path))
        return doc

    def loads(self, xml_string: str | bytes) -> Document:
        if (
            isinstance(xml_string, bytes)
            and xml_string.startswith(PRE_VERSION_6_MAGIC)
        ):
            raise DigParseError(
                "Binäres Engauge-.dig-Altformat vor Version 6 wird vom "
                "Python-Port nicht unterstützt."
            )
        builder = _DigTreeBuilder()
        try:
            tree = ET.ElementTree(
                ET.fromstring(
                    xml_string,
                    parser=ET.XMLParser(target=builder),
                )
            )
        except ET.ParseError as exc:
            raise DigParseError(f"XML-Parse-Fehler: {exc}") from exc
        self._validate_xml_envelope(builder)
        doc = Document()
        doc.xml_doctype = builder.doctype_name
        self._parse_tree(tree, doc)
        return doc

    def save(self, doc: Document,
             filepath: str | os.PathLike[str]) -> None:
        """Schreibt atomisch, damit ein Abbruch keine vorhandene Datei zerstört."""
        self._ensure_writable(doc)
        path = os.path.abspath(os.fspath(filepath))
        directory = os.path.dirname(path) or os.curdir
        data = self._serialize_xml(
            self._build_xml(doc),
            xml_declaration=True,
            doctype=doc.xml_doctype,
        )

        fd, temporary = tempfile.mkstemp(
            dir=directory,
            prefix=f".{os.path.basename(path)}.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            doc.source_path = os.path.realpath(path)
        except BaseException:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise

    def dumps(self, doc: Document) -> str:
        self._ensure_writable(doc)
        data = self._serialize_xml(
            self._build_xml(doc),
            xml_declaration=False,
            doctype=doc.xml_doctype,
        )
        return data.decode("utf-8")

    @staticmethod
    def _ensure_writable(doc: Document) -> None:
        if not doc.successful_read:
            reason = doc.read_error or "Der Import war nicht verlustfrei."
            raise DigParseError(
                "Speichern wurde verweigert, um Datenverlust zu vermeiden: "
                f"{reason}"
            )

    @staticmethod
    def _validate_xml_envelope(builder: _DigTreeBuilder) -> None:
        if builder.doctype_seen:
            if (
                builder.doctype_name != "engauge"
                or builder.doctype_pubid is not None
                or builder.doctype_system is not None
            ):
                raise DigParseError(
                    "Nur die native Deklaration <!DOCTYPE engauge> wird "
                    "unterstützt; externe oder fremde Dokumenttypen sind "
                    "nicht zulässig."
                )
        if builder.outside_root_markup:
            raise DigParseError(
                "Kommentare oder Verarbeitungsanweisungen außerhalb des "
                "<Document>-Elements können nicht verlustfrei gespeichert "
                "werden."
            )

    # ------------------------------------------------------------------
    # Parse-Logik
    # ------------------------------------------------------------------

    def _parse_tree(self, tree: ET.ElementTree, doc: Document) -> None:
        outer_root = tree.getroot()
        root_name = self._tag_name(outer_root)
        if root_name not in (TAG_DOCUMENT, TAG_ERROR_REPORT):
            raise DigParseError(
                f"Unerwartetes Wurzelelement <{root_name}>; "
                f"erwartet wurde <{TAG_DOCUMENT}>"
            )

        root = outer_root
        if root_name == TAG_ERROR_REPORT:
            documents = self._children(outer_root, TAG_DOCUMENT)
            if not documents:
                raise DigParseError(
                    "<ErrorReport> enthält kein direktes <Document>-Element"
                )
            if len(documents) > 1:
                raise DigParseError(
                    "<ErrorReport> enthält mehrere direkte <Document>-Elemente"
                )
            root = documents[0]

        namespaced_known = [
            self._tag_name(element)
            for element in root.iter()
            if (
                isinstance(element.tag, str)
                and element.tag != self._tag_name(element)
                and self._tag_name(element) in _KNOWN_SEMANTIC_TAGS
            )
        ]
        if namespaced_known:
            self._warn(
                doc,
                "XML-Namensräume an bekannten Engauge-Elementen werden "
                "nicht verlustfrei unterstützt: "
                + ", ".join(sorted(set(namespaced_known))),
                lossy=True,
            )

        version_text = root.get(ATTR_VERSION)
        if version_text:
            version_number = self._parse_float_value(
                version_text, f"{TAG_DOCUMENT}.{ATTR_VERSION}"
            )
            if version_number > 13.0:
                raise DigParseError(
                    f"Dateiversion {version_number:g} ist neuer als die "
                    "unterstützte "
                    "Version 13; ein verlustfreier Import ist nicht garantiert."
                )
            if version_number < 6.0:
                raise DigParseError(
                    f"Dateiversion {version_number:g} wird nicht unterstützt; "
                    "erwartet "
                    "wird das XML-Format der Versionen 6 bis 13."
                )

        self._warn_duplicate_children(doc, root, TAG_IMAGE)
        self._parse_image(root, doc)
        if (
            self._first_child(root, TAG_IMAGE) is None
            and root is not outer_root
        ):
            # ErrorReports können außerhalb des Document-Unterbaums ein
            # leeres Bild mit den Abmessungen enthalten.
            self._warn_duplicate_children(doc, outer_root, TAG_IMAGE)
            self._parse_image(outer_root, doc)
        doc.coord_system.axes_points_required = self._parse_axes_required(
            root.get(ATTR_AXES_REQUIRED, "0"), doc
        )
        doc.extra_root_attributes = {
            name: value
            for name, value in root.attrib.items()
            if name not in (ATTR_VERSION, ATTR_AXES_REQUIRED)
        }

        coord_systems = self._children(root, TAG_COORD_SYSTEM)
        if len(coord_systems) > 1:
            doc.successful_read = False
            self._warn(
                doc,
                f"Die Datei enthält {len(coord_systems)} Koordinatensysteme; "
                "der Python-Port lädt derzeit nur das erste.",
            )
        if coord_systems:
            scope = coord_systems[0]
            doc.coord_system.extra_attributes = dict(scope.attrib)
        else:
            # Rückwärtskompatibilität zu sehr alten/vereinfachten Python-Dateien.
            scope = root
            self._warn(
                doc,
                "Kein <CoordSystem>-Element gefunden; Dokumentinhalt wurde "
                "direkt aus dem Wurzelelement gelesen.",
            )

        image_elem = self._first_child(root, TAG_IMAGE)
        if scope is root:
            # Bei Version 6 gehören alle direkten Dokumentkinder zum impliziten
            # Koordinatensystem und werden weiter unten einsortiert.
            doc.extra_root_children = []
        else:
            doc.extra_root_children = self._raw_children_except(
                root,
                [element for element in [image_elem, *coord_systems]
                 if element is not None],
            )

        for singleton_tag in (
            TAG_GENERAL,
            TAG_COORDS,
            TAG_EXPORT,
            TAG_GRID_REMOVAL,
            TAG_SEGMENTS,
            TAG_POINT_MATCH,
            TAG_CURVES_GRAPHS,
        ):
            self._warn_duplicate_children(doc, scope, singleton_tag)

        general_elem = self._first_child(scope, TAG_GENERAL)
        if general_elem is not None:
            doc.coord_system.model_general = self._parse_model_general(
                general_elem, doc
            )

        coords_elem = self._first_child(scope, TAG_COORDS)
        if coords_elem is not None:
            doc.coord_system.model_coords = self._parse_model_coords(
                coords_elem, doc
            )

        export_elem = self._first_child(scope, TAG_EXPORT)
        if export_elem is not None:
            doc.coord_system.model_export = self._parse_model_export(
                export_elem, doc
            )

        grid_elem = self._first_child(scope, TAG_GRID_REMOVAL)
        if grid_elem is not None:
            doc.coord_system.model_grid_removal = self._parse_model_grid(
                grid_elem, doc
            )

        segments_elem = self._first_child(scope, TAG_SEGMENTS)
        if segments_elem is not None:
            doc.coord_system.model_segments = self._parse_model_segments(
                segments_elem, doc
            )

        point_match_elem = self._first_child(scope, TAG_POINT_MATCH)
        if point_match_elem is not None:
            doc.coord_system.model_point_match = self._parse_model_point_match(
                point_match_elem, doc
            )

        graph_container = self._first_child(scope, TAG_CURVES_GRAPHS)
        if graph_container is not None:
            doc.coord_system.curves_graphs_attributes = dict(
                graph_container.attrib
            )
            doc.coord_system.curves_graphs_extra_children = (
                self._raw_children_except(
                    graph_container,
                    self._children(graph_container, TAG_CURVE),
                )
            )

        consumed_scope = [
            element
            for element in (
                general_elem,
                coords_elem,
                export_elem,
                grid_elem,
                segments_elem,
                point_match_elem,
                graph_container,
            )
            if element is not None
        ]
        consumed_scope.extend(self._children(scope, TAG_CURVE))
        if scope is root and image_elem is not None:
            consumed_scope.append(image_elem)
        doc.coord_system.extra_xml_children = self._raw_children_except(
            scope, consumed_scope
        )

        curve_elements = self._curve_elements(scope)
        recognised_curve_ids = {id(element) for element in curve_elements}
        nested_curve_elements = [
            element
            for element in self._descendants(scope, TAG_CURVE)
            if id(element) not in recognised_curve_ids
        ]
        if nested_curve_elements:
            self._warn(
                doc,
                f"{len(nested_curve_elements)} Kurve(n) in einer unbekannten "
                "XML-Struktur wurden nicht importiert.",
                lossy=True,
            )
        self._identifier_floor = self._initial_identifier_value(
            curve_elements, doc
        )
        doc.identifier_index_floor = self._identifier_floor
        reset_identifier_counter(self._identifier_floor)
        self._seen_identifiers: set[str] = set()

        coord_system = doc.coord_system
        coord_system.axes_curve.clear()
        coord_system.graph_curves.clear()

        seen_curve_names: set[str] = set()
        for curve_elem in curve_elements:
            curve_name = curve_elem.get(TAG_CURVE_NAME) or ""
            if not curve_name.strip():
                self._warn(
                    doc,
                    "Kurve ohne CurveName wurde übersprungen.",
                    lossy=True,
                )
                continue
            if curve_name in seen_curve_names:
                raise DigParseError(
                    f"Doppelter Kurvenname {curve_name!r} in der .dig-Datei"
                )
            seen_curve_names.add(curve_name)
            if curve_name == AXIS_CURVE_NAME:
                self._parse_curve_metadata(
                    curve_elem, coord_system.axes_curve, doc
                )
                self._parse_curve_points(
                    curve_elem, coord_system.axes_curve, True, doc
                )
            else:
                try:
                    curve = coord_system.add_graph_curve(curve_name)
                except ValueError as exc:
                    raise DigParseError(
                        f"Ungültiger Kurvenname {curve_name!r}: {exc}"
                    ) from exc
                self._parse_curve_metadata(curve_elem, curve, doc)
                self._parse_curve_points(curve_elem, curve, False, doc)

        coord_system.selected_curve_name = next(
            iter(coord_system.graph_curves),
            DEFAULT_GRAPH_CURVE_NAME,
        )

        # Legacy-Zugriffe auf model_color_filter verwenden weiterhin den Filter
        # der ausgewählten Kurve; die einzelnen Kurven behalten dennoch ihre
        # jeweils eigenen Einstellungen.
        coord_system._legacy_model_color_filter = (
            coord_system.model_color_filter
        )

        self._sync_identifier_counter(coord_system)

    def _parse_image(self, root: ET.Element, doc: Document) -> None:
        image = self._first_child(root, TAG_IMAGE)
        if image is None:
            return
        self._warn_unhandled_xml(
            doc,
            image,
            known_attributes=_IMAGE_ATTRIBUTES,
            allow_text=True,
        )
        doc.image_width = self._int_attr(
            image, ATTR_WIDTH, default=0, minimum=0
        )
        doc.image_height = self._int_attr(
            image, ATTR_HEIGHT, default=0, minimum=0
        )
        if not image.text or not image.text.strip():
            return

        encoded = "".join(image.text.split())
        try:
            payload = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise DigParseError("Ungültige Base64-Bilddaten im <Image>-Element") from exc
        if payload.startswith(QIMAGE_STREAM_PREFIX):
            payload = payload[len(QIMAGE_STREAM_PREFIX):]
        if not payload:
            raise DigParseError("Das <Image>-Element enthält keine Bilddaten")
        doc.image_data = payload

    def _parse_axes_required(
        self, text: str, doc: Document
    ) -> DocumentAxesPointsRequired:
        try:
            value = self._parse_int_value(
                text, f"{TAG_DOCUMENT}.{ATTR_AXES_REQUIRED}"
            )
            return DocumentAxesPointsRequired.from_serialized_value(value)
        except (DigParseError, ValueError):
            self._warn(
                doc,
                f"Unbekannter Achsenmodus {text!r}; es werden drei "
                "Achsenpunkte angenommen.",
                lossy=True,
            )
            return DocumentAxesPointsRequired.REQUIRED_3

    def _parse_model_coords(
        self, elem: ET.Element, doc: Document
    ) -> ModelCoords:
        model = ModelCoords()
        model.raw_attributes = dict(elem.attrib)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=_COORDS_ATTRIBUTES,
        )

        if elem.get("Type") is not None:
            value = self._int_attr(elem, "Type")
            if value == 0:
                model.coords_type = CoordsType.CARTESIAN
            elif value == 1:
                model.coords_type = CoordsType.POLAR
            else:
                self._warn(
                    doc,
                    f"Unbekannter Koordinatentyp {value}; Cartesian.",
                    lossy=True,
                )
        elif (elem.get("TypeString") or "").casefold() == "polar":
            model.coords_type = CoordsType.POLAR

        model.origin_radius = self._float_attr(
            elem, "Coords", aliases=("OriginRadius",), default=0.0
        )
        model.scale_x_theta = self._parse_scale(
            elem, "ScaleXTheta", "ScaleXThetaString", doc
        )
        model.scale_y_radius = self._parse_scale(
            elem, "ScaleYRadius", "ScaleYRadiusString", doc
        )

        model.units_x = self._int_attr(
            elem, "UnitsX", default=model.units_x
        )
        model.units_x_string = elem.get(
            "UnitsXString", model.units_x_string
        )
        model.units_y = self._int_attr(
            elem, "UnitsY", default=model.units_y
        )
        model.units_y_string = elem.get(
            "UnitsYString", model.units_y_string
        )
        model.units_radius = self._int_attr(
            elem, "UnitsRadius", default=model.units_radius
        )
        model.units_radius_string = elem.get(
            "UnitsRadiusString", model.units_radius_string
        )
        model.units_date = self._int_attr(
            elem, "UnitsDate", default=model.units_date
        )
        model.units_date_string = elem.get(
            "UnitsDateString", model.units_date_string
        )
        model.units_time = self._int_attr(
            elem, "UnitsTime", default=model.units_time
        )
        model.units_time_string = elem.get(
            "UnitsTimeString", model.units_time_string
        )

        model.units_theta_string = elem.get(
            "UnitsThetaString", model.units_theta_string
        )
        if elem.get("UnitsTheta") is not None:
            value = self._int_attr(elem, "UnitsTheta")
            if value in _THETA_BY_NUMBER:
                model.units_theta = _THETA_BY_NUMBER[value]
            else:
                self._warn(
                    doc,
                    f"Unbekannte Polar-Winkeleinheit {value}; Grad.",
                    lossy=True,
                )
        elif elem.get("UnitsThetaString") is not None:
            parsed_theta = self._theta_from_string(model.units_theta_string)
            if parsed_theta is None:
                self._warn(
                    doc,
                    "Unbekannter Text für Polar-Winkeleinheit "
                    f"{model.units_theta_string!r}; Grad.",
                    lossy=True,
                )
            else:
                model.units_theta = parsed_theta
        return model

    def _parse_scale(
        self,
        elem: ET.Element,
        numeric_name: str,
        string_name: str,
        doc: Document,
    ) -> CoordScale:
        if elem.get(numeric_name) is not None:
            value = self._int_attr(elem, numeric_name)
            if value == 0:
                return CoordScale.LINEAR
            if value == 1:
                return CoordScale.LOG
            self._warn(
                doc,
                f"Unbekannter Skalenwert {value}; Linear.",
                lossy=True,
            )
            return CoordScale.LINEAR
        return (
            CoordScale.LOG
            if (elem.get(string_name) or "").casefold() == "log"
            else CoordScale.LINEAR
        )

    def _parse_model_export(
        self, elem: ET.Element, doc: Document
    ) -> ModelExport:
        model = ModelExport()
        model.raw_attributes = dict(elem.attrib)
        delimiter_number = self._enum_attr(
            elem, ATTR_DELIMITER, default=0, valid_values=range(4), doc=doc
        )
        model.delimiter = ExportDelimiter.from_enum_int(delimiter_number)

        # Das Dezimalzeichen ist eine Erweiterung dieses Python-Ports. Native
        # beziehungsweise aeltere .dig-Dateien kennen das Attribut nicht und
        # behalten deshalb ihr historisches Punkt-Format. Neue Dokumente
        # starten dagegen bereits im Modell mit Komma und Semikolon.
        decimal_text = elem.get("PythonDecimalSeparator")
        if decimal_text is None:
            model.decimal_separator = ExportDecimalSeparator.POINT
        else:
            decimal_aliases = {
                ".": ExportDecimalSeparator.POINT,
                "point": ExportDecimalSeparator.POINT,
                "dot": ExportDecimalSeparator.POINT,
                ",": ExportDecimalSeparator.COMMA,
                "comma": ExportDecimalSeparator.COMMA,
            }
            decimal = decimal_aliases.get(decimal_text.strip().casefold())
            if decimal is None:
                self._warn(
                    doc,
                    "Unbekanntes PythonDecimalSeparator "
                    f"{decimal_text!r}; Dezimalpunkt wird verwendet.",
                )
                decimal = ExportDecimalSeparator.POINT
            model.decimal_separator = decimal

        if (
            model.decimal_separator is ExportDecimalSeparator.COMMA
            and model.delimiter is ExportDelimiter.COMMA
        ):
            self._warn(
                doc,
                "Dezimalkomma und Komma-Feldtrenner kollidieren; "
                "der Feldtrenner wurde auf Semikolon gesetzt.",
            )
            model.delimiter = ExportDelimiter.SEMICOLON

        model.points_selection_functions = self._enum_attr(
            elem,
            "PointsSelectionFunctions",
            default=3,
            valid_values=range(5),
            doc=doc,
        )
        model.points_interval_functions = self._float_attr(
            elem, "PointsIntervalFunctions", default=10.0
        )
        model.points_interval_units_functions = self._enum_attr(
            elem,
            "PointsIntervalUnitsFunctions",
            default=1,
            valid_values=range(2),
            doc=doc,
        )
        model.points_selection_relations = self._enum_attr(
            elem,
            "PointsSelectionRelations",
            default=0,
            valid_values=range(2),
            doc=doc,
        )
        model.points_interval_relations = self._float_attr(
            elem, "PointsIntervalRelations", default=10.0
        )
        model.points_interval_units_relations = self._enum_attr(
            elem,
            "PointsIntervalUnitsRelations",
            default=1,
            valid_values=range(2),
            doc=doc,
        )
        model.layout_functions = self._enum_attr(
            elem,
            "LayoutFunctions",
            default=0,
            valid_values=range(2),
            doc=doc,
        )
        model.override_csv_tsv = self._bool_attr(
            elem, "OverrideCsvTsv", default=False
        )
        model.extrapolate_outside_endpoints = self._bool_attr(
            elem, "ExtrapolateOutsideEndpoints", default=True
        )
        model.header_style = self._enum_attr(
            elem, "Header", default=1, valid_values=range(3), doc=doc
        )
        model.header = model.header_style != 0
        model.x_label = elem.get("XLabel", "x")

        # Python-spezifische Zusatzoptionen sind für Engauge harmlose,
        # unbekannte Attribute und ermöglichen einen vollständigen Roundtrip.
        # Native Engauge-Interpolationsmodi verwenden Intervall/Einheiten und
        # dürfen nicht mit unserer Anzahl-basierenden Interpolation verwechselt
        # werden. Alte Dateien dieses Ports hatten noch kein explizites
        # PythonInterpolateOn; dort dient die vorhandene Count-Angabe zusammen
        # mit einem nativen Nicht-Raw-Modus als rückwärtskompatibles Signal.
        legacy_python_interpolation = (
            "PythonInterpolateCount" in elem.attrib
            and model.points_selection_functions != 3
        )
        model.interpolate_on = self._bool_attr(
            elem,
            "PythonInterpolateOn",
            default=legacy_python_interpolation,
        )
        model.interpolate_count = self._int_attr(
            elem, "PythonInterpolateCount", default=model.interpolate_count,
            minimum=2,
        )
        interpolation_text = elem.get(
            "PythonInterpolationMethod",
            ExportInterpolationMethod.LINEAR.value,
        ).strip().casefold()
        interpolation_aliases = {
            "linear": ExportInterpolationMethod.LINEAR,
            "fit": ExportInterpolationMethod.FIT,
            "curvefit": ExportInterpolationMethod.FIT,
        }
        interpolation_method = interpolation_aliases.get(interpolation_text)
        if interpolation_method is None:
            self._warn(
                doc,
                "Unbekannte PythonInterpolationMethod "
                f"{interpolation_text!r}; lineare Interpolation wird verwendet.",
            )
            interpolation_method = ExportInterpolationMethod.LINEAR
        model.interpolation_method = interpolation_method
        model.interpolate_across_curves = self._bool_attr(
            elem,
            "PythonInterpolateAcrossCurves",
            default=False,
        )
        model.fit_on = self._bool_attr(
            elem, "PythonFitOn", default=model.fit_on
        )
        model.fit_strategy_value = elem.get(
            "PythonFitStrategy", model.fit_strategy_value
        )
        model.fit_include_residuals = self._bool_attr(
            elem,
            "PythonFitIncludeResiduals",
            default=model.fit_include_residuals,
        )
        model.fit_eval_count = self._int_attr(
            elem, "PythonFitEvalCount", default=model.fit_eval_count,
            minimum=0,
        )

        excluded = self._first_child(elem, TAG_CURVE_NAMES_NOT_EXPORTED)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=elem.attrib,
            consumed_children=[excluded] if excluded is not None else (),
        )
        if excluded is not None:
            excluded_curves = self._children(
                excluded, TAG_CURVE_NAME_NOT_EXPORTED
            )
            self._warn_unhandled_xml(
                doc,
                excluded,
                known_attributes=set(),
                consumed_children=excluded_curves,
            )
            for child in excluded_curves:
                self._warn_unhandled_xml(
                    doc,
                    child,
                    known_attributes={"CurveNameNotSupportedName", "Name"},
                    allow_text=True,
                )
                name = child.get("CurveNameNotSupportedName")
                if name is None:
                    name = child.get("Name")
                if name is None:
                    name = (child.text or "").strip()
                if name != "":
                    model.curve_names_not_exported.append(name)
        return model

    def _parse_model_segments(
        self, elem: ET.Element, doc: Document
    ) -> ModelSegments:
        model = ModelSegments()
        model.raw_attributes = dict(elem.attrib)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=elem.attrib,
        )
        model.min_length = self._float_attr(
            elem, "MinLength", default=model.min_length
        )
        model.point_separation = self._float_attr(
            elem, "PointSeparation", default=model.point_separation
        )
        model.fill_corners = self._bool_attr(
            elem, "FillCorners", default=model.fill_corners
        )
        legacy_width = self._float_attr(
            elem, "LineWidth", default=model.line_width_active
        )
        model.line_width_active = self._float_attr(
            elem, "LineWidthActive", default=legacy_width
        )
        model.line_width_inactive = self._float_attr(
            elem, "LineWidthInactive", default=legacy_width
        )
        model.line_color = self._int_attr(
            elem, "LineColor", default=model.line_color
        )
        model.inactive_opacity = self._int_attr(
            elem, "InactiveOpacity", default=model.inactive_opacity
        )
        return model

    def _parse_model_general(
        self, elem: ET.Element, doc: Document
    ) -> ModelGeneral:
        model = ModelGeneral()
        model.raw_attributes = dict(elem.attrib)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=elem.attrib,
        )
        model.cursor_size = self._int_attr(
            elem, "CursorSize", default=model.cursor_size, minimum=1,
        )
        model.extra_precision = self._int_attr(
            elem, "ExtraPrecision", default=model.extra_precision, minimum=0,
        )
        return model

    def _parse_model_point_match(
        self, elem: ET.Element, doc: Document
    ) -> ModelPointMatch:
        model = ModelPointMatch()
        model.raw_attributes = dict(elem.attrib)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=elem.attrib,
        )
        model.max_point_size = self._float_attr(
            elem, "PointSize", default=model.max_point_size
        )
        if not 1.0 <= model.max_point_size <= 1024.0:
            raise DigParseError(
                "PointMatch.PointSize muss zwischen 1 und 1024 liegen"
            )
        model.color_accepted = self._int_attr(
            elem, "ColorAccepted", default=model.color_accepted,
            minimum=0, maximum=8,
        )
        model.color_candidate = self._int_attr(
            elem, "ColorCandidate", default=model.color_candidate,
            minimum=0, maximum=8,
        )
        model.color_rejected = self._int_attr(
            elem, "ColorRejected", default=model.color_rejected,
            minimum=0, maximum=8,
        )
        return model

    def _parse_model_grid(
        self, elem: ET.Element, doc: Document
    ) -> ModelGridRemoval:
        model = ModelGridRemoval()
        model.raw_attributes = dict(elem.attrib)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=elem.attrib,
        )
        model.stable = self._bool_attr(
            elem, "Stable", default=model.stable
        )
        model.remove_grid = self._bool_attr(
            elem, "DefinedGridLines",
            aliases=("RemoveGrid",), default=model.remove_grid,
        )
        model.close_distance = self._float_attr(
            elem, "CloseDistance", default=model.close_distance
        )
        model.coord_disable_x = self._int_attr(
            elem, "CoordDisableX", default=model.coord_disable_x
        )
        model.coord_disable_y = self._int_attr(
            elem, "CoordDisableY", default=model.coord_disable_y
        )
        model.count_x = self._int_attr(
            elem, "CountX", default=model.count_x, minimum=0
        )
        model.count_y = self._int_attr(
            elem, "CountY", default=model.count_y, minimum=0
        )
        model.start_x = self._float_attr(
            elem, "StartX", default=model.start_x
        )
        model.start_y = self._float_attr(
            elem, "StartY", default=model.start_y
        )
        model.step_x = self._float_attr(elem, "StepX", default=model.step_x)
        model.step_y = self._float_attr(elem, "StepY", default=model.step_y)
        model.stop_x = self._float_attr(elem, "StopX", default=None)
        model.stop_y = self._float_attr(elem, "StopY", default=None)
        return model

    def _parse_color_filter(
        self, elem: ET.Element, doc: Document
    ) -> ModelColorFilter:
        model = ModelColorFilter()
        model.raw_attributes = dict(elem.attrib)
        self._warn_unhandled_xml(
            doc,
            elem,
            known_attributes=_COLOR_FILTER_ATTRIBUTES,
        )
        modes = {
            0: ColorFilterMode.FOREGROUND,
            1: ColorFilterMode.HUE,
            2: ColorFilterMode.INTENSITY,
            3: ColorFilterMode.SATURATION,
            4: ColorFilterMode.VALUE,
        }
        mode_number = self._int_attr(elem, "Mode", default=2)
        if mode_number not in modes:
            self._warn(
                doc,
                f"Unbekannter Farbfiltermodus {mode_number}.",
                lossy=True,
            )
            mode_number = 2
        model.mode = modes[mode_number]

        if elem.get("PythonLow") is not None:
            model.low = self._float_attr(elem, "PythonLow")
            model.high = self._float_attr(elem, "PythonHigh")
        else:
            attr_and_scale = {
                ColorFilterMode.FOREGROUND: (
                    "ForegroundLow", "ForegroundHigh", 100.0
                ),
                ColorFilterMode.HUE: ("HueLow", "HueHigh", 360.0),
                ColorFilterMode.INTENSITY: (
                    "IntensityLow", "IntensityHigh", 100.0
                ),
                ColorFilterMode.SATURATION: (
                    "SaturationLow", "SaturationHigh", 100.0
                ),
                ColorFilterMode.VALUE: ("ValueLow", "ValueHigh", 100.0),
            }
            low_name, high_name, scale = attr_and_scale[model.mode]
            model.low = self._int_attr(
                elem,
                low_name,
                default=round(model.low * scale),
                minimum=0,
                maximum=int(scale),
            ) / scale
            model.high = self._int_attr(
                elem,
                high_name,
                default=round(model.high * scale),
                minimum=0,
                maximum=int(scale),
            ) / scale
        if not (0.0 <= model.low <= 1.0 and 0.0 <= model.high <= 1.0):
            raise DigParseError("Farbfiltergrenzen müssen zwischen 0 und 1 liegen")

        model.foreground_r = self._int_attr(
            elem, "PythonForegroundR", default=model.foreground_r,
            minimum=0, maximum=255,
        )
        model.foreground_g = self._int_attr(
            elem, "PythonForegroundG", default=model.foreground_g,
            minimum=0, maximum=255,
        )
        model.foreground_b = self._int_attr(
            elem, "PythonForegroundB", default=model.foreground_b,
            minimum=0, maximum=255,
        )
        return model

    def _parse_curve_metadata(
        self,
        curve_elem: ET.Element,
        curve: Curve,
        doc: Document,
    ) -> None:
        curve.extra_attributes = {
            name: value
            for name, value in curve_elem.attrib.items()
            if name != TAG_CURVE_NAME
        }
        for singleton_tag in (
            TAG_COLOR_FILTER,
            TAG_CURVE_STYLE,
            TAG_CURVE_POINTS,
        ):
            self._warn_duplicate_children(doc, curve_elem, singleton_tag)
        filter_elem = self._first_child(curve_elem, TAG_COLOR_FILTER)
        if filter_elem is not None:
            curve.color_filter = self._parse_color_filter(filter_elem, doc)
            self._warn_mismatched_curve_name(
                doc, filter_elem, curve.name
            )

        style_elem = self._first_child(curve_elem, TAG_CURVE_STYLE)
        if style_elem is not None:
            self._warn_mismatched_curve_name(doc, style_elem, curve.name)
            curve.curve_style = self._parse_curve_style(
                style_elem, curve.name, doc
            )

        points_elem = self._first_child(curve_elem, TAG_CURVE_POINTS)
        legacy_points = (
            self._children(curve_elem, TAG_POINT)
            if points_elem is None
            else []
        )
        curve.extra_xml_children = self._raw_children_except(
            curve_elem,
            [
                element
                for element in (
                    filter_elem,
                    style_elem,
                    points_elem,
                    *legacy_points,
                )
                if element is not None
            ],
        )

    def _parse_curve_style(
        self, elem: ET.Element, curve_name: str, doc: Document
    ) -> ModelCurveStyle:
        self._warn_duplicate_children(doc, elem, TAG_LINE_STYLE)
        self._warn_duplicate_children(doc, elem, TAG_POINT_STYLE)
        line_style = self._first_child(elem, TAG_LINE_STYLE)
        point_style = self._first_child(elem, TAG_POINT_STYLE)
        if line_style is not None:
            self._warn_unhandled_xml(
                doc,
                line_style,
                known_attributes=_LINE_STYLE_ATTRIBUTES,
            )
            self._warn_mismatched_curve_name(doc, line_style, curve_name)
        if point_style is not None:
            self._warn_unhandled_xml(
                doc,
                point_style,
                known_attributes=_POINT_STYLE_ATTRIBUTES,
            )
            self._warn_mismatched_curve_name(doc, point_style, curve_name)
        return ModelCurveStyle(
            attributes=dict(elem.attrib),
            line_style_attributes=(
                dict(line_style.attrib) if line_style is not None else None
            ),
            point_style_attributes=(
                dict(point_style.attrib) if point_style is not None else None
            ),
            extra_children=self._raw_children_except(
                elem,
                [
                    child
                    for child in (line_style, point_style)
                    if child is not None
                ],
            ),
        )

    def _parse_curve_points(
        self,
        curve_elem: ET.Element,
        curve: Curve,
        is_axis: bool,
        doc: Document,
    ) -> None:
        ordinal = curve.next_ordinal()
        points_container = self._first_child(curve_elem, TAG_CURVE_POINTS)
        source = points_container if points_container is not None else curve_elem
        point_elements = self._children(source, TAG_POINT)
        if points_container is not None:
            self._warn_unhandled_xml(
                doc,
                points_container,
                known_attributes=set(),
                consumed_children=self._children(
                    points_container, TAG_POINT
                ),
            )
        for point_elem in point_elements:
            screen = self._first_child(point_elem, TAG_POS_SCREEN)
            if screen is None:
                raise DigParseError(
                    f"Punkt in Kurve {curve.name!r} hat keine PositionScreen"
                )
            self._warn_unhandled_xml(
                doc,
                screen,
                known_attributes=_POSITION_ATTRIBUTES,
            )
            sx = self._float_attr(screen, ATTR_X, required=True)
            sy = self._float_attr(screen, ATTR_Y, required=True)

            graph = self._first_child(point_elem, TAG_POS_GRAPH)
            if graph is not None:
                self._warn_unhandled_xml(
                    doc,
                    graph,
                    known_attributes=_POSITION_ATTRIBUTES,
                )

            consumed_positions = [screen]
            if graph is not None:
                consumed_positions.append(graph)
            self._warn_unhandled_xml(
                doc,
                point_elem,
                known_attributes=_POINT_ATTRIBUTES,
                consumed_children=consumed_positions,
            )

            ordinal_text = self._attribute(
                point_elem, TAG_ORDINAL, aliases=(LEGACY_ORDINAL,)
            )
            ordinal_explicit = ordinal_text is not None
            if ordinal_text is not None:
                ordinal = self._parse_float_value(
                    ordinal_text,
                    f"Punkt {curve.name}.{TAG_ORDINAL}",
                )

            graph_position = None
            if is_axis:
                if graph is not None:
                    graph_position = (
                        self._float_attr(graph, ATTR_X, required=True),
                        self._float_attr(graph, ATTR_Y, required=True),
                    )
                else:
                    self._warn(
                        doc,
                        f"Achsenpunkt in {curve.name!r} besitzt keine "
                        "PositionGraph.",
                    )
            elif graph is not None:
                self._warn(
                    doc,
                    f"Kurvenpunkt in {curve.name!r} enthält eine "
                    "PositionGraph, die bewusst nicht gespeichert wird.",
                    lossy=True,
                )

            identifier = self._unique_identifier(point_elem, curve.name, doc)
            axis_text = self._attribute(
                point_elem,
                TAG_IS_AXIS_POINT,
                aliases=(LEGACY_IS_AXIS_POINT,),
            )
            if axis_text is not None:
                declared_axis = self._bool_attr(
                    point_elem,
                    TAG_IS_AXIS_POINT,
                    aliases=(LEGACY_IS_AXIS_POINT,),
                    default=is_axis,
                )
                if declared_axis is not is_axis:
                    self._warn(
                        doc,
                        f"Punkt {identifier!r} widerspricht mit "
                        f"{TAG_IS_AXIS_POINT}={axis_text!r} seiner Kurve.",
                        lossy=True,
                    )
            is_x_only = self._bool_attr(
                point_elem,
                TAG_IS_X_ONLY,
                aliases=(LEGACY_IS_X_ONLY,),
                default=False,
            )
            curve.add_point(
                Point(
                    curve_name=curve.name,
                    pos_screen=(sx, sy),
                    identifier=identifier,
                    pos_graph=graph_position,
                    ordinal=ordinal,
                    ordinal_explicit=ordinal_explicit,
                    is_axis=is_axis,
                    is_x_only=is_x_only,
                )
            )
            ordinal += 1.0

    # ------------------------------------------------------------------
    # Schreib-Logik
    # ------------------------------------------------------------------

    def _build_xml(self, doc: Document) -> ET.Element:
        doc.coord_system.validate_serializable()
        root = ET.Element(TAG_DOCUMENT)
        root.set(ATTR_VERSION, "13")
        root.set(
            ATTR_AXES_REQUIRED,
            str(doc.coord_system.axes_points_required.serialized_value),
        )
        for name, value in doc.extra_root_attributes.items():
            if name not in (ATTR_VERSION, ATTR_AXES_REQUIRED):
                root.set(name, value)

        width = self._validated_int(doc.image_width, "Bildbreite", minimum=0)
        height = self._validated_int(doc.image_height, "Bildhöhe", minimum=0)
        image = ET.SubElement(root, TAG_IMAGE)
        image.set(ATTR_WIDTH, str(width))
        image.set(ATTR_HEIGHT, str(height))
        if doc.image_data:
            payload = bytes(doc.image_data)
            if payload.startswith(QIMAGE_STREAM_PREFIX):
                payload = payload[len(QIMAGE_STREAM_PREFIX):]
            image.text = base64.b64encode(
                QIMAGE_STREAM_PREFIX + payload
            ).decode("ascii")

        all_points = (
            doc.coord_system.axes_curve.points()
            + doc.coord_system.all_graph_points()
        )
        self._write_identifier_index = max(
            self._validated_int(
                doc.identifier_index_floor,
                "Identifier-Index-Floor",
                minimum=0,
            ),
            len(all_points),
            max(
                (self._identifier_suffix(point.identifier) + 1
                 for point in all_points
                 if self._identifier_suffix(point.identifier) is not None),
                default=0,
            ),
        )

        coord_system = ET.SubElement(root, TAG_COORD_SYSTEM)
        for name, value in doc.coord_system.extra_attributes.items():
            coord_system.set(name, value)
        self._write_model_general(coord_system, doc.model_general)
        self._write_model_coords(coord_system, doc.model_coords)
        self._write_model_export(coord_system, doc.model_export)
        self._write_model_grid(coord_system, doc.model_grid_removal)
        self._write_model_point_match(coord_system, doc.model_point_match)
        self._write_model_segments(coord_system, doc.model_segments)
        self._write_curve(
            coord_system,
            doc.coord_system.axes_curve,
            is_axis=True,
        )

        graph_curves = ET.SubElement(coord_system, TAG_CURVES_GRAPHS)
        for name, value in doc.coord_system.curves_graphs_attributes.items():
            graph_curves.set(name, value)
        for curve in doc.coord_system.graph_curves.values():
            self._write_curve(
                graph_curves,
                curve,
                is_axis=False,
            )
        self._insert_raw_children(
            graph_curves,
            doc.coord_system.curves_graphs_extra_children,
        )
        self._insert_raw_children(
            coord_system,
            doc.coord_system.extra_xml_children,
        )
        self._insert_raw_children(root, doc.extra_root_children)
        return root

    def _serialize_xml(
        self,
        root: ET.Element,
        *,
        xml_declaration: bool,
        doctype: Optional[str] = None,
    ) -> bytes:
        image = self._first_child(root, TAG_IMAGE)
        cdata = image.text if image is not None and image.text else None
        sentinel_text = f"{_CDATA_SENTINEL}_{uuid.uuid4().hex}"
        if image is not None and cdata is not None:
            image.text = sentinel_text

        ET.indent(root, space="  ")
        payload = ET.tostring(
            root,
            encoding="utf-8",
            xml_declaration=xml_declaration,
        )
        if doctype is not None:
            if doctype != "engauge":
                raise ValueError(f"Nicht unterstützter DOCTYPE: {doctype!r}")
            declaration = b"<!DOCTYPE engauge>"
            if xml_declaration:
                end = payload.find(b"?>")
                if end < 0:
                    raise RuntimeError("XML-Deklaration wurde nicht erzeugt")
                payload = (
                    payload[:end + 2]
                    + b"\n"
                    + declaration
                    + payload[end + 2:]
                )
            else:
                payload = declaration + b"\n" + payload
        if cdata is not None:
            sentinel = sentinel_text.encode("ascii")
            if payload.count(sentinel) != 1:
                raise RuntimeError("CDATA-Platzhalter ging bei XML-Ausgabe verloren")
            payload = payload.replace(
                sentinel,
                b"<![CDATA[" + cdata.encode("ascii") + b"]]>",
                1,
            )
        return payload

    def _write_model_coords(
        self, parent: ET.Element, model: ModelCoords
    ) -> None:
        element = ET.SubElement(parent, TAG_COORDS)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        coord_type = 1 if model.is_polar() else 0
        scale_x = 1 if model.is_log_x() else 0
        scale_y = 1 if model.is_log_y() else 0
        element.set("Type", str(coord_type))
        element.set("TypeString", "Polar" if coord_type else "Cartesian")
        element.set(
            "Coords",
            self._format_number(model.origin_radius, "Ursprungsradius"),
        )
        element.set("ScaleXTheta", str(scale_x))
        element.set("ScaleXThetaString", "Log" if scale_x else "Linear")
        element.set("ScaleYRadius", str(scale_y))
        element.set("ScaleYRadiusString", "Log" if scale_y else "Linear")
        element.set(
            "UnitsX",
            str(self._validated_int(model.units_x, "UnitsX")),
        )
        element.set("UnitsXString", model.units_x_string)
        element.set(
            "UnitsY",
            str(self._validated_int(model.units_y, "UnitsY")),
        )
        element.set("UnitsYString", model.units_y_string)
        theta_value = _THETA_VALUES[model.units_theta]
        element.set("UnitsTheta", str(theta_value))
        raw_theta_value = model.raw_attributes.get("UnitsTheta")
        raw_theta_string = model.raw_attributes.get("UnitsThetaString")
        preserve_theta_string = False
        if raw_theta_string is not None:
            if raw_theta_value is not None:
                try:
                    preserve_theta_string = int(raw_theta_value) == theta_value
                except ValueError:
                    preserve_theta_string = False
            else:
                preserve_theta_string = (
                    self._theta_from_string(raw_theta_string)
                    is model.units_theta
                )
        element.set(
            "UnitsThetaString",
            model.units_theta_string
            if preserve_theta_string
            else _THETA_CANONICAL_STRINGS[model.units_theta],
        )
        element.set(
            "UnitsRadius",
            str(self._validated_int(model.units_radius, "UnitsRadius")),
        )
        element.set("UnitsRadiusString", model.units_radius_string)
        element.set(
            "UnitsDate",
            str(self._validated_int(model.units_date, "UnitsDate")),
        )
        element.set("UnitsDateString", model.units_date_string)
        element.set(
            "UnitsTime",
            str(self._validated_int(model.units_time, "UnitsTime")),
        )
        element.set("UnitsTimeString", model.units_time_string)

    def _write_model_export(
        self, parent: ET.Element, model: ModelExport
    ) -> None:
        element = ET.SubElement(parent, TAG_EXPORT)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        delimiter_values = {
            ExportDelimiter.COMMA: 0,
            ExportDelimiter.SPACE: 1,
            ExportDelimiter.TAB: 2,
            ExportDelimiter.SEMICOLON: 3,
        }
        delimiter_strings = {
            ExportDelimiter.COMMA: "Commas",
            ExportDelimiter.SPACE: "Spaces",
            ExportDelimiter.TAB: "Tabs",
            ExportDelimiter.SEMICOLON: "Semicolons",
        }
        selection = self._validated_int(
            model.points_selection_functions,
            "PointsSelectionFunctions",
            minimum=0,
            maximum=4,
        )
        selection_strings = {
            0: "InterpolateAllCurves",
            1: "InterpolateFirstCurve",
            2: "InterpolatePeriodic",
            3: "Raw",
            4: "InterpolateGridLines",
        }
        header_style = self._validated_int(
            model.header_style, "Header", minimum=0, maximum=2
        )
        if not model.header:
            header_style = 0
        elif header_style == 0:
            header_style = 1

        element.set("PointsSelectionFunctions", str(selection))
        element.set("PointsSelectionFunctionsString", selection_strings[selection])
        element.set(
            "PointsIntervalFunctions",
            self._format_number(
                model.points_interval_functions,
                "PointsIntervalFunctions",
            ),
        )
        element.set(
            "PointsIntervalUnitsFunctions",
            str(self._validated_int(
                model.points_interval_units_functions,
                "PointsIntervalUnitsFunctions",
                minimum=0,
                maximum=1,
            )),
        )
        element.set(
            "PointsSelectionRelations",
            str(self._validated_int(
                model.points_selection_relations,
                "PointsSelectionRelations",
                minimum=0,
                maximum=1,
            )),
        )
        element.set(
            "PointsSelectionRelationsString",
            "Interpolate"
            if model.points_selection_relations == 0 else "Raw",
        )
        element.set(
            "PointsIntervalRelations",
            self._format_number(
                model.points_interval_relations,
                "PointsIntervalRelations",
            ),
        )
        element.set(
            "PointsIntervalUnitsRelations",
            str(self._validated_int(
                model.points_interval_units_relations,
                "PointsIntervalUnitsRelations",
                minimum=0,
                maximum=1,
            )),
        )
        element.set(
            "LayoutFunctions",
            str(self._validated_int(
                model.layout_functions,
                "LayoutFunctions",
                minimum=0,
                maximum=1,
            )),
        )
        element.set(
            "LayoutFunctionsString",
            "AllPerLine" if model.layout_functions == 0 else "OnePerLine",
        )
        element.set(ATTR_DELIMITER, str(delimiter_values[model.delimiter]))
        element.set("DelimiterString", delimiter_strings[model.delimiter])
        element.set(
            "PythonDecimalSeparator",
            model.decimal_separator.value,
        )
        element.set(
            "OverrideCsvTsv", self._format_bool(model.override_csv_tsv)
        )
        element.set(
            "ExtrapolateOutsideEndpoints",
            self._format_bool(model.extrapolate_outside_endpoints),
        )
        element.set("Header", str(header_style))
        element.set(
            "HeaderString",
            {0: "None", 1: "Simple", 2: "Gnuplot"}[header_style],
        )
        element.set("XLabel", model.x_label)

        element.set(
            "PythonInterpolateOn",
            self._format_bool(model.interpolate_on),
        )
        element.set(
            "PythonInterpolateCount",
            str(self._validated_int(
                model.interpolate_count,
                "PythonInterpolateCount",
                minimum=2,
            )),
        )
        element.set(
            "PythonInterpolationMethod",
            model.interpolation_method.value,
        )
        element.set(
            "PythonInterpolateAcrossCurves",
            self._format_bool(model.interpolate_across_curves),
        )
        element.set("PythonFitOn", self._format_bool(model.fit_on))
        element.set("PythonFitStrategy", model.fit_strategy_value)
        element.set(
            "PythonFitIncludeResiduals",
            self._format_bool(model.fit_include_residuals),
        )
        element.set(
            "PythonFitEvalCount",
            str(self._validated_int(
                model.fit_eval_count,
                "PythonFitEvalCount",
                minimum=0,
            )),
        )

        excluded = ET.SubElement(element, TAG_CURVE_NAMES_NOT_EXPORTED)
        for curve_name in model.curve_names_not_exported:
            child = ET.SubElement(excluded, TAG_CURVE_NAME_NOT_EXPORTED)
            child.set("CurveNameNotSupportedName", curve_name)

    def _write_model_grid(
        self, parent: ET.Element, model: ModelGridRemoval
    ) -> None:
        element = ET.SubElement(parent, TAG_GRID_REMOVAL)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        count_x = self._validated_int(model.count_x, "CountX", minimum=0)
        count_y = self._validated_int(model.count_y, "CountY", minimum=0)
        stop_x = (
            model.stop_x
            if model.stop_x is not None
            else model.start_x + max(count_x - 1, 0) * model.step_x
        )
        stop_y = (
            model.stop_y
            if model.stop_y is not None
            else model.start_y + max(count_y - 1, 0) * model.step_y
        )
        disable_strings = {0: "Count", 1: "Start", 2: "Step", 3: "Stop"}
        element.set("Stable", self._format_bool(model.stable))
        element.set("DefinedGridLines", self._format_bool(model.remove_grid))
        element.set(
            "CloseDistance",
            self._format_number(model.close_distance, "CloseDistance"),
        )
        element.set("CoordDisableX", str(model.coord_disable_x))
        element.set(
            "CoordDisableXString",
            disable_strings.get(
                model.coord_disable_x,
                model.raw_attributes.get("CoordDisableXString", "Unknown"),
            ),
        )
        element.set("CountX", str(count_x))
        element.set("StartX", self._format_number(model.start_x, "StartX"))
        element.set("StepX", self._format_number(model.step_x, "StepX"))
        element.set("StopX", self._format_number(stop_x, "StopX"))
        element.set("CoordDisableY", str(model.coord_disable_y))
        element.set(
            "CoordDisableYString",
            disable_strings.get(
                model.coord_disable_y,
                model.raw_attributes.get("CoordDisableYString", "Unknown"),
            ),
        )
        element.set("CountY", str(count_y))
        element.set("StartY", self._format_number(model.start_y, "StartY"))
        element.set("StepY", self._format_number(model.step_y, "StepY"))
        element.set("StopY", self._format_number(stop_y, "StopY"))

    def _write_model_general(
        self, parent: ET.Element, model: ModelGeneral
    ) -> None:
        element = ET.SubElement(parent, TAG_GENERAL)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        element.set(
            "CursorSize",
            str(self._validated_int(
                model.cursor_size, "CursorSize", minimum=1
            )),
        )
        element.set(
            "ExtraPrecision",
            str(self._validated_int(
                model.extra_precision, "ExtraPrecision", minimum=0
            )),
        )

    def _write_model_segments(
        self, parent: ET.Element, model: ModelSegments
    ) -> None:
        element = ET.SubElement(parent, TAG_SEGMENTS)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        element.set(
            "PointSeparation",
            self._format_number(model.point_separation, "PointSeparation"),
        )
        element.set(
            "MinLength", self._format_number(model.min_length, "MinLength")
        )
        element.set("FillCorners", self._format_bool(model.fill_corners))
        element.set(
            "LineWidthActive",
            self._format_number(model.line_width_active, "LineWidthActive"),
        )
        element.set(
            "LineWidthInactive",
            self._format_number(model.line_width_inactive, "LineWidthInactive"),
        )
        element.set("LineColor", str(model.line_color))
        color_strings = {
            0: "Black",
            1: "Blue",
            2: "Cyan",
            3: "Gold",
            4: "Green",
            5: "Magenta",
            6: "Red",
            7: "Yellow",
            8: "Transparent",
        }
        element.set(
            "LineColorString",
            color_strings.get(
                model.line_color,
                model.raw_attributes.get("LineColorString", "Unknown"),
            ),
        )
        element.set("InactiveOpacity", str(model.inactive_opacity))

    def _write_model_point_match(
        self, parent: ET.Element, model: ModelPointMatch
    ) -> None:
        element = ET.SubElement(parent, TAG_POINT_MATCH)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        size = float(model.max_point_size)
        if not math.isfinite(size) or not 1.0 <= size <= 1024.0:
            raise ValueError("PointSize muss zwischen 1 und 1024 liegen")
        element.set("PointSize", self._format_number(size, "PointSize"))
        colors = {
            "ColorAccepted": (model.color_accepted, "Green"),
            "ColorCandidate": (model.color_candidate, "Yellow"),
            "ColorRejected": (model.color_rejected, "Red"),
        }
        palette_names = {
            0: "Black", 1: "Blue", 2: "Cyan", 3: "Gold", 4: "Green",
            5: "Magenta", 6: "Red", 7: "Yellow", 8: "Transparent",
        }
        for attribute, (value, default_name) in colors.items():
            color = self._validated_int(
                value, attribute, minimum=0, maximum=8
            )
            element.set(attribute, str(color))
            string_attribute = f"{attribute}String"
            element.set(
                string_attribute,
                palette_names.get(
                    color,
                    model.raw_attributes.get(string_attribute, default_name),
                ),
            )

    def _write_curve(
        self,
        parent: ET.Element,
        curve: Curve,
        *,
        is_axis: bool,
    ) -> None:
        curve_element = ET.SubElement(parent, TAG_CURVE)
        for name, value in curve.extra_attributes.items():
            if name != TAG_CURVE_NAME:
                curve_element.set(name, value)
        curve_element.set(TAG_CURVE_NAME, curve.name)
        self._write_color_filter(
            curve_element, curve.name, curve.color_filter
        )
        if curve.curve_style is not None:
            self._write_curve_style(
                curve_element, curve.name, curve.curve_style
            )
        points = ET.SubElement(curve_element, TAG_CURVE_POINTS)
        for point in curve.points():
            self._write_point(points, point, is_axis)
        self._insert_raw_children(curve_element, curve.extra_xml_children)

    def _write_curve_style(
        self,
        parent: ET.Element,
        curve_name: str,
        model: ModelCurveStyle,
    ) -> None:
        element = ET.SubElement(parent, TAG_CURVE_STYLE)
        for name, value in model.attributes.items():
            element.set(name, value)
        element.set(TAG_CURVE_NAME, curve_name)
        if model.line_style_attributes is not None:
            line_style_attributes = dict(model.line_style_attributes)
            if TAG_CURVE_NAME in line_style_attributes:
                line_style_attributes[TAG_CURVE_NAME] = curve_name
            ET.SubElement(
                element,
                TAG_LINE_STYLE,
                line_style_attributes,
            )
        if model.point_style_attributes is not None:
            point_style_attributes = dict(model.point_style_attributes)
            if TAG_CURVE_NAME in point_style_attributes:
                point_style_attributes[TAG_CURVE_NAME] = curve_name
            ET.SubElement(
                element,
                TAG_POINT_STYLE,
                point_style_attributes,
            )
        self._insert_raw_children(element, model.extra_children)

    def _write_color_filter(
        self,
        parent: ET.Element,
        curve_name: str,
        model: ModelColorFilter,
    ) -> None:
        element = ET.SubElement(parent, TAG_COLOR_FILTER)
        for name, value in model.raw_attributes.items():
            element.set(name, value)
        mode_values = {
            ColorFilterMode.FOREGROUND: 0,
            ColorFilterMode.HUE: 1,
            ColorFilterMode.INTENSITY: 2,
            ColorFilterMode.SATURATION: 3,
            ColorFilterMode.VALUE: 4,
        }
        low = self._normalised_filter_value(model.low, "Filter-Untergrenze")
        high = self._normalised_filter_value(model.high, "Filter-Obergrenze")
        thresholds: dict[str, str | int] = {
            "IntensityLow": 0,
            "IntensityHigh": 50,
            "ForegroundLow": 0,
            "ForegroundHigh": 10,
            "HueLow": 180,
            "HueHigh": 360,
            "SaturationLow": 50,
            "SaturationHigh": 100,
            "ValueLow": 0,
            "ValueHigh": 50,
        }
        for name in thresholds:
            if name in model.raw_attributes:
                thresholds[name] = model.raw_attributes[name]
        active_attrs = {
            ColorFilterMode.FOREGROUND: (
                "ForegroundLow", "ForegroundHigh", 100
            ),
            ColorFilterMode.HUE: ("HueLow", "HueHigh", 360),
            ColorFilterMode.INTENSITY: (
                "IntensityLow", "IntensityHigh", 100
            ),
            ColorFilterMode.SATURATION: (
                "SaturationLow", "SaturationHigh", 100
            ),
            ColorFilterMode.VALUE: ("ValueLow", "ValueHigh", 100),
        }
        low_name, high_name, scale = active_attrs[model.mode]
        thresholds[low_name] = math.floor(low * scale + 0.5)
        thresholds[high_name] = math.floor(high * scale + 0.5)

        element.set(TAG_CURVE_NAME, curve_name)
        element.set("Mode", str(mode_values[model.mode]))
        try:
            raw_mode = int(model.raw_attributes.get("Mode", ""))
        except ValueError:
            raw_mode = None
        if (
            raw_mode != mode_values[model.mode]
            or "ModeString" not in model.raw_attributes
        ):
            element.set("ModeString", model.mode.value)
        for name, value in thresholds.items():
            element.set(name, str(value))
        element.set("PythonLow", self._format_number(low, "PythonLow"))
        element.set("PythonHigh", self._format_number(high, "PythonHigh"))
        element.set(
            "PythonForegroundR",
            str(self._validated_int(
                model.foreground_r, "PythonForegroundR",
                minimum=0, maximum=255,
            )),
        )
        element.set(
            "PythonForegroundG",
            str(self._validated_int(
                model.foreground_g, "PythonForegroundG",
                minimum=0, maximum=255,
            )),
        )
        element.set(
            "PythonForegroundB",
            str(self._validated_int(
                model.foreground_b, "PythonForegroundB",
                minimum=0, maximum=255,
            )),
        )

    def _write_point(
        self, parent: ET.Element, point: Point, is_axis: bool
    ) -> None:
        element = ET.SubElement(parent, TAG_POINT)
        element.set(TAG_IDENTIFIER, point.identifier)
        element.set(TAG_IDENTIFIER_INDEX, str(self._write_identifier_index))
        element.set(TAG_IS_AXIS_POINT, self._format_bool(is_axis))
        element.set(TAG_IS_X_ONLY, self._format_bool(point.is_x_only))
        if point.ordinal is not None and point.ordinal_explicit:
            element.set(
                TAG_ORDINAL,
                self._format_number(point.ordinal, f"{point.identifier}.Ordinal"),
            )

        screen = ET.SubElement(element, TAG_POS_SCREEN)
        screen.set(
            ATTR_X,
            self._format_number(
                point.pos_screen[0], f"{point.identifier}.PositionScreen.X"
            ),
        )
        screen.set(
            ATTR_Y,
            self._format_number(
                point.pos_screen[1], f"{point.identifier}.PositionScreen.Y"
            ),
        )

        # Graphkoordinaten von Kurvenpunkten werden immer aus der aktuellen
        # Transformation berechnet und dürfen nicht veraltet gespeichert werden.
        if is_axis and point.pos_graph is not None:
            graph = ET.SubElement(element, TAG_POS_GRAPH)
            graph.set(
                ATTR_X,
                self._format_number(
                    point.pos_graph[0], f"{point.identifier}.PositionGraph.X"
                ),
            )
            graph.set(
                ATTR_Y,
                self._format_number(
                    point.pos_graph[1], f"{point.identifier}.PositionGraph.Y"
                ),
            )

    # ------------------------------------------------------------------
    # Gemeinsame Hilfsfunktionen
    # ------------------------------------------------------------------

    @classmethod
    def _warn_duplicate_children(
        cls,
        doc: Document,
        parent: ET.Element,
        tag_name: str,
    ) -> None:
        count = len(cls._children(parent, tag_name))
        if count > 1:
            cls._warn(
                doc,
                f"<{cls._tag_name(parent)}> enthält {count} direkte "
                f"<{tag_name}>-Elemente; erwartet wird höchstens eines.",
                lossy=True,
            )

    @classmethod
    def _warn_mismatched_curve_name(
        cls,
        doc: Document,
        element: ET.Element,
        expected: str,
    ) -> None:
        actual = element.get(TAG_CURVE_NAME)
        if actual is not None and actual != expected:
            cls._warn(
                doc,
                f"<{cls._tag_name(element)}> verweist auf Kurve {actual!r} "
                f"statt {expected!r}.",
                lossy=True,
            )

    @classmethod
    def _warn_unhandled_xml(
        cls,
        doc: Document,
        element: ET.Element,
        *,
        known_attributes: Iterable[str],
        consumed_children: Iterable[ET.Element] = (),
        allow_text: bool = False,
    ) -> None:
        """Blockiert späteres Speichern bei nicht modelliertem Leaf-Inhalt."""
        known = set(known_attributes)
        unknown_attributes = sorted(set(element.attrib) - known)
        consumed_ids = {id(child) for child in consumed_children}
        unknown_children = [
            cls._tag_name(child)
            for child in list(element)
            if id(child) not in consumed_ids
        ]
        unexpected_text = bool(
            not allow_text and (element.text or "").strip()
        )
        if not (unknown_attributes or unknown_children or unexpected_text):
            return

        details = []
        if unknown_attributes:
            details.append("Attribute " + ", ".join(unknown_attributes))
        if unknown_children:
            details.append("Kindelemente " + ", ".join(unknown_children))
        if unexpected_text:
            details.append("Textinhalt")
        cls._warn(
            doc,
            f"Nicht unterstützte XML-Erweiterung in "
            f"<{cls._tag_name(element)}> ({'; '.join(details)}).",
            lossy=True,
        )

    @staticmethod
    def _theta_from_string(
        value: str,
    ) -> Optional[CoordUnitsPolarTheta]:
        units = value.strip().casefold()
        for unit, canonical in _THETA_CANONICAL_STRINGS.items():
            if units == canonical.casefold():
                return unit
        if "gradian" in units:
            return CoordUnitsPolarTheta.GRADIANS
        if "radian" in units:
            return CoordUnitsPolarTheta.RADIANS
        if "turn" in units:
            return CoordUnitsPolarTheta.TURNS
        if "nsew" in units:
            return CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS_NSEW
        if "second" in units:
            return CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS
        if "minute" in units:
            return CoordUnitsPolarTheta.DEGREES_MINUTES
        if units.startswith("degree"):
            return CoordUnitsPolarTheta.DEGREES
        return None

    @staticmethod
    def _raw_children_except(
        parent: ET.Element,
        consumed: Iterable[ET.Element],
    ) -> list[RawXmlChild]:
        consumed_ids = {id(element) for element in consumed}
        fragments: list[RawXmlChild] = []
        for index, child in enumerate(list(parent)):
            if id(child) in consumed_ids:
                continue
            clone = deepcopy(child)
            clone.tail = None
            fragments.append(
                RawXmlChild(
                    index=index,
                    xml=ET.tostring(clone, encoding="unicode"),
                )
            )
        return fragments

    @classmethod
    def _insert_raw_children(
        cls,
        parent: ET.Element,
        fragments: Iterable[RawXmlChild],
    ) -> None:
        for fragment in sorted(fragments, key=lambda item: item.index):
            try:
                wrapper = ET.fromstring(
                    f"<_EngaugeRawWrapper>{fragment.xml}"
                    "</_EngaugeRawWrapper>",
                    parser=ET.XMLParser(target=_DigTreeBuilder()),
                )
            except ET.ParseError as exc:
                raise ValueError(
                    "Gespeichertes XML-Erweiterungselement ist ungültig"
                ) from exc
            children = list(wrapper)
            if len(children) != 1:
                raise ValueError(
                    "Gespeichertes XML-Erweiterungselement muss genau ein "
                    "Kindelement enthalten"
                )
            child = children[0]
            index = max(0, min(fragment.index, len(parent)))
            parent.insert(index, child)

    @staticmethod
    def _tag_name(element: ET.Element) -> str:
        if not isinstance(element.tag, str):
            if element.tag is ET.Comment:
                return "#comment"
            if element.tag is ET.ProcessingInstruction:
                return "#processing-instruction"
            return "#special"
        return element.tag.rsplit("}", 1)[-1]

    @classmethod
    def _children(
        cls, parent: ET.Element, tag_name: str
    ) -> list[ET.Element]:
        return [
            child for child in list(parent)
            if cls._tag_name(child) == tag_name
        ]

    @classmethod
    def _first_child(
        cls, parent: ET.Element, tag_name: str
    ) -> Optional[ET.Element]:
        return next(iter(cls._children(parent, tag_name)), None)

    @classmethod
    def _descendants(
        cls, parent: ET.Element, tag_name: str
    ) -> Iterable[ET.Element]:
        return (
            element for element in parent.iter()
            if element is not parent and cls._tag_name(element) == tag_name
        )

    @classmethod
    def _curve_elements(cls, scope: ET.Element) -> list[ET.Element]:
        result = cls._children(scope, TAG_CURVE)
        graph_container = cls._first_child(scope, TAG_CURVES_GRAPHS)
        if graph_container is not None:
            result.extend(cls._children(graph_container, TAG_CURVE))
        return result

    @staticmethod
    def _attribute(
        element: ET.Element,
        name: str,
        *,
        aliases: tuple[str, ...] = (),
    ) -> Optional[str]:
        for candidate in (name, *aliases):
            value = element.get(candidate)
            if value is not None:
                return value
        return None

    @classmethod
    def _float_attr(
        cls,
        element: ET.Element,
        name: str,
        *,
        aliases: tuple[str, ...] = (),
        default: Optional[float] = None,
        required: bool = False,
    ) -> Optional[float]:
        value = cls._attribute(element, name, aliases=aliases)
        if value is None:
            if required:
                raise DigParseError(
                    f"Pflichtattribut {cls._tag_name(element)}.{name} fehlt"
                )
            return default
        return cls._parse_float_value(
            value, f"{cls._tag_name(element)}.{name}"
        )

    @staticmethod
    def _parse_float_value(value: str, context: str) -> float:
        value = value.strip()
        if not _XML_FLOAT.fullmatch(value):
            raise DigParseError(
                f"Ungültige Zahl in {context}: {value!r}"
            )
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise DigParseError(
                f"Ungültige Zahl in {context}: {value!r}"
            ) from exc
        if not math.isfinite(number):
            raise DigParseError(
                f"Nicht-endliche Zahl in {context}: {value!r}"
            )
        return number

    @classmethod
    def _int_attr(
        cls,
        element: ET.Element,
        name: str,
        *,
        aliases: tuple[str, ...] = (),
        default: Optional[int] = None,
        minimum: Optional[int] = None,
        maximum: Optional[int] = None,
    ) -> Optional[int]:
        value = cls._attribute(element, name, aliases=aliases)
        if value is None:
            if default is None:
                raise DigParseError(
                    f"Pflichtattribut {cls._tag_name(element)}.{name} fehlt"
                )
            return default
        number = cls._parse_int_value(
            value, f"{cls._tag_name(element)}.{name}"
        )
        if minimum is not None and number < minimum:
            raise DigParseError(
                f"{cls._tag_name(element)}.{name} muss mindestens "
                f"{minimum} sein"
            )
        if maximum is not None and number > maximum:
            raise DigParseError(
                f"{cls._tag_name(element)}.{name} darf höchstens "
                f"{maximum} sein"
            )
        return number

    @classmethod
    def _enum_attr(
        cls,
        element: ET.Element,
        name: str,
        *,
        default: int,
        valid_values: Iterable[int],
        doc: Document,
    ) -> int:
        number = cls._int_attr(element, name, default=default)
        if number not in set(valid_values):
            cls._warn(
                doc,
                f"Unbekannter Enumwert {number} in "
                f"{cls._tag_name(element)}.{name}; {default} wird verwendet.",
                lossy=True,
            )
            return default
        return number

    @staticmethod
    def _parse_int_value(value: str, context: str) -> int:
        value = value.strip()
        if not _XML_INTEGER.fullmatch(value):
            raise DigParseError(
                f"Ungültige Ganzzahl in {context}: {value!r}"
            )
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise DigParseError(
                f"Ungültige Ganzzahl in {context}: {value!r}"
            ) from exc

    @classmethod
    def _bool_attr(
        cls,
        element: ET.Element,
        name: str,
        *,
        aliases: tuple[str, ...] = (),
        default: bool,
    ) -> bool:
        value = cls._attribute(element, name, aliases=aliases)
        if value is None:
            return default
        normalised = value.strip().casefold()
        if normalised in ("true", "1", "yes"):
            return True
        if normalised in ("false", "0", "no"):
            return False
        raise DigParseError(
            f"Ungültiger Bool-Wert in {cls._tag_name(element)}.{name}: "
            f"{value!r}"
        )

    @staticmethod
    def _format_bool(value: bool) -> str:
        return "True" if value else "False"

    @staticmethod
    def _format_number(value: float, context: str) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Ungültige Zahl für {context}: {value!r}") from exc
        if not math.isfinite(number):
            raise ValueError(f"Nicht-endliche Zahl für {context}: {value!r}")
        # repr(float) liefert seit Python 3.1 die kürzeste Dezimaldarstellung,
        # die exakt wieder zum selben IEEE-754-Wert eingelesen wird. Das
        # bisherige .15g verlor bei vielen gültigen doubles messbare Bits.
        text = repr(number)
        return text[:-2] if text.endswith(".0") else text

    @staticmethod
    def _validated_int(
        value: int,
        context: str,
        *,
        minimum: Optional[int] = None,
        maximum: Optional[int] = None,
    ) -> int:
        if isinstance(value, bool):
            raise ValueError(f"Ungültige Ganzzahl für {context}: {value!r}")
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Ungültige Ganzzahl für {context}: {value!r}"
            ) from exc
        if number != value:
            raise ValueError(f"Ungültige Ganzzahl für {context}: {value!r}")
        if minimum is not None and number < minimum:
            raise ValueError(f"{context} muss mindestens {minimum} sein")
        if maximum is not None and number > maximum:
            raise ValueError(f"{context} darf höchstens {maximum} sein")
        return number

    @staticmethod
    def _normalised_filter_value(value: float, context: str) -> float:
        number = float(value)
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise ValueError(f"{context} muss zwischen 0 und 1 liegen")
        return number

    @staticmethod
    def _warn(doc: Document, message: str, *, lossy: bool = False) -> None:
        if message not in doc.read_warnings:
            doc.read_warnings.append(message)
        doc.read_error = "\n".join(doc.read_warnings)
        if lossy:
            doc.successful_read = False

    def _initial_identifier_value(
        self, curves: Iterable[ET.Element], doc: Document
    ) -> int:
        suffix_floor = 0
        explicit_indices: list[int] = []
        for curve in curves:
            points_container = self._first_child(curve, TAG_CURVE_POINTS)
            source = points_container if points_container is not None else curve
            for point in self._children(source, TAG_POINT):
                index_text = point.get(TAG_IDENTIFIER_INDEX)
                if index_text is not None:
                    try:
                        index = self._parse_int_value(
                            index_text, f"{TAG_POINT}.{TAG_IDENTIFIER_INDEX}"
                        )
                    except DigParseError as exc:
                        self._warn(doc, str(exc), lossy=True)
                    else:
                        if index < 0:
                            self._warn(
                                doc,
                                f"{TAG_POINT}.{TAG_IDENTIFIER_INDEX} darf "
                                "nicht negativ sein.",
                                lossy=True,
                            )
                        else:
                            explicit_indices.append(index)
                identifier = self._attribute(
                    point, TAG_IDENTIFIER, aliases=(LEGACY_IDENTIFIER,)
                )
                suffix = self._identifier_suffix(identifier or "")
                if suffix is not None:
                    suffix_floor = max(suffix_floor, suffix + 1)

        distinct_indices = set(explicit_indices)
        if len(distinct_indices) > 1:
            self._warn(
                doc,
                "Punkt-Index ist als globaler Zähler nicht in allen Punkten "
                f"gleich: {sorted(distinct_indices)}.",
                lossy=True,
            )
        explicit_floor = max(explicit_indices, default=0)
        if explicit_indices and explicit_floor < suffix_floor:
            self._warn(
                doc,
                f"Globaler Punkt-Index {explicit_floor} liegt unter dem "
                f"benötigten nächsten Identifier {suffix_floor}.",
                lossy=True,
            )
        return max(explicit_floor, suffix_floor)

    def _unique_identifier(
        self,
        point: ET.Element,
        curve_name: str,
        doc: Document,
    ) -> str:
        identifier = (
            self._attribute(
                point, TAG_IDENTIFIER, aliases=(LEGACY_IDENTIFIER,)
            )
            or ""
        )
        if identifier and identifier not in self._seen_identifiers:
            self._seen_identifiers.add(identifier)
            return identifier
        if identifier:
            self._warn(
                doc,
                f"Doppelter Punkt-Identifier {identifier!r} wurde ersetzt.",
                lossy=True,
            )
        while True:
            candidate = make_identifier(curve_name)
            if candidate not in self._seen_identifiers:
                self._seen_identifiers.add(candidate)
                return candidate

    @classmethod
    def _identifier_suffix(cls, identifier: str) -> Optional[int]:
        match = _IDENTIFIER_SUFFIX.search(identifier)
        return int(match.group(1)) if match else None

    def _sync_identifier_counter(self, coord_system) -> None:
        points = (
            coord_system.axes_curve.points()
            + coord_system.all_graph_points()
        )
        next_value = max(
            self._identifier_floor,
            max(
                (
                suffix + 1
                for point in points
                if (suffix := self._identifier_suffix(point.identifier))
                is not None
                ),
                default=0,
            ),
        )
        reset_identifier_counter(next_value)
