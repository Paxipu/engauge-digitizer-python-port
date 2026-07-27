from __future__ import annotations

import copy
import csv
import io
import math
import os
import sys
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QLabel, QTextBrowser
from PIL import Image as PilImage

from contrib.insert_derived_column import process_csv
from contrib.curve_fitting import fit_polynomial
from contrib.parse_dig import ParseDig
from gui.dialogs import (
    CoordSystemDialog,
    DataValuesDialog,
    ExportDialog,
    FitAnalysisDialog,
    FilterDialog,
    HelpDialog,
    PointEditDialog,
    SegmentsDialog,
)
from gui.main_window import MainWindow
from gui.canvas import CURVE_COLOR, DigitizeMode
from gui.i18n import set_language
from core.models import (
    ColorFilterMode,
    CoordsType,
    CoordScale,
    CoordUnitsPolarTheta,
    Document,
    DocumentAxesPointsRequired,
    ModelColorFilter,
    ModelCoords,
    ModelExport,
    ModelSegments,
    Point,
)
from core.transform import TransformError
from core.curve_tracer import TraceStopReason
from core.export import Exporter
from main import main as cli_main
from main import run_cli_export, run_dump, run_fit


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def test_insert_derived_column_preserves_csv_and_first_point(capsys):
    source = io.StringIO('lon,lat,label\n0,0,"a,b"\n0.001,0,"c,d"\n')

    process_csv(source, 5000.0, 100.0, datetime(2020, 1, 1))

    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0] == ["timestamp", "lon", "lat", "label"]
    assert rows[1][1:] == ["0", "0", "a,b"]
    assert rows[2][1:] == ["0.001", "0", "c,d"]
    assert rows[1][0].startswith("001 2020 00:00:00")
    assert rows[2][0] > rows[1][0]


@pytest.mark.parametrize("velocity", [0.0, -1.0, float("nan")])
def test_insert_derived_column_rejects_invalid_velocity(velocity):
    with pytest.raises(ValueError):
        process_csv(io.StringIO("0,0\n"), 0.0, velocity, datetime(2020, 1, 1))


def test_insert_derived_column_rejects_partial_header_without_partial_output(
    capsys,
):
    with pytest.raises(ValueError, match="nicht numerisch"):
        process_csv(
            io.StringIO("0,bad\n1,2\n"),
            0.0,
            10.0,
            datetime(2020, 1, 1),
        )
    assert capsys.readouterr().out == ""


def test_insert_derived_column_accepts_bom_on_first_numeric_value(capsys):
    process_csv(
        io.StringIO("\ufeff0,0\n"),
        0.0,
        10.0,
        datetime(2020, 1, 1),
    )
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0][1:] == ["0", "0"]


def test_insert_derived_column_datetime_overflow_is_atomic(capsys):
    with pytest.raises(OverflowError):
        process_csv(
            io.StringIO("0,0\n1,0\n"),
            0.0,
            1.0,
            datetime.max,
        )
    assert capsys.readouterr().out == ""


def test_parse_dig_does_not_silently_drop_untransformable_points(
    monkeypatch,
):
    document = Document()
    document.model_coords.scale_x_theta = CoordScale.LOG
    axes = document.coord_system.axes_curve
    axes.add_point(Point.make_axis_point("Axes", (0, 0), (1, 1), 0))
    axes.add_point(Point.make_axis_point("Axes", (1, 0), (math.e, 1), 1))
    axes.add_point(Point.make_axis_point("Axes", (0, 1), (1, 2), 2))
    curve = document.coord_system.graph_curves["Curve1"]
    curve.add_point(Point.make_graph_point("Curve1", (1000, 0), 0))
    monkeypatch.setattr(
        "contrib.parse_dig.DigParser.load",
        lambda _self, _path: document,
    )

    with pytest.raises(TransformError, match="konnte nicht transformiert"):
        ParseDig("ignored.dig")


def test_cli_tools_reject_partial_imports(monkeypatch, tmp_path, capsys):
    document = Document()
    document.successful_read = False
    document.read_error = "mehrere Koordinatensysteme"
    monkeypatch.setattr(
        "fileio.dig_parser.DigParser.load",
        lambda _self, _path: document,
    )

    with pytest.raises(RuntimeError, match="unvollständige Daten"):
        ParseDig("ignored.dig")

    output = tmp_path / "must-not-exist.csv"
    assert run_cli_export("ignored.dig", str(output)) == 1
    assert not output.exists()
    assert "Export verweigert" in capsys.readouterr().err


def test_cli_export_never_overwrites_its_input(tmp_path, capsys):
    source = tmp_path / "source.dig"
    source.write_text("original project", encoding="utf-8")

    assert run_cli_export(str(source), str(source)) == 1

    assert source.read_text(encoding="utf-8") == "original project"
    assert "duerfen nicht identisch sein" in capsys.readouterr().err


def test_cli_export_reports_unexpected_export_errors(monkeypatch, tmp_path, capsys):
    document = Document()
    axes = document.coord_system.axes_curve
    axes.add_point(Point.make_axis_point("Axes", (0, 0), (0, 0), 0))
    axes.add_point(Point.make_axis_point("Axes", (10, 0), (1, 0), 1))
    axes.add_point(Point.make_axis_point("Axes", (0, 10), (0, 1), 2))
    monkeypatch.setattr(
        "fileio.dig_parser.DigParser.load",
        lambda _self, _path: document,
    )

    def fail_export(*_args, **_kwargs):
        raise RuntimeError("unerwarteter Writer-Fehler")

    monkeypatch.setattr("core.export.Exporter.to_file", fail_export)

    assert run_cli_export("input.dig", str(tmp_path / "output.csv")) == 1
    assert "unerwarteter Writer-Fehler" in capsys.readouterr().err


def test_cli_rejects_order_without_fit(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["main.py", "--order", "4"])

    with pytest.raises(SystemExit) as exc_info:
        cli_main()

    assert exc_info.value.code == 2
    assert "--order ist nur zusammen mit --fit" in capsys.readouterr().err


def test_cli_uses_default_fit_order(monkeypatch):
    observed = []
    monkeypatch.setattr(sys, "argv", ["main.py", "--fit", "input.dig"])
    monkeypatch.setattr(
        "main.run_fit",
        lambda path, order: observed.append((path, order)) or 0,
    )

    assert cli_main() == 0
    assert observed == [("input.dig", 3)]


@pytest.mark.parametrize(
    ("runner", "target", "expected"),
    [
        (run_dump, "contrib.dump_coordinates.main", ["dump_coordinates", "x.dig"]),
        (
            lambda path: run_fit(path, 4),
            "contrib.curve_fitting.main",
            ["curve_fitting", "x.dig", "4"],
        ),
    ],
)
def test_cli_wrappers_restore_process_arguments(monkeypatch, runner, target, expected):
    original = sys.argv
    observed = []
    monkeypatch.setattr(target, lambda: observed.extend(sys.argv))

    assert runner("x.dig") == 0

    assert observed == expected
    assert sys.argv is original


def test_polynomial_fit_limits_degree_for_repeated_x(capsys):
    fit_polynomial([1, 1, 1], [2, 3, 4], 5)
    output = capsys.readouterr().out
    assert "Ordnung  0" in output
    assert "Ordnung  1" not in output


def test_export_dialog_preserves_fit_options(app):
    model = ModelExport(
        fit_on=True,
        fit_strategy_value="poly2",
        fit_include_residuals=False,
        fit_eval_count=321,
    )
    dialog = ExportDialog(model)

    result = dialog.get_model()

    assert result.fit_on is True
    assert result.fit_strategy_value == "poly2"
    assert result.fit_include_residuals is False
    assert result.fit_eval_count == 321


def test_integrated_help_covers_workflows_and_f1_action(app, monkeypatch):
    # Der Test darf nicht von einer benutzerweit gespeicherten GUI-Sprache
    # oder einem vorherigen run_gui-Test abhängen.
    set_language("de")
    dialog = HelpDialog()
    help_text = '\n'.join(
        browser.toPlainText()
        for browser in dialog.findChildren(QTextBrowser)
    )

    for expected in (
        'Segmentmodus',
        'Esc',
        'Werte anzeigen und kopieren',
        'Kurvenanalyse',
        'Extrapolation',
        'Systemweiter Aufnahme-Hotkey',
        'PDF',
    ):
        assert expected in help_text
    assert 'Punkt-Abgleich' not in help_text

    opened = []
    monkeypatch.setattr(
        'gui.main_window.HelpDialog.exec',
        lambda self: opened.append(self),
    )
    window = MainWindow()
    assert window._act_help.shortcut().toString() == 'F1'

    window._act_help.trigger()

    assert len(opened) == 1


def test_data_values_dialog_sorts_transforms_and_copies_export_format(app):
    class OffsetTransform:
        @staticmethod
        def screen_to_graph(screen_x, screen_y):
            return screen_x * 10 + 0.5, -2 * screen_y

    document = Document()
    other = document.coord_system.add_graph_curve('Other')
    document.coord_system.selected_curve_name = 'Other'
    other.add_point(Point.make_graph_point('Other', (3.0, 4.0), 9))
    other.add_point(Point.make_graph_point('Other', (1.25, 2.5), 2))

    dialog = DataValuesDialog(document, OffsetTransform())

    assert dialog._curve_combo.currentData() == 'Other'
    assert dialog._headers == ['x', 'Other']
    assert dialog._rows == [
        ['13', '-5'],
        ['30,5', '-8'],
    ]

    expected_all = (
        'x;Other\n'
        '13;-5\n'
        '30,5;-8'
    )
    dialog._copy_all()
    assert QApplication.clipboard().text() == expected_all

    dialog._table.selectRow(1)
    dialog._copy_selected()
    assert QApplication.clipboard().text() == (
        'x;Other\n'
        '30,5;-8'
    )


def test_fit_dialog_starts_with_currently_selected_curve(app):
    document = Document()
    document.coord_system.add_graph_curve('Other')
    document.coord_system.selected_curve_name = 'Other'

    dialog = FitAnalysisDialog(document, object())

    assert dialog._curve_combo.currentText() == 'Other'


def test_settings_dialogs_preserve_hidden_native_fields(app):
    coords = ModelCoords(
        units_theta=CoordUnitsPolarTheta.RADIANS,
        units_x=3,
        units_x_string="Date/Time",
        units_y=4,
        units_y_string="Time",
    )
    coords_dialog = CoordSystemDialog(
        coords,
        axes_points_required=DocumentAxesPointsRequired.REQUIRED_4,
    )
    coords_dialog._accept()
    coords_result = coords_dialog.get_model()
    assert coords_result.units_x == 3
    assert coords_result.units_x_string == "Date/Time"
    assert coords_result.units_y == 4
    assert coords_result.units_y_string == "Time"
    assert coords_result.units_theta is CoordUnitsPolarTheta.RADIANS
    assert (
        coords_dialog.get_axes_points_required()
        is DocumentAxesPointsRequired.REQUIRED_4
    )

    coords_dialog._type_combo.setCurrentIndex(1)
    coords_dialog._scale_y.setCurrentIndex(1)
    coords_dialog._origin.setValue(0)
    coords_dialog._sync_polar_controls()
    assert coords_dialog._origin.value() > 0

    color_filter = ModelColorFilter(
        mode=ColorFilterMode.FOREGROUND,
        low=0.1,
        high=0.9,
        foreground_r=12,
        foreground_g=34,
        foreground_b=56,
        raw_attributes={"HueLow": "123", "FutureFilterOption": "kept"},
    )
    filter_dialog = FilterDialog(color_filter)
    filter_dialog._accept()
    filter_result = filter_dialog.get_model()
    assert (
        filter_result.foreground_r,
        filter_result.foreground_g,
        filter_result.foreground_b,
    ) == (12, 34, 56)
    assert filter_result.raw_attributes["FutureFilterOption"] == "kept"

    segments = ModelSegments(
        min_length=7,
        point_separation=9,
        fill_corners=True,
        line_width_active=11,
        line_width_inactive=12,
        line_color=6,
        inactive_opacity=44,
    )
    segments_dialog = SegmentsDialog(segments)
    segments_dialog._accept()
    segments_result = segments_dialog.get_model()
    assert segments_result.fill_corners is True
    assert segments_result.line_width_active == 11
    assert segments_result.line_width_inactive == 12
    assert segments_result.line_color == 6
    assert segments_result.inactive_opacity == 44


def test_filter_and_segment_dialogs_do_not_quantize_native_values(app):
    color_filter = ModelColorFilter(
        mode=ColorFilterMode.HUE,
        low=204 / 360,
        high=211 / 360,
    )
    filter_dialog = FilterDialog(color_filter)
    filter_dialog._accept()
    filter_result = filter_dialog.get_model()
    assert filter_result == color_filter

    segments = ModelSegments(
        min_length=1234.567,
        point_separation=789.123,
    )
    segments_dialog = SegmentsDialog(segments)
    segments_dialog._accept()
    result = segments_dialog.get_model()
    assert result == segments


def test_untouched_numeric_dialog_fields_keep_exact_values(app):
    export = ModelExport(interpolate_count=12000)
    export_dialog = ExportDialog(export)
    export_dialog._accept()
    assert export_dialog.get_model().interpolate_count == 12000

    segments = ModelSegments(
        min_length=12345.678901234,
        point_separation=1.234567890123,
    )
    segments_dialog = SegmentsDialog(segments)
    segments_dialog._accept()
    assert segments_dialog.get_model() == segments

    point_dialog = PointEditDialog(
        identifier="Curve1\tpoint\t0",
        screen_x=1 / 3,
        screen_y=2 / 3,
        is_axis=False,
    )
    assert point_dialog.get_screen_pos() == (1 / 3, 2 / 3)

    coords = ModelCoords(origin_radius=1 / 3)
    coords_dialog = CoordSystemDialog(coords)
    coords_dialog._accept()
    assert coords_dialog.get_model().origin_radius == 1 / 3


def test_fit_dialog_preserves_untouched_large_evaluation_count(app):
    document = Document()
    document.model_export.fit_eval_count = 12000
    dialog = FitAnalysisDialog(document, object())

    assert dialog.get_export_options()["fit_eval_count"] == 12000


def test_hidden_x_only_flag_survives_point_dialog(app):
    dialog = PointEditDialog(
        identifier="Axes\tpoint\t0",
        screen_x=1,
        screen_y=2,
        graph_x=3,
        graph_y=4,
        is_axis=True,
        is_x_only=True,
        allow_x_only=False,
    )

    assert dialog.get_is_x_only() is True


def test_filter_dialog_keeps_ranges_per_mode(app):
    color_filter = ModelColorFilter(
        mode=ColorFilterMode.HUE,
        low=0.5,
        high=1.0,
        raw_attributes={
            "HueLow": "180",
            "HueHigh": "360",
            "IntensityLow": "10",
            "IntensityHigh": "90",
        },
    )
    dialog = FilterDialog(color_filter)
    dialog._mode_combo.setCurrentIndex(
        dialog._mode_combo.findData(ColorFilterMode.INTENSITY)
    )
    assert dialog._low_slider.value() / dialog._SLIDER_SCALE == pytest.approx(0.1)
    assert dialog._high_slider.value() / dialog._SLIDER_SCALE == pytest.approx(0.9)

    dialog._accept()
    result = dialog.get_model()
    assert result.mode is ColorFilterMode.INTENSITY
    assert result.low == pytest.approx(0.1)
    assert result.high == pytest.approx(0.9)
    assert result.raw_attributes["HueLow"] == "180"
    assert result.raw_attributes["HueHigh"] == "360"


def test_linear_polar_origin_can_be_negative(app):
    model = ModelCoords(
        coords_type=CoordsType.POLAR,
        scale_y_radius=CoordScale.LINEAR,
        origin_radius=-12.5,
    )
    dialog = CoordSystemDialog(model)
    dialog._accept()
    assert dialog.get_model().origin_radius == pytest.approx(-12.5)


def test_graph_point_dialog_does_not_return_stale_graph_position(app):
    dialog = PointEditDialog(
        identifier="Curve1\tpoint\t0",
        screen_x=1,
        screen_y=2,
        graph_x=10,
        graph_y=20,
        is_axis=False,
    )
    assert dialog.get_graph_pos() is None


def test_clipboard_rgb888_padding_is_handled(app):
    image = QImage(1, 2, QImage.Format.Format_RGB888)
    image.setPixelColor(0, 0, QColor(255, 0, 0))
    image.setPixelColor(0, 1, QColor(0, 255, 0))
    QApplication.clipboard().setImage(image)
    window = MainWindow()

    window._on_paste_image()

    assert window._pil_image is not None
    assert window._pil_image.getpixel((0, 0)) == (255, 0, 0)
    assert window._pil_image.getpixel((0, 1)) == (0, 255, 0)


def test_document_reset_clears_transient_state(app):
    window = MainWindow()
    window._document = Document()
    window._fit_results["old"] = object()
    window._fit_curve_map["old"] = "Curve1"
    window._pm_candidates = [(1.0, 2.0)]
    window._remember_source_path("old.dig")

    window._reset_transient_state(clear_image=True)

    assert not window._fit_results
    assert not window._fit_curve_map
    assert not window._pm_candidates
    assert not window._source_paths
    assert not window._transform.is_defined


def test_undo_restores_the_previous_dirty_state(app):
    window = MainWindow()
    window._document = Document()
    window._set_dirty(False)
    window._save_undo()
    window._document.coord_system.add_graph_curve("Curve2")
    window._set_dirty(True)
    window._pm_candidates = [(1.0, 2.0)]
    window._pm_candidate_id = "_pm_candidate_"

    window._on_undo()

    assert "Curve2" not in window._document.coord_system.graph_curves
    assert window._dirty is False
    assert not window._pm_candidates
    assert window._canvas._mode is DigitizeMode.SELECT


def test_successful_save_resets_undo_and_remembers_source(
    app, monkeypatch, tmp_path,
):
    window = MainWindow()
    window._document = Document()
    window._save_undo()
    window._set_dirty(True)
    target = tmp_path / "PROJECT.DIG"
    saved_paths = []
    monkeypatch.setattr(
        "gui.main_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(target), ""),
    )
    monkeypatch.setattr(
        "gui.main_window.DigParser.save",
        lambda _self, _document, path: saved_paths.append(path),
    )

    assert window._on_save_dig() is True

    assert saved_paths == [str(target)]
    assert window._dirty is False
    assert not window._undo_stack.can_undo
    assert window._is_source_path(str(target))


def test_gui_export_never_overwrites_a_source_file(
    app, monkeypatch, tmp_path,
):
    source = tmp_path / "project.dig"
    source.write_text("source", encoding="utf-8")
    window = MainWindow()
    window._document = Document()
    window._transform._is_defined = True
    window._remember_source_path(str(source))
    warnings = []
    exports = []
    monkeypatch.setattr(
        "gui.main_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(source), ""),
    )
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.warning",
        lambda *args, **kwargs: warnings.append((args, kwargs)),
    )
    monkeypatch.setattr(
        "gui.main_window.Exporter.to_file",
        lambda *_args, **_kwargs: exports.append(True),
    )

    window._on_export_csv()

    assert warnings
    assert not exports
    assert source.read_text(encoding="utf-8") == "source"


def test_cancelled_document_switch_does_not_parse_or_replace_current_document(
    app, monkeypatch,
):
    window = MainWindow()
    current = Document()
    window._document = current
    window._set_dirty(True)
    loads = []
    monkeypatch.setattr(
        "gui.main_window.QFileDialog.getOpenFileName",
        lambda *_args, **_kwargs: ("new.dig", ""),
    )
    monkeypatch.setattr(window, "_confirm_discard_changes", lambda: False)
    monkeypatch.setattr(
        "gui.main_window.DigParser.load",
        lambda _self, path: loads.append(path) or Document(),
    )

    window._on_open_dig()

    assert window._document is current
    assert window._dirty is True
    assert not loads


def test_accepted_unchanged_settings_do_not_mark_document_dirty(
    app, monkeypatch,
):
    window = MainWindow()
    window._document = Document()
    monkeypatch.setattr(
        "gui.main_window.FilterDialog.exec",
        lambda self: self.DialogCode.Accepted,
    )

    window._on_settings_filter()

    assert window._dirty is False
    assert not window._undo_stack.can_undo


def test_rejected_settings_do_not_mutate_document(app, monkeypatch):
    window = MainWindow()
    window._document = Document()
    original = copy.deepcopy(window._document.model_color_filter)

    def mutate_copy_and_reject(dialog):
        dialog._model.low = 0.99
        return dialog.DialogCode.Rejected

    monkeypatch.setattr(
        "gui.main_window.FilterDialog.exec", mutate_copy_and_reject
    )

    window._on_settings_filter()

    assert window._document.model_color_filter == original
    assert window._dirty is False


def test_accepted_unchanged_point_edit_is_a_noop(app, monkeypatch):
    window = MainWindow()
    window._document = Document()
    curve = window._document.coord_system.selected_curve()
    point = Point.make_graph_point("Curve1", (1 / 3, 2 / 3), 0)
    curve.add_point(point)
    monkeypatch.setattr(
        "gui.main_window.PointEditDialog.exec",
        lambda self: self.DialogCode.Accepted,
    )

    window._on_point_edit(point.identifier)

    assert point.pos_screen == (1 / 3, 2 / 3)
    assert window._dirty is False
    assert not window._undo_stack.can_undo


def test_noop_point_drag_does_not_mark_document_dirty(app):
    window = MainWindow()
    window._document = Document()
    curve = window._document.coord_system.selected_curve()
    point = Point.make_graph_point("Curve1", (1.0, 2.0), 0)
    curve.add_point(point)

    window._on_point_drag_finished(point.identifier, 1.0, 2.0)

    assert window._dirty is False
    assert not window._undo_stack.can_undo


@pytest.mark.parametrize(
    "handler_name",
    ["_on_filter_preview", "_on_segment_click", "_on_point_match_click"],
)
def test_gui_automation_errors_are_reported_without_state_changes(
    app, monkeypatch, handler_name,
):
    window = MainWindow()
    window._document = Document()
    window._pil_image = PilImage.new("RGB", (2, 2), "white")
    window._transform._is_defined = True
    prior_fit = object()
    prior_extrapolation = object()
    if handler_name == "_on_point_match_click":
        window._fit_results = {"Curve1 [poly1]": prior_fit}
        window._fit_curve_map = {"Curve1 [poly1]": "Curve1"}
        window._extrapolation_specs = {
            "Curve1 [poly1]": prior_extrapolation
        }
    warnings = []
    monkeypatch.setattr(
        "gui.main_window.apply_image_filter",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("synthetischer Automatikfehler")
        ),
    )
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.warning",
        lambda *args, **kwargs: warnings.append((args, kwargs)),
    )

    if handler_name == "_on_filter_preview":
        window._btn_filter_preview.setChecked(True)
        window._on_filter_preview(True)
        assert not window._btn_filter_preview.isChecked()
    else:
        getattr(window, handler_name)(0.0, 0.0)

    assert warnings
    assert "synthetischer Automatikfehler" in warnings[0][0][2]
    assert window._dirty is False
    if handler_name == "_on_point_match_click":
        assert window._fit_results == {"Curve1 [poly1]": prior_fit}
        assert window._fit_curve_map == {"Curve1 [poly1]": "Curve1"}
        assert window._extrapolation_specs == {
            "Curve1 [poly1]": prior_extrapolation
        }


def test_point_match_uses_sample_point_active_curve_and_loaded_size(
    app, monkeypatch,
):
    window = MainWindow()
    window._document = Document()
    window._pil_image = PilImage.new("RGB", (64, 64), "white")
    window._document.model_point_match.max_point_size = 17.9
    active = window._document.coord_system.selected_curve()
    active.add_point(Point.make_graph_point("Curve1", (5.0, 6.0), 0))
    other = window._document.coord_system.add_graph_curve("Other")
    other.add_point(Point.make_graph_point("Other", (7.0, 8.0), 0))
    observed = {}
    monkeypatch.setattr(
        "gui.main_window.apply_image_filter",
        lambda *_args, **_kwargs: object(),
    )

    def fake_extract(mask, click_x, click_y, point_size):
        observed["extract"] = (mask, click_x, click_y, point_size)
        return object(), 1, 2

    def fake_find(sample, com_x, com_y, mask, existing, point_size):
        observed["find"] = (
            sample,
            com_x,
            com_y,
            mask,
            list(existing),
            point_size,
        )
        return [(30.0, 31.0)]

    monkeypatch.setattr("core.point_match.extract_sample", fake_extract)
    monkeypatch.setattr("core.point_match.find_points", fake_find)

    window._on_point_match_click(10.75, 20.9)

    assert observed["extract"][1:] == (10, 20, 17)
    assert observed["find"][4] == [(5.0, 6.0), (10.75, 20.9)]
    assert observed["find"][5] == 17
    assert (7.0, 8.0) not in observed["find"][4]
    assert [point.pos_screen for point in active.points()] == [
        (5.0, 6.0),
        (10.75, 20.9),
    ]
    assert window._pm_undo_saved is True

    window._on_pm_accept()
    assert [point.pos_screen for point in active.points()] == [
        (5.0, 6.0),
        (10.75, 20.9),
        (30.0, 31.0),
    ]

    window._on_undo()
    restored = window._document.coord_system.graph_curves["Curve1"]
    assert [point.pos_screen for point in restored.points()] == [(5.0, 6.0)]
    assert window._document.coord_system.graph_curves["Other"].point_count() == 1
    assert window._dirty is False
    assert window._canvas._mode is DigitizeMode.SELECT


def test_segment_click_uses_targeted_line_tracer(app, monkeypatch):
    class TracedLine:
        estimated_width = 7.5
        stop_backward = TraceStopReason.ENDPOINT
        stop_forward = TraceStopReason.ENDPOINT

        @staticmethod
        def fill_points(_model):
            return [(240, 10), (260, 10)]

    window = MainWindow()
    window._document = Document()
    window._document.model_segments.min_length = 1
    window._pil_image = PilImage.new("RGB", (501, 20), "white")
    window._transform._is_defined = True
    monkeypatch.setattr(
        window._transform,
        'screen_to_graph',
        lambda screen_x, screen_y: (screen_x / 10, screen_y / 10),
    )
    monkeypatch.setattr(
        "gui.main_window.apply_image_filter",
        lambda *_args, **_kwargs: object(),
    )
    monkeypatch.setattr(
        "gui.main_window.ClickLineTracer.trace",
        lambda *_args, **_kwargs: TracedLine(),
    )

    window._on_segment_click(250.0, 10.0)

    curve = window._document.coord_system.selected_curve()
    assert [point.pos_screen for point in curve.points()] == [
        (240.0, 10.0),
        (260.0, 10.0),
    ]
    assert [marker.identifier for marker in window._canvas._markers] == [
        point.identifier for point in curve.points()
    ]
    assert CURVE_COLOR == QColor(0, 0, 255)
    assert all(
        marker.color == CURVE_COLOR for marker in window._canvas._markers
    )
    # FitAnalysisDialog liest seine Eingabepunkte ueber genau diesen Pfad.
    assert Exporter(window._document, window._transform)._get_graph_points(
        'Curve1'
    ) == [(24.0, 1.0), (26.0, 1.0)]
    assert window._dirty is True
    assert "Dicke ca. 7.5" in window._status_bar.currentMessage()


def test_segment_mode_uses_crosshair_and_automatic_width_dialog(app):
    window = MainWindow()
    window._canvas.set_mode(DigitizeMode.SEGMENT)
    assert window._canvas.cursor().shape() is Qt.CursorShape.CrossCursor

    dialog = SegmentsDialog(ModelSegments(point_separation=17.0))
    assert dialog._pt_sep.suffix() == ""
    labels = [label.text() for label in dialog.findChildren(QLabel)]
    assert "automatisch aus der angeklickten Linie" in labels


def test_gui_prevents_surplus_axis_points(app):
    window = MainWindow()
    window._document = Document()
    axes = window._document.coord_system.axes_curve
    axes.add_point(Point.make_axis_point("Axes", (0, 0), (0, 0), 0))
    axes.add_point(Point.make_axis_point("Axes", (10, 0), (1, 0), 1))
    axes.add_point(Point.make_axis_point("Axes", (0, 10), (0, 1), 2))
    window._axis_count = 3

    window._update_ui_state()
    assert not window._btn_axis.isEnabled()

    window._set_mode(DigitizeMode.AXIS)
    window._on_axis_click(5, 5)
    assert axes.point_count() == 3
    assert window._canvas._mode is DigitizeMode.SELECT


def test_gui_blocks_export_after_partial_import(app, monkeypatch):
    window = MainWindow()
    window._document = Document()
    window._document.successful_read = False
    window._document.read_error = "mehrere Koordinatensysteme"
    window._transform._is_defined = True
    messages = []
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.warning",
        lambda *args, **kwargs: messages.append((args, kwargs)),
    )

    window._on_export_csv()

    assert messages
    assert "mehrere Koordinatensysteme" in messages[0][0][2]


def test_gui_blocks_value_copy_after_partial_import(app, monkeypatch):
    window = MainWindow()
    window._document = Document()
    window._document.successful_read = False
    window._document.read_error = "mehrere Koordinatensysteme"
    window._transform._is_defined = True
    messages = []
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.warning",
        lambda *args, **kwargs: messages.append((args, kwargs)),
    )
    monkeypatch.setattr(
        "gui.main_window.DataValuesDialog",
        lambda *_args, **_kwargs: pytest.fail(
            "Wertedialog darf bei Teilimport nicht geoeffnet werden"
        ),
    )

    window._on_show_values()

    assert messages
    assert "mehrere Koordinatensysteme" in messages[0][0][2]


def test_filter_preview_button_is_a_toggle(app):
    window = MainWindow()
    assert window._btn_filter_preview.isCheckable()


@pytest.mark.parametrize("name", ["", "   ", "Axes", "axes", "bad\tname"])
def test_reserved_or_invalid_curve_names_are_rejected(name):
    document = Document()
    with pytest.raises(ValueError):
        document.coord_system.add_graph_curve(name)
