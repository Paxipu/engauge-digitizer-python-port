from __future__ import annotations

import copy
import math
import os
from pathlib import Path
import random
import sys

import pytest
from hypothesis import given, settings as hypothesis_settings, strategies as st

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image as PilImage  # noqa: E402
from PyQt6.QtCore import (  # noqa: E402
    QObject,
    QPoint,
    QPointF,
    QRectF,
    QLocale,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import (  # noqa: E402
    QColor,
    QCloseEvent,
    QImage,
    QPixmap,
    QValidator,
)
from PyQt6.QtTest import QSignalSpy, QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QTextBrowser  # noqa: E402

from core.models import (  # noqa: E402
    ColorFilterMode,
    CoordsType,
    CoordScale,
    Document,
    ModelColorFilter,
)
from gui.canvas import DigitizeCanvas  # noqa: E402
from gui.dialogs import (  # noqa: E402
    AxisPointDialog,
    FilterDialog,
    LicenseDialog,
    PointEditDialog,
    ScientificDoubleSpinBox,
)
from gui.main_window import MainWindow  # noqa: E402
from gui.global_hotkey import HotkeyResult  # noqa: E402
from gui.screen_capture import ScreenCaptureError  # noqa: E402


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture(scope="module")
def property_canvas(app):
    canvas = DigitizeCanvas()
    canvas.resize(720, 480)
    canvas.show()
    app.processEvents()
    yield canvas
    canvas.close()
    app.processEvents()


class _MemorySettings:
    """Minimaler, pro Test isolierter QSettings-Ersatz."""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def contains(self, key: str) -> bool:
        return key in self.values

    def value(self, key: str, default=None):
        return self.values.get(key, default)

    def setValue(self, key: str, value) -> None:  # noqa: N802 - QSettings API
        self.values[key] = value

    def sync(self) -> None:
        pass


class _WheelEvent:
    """Kleines, deterministisches Mausrad-Ereignis fuer Canvas-Tests."""

    def __init__(self, position: QPointF, delta: int) -> None:
        self._position = QPointF(position)
        self._delta = delta
        self.accepted = False
        self.ignored = False

    def angleDelta(self) -> QPoint:  # noqa: N802 - Qt API
        return QPoint(0, self._delta)

    @staticmethod
    def pixelDelta() -> QPoint:  # noqa: N802 - Qt API
        return QPoint()

    def position(self) -> QPointF:
        return QPointF(self._position)

    def accept(self) -> None:
        self.accepted = True

    def ignore(self) -> None:
        self.ignored = True


class _FakeCaptureDialog(QObject):
    image_captured = pyqtSignal(QImage)
    cancelled = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.shown = False
        self.hidden = False
        self.deleted = False
        self.raised = False
        self.activated = False

    def show(self) -> None:
        self.shown = True

    def hide(self) -> None:
        self.hidden = True

    def raise_(self) -> None:
        self.raised = True

    def activateWindow(self) -> None:  # noqa: N802 - Qt API
        self.activated = True

    def deleteLater(self) -> None:  # noqa: N802 - Qt API
        self.deleted = True
        super().deleteLater()


class _FakeGlobalHotkeyService(QObject):
    activated = pyqtSignal()

    def __init__(
        self,
        result: HotkeyResult | None = None,
    ) -> None:
        super().__init__()
        self.result = result or HotkeyResult(True, True, "global aktiv")
        self.start_calls: list[object] = []
        self.stop_count = 0
        self.is_active = False

    def start(self, application=None) -> HotkeyResult:
        self.start_calls.append(application)
        self.is_active = self.result.active
        return self.result

    def stop(self) -> None:
        self.stop_count += 1
        self.is_active = False


class _ImmediateTimer:
    @staticmethod
    def singleShot(_delay: int, callback) -> None:  # noqa: N802 - Qt API
        callback()


def _set_typed_value(spin: ScientificDoubleSpinBox, text: str) -> float:
    spin.lineEdit().setText(text)
    spin.interpretText()
    return spin.value()


@pytest.mark.parametrize(
    ("locale", "text", "expected"),
    [
        (QLocale(QLocale.Language.English), "1e-12", 1e-12),
        (QLocale(QLocale.Language.English), "-2.5e3", -2500.0),
        (QLocale(QLocale.Language.German), "-2,5e3", -2500.0),
        (QLocale(QLocale.Language.German), ".5e2", 50.0),
        (QLocale(QLocale.Language.German), "1e300", 1e300),
        (QLocale(QLocale.Language.German), "-1e300", -1e300),
    ],
)
def test_scientific_spinbox_accepts_dot_comma_and_extreme_finite_values(
    app, locale: QLocale, text: str, expected: float
) -> None:
    spin = ScientificDoubleSpinBox()
    spin.setLocale(locale)
    spin.setRange(-1e300, 1e300)

    state, unchanged_text, position = spin.validate(text, len(text))

    assert state is QValidator.State.Acceptable
    assert unchanged_text == text
    assert position == len(text)
    assert spin.valueFromText(text) == pytest.approx(expected)


@pytest.mark.parametrize(
    "text",
    ["1e301", "-1e301", "1e309", "1e-400", "nan", "inf", "-inf", "1,2,3", "--1"],
)
def test_scientific_spinbox_rejects_overflow_underflow_and_malformed_values(
    app, text: str
) -> None:
    spin = ScientificDoubleSpinBox()
    spin.setRange(-1e300, 1e300)

    state, _, _ = spin.validate(text, len(text))

    assert state is QValidator.State.Invalid


@pytest.mark.parametrize("text", ["", "+", "-", ".", "1e", "1e-", "1e+"])
def test_scientific_spinbox_keeps_incomplete_typing_editable(app, text: str) -> None:
    spin = ScientificDoubleSpinBox()
    spin.setRange(-1e300, 1e300)

    state, _, _ = spin.validate(text, len(text))

    assert state is QValidator.State.Intermediate


def test_axis_and_axis_edit_dialogs_commit_scientific_notation(app) -> None:
    locale = QLocale(QLocale.Language.German, QLocale.Country.Germany)
    axis_dialog = AxisPointDialog()
    axis_dialog._x_spin.setLocale(locale)
    axis_dialog._y_spin.setLocale(locale)

    assert _set_typed_value(axis_dialog._x_spin, "1e-12") == pytest.approx(1e-12)
    assert _set_typed_value(axis_dialog._y_spin, "-2,5e3") == pytest.approx(-2500)
    assert axis_dialog.get_coords()[:2] == pytest.approx((1e-12, -2500.0))

    edit_dialog = PointEditDialog(
        identifier="Axes\tpoint\t0",
        graph_x=1.0,
        graph_y=2.0,
        is_axis=True,
    )
    assert edit_dialog._gx_spin is not None
    assert edit_dialog._gy_spin is not None
    edit_dialog._gx_spin.setLocale(locale)
    edit_dialog._gy_spin.setLocale(locale)
    _set_typed_value(edit_dialog._gx_spin, "3,75e-9")
    _set_typed_value(edit_dialog._gy_spin, "-4.25e12")

    assert edit_dialog.get_graph_pos() == pytest.approx((3.75e-9, -4.25e12))


def test_filter_dialog_debounces_live_preview_and_cancel_keeps_source_model(
    app,
) -> None:
    source = ModelColorFilter(
        mode=ColorFilterMode.INTENSITY,
        low=0.1,
        high=0.8,
        raw_attributes={"FutureOption": "must survive"},
    )
    original = copy.deepcopy(source)
    dialog = FilterDialog(source)
    spy = QSignalSpy(dialog.preview_changed)

    dialog._low_slider.setValue(200_000)
    dialog._low_slider.setValue(300_000)
    dialog._high_slider.setValue(700_000)
    assert len(spy) == 0

    assert spy.wait(1_000)

    assert len(spy) == 1
    emitted_model = spy[0][0]
    assert emitted_model is not source
    assert emitted_model.low == pytest.approx(0.3)
    assert emitted_model.high == pytest.approx(0.7)
    assert emitted_model.raw_attributes == source.raw_attributes

    # Ein unmittelbar abgebrochener weiterer Reglerimpuls darf spaeter weder
    # das Dokument noch die sichtbare Vorschau erneut veraendern.
    dialog._high_slider.setValue(650_000)
    dialog.reject()
    QTest.qWait(dialog._preview_timer.interval() + 30)

    assert len(spy) == 1
    assert source == original
    assert dialog.get_model() == original


def test_filter_dialog_titlebar_close_cancels_pending_live_preview(app) -> None:
    source = ModelColorFilter(low=0.12, high=0.91)
    original = copy.deepcopy(source)
    dialog = FilterDialog(source)
    emitted: list[ModelColorFilter] = []
    dialog.preview_changed.connect(emitted.append)
    dialog.show()
    app.processEvents()

    dialog._low_slider.setValue(456_789)
    assert dialog._preview_timer.isActive()
    assert dialog.close()
    QTest.qWait(dialog._preview_timer.interval() + 30)

    assert emitted == []
    assert source == original
    assert dialog.get_model() == original


def test_main_window_connects_filter_live_preview_but_reject_keeps_document(
    app, monkeypatch
) -> None:
    window = MainWindow(settings=_MemorySettings())
    window._document = Document()
    window._pil_image = PilImage.new("RGB", (12, 8), "white")
    original = copy.deepcopy(window._document.model_color_filter)
    previews: list[tuple[ModelColorFilter, bool]] = []

    def record_preview(model=None, *, temporary: bool = False) -> bool:
        previews.append((copy.deepcopy(model), temporary))
        return True

    def exercise_and_reject(dialog: FilterDialog):
        dialog._low_slider.setValue(234_567)
        dialog._emit_preview()
        dialog.reject()
        return dialog.DialogCode.Rejected

    monkeypatch.setattr(window, "_refresh_filter_preview", record_preview)
    monkeypatch.setattr("gui.main_window.FilterDialog.exec", exercise_and_reject)

    window._on_settings_filter()

    assert len(previews) == 2
    assert all(temporary for _, temporary in previews)
    assert previews[-1][0].low == pytest.approx(0.234567)
    assert window._document.model_color_filter == original
    assert not window._dirty
    assert not window._btn_filter_preview.isChecked()


def test_filter_overlay_is_fully_opaque_and_replaced_atomically(app) -> None:
    canvas = DigitizeCanvas()
    base = QPixmap(40, 30)
    base.fill(QColor("red"))
    canvas.set_image(base)
    first_mask = QPixmap(40, 30)
    first_mask.fill(QColor("white"))

    canvas.set_filtered_overlay(first_mask)

    items = canvas.scene().items()
    assert len(items) == 2
    overlay = items[0]
    assert overlay.opacity() == pytest.approx(1.0)

    second_mask = QPixmap(40, 30)
    second_mask.fill(QColor("black"))
    canvas.set_filtered_overlay(second_mask)
    items = canvas.scene().items()
    assert len(items) == 2
    assert items[0].opacity() == pytest.approx(1.0)

    canvas.set_filtered_overlay(None)
    assert len(canvas.scene().items()) == 1
    canvas.close()
    app.processEvents()


def test_zoom_keeps_cursor_anchor_for_small_image_across_random_sequence(app) -> None:
    canvas = DigitizeCanvas()
    canvas.resize(900, 600)
    canvas.show()
    app.processEvents()
    pixmap = QPixmap(100, 80)
    pixmap.fill(QColor("white"))
    canvas.set_image(pixmap)
    app.processEvents()

    # Der gueltige Bildbereich bleibt exakt, die groessere View-Navigation
    # stellt aber schon vor dem ersten Scrollleisten-Uebergang Reserven bereit.
    assert canvas.scene().sceneRect() == QRectF(0.0, 0.0, 100.0, 80.0)
    assert canvas.sceneRect().contains(canvas.scene().sceneRect())
    assert canvas.sceneRect().width() > canvas.scene().sceneRect().width()
    assert (
        canvas.horizontalScrollBar().maximum() > canvas.horizontalScrollBar().minimum()
    )
    viewport_rect = canvas.viewport().rect()
    mapped_corners = [
        canvas.mapFromScene(canvas.scene().sceneRect().topLeft()),
        canvas.mapFromScene(canvas.scene().sceneRect().bottomRight()),
    ]
    assert all(viewport_rect.contains(corner) for corner in mapped_corners)

    rng = random.Random(0xE6A9E)
    observed_directions: set[int] = set()
    for _ in range(240):
        x = rng.randrange(5, canvas.viewport().width() - 5)
        y = rng.randrange(5, canvas.viewport().height() - 5)
        delta = 120 if rng.random() < 0.53 else -120
        observed_directions.add(delta)
        event = _WheelEvent(QPointF(x, y), delta)
        viewport_point = event.position().toPoint()
        before = canvas.mapToScene(viewport_point)

        canvas.wheelEvent(event)  # type: ignore[arg-type]

        after = canvas.mapToScene(viewport_point)
        anchor_error = math.hypot(after.x() - before.x(), after.y() - before.y())
        assert anchor_error <= 1e-9
        assert event.accepted

    assert observed_directions == {-120, 120}
    canvas.close()
    app.processEvents()


@hypothesis_settings(max_examples=30, deadline=None)
@given(
    events=st.lists(
        st.tuples(
            st.floats(
                min_value=0.01,
                max_value=0.99,
                allow_nan=False,
                allow_infinity=False,
            ),
            st.floats(
                min_value=0.01,
                max_value=0.99,
                allow_nan=False,
                allow_infinity=False,
            ),
            st.sampled_from([-120, 120]),
        ),
        min_size=1,
        max_size=60,
    )
)
def test_zoom_cursor_anchor_property_for_arbitrary_positions_and_directions(
    property_canvas: DigitizeCanvas,
    events: list[tuple[float, float, int]],
) -> None:
    """Property: Skalieren veraendert nie den Bildpunkt unter dem Cursor."""
    canvas = property_canvas
    pixmap = QPixmap(73, 41)
    pixmap.fill(QColor("white"))
    canvas.set_image(pixmap)

    for relative_x, relative_y, delta in events:
        x = 1 + round(relative_x * (canvas.viewport().width() - 2))
        y = 1 + round(relative_y * (canvas.viewport().height() - 2))
        event = _WheelEvent(QPointF(x, y), delta)
        viewport_point = event.position().toPoint()
        before = canvas.mapToScene(viewport_point)

        canvas.wheelEvent(event)  # type: ignore[arg-type]

        after = canvas.mapToScene(viewport_point)
        anchor_error = math.hypot(after.x() - before.x(), after.y() - before.y())
        assert anchor_error <= 1e-9


def test_axis_scale_status_is_permanently_visible_and_tracks_both_axis_types(
    app,
) -> None:
    window = MainWindow(settings=_MemorySettings())
    window.show()
    app.processEvents()

    assert window._axis_scale_info.isVisible()
    assert "kein Dokument" in window._axis_scale_info.text()

    window._document = Document()
    coords = window._document.model_coords
    coords.coords_type = CoordsType.CARTESIAN
    coords.scale_x_theta = CoordScale.LOG
    coords.scale_y_radius = CoordScale.LINEAR
    window._update_ui_state()
    assert "Kartesisch" in window._axis_scale_info.text()
    assert "X-Achse: Logarithmisch" in window._axis_scale_info.text()
    assert "Y-Achse: Linear" in window._axis_scale_info.text()

    coords.coords_type = CoordsType.POLAR
    coords.scale_x_theta = CoordScale.LINEAR
    coords.scale_y_radius = CoordScale.LOG
    window._update_ui_state()
    assert "Polar" in window._axis_scale_info.text()
    assert "Theta: Linear" in window._axis_scale_info.text()
    assert "Radius: Logarithmisch" in window._axis_scale_info.text()
    assert window._axis_scale_info.isVisible()
    window.hide()


def test_global_hotkey_starts_capture_from_service_and_reuses_reentrancy_guard(
    app,
    monkeypatch,
) -> None:
    settings = _MemorySettings()
    service = _FakeGlobalHotkeyService()
    window = MainWindow(
        settings=settings,
        global_hotkey_service=service,
    )
    window.show()
    app.processEvents()
    dialogs: list[_FakeCaptureDialog] = []

    def create_dialog(_parent):
        dialog = _FakeCaptureDialog()
        dialogs.append(dialog)
        return dialog

    monkeypatch.setattr("gui.main_window.QTimer", _ImmediateTimer)
    monkeypatch.setattr(
        "gui.main_window.create_screen_capture_dialog",
        create_dialog,
    )

    result = window.start_global_capture_hotkey()
    assert result.active
    assert service.start_calls == [app]
    assert window._act_global_capture_hotkey.isChecked()

    service.activated.emit()
    assert window._screen_capture_in_progress
    service.activated.emit()
    app.processEvents()

    assert len(dialogs) == 1
    assert dialogs[0].shown
    assert window._screen_capture_in_progress

    dialogs[0].cancelled.emit()
    app.processEvents()
    assert not window._screen_capture_in_progress
    window.stop_global_capture_hotkey()
    assert service.stop_count == 1
    window.hide()


def test_global_hotkey_preference_toggle_and_registration_failure_keep_local_key(
    app,
) -> None:
    settings = _MemorySettings()
    settings.setValue("global_hotkey/enabled", False)
    service = _FakeGlobalHotkeyService(
        HotkeyResult(
            False,
            True,
            "Tastenkombination bereits belegt; lokaler Fallback aktiv.",
        )
    )
    window = MainWindow(
        settings=settings,
        global_hotkey_service=service,
    )

    disabled = window.start_global_capture_hotkey()
    assert not disabled.active
    assert service.start_calls == []
    assert not window._act_global_capture_hotkey.isChecked()
    assert window._act_capture_screen.shortcut().toString() == "Ctrl+Shift+X"

    window._on_global_capture_hotkey_toggled(True, show_error=False)
    assert settings.value("global_hotkey/enabled") is True
    assert len(service.start_calls) == 1
    assert window._act_global_capture_hotkey.isChecked()
    assert "bereits belegt" in window._act_global_capture_hotkey.statusTip()
    assert "nicht aktiv" in window._act_global_capture_hotkey.text()
    assert window._act_capture_screen.isEnabled()

    window._on_global_capture_hotkey_toggled(False)
    assert settings.value("global_hotkey/enabled") is False
    assert service.stop_count == 1
    assert not window._act_global_capture_hotkey.isChecked()
    window.hide()


def test_global_capture_cancel_restores_background_without_activation(
    app,
    monkeypatch,
) -> None:
    service = _FakeGlobalHotkeyService()
    window = MainWindow(
        settings=_MemorySettings(),
        global_hotkey_service=service,
    )
    window.show()
    app.processEvents()
    dialog = _FakeCaptureDialog()
    restore_calls: list[bool] = []

    monkeypatch.setattr("gui.main_window.QTimer", _ImmediateTimer)
    monkeypatch.setattr(
        "gui.main_window.create_screen_capture_dialog",
        lambda _parent: dialog,
    )
    monkeypatch.setattr(
        window,
        "_restore_after_screen_capture",
        lambda *, activate: restore_calls.append(activate),
    )
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)

    window._on_global_capture_hotkey()
    assert window._screen_capture_triggered_globally
    dialog.cancelled.emit()
    app.processEvents()

    assert restore_calls == [False]
    assert not window._screen_capture_in_progress
    window.hide()


def test_accepted_window_close_stops_injected_global_hotkey(app, monkeypatch):
    service = _FakeGlobalHotkeyService()
    window = MainWindow(
        settings=_MemorySettings(),
        global_hotkey_service=service,
    )
    service.is_active = True
    monkeypatch.setattr(window, "_confirm_discard_changes", lambda: True)
    event = QCloseEvent()

    window.closeEvent(event)

    assert event.isAccepted()
    assert service.stop_count == 1


def test_rejected_window_close_keeps_injected_global_hotkey(app, monkeypatch):
    service = _FakeGlobalHotkeyService()
    window = MainWindow(
        settings=_MemorySettings(),
        global_hotkey_service=service,
    )
    service.is_active = True
    monkeypatch.setattr(window, "_confirm_discard_changes", lambda: False)
    event = QCloseEvent()

    window.closeEvent(event)

    assert not event.isAccepted()
    assert service.stop_count == 0
    window.hide()


def test_screen_capture_success_hides_window_installs_image_and_restores_state(
    app, monkeypatch
) -> None:
    window = MainWindow(settings=_MemorySettings())
    previous = Document()
    window._document = previous
    window.setWindowState(Qt.WindowState.WindowMaximized)
    window.show()
    app.processEvents()
    dialog = _FakeCaptureDialog()
    hidden_at_creation: list[bool] = []
    discard_checks: list[bool] = []

    def create_dialog(parent):
        assert parent is None
        hidden_at_creation.append(window.isHidden())
        return dialog

    monkeypatch.setattr("gui.main_window.QTimer", _ImmediateTimer)
    monkeypatch.setattr("gui.main_window.create_screen_capture_dialog", create_dialog)
    monkeypatch.setattr(
        window,
        "_confirm_discard_changes",
        lambda: discard_checks.append(True) or True,
    )

    window._on_capture_screen_region()

    assert hidden_at_creation == [True]
    assert dialog.shown and dialog.raised and dialog.activated
    assert window._screen_capture_in_progress
    assert not window._act_capture_screen.isEnabled()

    image = QImage(3, 2, QImage.Format.Format_RGB32)
    image.fill(QColor(12, 34, 56))
    dialog.image_captured.emit(image)
    app.processEvents()

    assert discard_checks == [True]
    assert window._document is not None and window._document is not previous
    assert window._document.name == "Bildschirm-Ausschnitt"
    assert window._pil_image is not None
    assert window._pil_image.size == (3, 2)
    assert window._pil_image.getpixel((1, 1)) == (12, 34, 56)
    assert not window._screen_capture_in_progress
    assert window._act_capture_screen.isEnabled()
    assert dialog.hidden and dialog.deleted
    assert window.isVisible()
    assert window.windowState() & Qt.WindowState.WindowMaximized
    window._set_dirty(False)
    window.hide()


def test_screen_capture_cancel_restores_window_without_touching_document(
    app, monkeypatch
) -> None:
    window = MainWindow(settings=_MemorySettings())
    current = Document()
    window._document = current
    window._pil_image = PilImage.new("RGB", (4, 4), "blue")
    window._set_dirty(True)
    window.show()
    app.processEvents()
    dialog = _FakeCaptureDialog()
    discard_checks: list[bool] = []
    monkeypatch.setattr("gui.main_window.QTimer", _ImmediateTimer)
    monkeypatch.setattr(
        "gui.main_window.create_screen_capture_dialog", lambda _parent: dialog
    )
    monkeypatch.setattr(
        window,
        "_confirm_discard_changes",
        lambda: discard_checks.append(True) or True,
    )

    window._on_capture_screen_region()
    dialog.cancelled.emit()
    app.processEvents()

    assert window._document is current
    assert window._pil_image is not None
    assert window._pil_image.getpixel((0, 0)) == (0, 0, 255)
    assert window._dirty
    assert discard_checks == []
    assert not window._screen_capture_in_progress
    assert window._act_capture_screen.isEnabled()
    assert window.isVisible()
    assert "abgebrochen" in window._status_bar.currentMessage()
    window._set_dirty(False)
    window.hide()


def test_screen_capture_error_restores_window_and_preserves_document(
    app, monkeypatch
) -> None:
    window = MainWindow(settings=_MemorySettings())
    current = Document()
    window._document = current
    window._set_dirty(True)
    window.show()
    app.processEvents()
    warnings: list[str] = []
    discard_checks: list[bool] = []

    def fail_capture(_parent):
        assert window.isHidden()
        raise ScreenCaptureError("kein Desktop verfuegbar")

    monkeypatch.setattr("gui.main_window.QTimer", _ImmediateTimer)
    monkeypatch.setattr("gui.main_window.create_screen_capture_dialog", fail_capture)
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.warning",
        lambda _parent, _title, message: warnings.append(message),
    )
    monkeypatch.setattr(
        window,
        "_confirm_discard_changes",
        lambda: discard_checks.append(True) or True,
    )

    window._on_capture_screen_region()
    app.processEvents()

    assert window._document is current
    assert window._dirty
    assert discard_checks == []
    assert warnings and "kein Desktop verfuegbar" in warnings[0]
    assert not window._screen_capture_in_progress
    assert window._act_capture_screen.isEnabled()
    assert window.isVisible()
    assert "fehlgeschlagen" in window._status_bar.currentMessage()
    window._set_dirty(False)
    window.hide()


def test_selected_screen_capture_can_be_discarded_without_replacing_document(
    app, monkeypatch
) -> None:
    window = MainWindow(settings=_MemorySettings())
    current = Document()
    window._document = current
    window._set_dirty(True)
    window.show()
    app.processEvents()
    dialog = _FakeCaptureDialog()
    monkeypatch.setattr("gui.main_window.QTimer", _ImmediateTimer)
    monkeypatch.setattr(
        "gui.main_window.create_screen_capture_dialog", lambda _parent: dialog
    )
    monkeypatch.setattr(window, "_confirm_discard_changes", lambda: False)

    window._on_capture_screen_region()
    image = QImage(5, 5, QImage.Format.Format_RGB32)
    image.fill(QColor("green"))
    dialog.image_captured.emit(image)
    app.processEvents()

    assert window._document is current
    assert window._dirty
    assert "Dokument blieb unverändert" in window._status_bar.currentMessage()
    assert window.isVisible()
    window._set_dirty(False)
    window.hide()


def test_license_path_finds_source_license_and_prefers_bundle_override(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    source_path = MainWindow._license_file_path()
    expected_source = Path(__file__).resolve().parents[2] / "LICENSE"

    assert source_path == expected_source
    assert source_path is not None
    assert "GNU GENERAL PUBLIC LICENSE" in source_path.read_text(encoding="utf-8")

    bundled_license = tmp_path / "LICENSE"
    bundled_license.write_text("bundled license text", encoding="utf-8")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert MainWindow._license_file_path() == bundled_license


def test_license_dialog_is_copyable_and_about_names_author_version_and_license(
    app, monkeypatch
) -> None:
    license_text = "GNU GPL test text\nsecond line"
    dialog = LicenseDialog(license_text)
    browser = dialog.findChild(QTextBrowser)

    assert browser is not None
    assert browser.toPlainText() == license_text
    assert "GNU General Public License" in dialog.windowTitle()

    messages: list[str] = []
    monkeypatch.setattr(
        "gui.main_window.QMessageBox.about",
        lambda _parent, _title, message: messages.append(message),
    )
    window = MainWindow(settings=_MemorySettings())
    window._on_about()

    assert len(messages) == 1
    assert "Engauge Digitizer 13.0" in messages[0]
    assert "Mark Mitchell" in messages[0]
    assert "GPL-2.0-or-later" in messages[0]
