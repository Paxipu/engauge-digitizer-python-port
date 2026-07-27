from __future__ import annotations

import csv
import io
import math
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


PYTHON_ROOT = Path(__file__).resolve().parents[1]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from core import point_match  # noqa: E402
from core.curve_analyzer import CurveAnalyzer, FitStrategy  # noqa: E402
from core.export import Exporter  # noqa: E402
from core.filter_image import ColorFilter, GridRemoval, get_intensity  # noqa: E402
from core.models import (  # noqa: E402
    AXIS_CURVE_NAME,
    ColorFilterMode,
    CoordScale,
    Document,
    DocumentAxesPointsRequired,
    ModelColorFilter,
    ModelCoords,
    ModelCurveStyle,
    ModelGridRemoval,
    ModelSegments,
    Point,
)
from fileio.dig_parser import DigParseError, DigParser  # noqa: E402
from core.segment import Segment, SegmentFactory  # noqa: E402
from core.spline import Spline  # noqa: E402
from core.transform import Transformation, TransformError  # noqa: E402


def _axis_point(screen, graph, *, x_only=False, ordinal=0):
    return Point.make_axis_point(
        AXIS_CURVE_NAME, screen, graph, ordinal, is_x_only=x_only
    )


def _two_axis_transform() -> Transformation:
    transform = Transformation()
    transform.update_from_axis_points(
        [
            _axis_point((0, 0), (0, 0), ordinal=0),
            _axis_point((10, 0), (10, 0), ordinal=1),
        ],
        ModelCoords(),
        DocumentAxesPointsRequired.REQUIRED_2,
    )
    return transform


def _export_rows(document: Document, exported: str) -> list[list[str]]:
    """Liest einen Export mit dem im Dokument eingestellten Feldtrenner."""
    return list(csv.reader(
        io.StringIO(exported),
        delimiter=document.model_export.delimiter.value,
    ))


def _export_float(value: str) -> float:
    """Parst sowohl deutsche Dezimalkommas als auch Dezimalpunkte."""
    return float(value.replace(",", "."))


def test_two_axis_transform_adds_perpendicular_calibration() -> None:
    transform = _two_axis_transform()

    assert transform.is_defined
    assert transform.screen_to_graph(5, -3) == pytest.approx((5, 3))
    assert transform.graph_to_screen(5, 3) == pytest.approx((5, -3))


def test_four_axis_transform_uses_intersection_and_log_interpolation() -> None:
    points = [
        _axis_point((2, 10), (1, 999), x_only=True, ordinal=0),
        _axis_point((8, 10), (100, 999), x_only=True, ordinal=1),
        _axis_point((5, 4), (999, 1), ordinal=2),
        _axis_point((5, 16), (999, 100), ordinal=3),
    ]
    coords = ModelCoords(
        scale_x_theta=CoordScale.LOG,
        scale_y_radius=CoordScale.LOG,
    )
    transform = Transformation()
    transform.update_from_axis_points(
        points, coords, DocumentAxesPointsRequired.REQUIRED_4
    )

    assert transform.is_defined
    assert transform.screen_to_graph(5, 10) == pytest.approx((10, 10))
    assert transform.graph_to_screen(10, 10) == pytest.approx((5, 10))


def test_transform_rejects_nonfinite_inputs_and_clears_old_matrix() -> None:
    transform = _two_axis_transform()
    transform.update_from_axis_points(
        [
            _axis_point((0, 0), (0, 0)),
            _axis_point((math.nan, 0), (10, 0)),
        ],
        ModelCoords(),
        DocumentAxesPointsRequired.REQUIRED_2,
    )

    assert not transform.is_defined
    with pytest.raises(TransformError):
        transform.screen_to_graph(0, 0)


def test_public_transform_wraps_numeric_overflow() -> None:
    transform = Transformation()
    transform.update_from_axis_points(
        [
            _axis_point((0, 0), (1, 0), ordinal=0),
            _axis_point((1, 0), (math.e, 0), ordinal=1),
            _axis_point((0, -1), (1, 1), ordinal=2),
        ],
        ModelCoords(scale_x_theta=CoordScale.LOG),
        DocumentAxesPointsRequired.REQUIRED_3,
    )

    with pytest.raises(TransformError, match="Screen-zu-Graph"):
        transform.screen_to_graph(1e308, 0)


def test_export_is_rectangular_for_multiple_curves() -> None:
    document = Document()
    curve_one = document.coord_system.graph_curves["Curve1"]
    curve_two = document.coord_system.add_graph_curve("Curve2")
    curve_one.add_point(Point("Curve1", (1, -10), pos_graph=(999, 999), ordinal=0))
    curve_one.add_point(Point("Curve1", (2, -20), pos_graph=(999, 999), ordinal=1))
    curve_two.add_point(Point("Curve2", (3, -30), pos_graph=(999, 999), ordinal=0))

    exported = Exporter(document, _two_axis_transform()).to_string()
    rows = _export_rows(document, exported)

    assert rows[0] == ["x", "Curve1", "Curve2"]
    assert all(len(row) == 3 for row in rows)
    assert [_export_float(value) for value in rows[1][:2]] == pytest.approx([1, 10])
    assert rows[1][2] == ""
    assert [_export_float(value) for value in rows[2][:2]] == pytest.approx([2, 20])
    assert rows[2][2] == ""
    assert _export_float(rows[3][0]) == pytest.approx(3)
    assert rows[3][1] == ""
    assert _export_float(rows[3][2]) == pytest.approx(30)


def test_export_recomputes_stale_graph_coordinates_from_screen() -> None:
    document = Document()
    curve = document.coord_system.graph_curves["Curve1"]
    curve.add_point(Point("Curve1", (2, -3), pos_graph=(999, 999), ordinal=0))

    rows = _export_rows(
        document,
        Exporter(document, _two_axis_transform()).to_string(),
    )

    assert [_export_float(value) for value in rows[1]] == pytest.approx([2, 3])


def test_export_matches_version13_native_reference() -> None:
    source = PYTHON_ROOT.parent / "test" / "version13_1.dig"
    expected_path = PYTHON_ROOT.parent / "test" / "version13_1.csv_expected_1"
    document = DigParser().load(source)
    transform = Transformation()
    transform.update_from_axis_points(
        document.coord_system.all_axis_points(),
        document.model_coords,
        document.coord_system.axes_points_required,
    )

    actual = list(csv.reader(io.StringIO(
        Exporter(document, transform).to_string()
    )))
    with expected_path.open(encoding="utf-8", newline="") as stream:
        expected = list(csv.reader(stream))

    assert document.model_general.extra_precision == 1
    assert actual == expected


def test_supported_native_export_fixtures_match_exactly(monkeypatch) -> None:
    fixture_root = PYTHON_ROOT.parent / "test"
    parser = DigParser()
    checked: list[str] = []
    monkeypatch.setenv("TZ", "America/Los_Angeles")

    for source in sorted(fixture_root.glob("*.dig")):
        expected_path = fixture_root / f"{source.stem}.csv_expected_1"
        if not expected_path.exists() or source.stem.startswith("extract_image_only"):
            continue
        try:
            document = parser.load(source)
        except DigParseError:
            continue
        if not document.successful_read:
            continue
        transform = Transformation()
        transform.update_from_axis_points(
            document.coord_system.all_axis_points(),
            document.model_coords,
            document.coord_system.axes_points_required,
        )
        if not transform.is_defined:
            continue

        actual_lines = Exporter(document, transform).to_string().splitlines()
        expected_lines = expected_path.read_text(
            encoding="utf-8"
        ).splitlines()
        assert len(actual_lines) == len(expected_lines), source.name
        for actual_line, expected_line in zip(actual_lines, expected_lines):
            # Die C++-Regressionen markieren plattformabhängige Werte nahe
            # exakt Null mit XXX und vergleichen diese Zeilen bewusst nicht.
            if expected_line.startswith("XXX"):
                continue
            assert actual_line == expected_line, source.name
        checked.append(source.name)

    assert len(checked) == 30


def test_export_honors_connect_as_exclusions_headers_and_relations() -> None:
    document = Document()
    function = document.coord_system.graph_curves["Curve1"]
    excluded = document.coord_system.add_graph_curve("Excluded")
    relation = document.coord_system.add_graph_curve("Relation")
    skipped = document.coord_system.add_graph_curve("Skipped")
    relation.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "2"}
    )
    skipped.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "4"}
    )
    function.add_point(Point("Curve1", (0, 0), ordinal=0))
    function.add_point(Point("Curve1", (2, -2), ordinal=1))
    excluded.add_point(Point("Excluded", (1, -10), ordinal=0))
    relation.add_point(Point("Relation", (5, -50), ordinal=0))
    relation.add_point(Point("Relation", (4, -40), ordinal=1))
    skipped.add_point(Point("Skipped", (9, -90), ordinal=0))
    model = document.model_export
    model.curve_names_not_exported = ["Excluded"]
    model.points_selection_functions = 3
    model.points_selection_relations = 1
    model.header_style = 2
    model.x_label = "time"

    exported = Exporter(document, _two_axis_transform()).to_string()

    assert exported.startswith("# time;Curve1\n")
    assert "\n\n\n# time;Relation\n" in exported
    assert "Excluded" not in exported
    assert "Skipped" not in exported
    relation_rows = _export_rows(
        document,
        exported.split("# time;Relation\n", 1)[1],
    )
    assert [
        _export_float(value) for row in relation_rows for value in row
    ] == pytest.approx([5, 50, 4, 40])


def test_export_nonraw_interpolation_and_extrapolation_switch() -> None:
    document = Document()
    first = document.coord_system.graph_curves["Curve1"]
    second = document.coord_system.add_graph_curve("Curve2")
    first.add_point(Point("Curve1", (0, 0), ordinal=0))
    first.add_point(Point("Curve1", (2, -2), ordinal=1))
    second.add_point(Point("Curve2", (1, -10), ordinal=0))
    second.add_point(Point("Curve2", (3, -30), ordinal=1))
    model = document.model_export
    model.points_selection_functions = 0
    model.extrapolate_outside_endpoints = False

    rows = _export_rows(
        document,
        Exporter(document, _two_axis_transform()).to_string(),
    )

    assert rows[0] == ["x", "Curve1", "Curve2"]
    assert [_export_float(value) for value in rows[1][:2]] == pytest.approx([0, 0])
    assert rows[1][2] == ""
    assert [_export_float(value) for value in rows[2]] == pytest.approx([1, 1, 10])
    assert [_export_float(value) for value in rows[3]] == pytest.approx([2, 2, 20])
    assert _export_float(rows[4][0]) == pytest.approx(3)
    assert rows[4][1] == ""
    assert _export_float(rows[4][2]) == pytest.approx(30)

    model.extrapolate_outside_endpoints = True
    model.interpolate_on = True
    model.interpolate_count = 3
    interpolated = _export_rows(
        document,
        Exporter(document, _two_axis_transform()).to_string(),
    )
    assert len(interpolated) == 4
    assert [_export_float(row[0]) for row in interpolated[1:]] == pytest.approx(
        [0, 1.5, 3]
    )


def test_export_one_per_line_and_header_none() -> None:
    document = Document()
    first = document.coord_system.graph_curves["Curve1"]
    second = document.coord_system.add_graph_curve("Curve2")
    first.add_point(Point("Curve1", (0, 0), ordinal=0))
    second.add_point(Point("Curve2", (1, -1), ordinal=0))
    model = document.model_export
    model.layout_functions = 1
    model.header_style = 0

    blocks = Exporter(document, _two_axis_transform()).to_string().split("\n\n")
    assert len(blocks) == 2
    first_row = _export_rows(document, blocks[0])[0]
    second_row = _export_rows(document, blocks[1])[0]
    assert [_export_float(value) for value in first_row] == pytest.approx([0, 0])
    assert [_export_float(value) for value in second_row] == pytest.approx([1, 1])


def test_export_one_per_line_uses_shared_function_x_values() -> None:
    document = Document()
    first = document.coord_system.graph_curves["Curve1"]
    second = document.coord_system.add_graph_curve("Curve2")
    first.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "1"}
    )
    second.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "1"}
    )
    first.add_point(Point("Curve1", (0, 0), ordinal=0))
    first.add_point(Point("Curve1", (2, -2), ordinal=1))
    second.add_point(Point("Curve2", (1, -10), ordinal=0))
    second.add_point(Point("Curve2", (3, -30), ordinal=1))
    model = document.model_export
    model.points_selection_functions = 0
    model.layout_functions = 1

    blocks = Exporter(document, _two_axis_transform()).to_string().split("\n\n")
    first_rows = _export_rows(document, blocks[0])
    second_rows = _export_rows(document, blocks[1])

    assert [_export_float(row[0]) for row in first_rows[1:]] == pytest.approx(
        [0, 1, 2, 3]
    )
    assert [_export_float(row[0]) for row in second_rows[1:]] == pytest.approx(
        [0, 1, 2, 3]
    )


def test_periodic_screen_values_do_not_force_an_extra_endpoint() -> None:
    exporter = Exporter(Document(), _two_axis_transform())
    model = exporter._doc.model_export
    model.points_interval_units_functions = 1
    model.points_interval_functions = 10

    assert exporter._periodic_x_values(0, 25, model) == pytest.approx(
        [0, 10, 20]
    )


def test_relation_intervals_are_measured_in_screen_units() -> None:
    transform = Transformation()
    transform.update_from_axis_points(
        [
            _axis_point((0, 0), (0, 0), ordinal=0),
            _axis_point((100, 0), (10, 0), ordinal=1),
        ],
        ModelCoords(),
        DocumentAxesPointsRequired.REQUIRED_2,
    )
    document = Document()
    relation = document.coord_system.graph_curves["Curve1"]
    relation.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "3"}
    )
    relation.add_point(Point("Curve1", (0, 0), ordinal=0))
    relation.add_point(Point("Curve1", (100, 0), ordinal=1))
    model = document.model_export
    model.points_selection_relations = 0
    model.points_interval_units_relations = 1
    model.points_interval_relations = 10

    rows = _export_rows(document, Exporter(document, transform).to_string())

    assert len(rows) == 11
    assert [_export_float(row[0]) for row in rows[1:]] == pytest.approx(range(10))


def test_raw_function_x_values_merge_transform_roundoff() -> None:
    merged = Exporter._merge_nearby_values([1.0, 1.0 + 1e-12, 2.0])

    assert merged == pytest.approx([1.0, 2.0])
    assert Exporter._raw_value_at(
        [(1.0 + 1e-12, 7.0)], merged[0]
    ) == pytest.approx(7.0)


def test_export_formats_native_datetime_and_dms(monkeypatch) -> None:
    document = Document()
    document.model_coords.units_x = 3
    document.model_coords.units_date = 3
    document.model_coords.units_time = 2
    document.model_coords.units_y = 2
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    exporter = Exporter(document, _two_axis_transform())

    assert exporter._format_x(-2331163630.0108166) == (
        "1896/02/16 14:32:50"
    )
    assert exporter._format_y(-12.5) == "12° 30′ 0″ W"


def test_export_datetime_survives_unknown_zone_for_historical_value(
    monkeypatch,
) -> None:
    document = Document()
    document.model_coords.units_x = 3
    document.model_coords.units_date = 3
    document.model_coords.units_time = 2
    monkeypatch.setenv("TZ", "Invalid/Unknown_Zone")

    formatted = Exporter(document, _two_axis_transform())._format_x(
        -2331163630.0108166
    )

    assert formatted.startswith("1896/02/16 ")


def test_smooth_function_uses_cubic_spline_between_points() -> None:
    exporter = Exporter(Document(), _two_axis_transform())
    points = [(0, 0), (1, 1), (2, 0), (3, 1)]

    straight = exporter._evaluate_function(
        points, 0.5, extrapolate=False, smooth=False
    )
    smooth = exporter._evaluate_function(
        points, 0.5, extrapolate=False, smooth=True
    )

    assert straight == pytest.approx(0.5)
    assert smooth != pytest.approx(straight)


def test_export_fails_with_curve_and_point_context() -> None:
    document = Document()
    point = Point("Curve1", (math.inf, 0), ordinal=0)
    document.coord_system.graph_curves["Curve1"].add_point(point)

    with pytest.raises(
        TransformError,
        match=rf"Curve1.*{point.identifier.split(chr(9))[-1]}",
    ):
        Exporter(document, _two_axis_transform()).to_string()


def test_export_interpolation_is_x_monotone_without_overshoot() -> None:
    interpolated = Exporter._interpolate([(0, 0), (1, 1), (10, 2)], 9)
    xs = [point[0] for point in interpolated]
    ys = [point[1] for point in interpolated]

    assert xs == sorted(xs)
    assert xs[0] == 0
    assert xs[-1] == 10
    assert min(ys) >= 0
    assert max(ys) <= 2
    with pytest.raises(ValueError):
        Exporter._interpolate([(0, 0), (1, 1)], 1)


def test_fit_export_respects_fit_switch_and_evaluation_count() -> None:
    document = Document()
    curve = document.coord_system.graph_curves["Curve1"]
    curve.add_point(Point("Curve1", (0, 0), pos_graph=(999, 999), ordinal=0))
    curve.add_point(Point("Curve1", (10, -10), pos_graph=(999, 999), ordinal=1))
    fit = CurveAnalyzer().fit([0, 10], [0, 10], FitStrategy.POLY_1)
    exporter = Exporter(document, _two_axis_transform())

    document.model_export.fit_on = False
    without_fit = exporter.to_string(fit_result_map={"Curve1": fit})
    assert "# Fit" not in without_fit

    document.model_export.fit_on = True
    document.model_export.fit_eval_count = 5
    with_fit = exporter.to_string(fit_result_map={"Curve1": fit})
    numeric_rows = []
    for row in _export_rows(document, with_fit):
        try:
            _export_float(row[0])
        except (IndexError, ValueError):
            continue
        numeric_rows.append(row)

    assert "# Fit" in with_fit
    assert len(numeric_rows) == 5
    assert [_export_float(row[0]) for row in numeric_rows] == pytest.approx(
        [0, 2.5, 5, 7.5, 10]
    )

    document.model_export.fit_eval_count = 0
    document.model_export.curve_names_not_exported = ["Curve1"]
    assert exporter.to_string(fit_result_map={"Curve1": fit}) == ""
    document.model_export.curve_names_not_exported = []

    document.model_export.fit_eval_count = 1
    with pytest.raises(ValueError, match="0 oder mindestens 2"):
        exporter.to_string(fit_result_map={"Curve1": fit})


def test_segment_at_right_image_edge_is_finalized() -> None:
    mask = np.ones((1, 5), dtype=bool)
    model = ModelSegments(min_length=1, point_separation=1)

    segments = SegmentFactory().make_segments(mask, model)

    assert len(segments) == 1
    assert segments[0].all_points() == [(0.0, 0.0), (4.0, 0.0)]


def test_segment_rdp_respects_half_pixel_tolerance() -> None:
    segment = Segment(0, 0)
    model = ModelSegments(min_length=1, point_separation=1)
    for x in range(1, 101):
        segment.append_column(x, round(x * x / 250), model)
    original = segment.all_points()

    removed = segment.remove_unneeded_lines()
    simplified = segment.all_points()

    assert removed > 0
    for px, py in original:
        error = min(
            Segment._point_to_line_distance(px, py, *start, *stop)
            for start, stop in zip(simplified, simplified[1:])
        )
        assert error <= 0.5 + 1e-12


def test_segment_pixel_rounding_is_half_up() -> None:
    segment = Segment(0, 0)
    model = ModelSegments(
        min_length=1, point_separation=math.sqrt(5) / 2
    )
    segment.append_column(1, 2, model)

    assert segment.fill_points(model)[:2] == [(0, 0), (1, 1)]


@pytest.mark.parametrize(
    "t,xy",
    [
        ([0, 0], [(0, 0), (1, 1)]),
        ([0, math.nan], [(0, 0), (1, 1)]),
        ([0, 1], [(0, 0), (math.inf, 1)]),
    ],
)
def test_spline_rejects_invalid_support_points(t, xy) -> None:
    with pytest.raises(ValueError):
        Spline(t, xy)


def test_curve_analyzer_validates_data_and_model_complexity() -> None:
    analyzer = CurveAnalyzer()

    with pytest.raises(ValueError):
        analyzer.fit([0, 1], [0])
    with pytest.raises(ValueError):
        analyzer.fit([0, math.nan], [0, 1])
    with pytest.raises(ValueError):
        analyzer.fit([0, 1, 2], [0, 1, 4], FitStrategy.POLY_3)

    result = analyzer.fit([0, 1, 2, 3], [0, 1, 4, 9], FitStrategy.AUTO)
    assert result.quality.n_params < result.quality.n_points


def test_exponential_limit_fit_recovers_asymptote_and_is_used_by_auto() -> None:
    x_values = np.linspace(0.0, 5.0, 21)
    y_values = 12.0 - 9.0 * np.exp(-0.8 * x_values)
    analyzer = CurveAnalyzer()

    result = analyzer.fit(
        x_values, y_values, FitStrategy.EXPONENTIAL_LIMIT
    )
    automatic = analyzer.fit(x_values, y_values, FitStrategy.AUTO)

    assert result.coefficients == pytest.approx([-9.0, 0.8, 12.0])
    assert result.evaluate(2.2) == pytest.approx(
        12.0 - 9.0 * math.exp(-0.8 * 2.2)
    )
    assert result.quality.r_squared == pytest.approx(1.0)
    assert result.quality.n_params == 3
    assert "e^(" in result.formula
    assert automatic.chosen_strategy is FitStrategy.EXPONENTIAL_LIMIT


def test_hyperbolic_saturation_fit_recovers_parameters_and_is_used_by_auto() -> None:
    x_values = np.linspace(0.0, 12.0, 25)
    y_values = 1.5 + 8.0 * x_values / (2.2 + x_values)
    analyzer = CurveAnalyzer()

    result = analyzer.fit(
        x_values, y_values, FitStrategy.HYPERBOLIC_SATURATION
    )
    automatic = analyzer.fit(x_values, y_values, FitStrategy.AUTO)

    assert result.coefficients == pytest.approx([8.0, 2.2, 1.5])
    assert result.evaluate(2.2) == pytest.approx(5.5)
    assert result.quality.r_squared == pytest.approx(1.0)
    assert result.quality.n_params == 3
    assert automatic.chosen_strategy is FitStrategy.HYPERBOLIC_SATURATION

    with pytest.raises(ValueError, match="nichtnegative x-Werte"):
        analyzer.fit(
            [-1.0, 0.0, 1.0],
            [0.0, 1.0, 2.0],
            FitStrategy.HYPERBOLIC_SATURATION,
        )


def test_theil_sen_line_resists_a_large_outlier() -> None:
    x_values = np.arange(9.0)
    y_values = 2.0 * x_values + 1.0
    y_values[4] = 1000.0

    result = CurveAnalyzer().fit(x_values, y_values, FitStrategy.THEIL_SEN)

    assert result.coefficients == pytest.approx([2.0, 1.0])
    assert result.evaluate(20.0) == pytest.approx(41.0)
    assert result.quality.n_params == 2
    assert result.strategy is FitStrategy.THEIL_SEN


def test_theil_sen_bounds_quadratic_pair_work_for_dense_segment_curves(
    monkeypatch,
) -> None:
    import scipy.stats

    observed = {}

    def fake_theilslopes(y_values, x_values, method):
        observed["count"] = len(x_values)
        observed["method"] = method
        return type("Result", (), {"slope": 2.0, "intercept": 0.0})()

    monkeypatch.setattr(scipy.stats, "theilslopes", fake_theilslopes)
    x_values = np.linspace(0.0, 100.0, 5000)
    y_values = 2.0 * x_values + 1.0

    result = CurveAnalyzer().fit(x_values, y_values, FitStrategy.THEIL_SEN)

    assert observed == {
        "count": CurveAnalyzer.MAX_THEIL_SEN_POINTS,
        "method": "joint",
    }
    assert result.coefficients == pytest.approx([2.0, 1.0])
    assert result.quality.n_points == 5000


def test_new_analysis_methods_have_distinct_german_display_names() -> None:
    display_names = dict(FitStrategy.display_names())

    assert display_names[FitStrategy.EXPONENTIAL_LIMIT] == (
        "Exponential mit Grenzwert"
    )
    assert display_names[FitStrategy.HYPERBOLIC_SATURATION] == (
        "Hyperbolische Sättigung"
    )
    assert display_names[FitStrategy.THEIL_SEN] == (
        "Robuste Gerade (Theil–Sen)"
    )


def test_curve_quality_handles_constant_and_bad_predictions() -> None:
    analyzer = CurveAnalyzer()

    constant = analyzer._compute_quality(
        np.array([2.0, 2.0]), np.array([3.0, 3.0]), n_params=1
    )
    bad = analyzer._compute_quality(
        np.array([0.0, 1.0]), np.array([10.0, 10.0]), n_params=1
    )

    assert constant.r_squared == 0.0
    assert bad.r_squared < 0.0
    assert math.isfinite(constant.aic)


def test_curve_quality_is_scale_independent_for_small_values() -> None:
    quality = CurveAnalyzer()._compute_quality(
        np.array([0.0, 1e-8]), np.array([0.0, 0.0]), n_params=1
    )

    assert quality.r_squared == pytest.approx(-1.0)


def test_polynomial_fit_is_stable_for_large_x_offset() -> None:
    x_values = [1e16, 1e16 + 2.0, 1e16 + 4.0, 1e16 + 6.0]
    y_values = [0.0, 1.0, 2.0, 3.0]

    result = CurveAnalyzer().fit(x_values, y_values, FitStrategy.POLY_1)

    assert result.quality.r_squared == pytest.approx(1.0)
    assert [result.evaluate(x) for x in x_values] == pytest.approx(y_values)


def test_spline_preserves_very_small_parameter_scale() -> None:
    spline = Spline(
        [0.0, 1e-16, 2e-16, 3e-16],
        [(0.0, 0.0), (1.0, 1.0), (2.0, 0.0), (3.0, 1.0)],
    )

    values = [spline.interpolate(t)[1] for t in (0.5e-16, 1.5e-16, 2.5e-16)]
    assert values == pytest.approx([0.75, 0.5, 0.25])


def test_color_filter_uses_rgb_norm_and_excludes_background() -> None:
    assert get_intensity(255, 0, 0) == pytest.approx(1 / math.sqrt(3))
    pixels = np.full((3, 3, 3), 255, dtype=np.uint8)
    pixels[1, 1] = (255, 0, 0)
    image = Image.fromarray(pixels, "RGB")
    model = ModelColorFilter(
        mode=ColorFilterMode.INTENSITY, low=0.55, high=0.60
    )

    mask = ColorFilter(model).apply(image)

    assert mask[1, 1]
    assert not np.any(mask[[0, 2], :])
    assert not np.any(mask[:, [0, 2]])


def test_hsv_conversion_of_black_pixels_emits_no_warning() -> None:
    black = np.zeros((2, 2), dtype=np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        hue, saturation, value = ColorFilter._rgb_to_hsv_arrays(
            black, black, black
        )
    assert not np.any(hue)
    assert not np.any(saturation)
    assert not np.any(value)


def test_grid_removal_follows_rotated_graph_axis() -> None:
    transform = Transformation()
    transform.update_from_axis_points(
        [
            _axis_point((10, 10), (0, 0), ordinal=0),
            _axis_point((10, 20), (10, 0), ordinal=1),
            _axis_point((0, 10), (0, 10), ordinal=2),
        ],
        ModelCoords(),
        DocumentAxesPointsRequired.REQUIRED_3,
    )
    mask = np.ones((31, 31), dtype=bool)
    model = ModelGridRemoval(
        remove_grid=True,
        start_x=5,
        step_x=1,
        count_x=1,
        close_distance=3.0,
    )

    filtered = GridRemoval(model).apply(mask, transform, 31, 31)

    # Graph-X=5 ist in dieser Kalibrierung die horizontale Screen-Linie y=15.
    assert not np.any(filtered[14:17, :])
    assert filtered[5, 10]


def test_point_match_uses_linear_correlation_on_small_images() -> None:
    mask = np.zeros((20, 20), dtype=bool)
    for center_y, center_x in ((5, 5), (14, 14)):
        mask[center_y - 1:center_y + 2, center_x - 1:center_x + 2] = True
    sample = np.full((5, 5), point_match.PIXEL_OFF)
    sample[1:4, 1:4] = point_match.PIXEL_ON

    matches = point_match.find_points(sample, 2, 2, mask, [], 4)

    assert matches[:2] == [(5.0, 5.0), (14.0, 14.0)]


def test_point_match_collapses_a_flat_peak(monkeypatch) -> None:
    monkeypatch.setattr(
        point_match,
        "fftconvolve",
        lambda *args, **kwargs: np.full((4, 4), 25.0),
    )
    mask = np.zeros((4, 4), dtype=bool)
    sample = np.full((7, 7), point_match.PIXEL_OFF)

    matches = point_match.find_points(sample, 3, 3, mask, [], 2)

    assert matches == [(0.0, 0.0)]


def test_exporter_rejects_partial_documents() -> None:
    document = Document()
    document.successful_read = False
    document.read_error = "mehrere Koordinatensysteme"

    with pytest.raises(ValueError, match="unvollstaendige Daten"):
        Exporter(document, Transformation())


def test_export_cannot_overwrite_source_document(tmp_path) -> None:
    document = Document()
    source = tmp_path / "project.dig"
    DigParser().save(document, source)
    original = source.read_bytes()

    with pytest.raises(ValueError, match="Exportziel"):
        Exporter(document, _two_axis_transform()).to_file(source)

    assert source.read_bytes() == original


def test_failed_export_preserves_existing_target(tmp_path) -> None:
    transform = Transformation()
    transform.update_from_axis_points(
        [
            _axis_point((0, 0), (1, 0), ordinal=0),
            _axis_point((1, 0), (math.e, 0), ordinal=1),
            _axis_point((0, -1), (1, 1), ordinal=2),
        ],
        ModelCoords(scale_x_theta=CoordScale.LOG),
        DocumentAxesPointsRequired.REQUIRED_3,
    )
    document = Document()
    document.coord_system.graph_curves["Curve1"].add_point(
        Point.make_graph_point("Curve1", (1e308, 0), 0)
    )
    target = tmp_path / "existing.csv"
    target.write_text("unveraendert\n", encoding="utf-8")

    with pytest.raises(TransformError, match="konnte nicht transformiert"):
        Exporter(document, transform).to_file(target)

    assert target.read_text(encoding="utf-8") == "unveraendert\n"
