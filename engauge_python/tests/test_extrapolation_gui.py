from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image as PilImage  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from core.models import Document, Point  # noqa: E402
from gui.dialogs import ExtrapolationDialog, ExtrapolationSpec  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


class _IdentityTransform:
    def screen_to_graph(self, screen_x: float, screen_y: float):
        return float(screen_x), float(screen_y)


class _FitResult:
    @staticmethod
    def evaluate(x_value: float) -> float:
        return 2.0 * x_value + 1.0


class _DisplayTransform:
    is_defined = True

    def __init__(self, offset: float) -> None:
        self.offset = offset

    def graph_to_screen(self, graph_x: float, graph_y: float):
        return graph_x + self.offset, graph_y + self.offset


def _document_with_two_curves() -> Document:
    document = Document()
    curve1 = document.coord_system.graph_curves["Curve1"]
    curve1.add_point(Point.make_graph_point("Curve1", (20.0, 10.0), 0))
    curve1.add_point(Point.make_graph_point("Curve1", (80.0, 20.0), 1))
    curve2 = document.coord_system.add_graph_curve("Curve2")
    curve2.add_point(Point.make_graph_point("Curve2", (30.0, 15.0), 0))
    curve2.add_point(Point.make_graph_point("Curve2", (70.0, 25.0), 1))
    return document


def test_extrapolation_dialog_clamps_each_side_to_visible_image_x_range(
    app,
):
    document = _document_with_two_curves()
    fit_results = {
        "Curve1 [linear]": _FitResult(),
        "Curve2 [linear]": _FitResult(),
    }
    fit_curve_map = {
        "Curve1 [linear]": "Curve1",
        "Curve2 [linear]": "Curve2",
    }
    dialog = ExtrapolationDialog(
        document,
        _IdentityTransform(),
        fit_results,
        fit_curve_map,
        image_size=(101, 61),
    )

    assert dialog._current_ranges == pytest.approx((20.0, 80.0, 0.0, 100.0))
    assert dialog._left_spin.minimum() == pytest.approx(0.0)
    assert dialog._left_spin.maximum() == pytest.approx(20.0)
    assert dialog._right_spin.minimum() == pytest.approx(80.0)
    assert dialog._right_spin.maximum() == pytest.approx(100.0)

    dialog._left_check.setChecked(True)
    dialog._left_spin.setValue(-1000.0)
    assert dialog._left_spin.value() == pytest.approx(0.0)
    assert dialog._store_current()

    dialog._fit_combo.setCurrentIndex(1)
    assert dialog._current_ranges == pytest.approx((30.0, 70.0, 0.0, 100.0))
    dialog._right_check.setChecked(True)
    dialog._right_spin.setValue(1000.0)
    assert dialog._right_spin.value() == pytest.approx(100.0)
    assert dialog._store_current()

    specs = dialog.get_specs()
    assert specs == {
        "Curve1 [linear]": ExtrapolationSpec(left_x=0.0, right_x=None),
        "Curve2 [linear]": ExtrapolationSpec(left_x=None, right_x=100.0),
    }
    assert dialog._table.rowCount() == 2
    dialog.close()


def test_extrapolation_dialog_copies_existing_specs_instead_of_mutating_them(
    app,
):
    document = _document_with_two_curves()
    existing = {
        "Curve1 [linear]": ExtrapolationSpec(left_x=5.0, right_x=95.0),
    }
    dialog = ExtrapolationDialog(
        document,
        _IdentityTransform(),
        {"Curve1 [linear]": _FitResult()},
        {"Curve1 [linear]": "Curve1"},
        image_size=(101, 61),
        existing_specs=existing,
    )

    dialog._left_spin.setValue(0.0)
    assert dialog._store_current()

    assert existing == {
        "Curve1 [linear]": ExtrapolationSpec(left_x=5.0, right_x=95.0),
    }
    assert dialog.get_specs()["Curve1 [linear]"] == ExtrapolationSpec(
        left_x=0.0,
        right_x=95.0,
    )
    dialog.close()


def test_extrapolation_dialog_preserves_very_small_logarithmic_x_values(app):
    class _TinyLogTransform:
        @staticmethod
        def screen_to_graph(screen_x: float, screen_y: float):
            # Bildbreite 0..100 entspricht 1e-30..1e-20.
            return 10.0 ** (-30.0 + screen_x / 10.0), float(screen_y)

    document = Document()
    curve = document.coord_system.graph_curves["Curve1"]
    curve.add_point(Point.make_graph_point("Curve1", (20.0, 10.0), 0))
    curve.add_point(Point.make_graph_point("Curve1", (80.0, 20.0), 1))
    fit_key = "Curve1 [linear]"
    dialog = ExtrapolationDialog(
        document,
        _TinyLogTransform(),
        {fit_key: _FitResult()},
        {fit_key: "Curve1"},
        image_size=(101, 31),
    )

    assert dialog._current_ranges == pytest.approx(
        (1e-28, 1e-22, 1e-30, 1e-20)
    )
    assert dialog._left_check.isEnabled()
    assert dialog._right_check.isEnabled()
    assert dialog._left_spin.minimum() == pytest.approx(1e-30)
    assert dialog._right_spin.maximum() == pytest.approx(1e-20)
    assert "e-" in dialog._left_spin.text()

    dialog._left_check.setChecked(True)
    dialog._left_spin.lineEdit().setText("5e-30")
    dialog._left_spin.interpretText()
    assert dialog._left_spin.value() == pytest.approx(5e-30)
    dialog._right_check.setChecked(True)
    dialog._right_spin.setValue(1e-20)
    assert dialog._store_current()
    assert dialog.get_specs()[fit_key] == ExtrapolationSpec(5e-30, 1e-20)
    dialog.close()


def test_main_window_builds_measured_fit_and_separate_dashed_extensions(
    app, monkeypatch,
):
    window = MainWindow()
    window._document = Document()
    window._transform._is_defined = True
    window._fit_results = {"Curve1 [linear]": _FitResult()}
    window._fit_curve_map = {"Curve1 [linear]": "Curve1"}
    window._extrapolation_specs = {
        "Curve1 [linear]": ExtrapolationSpec(left_x=-3.0, right_x=14.0),
    }
    captured = []
    monkeypatch.setattr(
        "gui.main_window.Exporter._get_graph_points",
        lambda _self, _curve_name: [(2.0, 5.0), (5.0, 11.0), (8.0, 17.0)],
    )
    monkeypatch.setattr(
        window._canvas,
        "set_fit_overlays",
        lambda overlays: captured.extend(overlays),
    )

    window._update_fit_overlays()

    assert [(overlay.x_min, overlay.x_max) for overlay in captured] == [
        (2.0, 8.0),
        (-3.0, 2.0),
        (8.0, 14.0),
    ]
    measured, left, right = captured
    assert measured.pen_style is Qt.PenStyle.SolidLine
    assert not measured.clip_to_image
    assert left.pen_style is Qt.PenStyle.DashLine
    assert right.pen_style is Qt.PenStyle.DashLine
    assert left.clip_to_image and right.clip_to_image
    assert left.show_in_legend
    assert not right.show_in_legend
    assert left.reverse_sampling
    assert not right.reverse_sampling
    assert left.stop_after_exit and right.stop_after_exit
    window.close()


def test_fit_overlay_rebinds_stale_canvas_transform_and_tracks_replacement(
    app, monkeypatch,
):
    window = MainWindow()
    window._document = Document()
    current_transform = _DisplayTransform(100.0)
    window._transform = current_transform
    window._fit_results = {"Curve1 [linear]": _FitResult()}
    window._fit_curve_map = {"Curve1 [linear]": "Curve1"}
    monkeypatch.setattr(
        "gui.main_window.Exporter._get_graph_points",
        lambda _self, _curve_name: [(2.0, 5.0), (8.0, 17.0)],
    )
    # Simuliert genau den gemeldeten versteckten Zustand: Die Fit-Berechnung
    # nutzt schon die aktuelle Transformation, der Canvas noch eine alte.
    window._canvas._graph_to_screen = lambda _x, _y: (0.0, 999.0)

    window._update_fit_overlays()

    assert window._canvas._graph_to_screen(2.0, 5.0) == (102.0, 105.0)
    # Auch ein spaeterer Austausch des Transformation-Objekts darf die
    # Closure nicht wieder an die alte Instanz binden.
    window._transform = _DisplayTransform(200.0)
    assert window._canvas._graph_to_screen(2.0, 5.0) == (202.0, 205.0)
    window.close()


@pytest.mark.parametrize("dirty_before", [False, True])
def test_accepting_and_clearing_extrapolation_preserves_document_export_and_dirty(
    app, monkeypatch, dirty_before,
):
    window = MainWindow()
    document = _document_with_two_curves()
    document.model_export.fit_on = True
    document.model_export.fit_include_residuals = True
    document.model_export.fit_eval_count = 321
    export_before = copy.deepcopy(document.model_export)
    points_before = [
        (point.identifier, point.pos_screen, point.ordinal)
        for point in document.coord_system.all_graph_points()
    ]
    fit_result = _FitResult()
    window._document = document
    window._pil_image = PilImage.new("RGB", (101, 61), "white")
    window._transform._is_defined = True
    window._fit_results = {"Curve1 [linear]": fit_result}
    window._fit_curve_map = {"Curve1 [linear]": "Curve1"}
    window._set_dirty(dirty_before)
    overlay_updates = []
    monkeypatch.setattr(
        window,
        "_update_fit_overlays",
        lambda: overlay_updates.append(True),
    )

    class _AcceptedExtrapolationDialog:
        DialogCode = QDialog.DialogCode

        def __init__(self, *_args, **_kwargs):
            pass

        @staticmethod
        def exec():
            return QDialog.DialogCode.Accepted

        @staticmethod
        def get_specs():
            return {
                "Curve1 [linear]": ExtrapolationSpec(
                    left_x=0.0,
                    right_x=100.0,
                ),
            }

    monkeypatch.setattr(
        "gui.main_window.ExtrapolationDialog",
        _AcceptedExtrapolationDialog,
    )

    window._on_extrapolate()

    assert window._extrapolation_specs == {
        "Curve1 [linear]": ExtrapolationSpec(left_x=0.0, right_x=100.0),
    }
    assert window._fit_results == {"Curve1 [linear]": fit_result}
    assert window._fit_curve_map == {"Curve1 [linear]": "Curve1"}
    assert window._document is document
    assert document.model_export == export_before
    assert [
        (point.identifier, point.pos_screen, point.ordinal)
        for point in document.coord_system.all_graph_points()
    ] == points_before
    assert window._dirty is dirty_before

    window._on_clear_extrapolations()

    assert not window._extrapolation_specs
    assert window._fit_results == {"Curve1 [linear]": fit_result}
    assert window._fit_curve_map == {"Curve1 [linear]": "Curve1"}
    assert document.model_export == export_before
    assert window._dirty is dirty_before
    assert len(overlay_updates) == 2
    window._set_dirty(False)
    window.close()


def test_curve_data_change_invalidates_fit_and_extrapolation(app, monkeypatch):
    window = MainWindow()
    window._document = Document()
    window._transform._is_defined = True
    monkeypatch.setattr(
        window._transform,
        "screen_to_graph",
        lambda screen_x, screen_y: (screen_x, screen_y),
    )
    window._fit_results = {"Curve1 [linear]": _FitResult()}
    window._fit_curve_map = {"Curve1 [linear]": "Curve1"}
    window._extrapolation_specs = {
        "Curve1 [linear]": ExtrapolationSpec(left_x=0.0),
    }

    window._on_curve_click(12.0, 34.0)

    assert [
        point.pos_screen
        for point in window._document.coord_system.graph_curves["Curve1"].points()
    ] == [(12.0, 34.0)]
    assert not window._fit_results
    assert not window._fit_curve_map
    assert not window._extrapolation_specs
    assert not window._canvas._fit_overlays
    assert window._dirty
    window._set_dirty(False)
    window.close()


def test_clear_fits_also_clears_extrapolation_without_dirtying_document(app):
    window = MainWindow()
    document = _document_with_two_curves()
    export_before = copy.deepcopy(document.model_export)
    points_before = [point.pos_screen for point in document.coord_system.all_graph_points()]
    window._document = document
    window._fit_results = {"Curve1 [linear]": _FitResult()}
    window._fit_curve_map = {"Curve1 [linear]": "Curve1"}
    window._extrapolation_specs = {
        "Curve1 [linear]": ExtrapolationSpec(left_x=0.0),
    }
    window._set_dirty(False)

    window._on_clear_fits()

    assert not window._fit_results
    assert not window._fit_curve_map
    assert not window._extrapolation_specs
    assert not window._canvas._fit_overlays
    assert document.model_export == export_before
    assert [
        point.pos_screen for point in document.coord_system.all_graph_points()
    ] == points_before
    assert not window._dirty
    window.close()
