from __future__ import annotations

import base64
import copy
import random
import struct
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest


PYTHON_ROOT = Path(__file__).resolve().parents[1]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from core.models import (  # noqa: E402
    AXIS_CURVE_NAME,
    ColorFilterMode,
    CoordUnitsPolarTheta,
    Document,
    DocumentAxesPointsRequired,
    ExportDelimiter,
    Point,
    reset_identifier_counter,
)
from fileio.dig_parser import (  # noqa: E402
    QIMAGE_STREAM_PREFIX,
    DigParseError,
    DigParser,
)
import fileio.dig_parser as dig_parser_module  # noqa: E402


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _minimal_document(
    *,
    axes_required: str = "0",
    curve_name: str = "Measured",
    point_attributes: str = (
        'Identifier="Measured&#9;point&#9;1" Ordinal="1" '
        'IsAxisPoint="False" IsXOnly="False" Index="2"'
    ),
    screen_x: str = "4",
) -> str:
    return f"""<Document VersionNumber="13.0" AxesPointsRequired="{axes_required}">
  <Image Width="0" Height="0"/>
  <CoordSystem>
    <CurvesGraphs>
      <Curve CurveName="{curve_name}">
        <CurvePoints>
          <Point {point_attributes}>
            <PositionScreen X="{screen_x}" Y="5"/>
          </Point>
        </CurvePoints>
      </Curve>
    </CurvesGraphs>
  </CoordSystem>
</Document>
"""


def _curve_elements_by_name(root: ET.Element) -> dict[str, ET.Element]:
    return {
        curve.get("CurveName"): curve
        for curve in root.findall(".//Curve")
    }


def _document_with_all_leaf_models() -> ET.Element:
    root = ET.fromstring(_minimal_document())
    coord = root.find("CoordSystem")
    root.find(".//CurvesGraphs/Curve/CurvePoints/Point").set("Index", "3")
    coords = ET.Element(
        "Coords",
        {"UnitsTheta": "0", "UnitsThetaString": "Degrees (DDD.DDDDD)"},
    )
    coord.insert(0, coords)

    graph_curve = coord.find("./CurvesGraphs/Curve")
    graph_curve.insert(0, ET.Element("ColorFilter", {"Mode": "2"}))
    style = ET.Element("CurveStyle", {"CurveName": "Measured"})
    ET.SubElement(style, "LineStyle", {"Width": "1"})
    ET.SubElement(style, "PointStyle", {"Radius": "5"})
    graph_curve.insert(1, style)

    axis_curve = ET.fromstring(
        """<Curve CurveName="Axes">
  <CurvePoints>
    <Point Identifier="Axes&#9;point&#9;2" Ordinal="0"
           IsAxisPoint="True" IsXOnly="False" Index="3">
      <PositionScreen X="1" Y="2"/>
      <PositionGraph X="3" Y="4"/>
    </Point>
  </CurvePoints>
</Curve>"""
    )
    coord.insert(1, axis_curve)
    coord.insert(2, ET.Element("Export"))
    coord.insert(3, ET.Element("GridRemoval"))
    coord.insert(4, ET.Element("Segments"))
    return root


def _element_signature(element: ET.Element) -> tuple:
    return (
        element.tag,
        tuple(sorted(element.attrib.items())),
        (element.text or "").strip(),
        tuple(_element_signature(child) for child in list(element)),
    )


def test_file_load_records_canonical_source_path(tmp_path: Path) -> None:
    source = tmp_path / "source.dig"
    source.write_text(_minimal_document(), encoding="utf-8")

    document = DigParser().load(source)

    assert document.source_path == str(source.resolve())


@pytest.mark.parametrize(
    ("serialized", "expected"),
    [
        ("0", DocumentAxesPointsRequired.REQUIRED_3),
        ("1", DocumentAxesPointsRequired.REQUIRED_4),
        ("2", DocumentAxesPointsRequired.REQUIRED_2),
        ("3", DocumentAxesPointsRequired.REQUIRED_3),
        ("4", DocumentAxesPointsRequired.REQUIRED_4),
    ],
)
def test_axes_mode_supports_native_and_legacy_values(
    serialized: str,
    expected: DocumentAxesPointsRequired,
) -> None:
    document = DigParser().loads(
        _minimal_document(axes_required=serialized)
    )
    assert document.coord_system.axes_points_required is expected


def test_loads_native_engauge_attributes_and_qimage_prefix() -> None:
    encoded_image = base64.b64encode(
        QIMAGE_STREAM_PREFIX + PNG_BYTES
    ).decode("ascii")
    xml = f"""<Document VersionNumber="13.0" AxesPointsRequired="1">
  <Image Width="1" Height="1"><![CDATA[{encoded_image}]]></Image>
  <CoordSystem>
    <Coords Type="1" TypeString="Polar" Coords="2.5"
            ScaleXTheta="0" ScaleXThetaString="Linear"
            ScaleYRadius="1" ScaleYRadiusString="Log"
            UnitsX="0" UnitsY="0" UnitsTheta="5" UnitsRadius="0"
            UnitsDate="3" UnitsTime="2"/>
    <Export PointsSelectionFunctions="2" PointsIntervalFunctions="17.5"
            PointsIntervalUnitsFunctions="1" PointsSelectionRelations="0"
            PointsIntervalRelations="9" PointsIntervalUnitsRelations="1"
            LayoutFunctions="1" Delimiter="3" Header="2" XLabel="theta">
      <CurveNamesNotExported>
        <CurveNameNotExported CurveNameNotSupportedName="Hidden"/>
      </CurveNamesNotExported>
    </Export>
    <GridRemoval Stable="True" DefinedGridLines="True" CloseDistance="3"
                 CoordDisableX="0" CountX="3" StartX="1" StepX="2" StopX="5"
                 CoordDisableY="0" CountY="2" StartY="4" StepY="3" StopY="7"/>
    <Segments PointSeparation="25" MinLength="2" FillCorners="True"
              LineWidthActive="5" LineWidthInactive="2"
              LineColor="4" InactiveOpacity="40"/>
    <Curve CurveName="Axes">
      <CurvePoints>
        <Point Identifier="Axes&#9;point&#9;1" Ordinal="1"
               IsAxisPoint="True" IsXOnly="False" Index="8">
          <PositionScreen X="10" Y="20"/>
          <PositionGraph X="0" Y="1"/>
        </Point>
      </CurvePoints>
    </Curve>
    <CurvesGraphs>
      <Curve CurveName="Measured">
        <ColorFilter CurveName="Measured" Mode="2"
                     IntensityLow="10" IntensityHigh="90"
                     ForegroundLow="0" ForegroundHigh="10"
                     HueLow="180" HueHigh="360"
                     SaturationLow="50" SaturationHigh="100"
                     ValueLow="0" ValueHigh="50"/>
        <CurvePoints>
          <Point Identifier="Measured&#9;point&#9;2" Ordinal="7"
                 IsAxisPoint="False" IsXOnly="False" Index="8">
            <PositionScreen X="30" Y="40"/>
          </Point>
        </CurvePoints>
      </Curve>
    </CurvesGraphs>
  </CoordSystem>
</Document>
"""

    document = DigParser().loads(xml)

    assert document.image_data == PNG_BYTES
    assert (document.image_width, document.image_height) == (1, 1)
    assert document.curve_names() == ["Measured"]
    assert (
        document.coord_system.axes_points_required
        is DocumentAxesPointsRequired.REQUIRED_4
    )
    assert document.model_coords.is_polar()
    assert document.model_coords.is_log_y()
    assert document.model_coords.origin_radius == pytest.approx(2.5)
    assert (
        document.model_coords.units_theta
        is CoordUnitsPolarTheta.RADIANS
    )
    assert document.model_export.delimiter is ExportDelimiter.SEMICOLON
    assert document.model_export.header_style == 2
    # Native Engauge-Intervallmodi werden verlustfrei aufbewahrt, lösen aber
    # nicht die anders definierte, anzahlbasierte Python-Interpolation aus.
    assert document.model_export.points_selection_functions == 2
    assert not document.model_export.interpolate_on
    assert document.model_export.curve_names_not_exported == ["Hidden"]
    assert document.model_grid_removal.remove_grid
    assert document.model_grid_removal.stop_x == pytest.approx(5)
    assert document.model_segments.fill_corners
    assert document.model_segments.line_width_active == pytest.approx(5)
    assert document.model_color_filter.mode is ColorFilterMode.INTENSITY
    assert document.model_color_filter.low == pytest.approx(0.1)
    assert document.model_color_filter.high == pytest.approx(0.9)


def test_writer_emits_native_required_fields_cdata_and_roundtrips(
    tmp_path: Path,
) -> None:
    reset_identifier_counter()
    document = Document()
    document.image_data = PNG_BYTES
    document.image_width = 1
    document.image_height = 1
    document.coord_system.axes_points_required = (
        DocumentAxesPointsRequired.REQUIRED_4
    )
    document.model_coords.units_theta = CoordUnitsPolarTheta.RADIANS
    document.model_export.delimiter = ExportDelimiter.TAB
    document.model_export.interpolate_on = True
    document.model_export.interpolate_count = 31
    document.model_export.fit_on = True
    document.model_export.fit_strategy_value = "polynomial"
    document.model_export.fit_eval_count = 55
    document.model_export.curve_names_not_exported = ["Hidden"]
    document.model_grid_removal.remove_grid = True
    document.model_grid_removal.count_x = 3
    document.model_grid_removal.start_x = 1
    document.model_grid_removal.step_x = 2
    document.model_segments.fill_corners = True
    document.model_color_filter.mode = ColorFilterMode.HUE
    document.model_color_filter.low = 0.8
    document.model_color_filter.high = 0.1

    document.coord_system.axes_curve.add_point(
        Point.make_axis_point(
            AXIS_CURVE_NAME, (10, 20), (1, 2), ordinal=3
        )
    )
    document.coord_system.graph_curves.clear()
    curve = document.coord_system.add_graph_curve("Measured")
    graph_point = Point.make_graph_point("Measured", (30, 40), ordinal=7)
    graph_point.pos_graph = (999, 999)  # Darf nicht persistent werden.
    curve.add_point(graph_point)

    parser = DigParser()
    output = tmp_path / "roundtrip.dig"
    parser.save(document, output)
    xml = output.read_text(encoding="utf-8")
    assert "<![CDATA[" in xml
    assert not list(tmp_path.glob("*.tmp"))

    root = ET.fromstring(xml)
    assert root.get("AxesPointsRequired") == "1"
    payload = base64.b64decode(root.find("Image").text, validate=True)
    assert payload == QIMAGE_STREAM_PREFIX + PNG_BYTES

    coords = root.find("./CoordSystem/Coords")
    assert {
        "Type", "Coords", "ScaleXTheta", "ScaleYRadius", "UnitsX",
        "UnitsY", "UnitsTheta", "UnitsRadius", "UnitsDate", "UnitsTime",
    } <= set(coords.attrib)
    export = root.find("./CoordSystem/Export")
    assert {
        "PointsSelectionFunctions", "PointsIntervalFunctions",
        "PointsIntervalUnitsFunctions", "PointsSelectionRelations",
        "PointsIntervalRelations", "PointsIntervalUnitsRelations",
        "LayoutFunctions", "Delimiter", "Header", "XLabel",
    } <= set(export.attrib)

    points = root.findall(".//Point")
    assert points
    assert all("Identifier" in point.attrib for point in points)
    assert all("Index" in point.attrib for point in points)
    assert all("PointIdentifier" not in point.attrib for point in points)
    graph_xml_point = root.find(
        "./CoordSystem/CurvesGraphs/Curve/CurvePoints/Point"
    )
    assert graph_xml_point.find("PositionGraph") is None

    reloaded = parser.load(output)
    assert reloaded.image_data == PNG_BYTES
    assert reloaded.curve_names() == ["Measured"]
    assert reloaded.model_export.interpolate_count == 31
    assert reloaded.model_export.interpolate_on
    assert reloaded.model_export.fit_on
    assert reloaded.model_export.fit_eval_count == 55
    assert reloaded.model_color_filter.low == pytest.approx(0.8)
    assert reloaded.model_color_filter.high == pytest.approx(0.1)
    assert reloaded.coord_system.graph_curves["Measured"].next_ordinal() == 8

    new_point = Point.make_graph_point("Measured", (1, 1), ordinal=8)
    existing = {
        point.identifier
        for point in (
            reloaded.coord_system.axes_curve.points()
            + reloaded.coord_system.all_graph_points()
        )
    }
    assert new_point.identifier not in existing


def test_legacy_python_attributes_and_raw_image_are_supported() -> None:
    encoded_image = base64.b64encode(PNG_BYTES).decode("ascii")
    xml = f"""<Document VersionNumber="13" AxesPointsRequired="4">
  <Image Width="1" Height="1">{encoded_image}</Image>
  <CoordSystem>
    <Coords TypeString="Polar" OriginRadius="3"
            ScaleXThetaString="Log" ScaleYRadiusString="Linear"
            UnitsThetaString="Turns"/>
    <CurvesGraphs>
      <Curve CurveName="Legacy">
        <CurvePoints>
          <Point PointIdentifier="Legacy&#9;4" PointOrdinal="9"
                 PointIsAxisPoint="False" PointIsXOnly="False">
            <PositionScreen X="1" Y="2"/>
          </Point>
        </CurvePoints>
      </Curve>
    </CurvesGraphs>
  </CoordSystem>
</Document>
"""
    document = DigParser().loads(xml)

    assert document.image_data == PNG_BYTES
    assert document.curve_names() == ["Legacy"]
    assert "Curve1" not in document.curve_names()
    assert (
        document.coord_system.axes_points_required
        is DocumentAxesPointsRequired.REQUIRED_4
    )
    assert document.model_coords.origin_radius == pytest.approx(3)
    assert document.model_coords.is_log_x()
    assert document.model_coords.units_theta is CoordUnitsPolarTheta.TURNS
    point = document.coord_system.graph_curves["Legacy"].points()[0]
    assert point.identifier == "Legacy\t4"
    assert point.ordinal == pytest.approx(9)


def test_duplicate_identifiers_are_replaced_and_counter_is_synchronised() -> None:
    duplicate = (
        'Identifier="Measured&#9;point&#9;2" Ordinal="1" '
        'IsAxisPoint="False" IsXOnly="False" Index="10"'
    )
    xml = _minimal_document(point_attributes=duplicate).replace(
        "</CurvePoints>",
        f"""          <Point {duplicate}>
            <PositionScreen X="6" Y="7"/>
          </Point>
        </CurvePoints>""",
    )
    document = DigParser().loads(xml)
    curve = document.coord_system.graph_curves["Measured"]
    identifiers = [point.identifier for point in curve.points()]
    assert len(identifiers) == len(set(identifiers)) == 2
    assert document.read_warnings
    assert not document.successful_read
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)

    next_point = Point.make_graph_point(
        "Measured", (8, 9), curve.next_ordinal()
    )
    # Index=10 setzt den Zähler auf 10; der Ersatz verbraucht 10, der nächste
    # reguläre Punkt erhält daher 11.
    assert next_point.identifier.endswith("\t11")
    with pytest.raises(ValueError, match="Doppelter Punkt-Identifier"):
        curve.add_point(curve.points()[0])


def test_replaced_unknown_semantic_value_blocks_lossy_save() -> None:
    xml = _minimal_document(axes_required="99")
    document = DigParser().loads(xml)

    assert not document.successful_read
    assert document.read_warnings
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


def test_curve_names_preserve_whitespace_and_duplicates_are_rejected() -> None:
    document = DigParser().loads(
        _minimal_document(curve_name=" Measured ")
    )
    assert document.curve_names() == [" Measured "]

    root = ET.fromstring(_minimal_document())
    graphs = root.find("./CoordSystem/CurvesGraphs")
    graphs.append(ET.fromstring(ET.tostring(graphs.find("Curve"))))
    with pytest.raises(DigParseError, match="Doppelter Kurvenname"):
        DigParser().loads(ET.tostring(root, encoding="unicode"))


def test_multiple_coordinate_systems_load_only_first_and_blocks_save(
    tmp_path: Path,
) -> None:
    first = _minimal_document(curve_name="First")
    first_coord = ET.fromstring(first).find("CoordSystem")
    second_coord = ET.fromstring(
        _minimal_document(curve_name="Second")
    ).find("CoordSystem")
    root = ET.Element(
        "Document",
        {"VersionNumber": "13.0", "AxesPointsRequired": "0"},
    )
    ET.SubElement(root, "Image", {"Width": "0", "Height": "0"})
    root.extend([first_coord, second_coord])

    document = DigParser().loads(ET.tostring(root, encoding="unicode"))
    assert document.curve_names() == ["First"]
    assert not document.successful_read
    assert "nur das erste" in document.read_error
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().save(document, tmp_path / "must-not-save.dig")
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)
    assert not (tmp_path / "must-not-save.dig").exists()


@pytest.mark.parametrize(
    "xml",
    [
        "<WrongRoot/>",
        (
            '<Document VersionNumber="13" AxesPointsRequired="0">'
            '<Image Width="1" Height="1">***</Image>'
            "</Document>"
        ),
        _minimal_document(screen_x="NaN"),
    ],
)
def test_invalid_root_base64_and_nonfinite_numbers_raise(xml: str) -> None:
    with pytest.raises(DigParseError):
        DigParser().loads(xml)


def test_per_curve_filters_preserve_all_native_attributes(
    tmp_path: Path,
) -> None:
    source_path = (
        PYTHON_ROOT.parent / "test" /
        "export_only_all_curves_on_same_line.dig"
    )
    parser = DigParser()
    document = parser.load(source_path)

    curve1 = document.coord_system.graph_curves["Curve1"]
    curve2 = document.coord_system.graph_curves["Curve2"]
    curve3 = document.coord_system.graph_curves["Curve3"]
    assert curve1.color_filter.low == pytest.approx(204 / 360)
    assert curve2.color_filter.low == pytest.approx(7 / 360)
    assert curve3.color_filter.high == pytest.approx(59 / 360)

    # Die bestehende GUI-API zeigt weiterhin auf den Filter der Auswahl.
    assert document.model_color_filter is curve1.color_filter
    document.coord_system.selected_curve_name = "Curve2"
    assert document.model_color_filter is curve2.color_filter
    document.model_color_filter.low = 0.05
    assert curve2.color_filter.low == pytest.approx(0.05)
    assert curve1.color_filter.low == pytest.approx(204 / 360)

    # Für den unveränderten Fixture-Roundtrip wieder Originalwert setzen.
    curve2.color_filter.low = 7 / 360
    output = tmp_path / "filters.dig"
    parser.save(document, output)

    source_curves = _curve_elements_by_name(ET.parse(source_path).getroot())
    saved_curves = _curve_elements_by_name(ET.parse(output).getroot())
    for name, source_curve in source_curves.items():
        source_filter = source_curve.find("ColorFilter")
        saved_filter = saved_curves[name].find("ColorFilter")
        assert source_filter is not None
        assert saved_filter is not None
        for attribute, value in source_filter.attrib.items():
            assert saved_filter.get(attribute) == value


def test_curve_styles_and_connect_as_roundtrip_real_fixture(
    tmp_path: Path,
) -> None:
    source_path = PYTHON_ROOT.parent / "test" / "export_relations_intervals.dig"
    parser = DigParser()
    document = parser.load(source_path)

    for name in ("without bend", "with bend"):
        style = document.coord_system.graph_curves[name].curve_style
        assert style is not None
        assert style.line_style_attributes["ConnectAs"] == "3"
        assert style.line_style_attributes["ConnectAsString"] == "RelationStraight"

    output = tmp_path / "styles.dig"
    parser.save(document, output)
    source_curves = _curve_elements_by_name(ET.parse(source_path).getroot())
    saved_curves = _curve_elements_by_name(ET.parse(output).getroot())
    for name, source_curve in source_curves.items():
        source_style = source_curve.find("CurveStyle")
        saved_style = saved_curves[name].find("CurveStyle")
        assert source_style is not None
        assert saved_style is not None
        assert _element_signature(saved_style) == _element_signature(source_style)


def test_unknown_models_root_children_and_units_roundtrip(
    tmp_path: Path,
) -> None:
    parser = DigParser()
    source_path = PYTHON_ROOT.parent / "test" / "version13_1.dig"
    output = tmp_path / "unknown-models.dig"
    parser.save(parser.load(source_path), output)

    source_root = ET.parse(source_path).getroot()
    saved_root = ET.parse(output).getroot()
    assert [child.tag for child in saved_root] == [
        child.tag for child in source_root
    ]
    source_coord = source_root.find("CoordSystem")
    saved_coord = saved_root.find("CoordSystem")
    assert source_coord is not None
    assert saved_coord is not None
    assert [child.tag for child in saved_coord] == [
        child.tag for child in source_coord
    ]
    for tag in (
        "General",
        "DigitizeCurve",
        "AxesChecker",
        "GridDisplay",
        "Guidelines",
        "PointMatch",
    ):
        assert _element_signature(saved_coord.find(tag)) == _element_signature(
            source_coord.find(tag)
        )
    assert _element_signature(saved_root.find("LoadViews")) == _element_signature(
        source_root.find("LoadViews")
    )

    units_source = PYTHON_ROOT.parent / "test" / "time_2000_years.dig"
    units_output = tmp_path / "units.dig"
    document = parser.load(units_source)
    assert document.model_coords.units_x == 3
    assert document.model_coords.units_x_string == "Date/Time"
    parser.save(document, units_output)
    original_coords = ET.parse(units_source).getroot().find(
        "./CoordSystem/Coords"
    )
    saved_coords = ET.parse(units_output).getroot().find(
        "./CoordSystem/Coords"
    )
    for name in (
        "UnitsX", "UnitsXString", "UnitsY", "UnitsYString",
        "UnitsRadius", "UnitsRadiusString", "UnitsDate",
        "UnitsDateString", "UnitsTime", "UnitsTimeString",
    ):
        assert saved_coords.get(name) == original_coords.get(name)


def test_error_report_unwraps_direct_document_and_preserves_models(
    tmp_path: Path,
) -> None:
    source_path = PYTHON_ROOT.parent / "test" / "cartesian_linear_linear.xml"
    parser = DigParser()
    document = parser.load(source_path)
    assert (document.image_width, document.image_height) == (640, 622)
    assert document.image_data

    output = tmp_path / "from-error-report.dig"
    parser.save(document, output)
    root = ET.parse(output).getroot()
    assert root.tag == "Document"
    assert root.find("./CoordSystem/General") is not None
    assert root.find("./CoordSystem/DigitizeCurve") is not None


def test_future_version_and_binary_legacy_are_rejected(
    tmp_path: Path,
) -> None:
    for version in ("13.9", "99"):
        future = _minimal_document().replace(
            'VersionNumber="13.0"', f'VersionNumber="{version}"'
        )
        with pytest.raises(DigParseError, match="neuer"):
            DigParser().loads(future)

    binary = tmp_path / "version5.dig"
    binary.write_bytes(b"\x00\x00\xca\xfe" + b"legacy")
    with pytest.raises(DigParseError, match="Altformat vor Version 6"):
        DigParser().load(binary)


@pytest.mark.parametrize("fixture_name", ["endpoints.dig", "version13_1.dig"])
def test_known_models_keep_unmodelled_native_attributes(
    fixture_name: str,
    tmp_path: Path,
) -> None:
    source_path = PYTHON_ROOT.parent / "test" / fixture_name
    parser = DigParser()
    document = parser.load(source_path)

    # Modellierte Änderungen müssen das Raw-Overlay weiterhin überstimmen.
    document.model_export.x_label = "edited-x"
    document.model_segments.min_length = 3.5
    output = tmp_path / fixture_name
    parser.save(document, output)

    source_coord = ET.parse(source_path).getroot().find("CoordSystem")
    saved_coord = ET.parse(output).getroot().find("CoordSystem")
    for tag in ("Coords", "Export", "GridRemoval", "Segments"):
        source_element = source_coord.find(tag)
        saved_element = saved_coord.find(tag)
        assert set(source_element.attrib) <= set(saved_element.attrib)

    saved_export = saved_coord.find("Export")
    saved_segments = saved_coord.find("Segments")
    assert saved_export.get("XLabel") == "edited-x"
    assert float(saved_segments.get("MinLength")) == pytest.approx(3.5)

    if fixture_name == "endpoints.dig":
        for name in (
            "EndpointsEvenlySpaced",
            "EndpointsEvenlySpacedString",
            "EndpointsFirstCurve",
            "EndpointsFirstCurveString",
            "EndpointsGridLines",
            "EndpointsGridLinesString",
        ):
            expected = "Omit" if name.endswith("String") else "0"
            assert saved_export.get(name) == expected
        assert saved_segments.get("LineWidth") == "4"
        assert saved_segments.get("LineColorString") == "Green"
    else:
        assert saved_segments.get("InactiveColor") == "2"
        assert saved_segments.get("LineWidth") == "4"
        assert saved_segments.get("LineColorString") == "Green"


def test_global_identifier_floor_survives_fixture_roundtrip() -> None:
    source = PYTHON_ROOT.parent / "test" / "export.multiple.periods.dig"
    parser = DigParser()
    document = parser.load(source)
    assert document.identifier_index_floor == 329

    root = ET.fromstring(parser.dumps(document))
    assert {point.get("Index") for point in root.findall(".//Point")} == {"329"}


def test_hue_filter_integer_threshold_does_not_round_down() -> None:
    xml = _minimal_document().replace(
        "<CurvePoints>",
        '<ColorFilter Mode="1" HueLow="115" HueHigh="211"/>'
        "<CurvePoints>",
    )
    root = ET.fromstring(DigParser().dumps(DigParser().loads(xml)))
    color_filter = root.find("./CoordSystem/CurvesGraphs/Curve/ColorFilter")
    assert color_filter.get("HueLow") == "115"
    assert color_filter.get("HueHigh") == "211"


def test_nested_unknown_curve_structure_is_not_duplicated_or_writable() -> None:
    source_root = ET.fromstring(_minimal_document())
    curve = source_root.find("./CoordSystem/CurvesGraphs/Curve")
    coord = source_root.find("CoordSystem")
    extension = ET.SubElement(coord, "UnknownCurveWrapper")
    extension.append(ET.fromstring(ET.tostring(curve, encoding="unicode")))

    document = DigParser().loads(
        ET.tostring(source_root, encoding="unicode")
    )
    assert document.curve_names() == ["Measured"]
    assert not document.successful_read
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


def test_cdata_placeholder_text_in_extension_remains_unchanged() -> None:
    sentinel = "__ENGAUGE_PYTHON_IMAGE_CDATA__"
    encoded = base64.b64encode(QIMAGE_STREAM_PREFIX + PNG_BYTES).decode("ascii")
    xml = _minimal_document().replace(
        '<Image Width="0" Height="0"/>',
        f"<Extension>{sentinel}</Extension>"
        f'<Image Width="1" Height="1">{encoded}</Image>',
    )

    root = ET.fromstring(DigParser().dumps(DigParser().loads(xml)))
    assert root.findtext("Extension") == sentinel
    assert base64.b64decode(root.findtext("Image")) == (
        QIMAGE_STREAM_PREFIX + PNG_BYTES
    )


@pytest.mark.parametrize(
    ("xpath", "mutation"),
    [
        ("./Image", "attribute"),
        ("./CoordSystem/Coords", "child"),
        (
            "./CoordSystem/CurvesGraphs/Curve/ColorFilter",
            "attribute",
        ),
        (
            "./CoordSystem/CurvesGraphs/Curve/CurveStyle/LineStyle",
            "child",
        ),
        (
            "./CoordSystem/CurvesGraphs/Curve/CurveStyle/PointStyle",
            "attribute",
        ),
        (
            "./CoordSystem/CurvesGraphs/Curve/CurvePoints",
            "attribute",
        ),
        (
            "./CoordSystem/CurvesGraphs/Curve/CurvePoints/Point",
            "attribute",
        ),
        (
            "./CoordSystem/CurvesGraphs/Curve/CurvePoints/Point/PositionScreen",
            "child",
        ),
        (
            "./CoordSystem/Curve/CurvePoints/Point/PositionGraph",
            "attribute",
        ),
    ],
)
def test_unknown_leaf_extensions_block_lossy_save(
    xpath: str,
    mutation: str,
) -> None:
    root = _document_with_all_leaf_models()
    target = root.find(xpath)
    assert target is not None
    if mutation == "attribute":
        target.set("FutureExtension", "kept-by-future-engauge")
    else:
        ET.SubElement(target, "FutureExtension").text = "future payload"

    document = DigParser().loads(ET.tostring(root, encoding="unicode"))
    assert not document.successful_read
    assert "XML-Erweiterung" in document.read_error
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


@pytest.mark.parametrize(
    ("unit", "canonical"),
    [
        (CoordUnitsPolarTheta.DEGREES, "Degrees (DDD.DDDDD)"),
        (
            CoordUnitsPolarTheta.DEGREES_MINUTES,
            "Degrees Minutes (DDD\N{DEGREE SIGN} MM.MMM\N{PRIME})",
        ),
        (
            CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS,
            "Degrees Minutes Seconds (DDD\N{DEGREE SIGN} MM\N{PRIME} "
            "SS.S\N{DOUBLE PRIME})",
        ),
        (
            CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS_NSEW,
            "Degrees Minutes Seconds (DDD\N{DEGREE SIGN} MM\N{PRIME} "
            "SS.S\N{DOUBLE PRIME} NSEW)",
        ),
        (CoordUnitsPolarTheta.GRADIANS, "Gradians"),
        (CoordUnitsPolarTheta.RADIANS, "Radians"),
        (CoordUnitsPolarTheta.TURNS, "Turns"),
    ],
)
def test_theta_writer_uses_cpp_canonical_strings(
    unit: CoordUnitsPolarTheta,
    canonical: str,
) -> None:
    document = Document()
    document.model_coords.units_theta = unit
    coords = ET.fromstring(DigParser().dumps(document)).find(
        "./CoordSystem/Coords"
    )
    assert coords.get("UnitsThetaString") == canonical


def test_theta_string_is_preserved_until_unit_changes() -> None:
    root = ET.fromstring(_minimal_document())
    coord = root.find("CoordSystem")
    coord.insert(
        0,
        ET.Element(
            "Coords",
            {
                "UnitsTheta": "0",
                "UnitsThetaString": "Degrees (legacy spelling)",
            },
        ),
    )
    parser = DigParser()
    document = parser.loads(ET.tostring(root, encoding="unicode"))
    assert document.model_coords.units_theta_string == (
        "Degrees (legacy spelling)"
    )

    saved_coords = ET.fromstring(parser.dumps(document)).find(
        "./CoordSystem/Coords"
    )
    assert saved_coords.get("UnitsThetaString") == "Degrees (legacy spelling)"

    document.model_coords.units_theta = (
        CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS
    )
    changed_coords = ET.fromstring(parser.dumps(document)).find(
        "./CoordSystem/Coords"
    )
    assert changed_coords.get("UnitsThetaString") == (
        "Degrees Minutes Seconds (DDD\N{DEGREE SIGN} MM\N{PRIME} "
        "SS.S\N{DOUBLE PRIME})"
    )


@pytest.mark.parametrize(
    ("xml_name", "model_name", "fallback"),
    [
        ("Delimiter", "delimiter", ExportDelimiter.COMMA),
        ("PointsSelectionFunctions", "points_selection_functions", 3),
        (
            "PointsIntervalUnitsFunctions",
            "points_interval_units_functions",
            1,
        ),
        ("PointsSelectionRelations", "points_selection_relations", 0),
        (
            "PointsIntervalUnitsRelations",
            "points_interval_units_relations",
            1,
        ),
        ("LayoutFunctions", "layout_functions", 0),
        ("Header", "header_style", 1),
    ],
)
def test_invalid_export_enums_use_safe_fallback_and_block_save(
    xml_name: str,
    model_name: str,
    fallback: object,
) -> None:
    root = ET.fromstring(_minimal_document())
    coord = root.find("CoordSystem")
    coord.insert(0, ET.Element("Export", {xml_name: "99"}))

    document = DigParser().loads(ET.tostring(root, encoding="unicode"))
    assert getattr(document.model_export, model_name) == fallback
    assert not document.successful_read
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


def test_curve_rename_updates_all_style_and_filter_child_names() -> None:
    root = _document_with_all_leaf_models()
    style = root.find("./CoordSystem/CurvesGraphs/Curve/CurveStyle")
    style.find("LineStyle").set("CurveName", "Measured")
    style.find("PointStyle").set("CurveName", "Measured")

    parser = DigParser()
    document = parser.loads(ET.tostring(root, encoding="unicode"))
    curve = document.coord_system.graph_curves.pop("Measured")
    curve.name = "Renamed"
    document.coord_system.graph_curves["Renamed"] = curve

    saved = ET.fromstring(parser.dumps(document))
    saved_curve = saved.find("./CoordSystem/CurvesGraphs/Curve")
    assert saved_curve.get("CurveName") == "Renamed"
    for xpath in (
        "ColorFilter",
        "CurveStyle",
        "CurveStyle/LineStyle",
        "CurveStyle/PointStyle",
    ):
        assert saved_curve.find(xpath).get("CurveName") == "Renamed"


def test_native_doctype_comments_pi_names_and_missing_ordinal_roundtrip() -> None:
    xml = """<!DOCTYPE engauge>
<Document VersionNumber="13" AxesPointsRequired="0">
  <!--keep this comment--><?engauge-test keep-this-pi?>
  <Image Width="0" Height="0"/>
  <CoordSystem>
    <Export><CurveNamesNotExported>
      <CurveNameNotExported CurveNameNotSupportedName="  spaced curve  "/>
    </CurveNamesNotExported></Export>
    <CurvesGraphs><Curve CurveName="C"><CurvePoints>
      <Point Identifier="  spaced identifier  " Index="0"
             IsAxisPoint="False"><PositionScreen X="0" Y="0"/></Point>
    </CurvePoints></Curve></CurvesGraphs>
  </CoordSystem>
</Document>"""
    parser = DigParser()
    document = parser.loads(xml)
    point = document.coord_system.graph_curves["C"].points()[0]
    assert point.identifier == "  spaced identifier  "
    assert not point.ordinal_explicit
    assert document.model_export.curve_names_not_exported == [
        "  spaced curve  "
    ]

    output = parser.dumps(document)
    assert output.startswith("<!DOCTYPE engauge>\n")
    assert "<!--keep this comment-->" in output
    assert "<?engauge-test keep-this-pi?>" in output
    root = ET.fromstring(output)
    saved_point = root.find(".//CurvesGraphs/Curve/CurvePoints/Point")
    assert saved_point.get("Identifier") == "  spaced identifier  "
    assert "Ordinal" not in saved_point.attrib
    assert parser.loads(output).successful_read


@pytest.mark.parametrize(
    "prefix",
    [
        "<!DOCTYPE other>",
        '<!DOCTYPE engauge SYSTEM "https://example.invalid/engauge.dtd">',
        "<!--outside-root-->",
        "<?outside-root data?>",
    ],
)
def test_unsupported_xml_envelopes_are_rejected(prefix: str) -> None:
    with pytest.raises(DigParseError):
        DigParser().loads(prefix + _minimal_document())


@pytest.mark.parametrize(
    "xpath",
    [
        "./CoordSystem/Export",
        "./CoordSystem/Export/CurveNamesNotExported",
        "./CoordSystem/Export/CurveNamesNotExported/CurveNameNotExported",
        "./CoordSystem/GridRemoval",
        "./CoordSystem/Segments",
    ],
)
def test_unmodelled_children_in_remaining_known_models_block_save(
    xpath: str,
) -> None:
    root = ET.fromstring(_minimal_document())
    coord = root.find("CoordSystem")
    export = ET.Element("Export")
    excluded = ET.SubElement(export, "CurveNamesNotExported")
    ET.SubElement(
        excluded,
        "CurveNameNotExported",
        {"CurveNameNotSupportedName": "C"},
    )
    coord.insert(0, export)
    coord.insert(1, ET.Element("GridRemoval"))
    coord.insert(2, ET.Element("Segments"))
    target = root.find(xpath)
    ET.SubElement(target, "FutureExtension", {"Payload": "must-not-vanish"})

    document = DigParser().loads(ET.tostring(root, encoding="unicode"))
    assert not document.successful_read
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


@pytest.mark.parametrize(
    "xpath",
    [
        "./Image",
        "./CoordSystem/Coords",
        "./CoordSystem/Export",
        "./CoordSystem/GridRemoval",
        "./CoordSystem/Segments",
        "./CoordSystem/CurvesGraphs",
        "./CoordSystem/CurvesGraphs/Curve/ColorFilter",
        "./CoordSystem/CurvesGraphs/Curve/CurveStyle",
        "./CoordSystem/CurvesGraphs/Curve/CurveStyle/LineStyle",
        "./CoordSystem/CurvesGraphs/Curve/CurveStyle/PointStyle",
        "./CoordSystem/CurvesGraphs/Curve/CurvePoints",
    ],
)
def test_duplicate_singleton_elements_block_save(xpath: str) -> None:
    root = _document_with_all_leaf_models()
    target = root.find(xpath)
    parent = next(element for element in root.iter() if target in list(element))
    parent.append(copy.deepcopy(target))

    document = DigParser().loads(ET.tostring(root, encoding="unicode"))
    assert not document.successful_read
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


def test_random_finite_double_values_roundtrip_bit_exactly() -> None:
    rng = random.Random(0xE11A6E)
    values = [0.0, -0.0, 5e-324, sys.float_info.max]
    while len(values) < 260:
        value = struct.unpack(">d", rng.getrandbits(64).to_bytes(8, "big"))[0]
        if value == value and abs(value) != float("inf"):
            values.append(value)

    reset_identifier_counter()
    document = Document()
    curve = document.coord_system.graph_curves["Curve1"]
    for ordinal, value in enumerate(values):
        curve.add_point(
            Point.make_graph_point("Curve1", (value, value), ordinal)
        )

    reloaded = DigParser().loads(DigParser().dumps(document))
    actual = [
        point.pos_screen[0]
        for point in reloaded.coord_system.graph_curves["Curve1"].points()
    ]
    assert [struct.pack(">d", value) for value in actual] == [
        struct.pack(">d", value) for value in values
    ]


@pytest.mark.parametrize(
    "replacement",
    [
        '<PositionScreen X="1_000" Y="5"/>',
        '<PositionScreen X="\N{ARABIC-INDIC DIGIT ONE}" Y="5"/>',
    ],
)
def test_non_ascii_or_python_only_number_syntax_is_rejected(
    replacement: str,
) -> None:
    xml = _minimal_document().replace(
        '<PositionScreen X="4" Y="5"/>', replacement
    )
    with pytest.raises(DigParseError, match="Ungültige Zahl"):
        DigParser().loads(xml)


def test_python_only_integer_syntax_is_rejected() -> None:
    xml = _minimal_document().replace(
        "<CurvesGraphs>", '<Coords UnitsX="1_000"/><CurvesGraphs>'
    )
    with pytest.raises(DigParseError, match="Ungültige Ganzzahl"):
        DigParser().loads(xml)


def test_fractional_native_filter_threshold_is_rejected() -> None:
    xml = _minimal_document().replace(
        "<CurvePoints>",
        '<ColorFilter Mode="1" HueLow="1.5" HueHigh="2"/>'
        "<CurvePoints>",
    )
    with pytest.raises(DigParseError, match="Ganzzahl"):
        DigParser().loads(xml)


def test_inconsistent_axis_and_child_curve_names_block_save() -> None:
    root = _document_with_all_leaf_models()
    point = root.find(".//CurvesGraphs/Curve/CurvePoints/Point")
    point.set("IsAxisPoint", "True")
    color_filter = root.find(".//CurvesGraphs/Curve/ColorFilter")
    color_filter.set("CurveName", "Other")

    document = DigParser().loads(ET.tostring(root, encoding="unicode"))
    assert not document.successful_read
    assert "widerspricht" in document.read_error
    assert "verweist auf Kurve" in document.read_error
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


def test_writer_rejects_duplicate_identifiers_across_curves() -> None:
    document = Document()
    first = document.coord_system.graph_curves["Curve1"]
    second = document.coord_system.add_graph_curve("Curve2")
    first.add_point(Point("Curve1", (0, 0), identifier="same", ordinal=0))
    second.add_point(Point("Curve2", (1, 1), identifier="same", ordinal=0))

    with pytest.raises(ValueError, match="Doppelter Punkt-Identifier"):
        DigParser().dumps(document)


def test_nested_extension_point_is_preserved_but_not_imported_as_curve_data() -> None:
    root = ET.fromstring(_minimal_document())
    curve = root.find("./CoordSystem/CurvesGraphs/Curve")
    curve.remove(curve.find("CurvePoints"))
    extension = ET.SubElement(curve, "FuturePointMetadata")
    extension.append(
        ET.fromstring(
            """<Point Identifier="metadata-only" Index="999"
                       IsAxisPoint="False">
              <PositionScreen X="100" Y="200"/>
            </Point>"""
        )
    )

    parser = DigParser()
    document = parser.loads(ET.tostring(root, encoding="unicode"))
    assert document.successful_read
    assert not document.coord_system.graph_curves["Measured"].points()
    output = parser.dumps(document)
    assert "metadata-only" in output
    assert not parser.loads(output).coord_system.graph_curves["Measured"].points()


def test_namespace_on_known_model_blocks_lossy_save() -> None:
    xml = _minimal_document().replace(
        "<CurvesGraphs>",
        '<future:Coords xmlns:future="urn:future" Type="1"/><CurvesGraphs>',
    )
    document = DigParser().loads(xml)
    assert not document.successful_read
    assert "XML-Namensräume" in document.read_error
    with pytest.raises(DigParseError, match="Datenverlust"):
        DigParser().dumps(document)


def test_atomic_save_failure_keeps_target_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "atomic.dig"
    target.write_bytes(b"original-content")
    document = Document()
    document.source_path = "before-save"

    def fail_replace(source: str, destination: str) -> None:
        raise OSError(f"simulated replace failure: {source} -> {destination}")

    monkeypatch.setattr(dig_parser_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        DigParser().save(document, target)

    assert target.read_bytes() == b"original-content"
    assert document.source_path == "before-save"
    assert not list(tmp_path.glob(".atomic.dig.*.tmp"))


def test_all_real_dig_fixtures_have_stable_safety_outcomes() -> None:
    parser = DigParser()
    fixture_root = PYTHON_ROOT.parent / "test"
    safe = blocked = rejected = 0
    for source in sorted(fixture_root.glob("*.dig")):
        try:
            document = parser.load(source)
        except DigParseError as exc:
            assert "Altformat vor Version 6" in str(exc)
            rejected += 1
            continue
        if not document.successful_read:
            assert "Koordinatensysteme" in document.read_error
            with pytest.raises(DigParseError, match="Datenverlust"):
                parser.dumps(document)
            blocked += 1
            continue

        reloaded = parser.loads(parser.dumps(document))
        assert reloaded.successful_read
        assert reloaded.image_data == document.image_data
        assert reloaded.curve_names() == document.curve_names()
        assert [
            (point.identifier, point.pos_screen, point.ordinal)
            for point in reloaded.coord_system.all_graph_points()
        ] == [
            (point.identifier, point.pos_screen, point.ordinal)
            for point in document.coord_system.all_graph_points()
        ]
        safe += 1

    assert (safe, blocked, rejected) == (36, 5, 3)
