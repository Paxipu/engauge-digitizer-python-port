from __future__ import annotations

import os
import random

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QColor,
    QCloseEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPixmap,
)
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from gui import screen_capture as screen_capture_module  # noqa: E402
from gui.screen_capture import (  # noqa: E402
    ScreenCaptureDialog,
    ScreenCaptureError,
    ScreenSnapshot,
    capture_screen_snapshots,
    compose_desktop_preview,
    compose_selection,
    create_screen_capture_dialog,
    exec_screen_capture,
    normalized_drag_rect,
    selection_pixel_size,
    virtual_desktop_geometry,
)


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def _solid_image(width: int, height: int, color: QColor) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(color)
    return image


def _snapshots() -> list[ScreenSnapshot]:
    return [
        ScreenSnapshot(
            QRect(-100, -20, 100, 60),
            _solid_image(100, 60, QColor("red")),
            name="normal",
        ),
        ScreenSnapshot(
            QRect(0, 0, 100, 50),
            _solid_image(200, 100, QColor("blue")),
            name="hidpi",
        ),
    ]


def test_snapshot_infers_native_pixel_scale_and_copies_inputs():
    geometry = QRect(-50, 10, 50, 25)
    image = _solid_image(100, 75, QColor("green"))
    snapshot = ScreenSnapshot(geometry, image)

    assert snapshot.scale_x == pytest.approx(2.0)
    assert snapshot.scale_y == pytest.approx(3.0)
    geometry.moveTo(999, 999)
    image.fill(QColor("black"))
    assert snapshot.geometry.topLeft() == QPoint(-50, 10)
    assert snapshot.image.pixelColor(0, 0) == QColor("green")


@pytest.mark.parametrize(
    ("geometry", "image"),
    [
        (QRect(0, 0, 0, 10), _solid_image(1, 1, QColor("red"))),
        (QRect(0, 0, 10, 10), QImage()),
    ],
)
def test_snapshot_rejects_empty_geometry_or_image(geometry, image):
    with pytest.raises(ValueError):
        ScreenSnapshot(geometry, image)


def test_virtual_geometry_keeps_negative_monitor_coordinates():
    assert virtual_desktop_geometry(_snapshots()) == QRect(-100, -20, 200, 70)
    with pytest.raises(ScreenCaptureError, match="keine Bildschirmabbilder"):
        virtual_desktop_geometry([])


def test_reverse_drag_uses_same_half_open_rectangle():
    expected = QRect(10, 20, 70, 50)
    assert normalized_drag_rect(QPoint(10, 20), QPoint(80, 70)) == expected
    assert normalized_drag_rect(QPoint(80, 70), QPoint(10, 20)) == expected


def test_single_hidpi_monitor_selection_is_native_and_not_resampled():
    image = QImage(200, 100, QImage.Format.Format_RGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            image.setPixelColor(x, y, QColor(x % 256, y % 256, 17))
    image.setDevicePixelRatio(2.0)
    snapshot = ScreenSnapshot(QRect(-50, 0, 100, 50), image)
    selection = QRect(-40, 5, 20, 10)

    result = compose_selection([snapshot], selection)

    assert result.size() == QSize(40, 20)
    assert result.devicePixelRatio() == pytest.approx(1.0)
    assert result.pixelColor(0, 0) == QColor(20, 10, 17)
    assert result.pixelColor(39, 19) == QColor(59, 29, 17)
    assert selection_pixel_size([snapshot], selection) == QSize(40, 20)


def test_mixed_dpi_monitors_are_composed_at_highest_participating_scale():
    snapshots = _snapshots()
    selection = QRect(-20, 10, 40, 20)

    result = compose_selection(snapshots, selection)

    assert result.size() == QSize(80, 40)
    assert selection_pixel_size(snapshots, selection) == QSize(80, 40)
    assert result.pixelColor(0, 20) == QColor("red")
    assert result.pixelColor(39, 20) == QColor("red")
    assert result.pixelColor(40, 20) == QColor("blue")
    assert result.pixelColor(79, 20) == QColor("blue")


def test_staggered_monitor_gap_is_black_in_composed_selection():
    snapshots = _snapshots()
    # At global y=-10 only the left screen exists; the top-right quarter is a
    # genuine hole in the rectangular virtual desktop.
    result = compose_selection(snapshots, QRect(-10, -10, 20, 20))

    assert result.size() == QSize(40, 40)
    assert result.pixelColor(5, 5) == QColor("red")
    assert result.pixelColor(35, 5) == QColor("black")
    assert result.pixelColor(35, 35) == QColor("blue")


def test_preview_uses_logical_virtual_desktop_coordinates():
    preview = compose_desktop_preview(_snapshots())

    assert preview.size() == QSize(200, 70)
    assert preview.pixelColor(0, 0) == QColor("red")
    assert preview.pixelColor(150, 10) == QColor("black")
    assert preview.pixelColor(150, 30) == QColor("blue")


def test_empty_or_off_desktop_selection_is_rejected():
    snapshots = _snapshots()
    with pytest.raises(ScreenCaptureError, match="leer"):
        compose_selection(snapshots, QRect(0, 0, 0, 10))
    with pytest.raises(ScreenCaptureError, match="keinem Bildschirm"):
        compose_selection(snapshots, QRect(500, 500, 10, 10))


def test_dialog_is_topmost_crosshair_and_accepts_reverse_selection(app):
    dialog = ScreenCaptureDialog(_snapshots(), minimum_selection_size=4)
    captured: list[QImage] = []
    dialog.image_captured.connect(captured.append)
    dialog._drag_start = QPoint(140, 45)
    dialog._drag_end = QPoint(80, 25)

    assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert dialog.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert dialog.cursor().shape() == Qt.CursorShape.CrossCursor
    assert dialog.selection_rect == QRect(-20, 5, 60, 20)
    assert dialog._complete_selection()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert len(captured) == 1
    assert captured[0].size() == QSize(120, 40)
    assert dialog.captured_image is not captured[0]


def test_dialog_ignores_too_small_selection_and_cancel_signal_fires_once(app):
    dialog = create_screen_capture_dialog(
        snapshots=_snapshots(), minimum_selection_size=QSize(8, 6)
    )
    cancelled: list[bool] = []
    dialog.cancelled.connect(lambda: cancelled.append(True))
    dialog._drag_start = QPoint(10, 10)
    dialog._drag_end = QPoint(17, 15)

    assert not dialog._complete_selection()
    assert dialog.selection_rect.isEmpty()
    assert dialog.captured_image is None

    dialog.reject()
    dialog.reject()
    assert cancelled == [True]
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_dialog_maps_local_selection_to_negative_global_origin(app):
    dialog = ScreenCaptureDialog(_snapshots())
    dialog._drag_start = QPoint(80, 40)
    dialog._drag_end = QPoint(20, 10)

    assert dialog.selection_rect == QRect(-80, -10, 60, 30)


def test_escape_and_right_click_cancel_the_dialog(app):
    escape_dialog = ScreenCaptureDialog(_snapshots())
    escape_cancelled: list[bool] = []
    escape_dialog.cancelled.connect(lambda: escape_cancelled.append(True))
    escape_dialog.keyPressEvent(
        QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert escape_cancelled == [True]
    assert escape_dialog.result() == QDialog.DialogCode.Rejected

    right_dialog = ScreenCaptureDialog(_snapshots())
    right_cancelled: list[bool] = []
    right_dialog.cancelled.connect(lambda: right_cancelled.append(True))
    right_dialog.mousePressEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(10, 10),
            QPointF(-90, -10),
            Qt.MouseButton.RightButton,
            Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert right_cancelled == [True]
    assert right_dialog.result() == QDialog.DialogCode.Rejected


def test_dialog_rejects_a_selection_entirely_inside_virtual_desktop_gap(app):
    dialog = ScreenCaptureDialog(_snapshots(), minimum_selection_size=4)
    # Global (10, -15)..(30, -5) is in the hole above the right monitor.
    dialog._drag_start = QPoint(110, 5)
    dialog._drag_end = QPoint(130, 15)

    assert not dialog._complete_selection()
    assert dialog.captured_image is None
    assert dialog.selection_rect.isEmpty()


@pytest.mark.parametrize(
    ("scale_x", "scale_y", "message"),
    [
        (0.0, 1.0, "horizontal"),
        (float("inf"), 1.0, "horizontal"),
        (1.0, 0.0, "vertikal"),
        (1.0, float("nan"), "vertikal"),
    ],
)
def test_snapshot_rejects_nonpositive_or_nonfinite_explicit_scales(
    scale_x, scale_y, message
):
    with pytest.raises(ValueError, match=message):
        ScreenSnapshot(
            QRect(0, 0, 10, 10),
            _solid_image(10, 10, QColor("red")),
            scale_x=scale_x,
            scale_y=scale_y,
        )


class _FakeScreen:
    def __init__(self, pixmap: QPixmap, *, name: str = "Monitor A") -> None:
        self._pixmap = pixmap
        self._name = name
        self.grabbed_window_ids: list[int] = []

    def geometry(self) -> QRect:
        return QRect(-20, 30, 40, 20)

    def grabWindow(self, window_id: int) -> QPixmap:  # noqa: N802
        self.grabbed_window_ids.append(window_id)
        return self._pixmap

    def name(self) -> str:
        return self._name


def test_capture_screen_snapshots_uses_supplied_and_application_screens(
    app, monkeypatch
):
    del app
    pixmap = QPixmap.fromImage(_solid_image(80, 60, QColor("magenta")))
    supplied = _FakeScreen(pixmap)

    snapshots = capture_screen_snapshots(screen for screen in [supplied])
    assert len(snapshots) == 1
    assert snapshots[0].geometry == QRect(-20, 30, 40, 20)
    assert snapshots[0].image.size() == QSize(80, 60)
    assert snapshots[0].name == "Monitor A"
    assert supplied.grabbed_window_ids == [0]

    discovered = _FakeScreen(pixmap, name="Automatically discovered")

    class _FakeGuiApplication:
        @staticmethod
        def screens():
            return [discovered]

    monkeypatch.setattr(
        screen_capture_module,
        "QGuiApplication",
        _FakeGuiApplication,
    )
    automatic = capture_screen_snapshots()
    assert [snapshot.name for snapshot in automatic] == ["Automatically discovered"]
    assert discovered.grabbed_window_ids == [0]


def test_capture_screen_snapshots_reports_missing_or_failed_screens(app):
    del app
    with pytest.raises(ScreenCaptureError, match="kein Bildschirm"):
        capture_screen_snapshots([])

    failed = _FakeScreen(QPixmap(), name="")
    with pytest.raises(ScreenCaptureError, match="unbekannt"):
        capture_screen_snapshots([failed])
    assert failed.grabbed_window_ids == [0]


def test_selection_pixel_size_is_empty_off_desktop_and_tiny_mixed_dpi_fails():
    snapshots = _snapshots()
    assert selection_pixel_size(snapshots, QRect(500, 500, 10, 10)).isEmpty()

    tiny_scale_snapshots = [
        ScreenSnapshot(
            QRect(0, 0, 1, 1),
            _solid_image(1, 1, QColor("red")),
            scale_x=0.1,
            scale_y=0.1,
        ),
        ScreenSnapshot(
            QRect(1, 0, 1, 1),
            _solid_image(1, 1, QColor("blue")),
            scale_x=0.1,
            scale_y=0.1,
        ),
    ]
    with pytest.raises(ScreenCaptureError, match="leer"):
        compose_selection(tiny_scale_snapshots, QRect(0, 0, 2, 1))


@pytest.mark.parametrize("minimum_size", [0, -2, QSize(1, 0), QSize(-1, 2)])
def test_dialog_rejects_invalid_minimum_selection_sizes(app, minimum_size):
    del app
    with pytest.raises(ValueError, match="Mindestauswahl"):
        ScreenCaptureDialog(_snapshots(), minimum_selection_size=minimum_size)


def test_dialog_can_capture_screens_lazily_and_clips_selection(app, monkeypatch):
    del app
    captured_calls: list[bool] = []

    def _capture():
        captured_calls.append(True)
        return _snapshots()

    monkeypatch.setattr(screen_capture_module, "capture_screen_snapshots", _capture)
    dialog = ScreenCaptureDialog(None, minimum_selection_size=3)

    assert captured_calls == [True]
    assert dialog.minimum_selection_size == QSize(3, 3)
    assert dialog.selection_rect.isEmpty()
    dialog._drag_start = QPoint(-25, -10)
    dialog._drag_end = QPoint(25, 20)
    assert dialog.selection_rect == QRect(-100, -20, 25, 20)


def _render_dialog(dialog: ScreenCaptureDialog) -> QImage:
    rendered = QImage(dialog.size(), QImage.Format.Format_RGB32)
    rendered.fill(QColor("black"))
    dialog.render(rendered)
    return rendered


def test_dialog_paints_crosshair_selection_border_and_dimension_label(app):
    dialog = ScreenCaptureDialog(_snapshots())
    baseline = _render_dialog(dialog)

    dialog._cursor_position = QPoint(50, 35)
    crosshair = _render_dialog(dialog)
    assert any(
        baseline.pixelColor(50, y) != crosshair.pixelColor(50, y)
        for y in range(dialog.height())
    )

    dialog._drag_start = QPoint(5, 1)
    dialog._drag_end = QPoint(55, 25)
    selection_at_top = _render_dialog(dialog)
    assert selection_at_top.pixelColor(20, 15).red() > baseline.pixelColor(20, 15).red()
    border = selection_at_top.pixelColor(5, 1)
    assert border.green() > border.red()
    assert border.blue() > border.red()

    # A lower selection has enough room for the dimension label above it and
    # exercises the alternative label-placement path.
    dialog._drag_start = QPoint(80, 45)
    dialog._drag_end = QPoint(145, 65)
    selection_at_bottom = _render_dialog(dialog)
    assert selection_at_bottom != selection_at_top


def _mouse_event(
    event_type: QEvent.Type,
    point: QPointF,
    button: Qt.MouseButton,
    buttons: Qt.MouseButton,
) -> QMouseEvent:
    return QMouseEvent(
        event_type,
        point,
        point,
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


def test_dialog_mouse_drag_events_capture_selected_region(app):
    del app
    dialog = ScreenCaptureDialog(_snapshots(), minimum_selection_size=4)
    captured: list[QImage] = []
    dialog.image_captured.connect(captured.append)

    press = _mouse_event(
        QEvent.Type.MouseButtonPress,
        QPointF(20, 20),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
    )
    dialog.mousePressEvent(press)
    assert press.isAccepted()
    assert dialog.selection_rect.isEmpty()

    move = _mouse_event(
        QEvent.Type.MouseMove,
        QPointF(50, 40),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
    )
    dialog.mouseMoveEvent(move)
    assert move.isAccepted()
    assert dialog.selection_rect == QRect(-80, 0, 30, 20)

    release = _mouse_event(
        QEvent.Type.MouseButtonRelease,
        QPointF(50, 40),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
    )
    dialog.mouseReleaseEvent(release)
    assert release.isAccepted()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert [image.size() for image in captured] == [QSize(30, 20)]


def test_dialog_tracks_hover_and_ignores_unhandled_input(app):
    del app
    dialog = ScreenCaptureDialog(_snapshots())

    hover = _mouse_event(
        QEvent.Type.MouseMove,
        QPointF(33, 22),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
    )
    dialog.mouseMoveEvent(hover)
    assert dialog._cursor_position == QPoint(33, 22)
    assert dialog.selection_rect.isEmpty()

    middle_press = _mouse_event(
        QEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.MiddleButton,
    )
    dialog.mousePressEvent(middle_press)
    assert dialog._drag_start is None

    middle_release = _mouse_event(
        QEvent.Type.MouseButtonRelease,
        QPointF(20, 20),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.NoButton,
    )
    dialog.mouseReleaseEvent(middle_release)
    dialog.keyPressEvent(
        QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_A,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert dialog.result() == 0


def test_close_event_cancels_only_once(app):
    del app
    dialog = ScreenCaptureDialog(_snapshots())
    cancelled: list[bool] = []
    dialog.cancelled.connect(lambda: cancelled.append(True))

    first = QCloseEvent()
    dialog.closeEvent(first)
    second = QCloseEvent()
    dialog.closeEvent(second)

    assert first.isAccepted()
    assert second.isAccepted()
    assert cancelled == [True]


@pytest.mark.parametrize(
    ("result", "expected_size"),
    [
        (QDialog.DialogCode.Rejected, None),
        (QDialog.DialogCode.Accepted, QSize(12, 8)),
    ],
)
def test_exec_screen_capture_returns_none_or_captured_image(
    monkeypatch, result, expected_size
):
    calls: list[tuple[object, object, object]] = []
    released: list[bool] = []
    image = _solid_image(12, 8, QColor("cyan"))

    class _FakeDialog:
        captured_image = image

        @staticmethod
        def exec():
            return result

        @staticmethod
        def release_resources():
            released.append(True)

    def _create(parent=None, *, snapshots=None, minimum_selection_size=None):
        calls.append((parent, snapshots, minimum_selection_size))
        return _FakeDialog()

    marker_parent = object()
    marker_snapshots = _snapshots()
    monkeypatch.setattr(screen_capture_module, "create_screen_capture_dialog", _create)

    captured = exec_screen_capture(
        marker_parent,
        snapshots=marker_snapshots,
        minimum_selection_size=9,
    )
    assert calls == [(marker_parent, marker_snapshots, 9)]
    assert released == [True]
    if expected_size is None:
        assert captured is None
    else:
        assert captured is image
        assert captured.size() == expected_size


def test_normalized_drag_rect_randomized_invariants():
    randomizer = random.Random(0xE6A6E)
    for _ in range(250):
        start = QPoint(
            randomizer.randint(-10_000, 10_000), randomizer.randint(-10_000, 10_000)
        )
        end = QPoint(
            randomizer.randint(-10_000, 10_000), randomizer.randint(-10_000, 10_000)
        )
        forward = normalized_drag_rect(start, end)
        reverse = normalized_drag_rect(end, start)

        assert forward == reverse
        assert forward.x() == min(start.x(), end.x())
        assert forward.y() == min(start.y(), end.y())
        assert forward.width() == abs(end.x() - start.x())
        assert forward.height() == abs(end.y() - start.y())
