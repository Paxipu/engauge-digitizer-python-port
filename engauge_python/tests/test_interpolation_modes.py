from __future__ import annotations

import csv
import io
import os
import re
import sys
from pathlib import Path

import pytest


PYTHON_ROOT = Path(__file__).resolve().parents[1]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.curve_analyzer import CurveAnalyzer, FitStrategy  # noqa: E402
from core.export import Exporter  # noqa: E402
from core.models import (  # noqa: E402
    CoordScale,
    Document,
    ExportInterpolationMethod,
    ModelCurveStyle,
    ModelExport,
    Point,
)
from fileio.dig_parser import DigParser  # noqa: E402
from gui.dialogs import DataValuesDialog, ExportDialog  # noqa: E402


class _IdentityTransform:
    is_defined = True

    @staticmethod
    def screen_to_graph(screen_x: float, screen_y: float):
        return float(screen_x), float(screen_y)

    @staticmethod
    def graph_to_screen(graph_x: float, graph_y: float):
        return float(graph_x), float(graph_y)


class _NanoXTransform:
    """Loest x-Abstaende bis 1e-12 Graph-Einheiten pro Pixel auf."""

    is_defined = True
    scale = 1e12

    @classmethod
    def screen_to_graph(cls, screen_x: float, screen_y: float):
        return float(screen_x) / cls.scale, float(screen_y)

    @classmethod
    def graph_to_screen(cls, graph_x: float, graph_y: float):
        return float(graph_x) * cls.scale, float(graph_y)


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def _add_points(
    document: Document,
    curve_name: str,
    points: list[tuple[float, float]],
):
    curve = document.coord_system.graph_curves.get(curve_name)
    if curve is None:
        curve = document.coord_system.add_graph_curve(curve_name)
    for ordinal, point in enumerate(points):
        curve.add_point(
            Point.make_graph_point(curve_name, point, ordinal)
        )
    return curve


def _number(value: object) -> float:
    return float(str(value).replace(",", "."))


def _rows_by_x(table) -> dict[float, list[object]]:
    return {_number(row[0]): row for row in table.rows}


def _numeric_csv_rows(text: str) -> list[list[str]]:
    rows = csv.reader(io.StringIO(text), delimiter=";")
    numeric: list[list[str]] = []
    for row in rows:
        if not row:
            continue
        try:
            _number(row[0])
        except ValueError:
            continue
        numeric.append(row)
    return numeric


def test_interpolation_model_defaults_are_linear_and_optional() -> None:
    model = ModelExport()

    assert not model.interpolate_on
    assert not model.interpolate_across_curves
    assert model.interpolation_method is ExportInterpolationMethod.LINEAR


def test_interpolation_settings_dig_roundtrip_and_legacy_fallback() -> None:
    parser = DigParser()
    document = Document()
    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 37
    model.interpolate_across_curves = True
    model.interpolation_method = ExportInterpolationMethod.FIT
    model.fit_strategy_value = FitStrategy.POLY_2.value

    serialized = parser.dumps(document)
    reloaded = parser.loads(serialized)

    assert 'PythonInterpolateOn="True"' in serialized
    assert 'PythonInterpolationMethod="fit"' in serialized
    assert 'PythonInterpolateAcrossCurves="True"' in serialized
    assert reloaded.model_export.interpolate_on
    assert reloaded.model_export.interpolate_count == 37
    assert reloaded.model_export.interpolate_across_curves
    assert (
        reloaded.model_export.interpolation_method
        is ExportInterpolationMethod.FIT
    )
    assert reloaded.model_export.fit_strategy_value == FitStrategy.POLY_2.value

    legacy_xml = re.sub(
        r' PythonInterpolationMethod="[^"]*"', "", serialized
    )
    legacy_xml = re.sub(
        r' PythonInterpolateAcrossCurves="[^"]*"', "", legacy_xml
    )
    legacy = parser.loads(legacy_xml)

    assert legacy.model_export.interpolate_on
    assert legacy.model_export.interpolate_count == 37
    assert not legacy.model_export.interpolate_across_curves
    assert (
        legacy.model_export.interpolation_method
        is ExportInterpolationMethod.LINEAR
    )


def test_export_dialog_enables_method_and_fit_strategy_only_when_needed(
    app,
) -> None:
    dialog = ExportDialog(ModelExport())

    assert not dialog._interp_cb.isChecked()
    assert not dialog._cross_curve_cb.isChecked()
    assert not dialog._interp_count.isEnabled()
    assert not dialog._interp_method_combo.isEnabled()
    assert not dialog._fit_strategy_combo.isEnabled()

    dialog._interp_cb.setChecked(True)
    app.processEvents()
    assert dialog._interp_count.isEnabled()
    assert dialog._interp_method_combo.isEnabled()
    assert not dialog._fit_strategy_combo.isEnabled()

    dialog._interp_cb.setChecked(False)
    dialog._cross_curve_cb.setChecked(True)
    app.processEvents()
    assert not dialog._interp_count.isEnabled()
    assert dialog._interp_method_combo.isEnabled()

    fit_index = dialog._interp_method_combo.findData(
        ExportInterpolationMethod.FIT
    )
    dialog._interp_method_combo.setCurrentIndex(fit_index)
    strategy_index = dialog._fit_strategy_combo.findData(
        FitStrategy.POLY_2.value
    )
    dialog._fit_strategy_combo.setCurrentIndex(strategy_index)
    app.processEvents()

    assert dialog._fit_strategy_combo.isEnabled()

    dialog._accept()
    result = dialog.get_model()
    assert not result.interpolate_on
    assert result.interpolate_across_curves
    assert result.interpolation_method is ExportInterpolationMethod.FIT
    assert result.fit_strategy_value == FitStrategy.POLY_2.value


def test_uniform_grid_is_linear_even_for_default_smooth_function_style() -> None:
    document = Document()
    first = _add_points(document, "Curve1", [(0, 0), (1, 10), (2, 0)])
    second = _add_points(document, "Curve2", [(1, 100), (3, 300)])
    assert first.curve_style is None
    assert second.curve_style is None

    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 7
    model.interpolation_method = ExportInterpolationMethod.LINEAR

    table = Exporter(document, _IdentityTransform()).build_display_table()
    rows = _rows_by_x(table)

    assert list(rows) == pytest.approx([0, 0.5, 1, 1.5, 2, 2.5, 3])
    assert _number(rows[0.5][1]) == pytest.approx(5)
    assert _number(rows[1.5][1]) == pytest.approx(5)
    assert rows[0][2] == ""
    assert rows[0.5][2] == ""
    assert rows[2.5][1] == ""
    assert rows[3][1] == ""
    assert _number(rows[2.5][2]) == pytest.approx(250)


def test_fit_interpolation_uses_poly2_but_preserves_measured_values() -> None:
    document = Document()
    measured = [(0, 0), (1, 2), (2, 4), (3, 10)]
    _add_points(document, "Curve1", measured)
    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 7
    model.interpolation_method = ExportInterpolationMethod.FIT
    model.fit_strategy_value = FitStrategy.POLY_2.value

    expected_fit = CurveAnalyzer().fit(
        [point[0] for point in measured],
        [point[1] for point in measured],
        FitStrategy.POLY_2,
    )
    table = Exporter(document, _IdentityTransform()).build_display_table()
    rows = _rows_by_x(table)

    for x_value in (0, 1, 2, 3):
        assert _number(rows[x_value][1]) == pytest.approx(
            dict(measured)[x_value]
        )
    for x_value in (0.5, 1.5, 2.5):
        assert _number(rows[x_value][1]) == pytest.approx(
            expected_fit.evaluate(x_value), rel=1e-6
        )
    assert _number(rows[0.5][1]) != pytest.approx(1.0)
    assert expected_fit.evaluate(1) != pytest.approx(dict(measured)[1])


def test_across_curve_union_fills_values_only_inside_each_curve_domain() -> None:
    document = Document()
    _add_points(document, "Curve1", [(0, 0), (2, 20)])
    _add_points(document, "Curve2", [(1, 100), (3, 300)])
    model = document.model_export
    model.interpolate_across_curves = True
    model.interpolation_method = ExportInterpolationMethod.LINEAR
    model.extrapolate_outside_endpoints = True

    table = Exporter(document, _IdentityTransform()).build_display_table()

    assert table.headers == ["x", "Curve1", "Curve2"]
    rows = _rows_by_x(table)
    assert list(rows) == pytest.approx([0, 1, 2, 3])
    assert [_number(value) for value in rows[1]] == pytest.approx(
        [1, 10, 100]
    )
    assert [_number(value) for value in rows[2]] == pytest.approx(
        [2, 20, 200]
    )
    assert rows[0][2] == ""
    assert rows[3][1] == ""


def test_uniform_grid_and_measured_x_union_are_merged_without_duplicates() -> None:
    document = Document()
    _add_points(document, "Curve1", [(0, 0), (2, 20)])
    _add_points(
        document,
        "Curve2",
        [(0.75, 75), (1.000000000001, 100), (2, 200)],
    )
    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 3
    model.interpolate_across_curves = True

    table = Exporter(document, _IdentityTransform()).build_display_table()
    x_values = [_number(row[0]) for row in table.rows]

    assert x_values == pytest.approx([0, 0.75, 1, 2])
    assert sum(x == pytest.approx(1) for x in x_values) == 1


def test_across_curve_union_keeps_distinct_nearby_measurements_exact() -> None:
    document = Document()
    first = document.coord_system.graph_curves["Curve1"]
    second = document.coord_system.add_graph_curve("Curve2")
    first.add_point(Point("Curve1", (0.0, 10), ordinal=0))
    first.add_point(Point("Curve1", (1e12, 20), ordinal=1))
    second.add_point(Point("Curve2", (50.0, 100), ordinal=0))
    second.add_point(Point("Curve2", (1e12, 200), ordinal=1))
    model = document.model_export
    model.interpolate_across_curves = True

    table = Exporter(document, _NanoXTransform()).build_display_table()
    rows = _rows_by_x(table)

    assert list(rows) == pytest.approx([0.0, 5e-11, 1.0])
    assert _number(rows[0.0][1]) == pytest.approx(10)
    assert rows[0.0][2] == ""
    assert _number(rows[5e-11][2]) == pytest.approx(100)
    assert _number(rows[5e-11][1]) == pytest.approx(10.0000000005)


def test_grid_merge_uses_ulp_precision_for_large_x_values() -> None:
    base = 1e12

    merged = Exporter(
        Document(), _IdentityTransform()
    )._merge_interpolation_x_values(
        [base, base + 1000, base + 2000],
        [base, base + 1050, base + 2000],
    )

    assert merged == [base, base + 1000, base + 1050, base + 2000]


def test_fit_across_curves_never_extrapolates() -> None:
    document = Document()
    _add_points(document, "Curve1", [(0, 0), (1, 1), (2, 4)])
    _add_points(document, "Curve2", [(-1, 5), (0.5, 6), (3, 7)])
    model = document.model_export
    model.interpolate_across_curves = True
    model.interpolation_method = ExportInterpolationMethod.FIT
    model.fit_strategy_value = FitStrategy.POLY_2.value

    table = Exporter(document, _IdentityTransform()).build_display_table()
    rows = _rows_by_x(table)

    assert rows[-1.0][1] == ""
    assert rows[3.0][1] == ""
    assert rows[0.0][2] != ""
    assert rows[2.0][2] != ""


def test_uniform_grid_uses_geometric_spacing_on_log_x_axis() -> None:
    document = Document()
    document.model_coords.scale_x_theta = CoordScale.LOG
    _add_points(document, "Curve1", [(1, 0), (100, 2)])
    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 3

    table = Exporter(document, _IdentityTransform()).build_display_table()

    assert [_number(row[0]) for row in table.rows] == pytest.approx(
        [1, 10, 100]
    )
    assert _number(table.rows[1][1]) == pytest.approx(1)


def test_data_values_dialog_uses_export_table_and_describes_interpolation(
    app,
) -> None:
    document = Document()
    _add_points(document, "Curve1", [(0, 0), (1, 2), (2, 4), (3, 10)])
    _add_points(document, "Curve2", [(1, 10), (2, 20), (3, 30)])
    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 7
    model.interpolate_across_curves = True
    model.interpolation_method = ExportInterpolationMethod.FIT
    model.fit_strategy_value = FitStrategy.POLY_2.value

    exporter = Exporter(document, _IdentityTransform())
    expected = exporter.build_display_table()
    dialog = DataValuesDialog(document, _IdentityTransform())
    dialog._curve_combo.setCurrentIndex(0)
    app.processEvents()

    assert dialog._headers == [str(value) for value in expected.headers]
    assert dialog._rows == [
        [str(value) for value in row] for row in expected.rows
    ]
    assert "per Fit (poly2)" in dialog._format_label.text()
    assert "Abgleich aller gemessenen Kurven-x-Werte" in (
        dialog._format_label.text()
    )
    assert "keine Extrapolation" in dialog._format_label.text()

    dialog._copy_all()
    assert QApplication.clipboard().text() == Exporter.serialize_table(
        expected, model
    )


def test_fit_export_maps_keep_shared_x_alignment_and_outer_blanks() -> None:
    document = Document()
    _add_points(document, "Curve1", [(0, 0), (2, 20)])
    _add_points(document, "Curve2", [(1, 100), (3, 300)])
    first_fit = CurveAnalyzer().fit([0, 2], [0, 20], FitStrategy.POLY_1)
    second_fit = CurveAnalyzer().fit(
        [1, 3], [100, 300], FitStrategy.POLY_1
    )
    model = document.model_export
    model.interpolate_across_curves = True
    model.interpolation_method = ExportInterpolationMethod.LINEAR
    model.fit_on = True
    model.fit_include_residuals = True

    exported = Exporter(document, _IdentityTransform()).to_string(
        fit_result_map={"first-result": first_fit, "second-result": second_fit},
        fit_curve_map={
            "first-result": "Curve1",
            "second-result": "Curve2",
        },
    )
    rows = _numeric_csv_rows(exported)

    assert len(rows) == 4
    assert all(len(row) == 8 for row in rows)
    assert [_number(row[0]) for row in rows] == pytest.approx([0, 1, 2, 3])
    assert [_number(row[4]) for row in rows] == pytest.approx([0, 1, 2, 3])
    assert rows[0][5:] == ["", "", ""]
    assert rows[-1][1:4] == ["", "", ""]
    assert _number(rows[1][1]) == pytest.approx(10)
    assert _number(rows[1][5]) == pytest.approx(100)


def test_fit_export_omits_grid_rows_outside_every_curve_domain() -> None:
    document = Document()
    _add_points(document, "Curve1", [(0, 0), (1, 1)])
    _add_points(document, "Curve2", [(3, 3), (4, 4)])
    first_fit = CurveAnalyzer().fit([0, 1], [0, 1], FitStrategy.POLY_1)
    second_fit = CurveAnalyzer().fit([3, 4], [3, 4], FitStrategy.POLY_1)
    model = document.model_export
    model.interpolate_on = True
    model.interpolate_count = 5
    model.fit_on = True

    exporter = Exporter(document, _IdentityTransform())
    exported = exporter.to_string(
        fit_result_map={"first": first_fit, "second": second_fit},
        fit_curve_map={"first": "Curve1", "second": "Curve2"},
    )
    csv_x_values = [_number(row[0]) for row in _numeric_csv_rows(exported)]
    displayed_x_values = [
        _number(row[0]) for row in exporter.build_display_table().rows
    ]

    assert csv_x_values == displayed_x_values == [0, 1, 3, 4]


def test_across_curve_interpolation_does_not_reorder_relation_curves() -> None:
    document = Document()
    first = _add_points(document, "Curve1", [(3, 30), (1, 10), (2, 20)])
    second = _add_points(document, "Relation2", [(8, 80), (5, 50)])
    first.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "3"}
    )
    second.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "3"}
    )
    model = document.model_export
    model.points_selection_relations = 1
    model.interpolate_across_curves = True

    table = Exporter(document, _IdentityTransform()).build_display_table()

    assert table.headers == ["x", "Curve1", "x", "Relation2"]
    assert [_number(row[0]) for row in table.rows] == pytest.approx([3, 1, 2])
    assert [_number(row[2]) for row in table.rows[:2]] == pytest.approx([8, 5])
    assert table.rows[2][2:] == ["", ""]
