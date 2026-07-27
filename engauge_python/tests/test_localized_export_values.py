from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


PYTHON_ROOT = Path(__file__).resolve().parents[1]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.export import Exporter  # noqa: E402
from core.models import (  # noqa: E402
    Document,
    ExportDecimalSeparator,
    ExportDelimiter,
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


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def _mark_as_straight_function(curve) -> None:
    curve.curve_style = ModelCurveStyle(
        line_style_attributes={"ConnectAs": "1"}
    )


def test_model_export_defaults_to_german_excel_format() -> None:
    model = ModelExport()

    assert model.decimal_separator is ExportDecimalSeparator.COMMA
    assert model.delimiter is ExportDelimiter.SEMICOLON


def test_exporter_localizes_interpolated_function_table_side_by_side() -> None:
    document = Document()
    curve_one = document.coord_system.graph_curves["Curve1"]
    curve_two = document.coord_system.add_graph_curve("Curve2")
    _mark_as_straight_function(curve_one)
    _mark_as_straight_function(curve_two)

    curve_one.add_point(Point.make_graph_point("Curve1", (1.5, 10.25), 0))
    curve_one.add_point(Point.make_graph_point("Curve1", (3.5, 30.25), 1))
    curve_two.add_point(Point.make_graph_point("Curve2", (1.5, 100.5), 0))
    curve_two.add_point(Point.make_graph_point("Curve2", (3.5, 300.5), 1))

    document.model_export.interpolate_on = True
    document.model_export.interpolate_count = 3

    exported = Exporter(document, _IdentityTransform()).to_string()

    assert exported.splitlines() == [
        "x;Curve1;Curve2",
        "1,5;10,25;100,5",
        "2,5;20,25;200,5",
        "3,5;30,25;300,5",
    ]


def test_exporter_rejects_decimal_and_field_separator_collision() -> None:
    document = Document()
    invalid_model = ModelExport(
        decimal_separator=ExportDecimalSeparator.COMMA,
        delimiter=ExportDelimiter.COMMA,
    )

    with pytest.raises(ValueError, match="identisch"):
        Exporter(document, _IdentityTransform()).to_string(
            model=invalid_model
        )


def test_dig_roundtrip_preserves_decimal_separator_and_legacy_uses_point() -> None:
    parser = DigParser()
    document = Document()

    serialized = parser.dumps(document)
    reloaded = parser.loads(serialized)

    assert 'PythonDecimalSeparator=","' in serialized
    assert reloaded.model_export.decimal_separator is ExportDecimalSeparator.COMMA
    assert reloaded.model_export.delimiter is ExportDelimiter.SEMICOLON

    legacy = serialized.replace(' PythonDecimalSeparator=","', "")
    legacy_reloaded = parser.loads(legacy)

    assert (
        legacy_reloaded.model_export.decimal_separator
        is ExportDecimalSeparator.POINT
    )
    assert legacy_reloaded.model_export.delimiter is ExportDelimiter.SEMICOLON


def test_export_dialog_switches_to_semicolon_and_disables_comma_immediately(
    app,
) -> None:
    model = ModelExport(
        decimal_separator=ExportDecimalSeparator.POINT,
        delimiter=ExportDelimiter.COMMA,
    )
    dialog = ExportDialog(model)
    comma_index = dialog._delim_combo.findData(ExportDelimiter.COMMA)
    decimal_comma_index = dialog._decimal_combo.findData(
        ExportDecimalSeparator.COMMA
    )

    assert dialog._delim_combo.currentData() is ExportDelimiter.COMMA
    assert dialog._delim_combo.model().item(comma_index).isEnabled()

    dialog._decimal_combo.setCurrentIndex(decimal_comma_index)
    app.processEvents()

    assert dialog._delim_combo.currentData() is ExportDelimiter.SEMICOLON
    assert not dialog._delim_combo.model().item(comma_index).isEnabled()


def test_data_values_header_sort_is_numeric_and_copy_uses_visible_order(
    app,
) -> None:
    document = Document()
    curve = document.coord_system.graph_curves["Curve1"]
    _mark_as_straight_function(curve)
    for ordinal, value in enumerate((10.5, 2.5, 1.5)):
        curve.add_point(
            Point.make_graph_point("Curve1", (value, value), ordinal)
        )

    document.model_export.decimal_separator = ExportDecimalSeparator.COMMA
    document.model_export.delimiter = ExportDelimiter.SEMICOLON
    dialog = DataValuesDialog(document, _IdentityTransform())

    dialog._sort_by_column(0)
    assert [row[0] for row in dialog._visible_rows()] == [
        "1,5",
        "2,5",
        "10,5",
    ]

    dialog._sort_by_column(0)
    assert [row[0] for row in dialog._visible_rows()] == [
        "10,5",
        "2,5",
        "1,5",
    ]

    dialog._copy_all()
    assert QApplication.clipboard().text() == (
        "x;Curve1\n"
        "10,5;10,5\n"
        "2,5;2,5\n"
        "1,5;1,5"
    )
