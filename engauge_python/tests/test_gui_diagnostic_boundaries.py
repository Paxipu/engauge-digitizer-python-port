from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.curve_analyzer import CurveAnalyzer, FitStrategy  # noqa: E402
from core.export import Exporter  # noqa: E402
from core.models import Document  # noqa: E402
from gui.diagnostics import DiagnosticDomain  # noqa: E402
from gui.dialogs import DataValuesDialog, FitAnalysisDialog  # noqa: E402
from gui.i18n import set_language  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture(autouse=True)
def reset_language():
    set_language("de")
    yield
    set_language("de")


def test_stored_transform_error_is_relocalized_live(app) -> None:
    window = MainWindow()
    try:
        window._transform_error_message = "Transformation ist nicht definiert."
        window._update_transform_info_label()
        assert "Transformation ist nicht definiert" in window._transform_info.text()

        window._language_actions["en"].trigger()
        app.processEvents()

        assert "The transformation is not defined" in window._transform_info.text()
        assert "ist nicht definiert" not in window._transform_info.text()
    finally:
        window.close()


def test_segment_backend_error_is_english_at_message_boundary(
    app,
    monkeypatch,
) -> None:
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.warning",
        lambda _parent, title, message: messages.append((title, message)),
    )
    window = MainWindow()
    try:
        window._language_actions["en"].trigger()
        app.processEvents()
        window._show_automation_error(
            "Segment detection",
            ValueError("Bild und Segmentmaske muessen dieselbe Groesse haben."),
            DiagnosticDomain.CURVE_TRACER,
        )

        assert messages == [
            (
                "Segment detection",
                "Segment detection failed:\n"
                "The image and segment mask must have the same dimensions.",
            )
        ]
        assert "dieselbe Groesse" not in window._status_bar.currentMessage()
    finally:
        window.close()


def test_save_time_model_error_is_english_in_main_window(
    app,
    monkeypatch,
    tmp_path,
) -> None:
    messages: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "gui.main_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(tmp_path / "broken.dig"), ""),
    )
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.critical",
        lambda _parent, title, message: messages.append((title, message)),
    )
    document = Document()
    document.coord_system.axes_curve.name = "Axis data"
    window = MainWindow()
    try:
        window._document = document
        window._language_actions["en"].trigger()
        app.processEvents()

        assert not window._on_save_dig()
        assert messages == [
            (
                "Error",
                "Save failed:\nThe axis curve must be named 'Axes', not 'Axis data'.",
            )
        ]
        assert not (tmp_path / "broken.dig").exists()
    finally:
        window.close()


def test_values_dialog_localizes_export_error(app, monkeypatch) -> None:
    def reject_table(*_args, **_kwargs):
        raise ValueError("Exportwert ist nicht endlich")

    monkeypatch.setattr(Exporter, "build_display_table", reject_table)
    set_language("en")
    dialog = DataValuesDialog(Document(), object())
    try:
        assert dialog._count_label.text() == (
            "The values could not be generated: The export value is not finite"
        )
    finally:
        dialog.close()


def test_fit_dialog_localizes_analyzer_error(app, monkeypatch) -> None:
    monkeypatch.setattr(
        Exporter,
        "_get_graph_points",
        lambda *_args, **_kwargs: [(0.0, 1.0), (1.0, 2.0)],
    )

    def reject_fit(*_args, **_kwargs):
        raise ValueError("Mindestens zwei verschiedene x-Werte sind erforderlich.")

    monkeypatch.setattr(CurveAnalyzer, "fit", reject_fit)
    set_language("en")
    dialog = FitAnalysisDialog(Document(), object())
    try:
        dialog._on_compute()
        assert dialog._formula_label.text() == (
            "Error: At least two distinct x values are required."
        )
    finally:
        dialog.close()


def test_spline_formula_is_language_neutral_in_english_dialog(app) -> None:
    result = CurveAnalyzer().fit(
        [0.0, 1.0, 2.0, 3.0],
        [0.0, 1.0, 4.0, 9.0],
        FitStrategy.SPLINE,
    )
    set_language("en")
    dialog = FitAnalysisDialog(Document(), object())
    try:
        dialog._show_result(result)
        assert dialog._formula_label.text() == "y = Spline(x)  [k=3, n=4]"
        assert "Punkte" not in dialog._formula_label.text()
    finally:
        dialog.close()
