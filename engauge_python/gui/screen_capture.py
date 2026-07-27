"""DPI-aware desktop-region capture for the Qt user interface.

The module deliberately separates grabbing screens from selecting/composing a
region.  ``ScreenSnapshot`` instances can therefore be supplied by tests and
by callers which have to delay the grab until their main window is hidden.
All rectangles use Qt's *logical, global* desktop coordinates; returned images
contain actual image pixels and have a device-pixel ratio of 1.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Sequence

from PyQt6.QtCore import QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QCloseEvent,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
)
from PyQt6.QtWidgets import QDialog, QWidget

from .i18n import tr


class ScreenCaptureError(RuntimeError):
    """Raised when the desktop cannot be captured or a region is unavailable."""


def _rounded_pixel(value: float) -> int:
    """Round non-negative pixel boundaries without Python's bankers rounding."""

    return int(math.floor(value + 0.5))


@dataclass(slots=True)
class ScreenSnapshot:
    """One monitor image and its logical position in the virtual desktop.

    ``scale_x`` and ``scale_y`` describe physical image pixels per logical Qt
    coordinate.  They are inferred from image and geometry sizes when omitted.
    Explicit values are useful for deterministic tests and unusual platforms.
    """

    geometry: QRect
    image: QImage
    scale_x: float | None = None
    scale_y: float | None = None
    name: str = ""

    def __post_init__(self) -> None:
        self.geometry = QRect(self.geometry)
        # QImage nutzt implizites Sharing und trennt sich bei der ersten
        # Aenderung. So bleibt der Snapshot unabhaengig vom Aufrufer, ohne bei
        # mehreren 4K-Monitoren sofort den gesamten Puffer zu duplizieren.
        self.image = QImage(self.image)
        if self.geometry.width() <= 0 or self.geometry.height() <= 0:
            raise ValueError(tr("The screen geometry must have a positive size."))
        if self.image.isNull() or self.image.width() <= 0 or self.image.height() <= 0:
            raise ValueError(tr("The screen image must not be empty."))

        if self.scale_x is None:
            self.scale_x = self.image.width() / self.geometry.width()
        if self.scale_y is None:
            self.scale_y = self.image.height() / self.geometry.height()
        if not math.isfinite(self.scale_x) or self.scale_x <= 0:
            raise ValueError(tr("The horizontal screen scaling is invalid."))
        if not math.isfinite(self.scale_y) or self.scale_y <= 0:
            raise ValueError(tr("The vertical screen scaling is invalid."))

    @classmethod
    def from_qscreen(cls, screen) -> ScreenSnapshot:
        """Grab a native-pixel snapshot from a ``QScreen``."""

        geometry = QRect(screen.geometry())
        pixmap = screen.grabWindow(0)
        if pixmap.isNull():
            screen_name = screen.name() or tr("unknown")
            raise ScreenCaptureError(
                tr("Screen capture for '{screen}' failed.", screen=screen_name)
            )
        image = pixmap.toImage()
        # Pixel dimensions, rather than DPR metadata, are authoritative here.
        # Some Qt platform plugins report a DPR but already return logical-size
        # buffers, while others provide full native buffers.
        return cls(geometry, image, name=screen.name())


def capture_screen_snapshots(screens: Iterable | None = None) -> list[ScreenSnapshot]:
    """Capture every supplied/available ``QScreen`` before an overlay is shown."""

    if screens is None:
        screens = QGuiApplication.screens()
    screen_list = list(screens)
    if not screen_list:
        raise ScreenCaptureError(tr("No screen is available for capture."))
    return [ScreenSnapshot.from_qscreen(screen) for screen in screen_list]


def virtual_desktop_geometry(snapshots: Sequence[ScreenSnapshot]) -> QRect:
    """Return the union of all logical monitor rectangles, including negatives."""

    if not snapshots:
        raise ScreenCaptureError(tr("No screen images are available."))
    result = QRect(snapshots[0].geometry)
    for snapshot in snapshots[1:]:
        result = result.united(snapshot.geometry)
    return result


def normalized_drag_rect(start: QPoint, end: QPoint) -> QRect:
    """Create a half-open selection rectangle, independent of drag direction."""

    left = min(start.x(), end.x())
    top = min(start.y(), end.y())
    return QRect(left, top, abs(end.x() - start.x()), abs(end.y() - start.y()))


def _intersections(
    snapshots: Sequence[ScreenSnapshot], selection: QRect
) -> list[tuple[ScreenSnapshot, QRect]]:
    return [
        (snapshot, intersection)
        for snapshot in snapshots
        if not (intersection := snapshot.geometry.intersected(selection)).isEmpty()
    ]


def _source_rect(snapshot: ScreenSnapshot, logical_rect: QRect) -> QRect:
    x0 = _rounded_pixel(
        (logical_rect.x() - snapshot.geometry.x()) * snapshot.scale_x
    )
    y0 = _rounded_pixel(
        (logical_rect.y() - snapshot.geometry.y()) * snapshot.scale_y
    )
    x1 = _rounded_pixel(
        (logical_rect.x() + logical_rect.width() - snapshot.geometry.x())
        * snapshot.scale_x
    )
    y1 = _rounded_pixel(
        (logical_rect.y() + logical_rect.height() - snapshot.geometry.y())
        * snapshot.scale_y
    )
    x0 = min(max(x0, 0), snapshot.image.width())
    y0 = min(max(y0, 0), snapshot.image.height())
    x1 = min(max(x1, x0), snapshot.image.width())
    y1 = min(max(y1, y0), snapshot.image.height())
    return QRect(x0, y0, x1 - x0, y1 - y0)


def selection_pixel_size(
    snapshots: Sequence[ScreenSnapshot], selection: QRect
) -> QSize:
    """Return the final native-pixel dimensions for a logical selection."""

    parts = _intersections(snapshots, selection)
    if not parts:
        return QSize()
    if len(parts) == 1 and parts[0][1] == selection:
        return _source_rect(parts[0][0], selection).size()
    target_x = max(float(snapshot.scale_x) for snapshot, _ in parts)
    target_y = max(float(snapshot.scale_y) for snapshot, _ in parts)
    return QSize(
        _rounded_pixel(selection.width() * target_x),
        _rounded_pixel(selection.height() * target_y),
    )


def compose_selection(
    snapshots: Sequence[ScreenSnapshot], selection: QRect
) -> QImage:
    """Compose a global logical rectangle into a native-pixel ``QImage``.

    A region fully contained by one screen is copied byte-for-byte at that
    screen's native resolution.  A multi-monitor selection uses the greatest
    participating X/Y scale so that the HiDPI part is never downsampled; lower
    resolution parts are scaled into the common output.  Areas not covered by
    a monitor (possible with staggered layouts) are black.
    """

    selection = QRect(selection)
    if selection.width() <= 0 or selection.height() <= 0:
        raise ScreenCaptureError(tr("The selected screen region is empty."))
    parts = _intersections(snapshots, selection)
    if not parts:
        raise ScreenCaptureError(
            tr("The selected area does not intersect any screen.")
        )

    if len(parts) == 1 and parts[0][1] == selection:
        snapshot = parts[0][0]
        result = snapshot.image.copy(_source_rect(snapshot, selection))
        if result.isNull():
            raise ScreenCaptureError(
                tr("The selected screen region could not be saved.")
            )
        # The result represents image data for digitization, not a UI pixmap.
        # Keeping a DPR of two would make the loaded document appear half-size.
        result.setDevicePixelRatio(1.0)
        return result

    target_x = max(float(snapshot.scale_x) for snapshot, _ in parts)
    target_y = max(float(snapshot.scale_y) for snapshot, _ in parts)
    output_size = QSize(
        _rounded_pixel(selection.width() * target_x),
        _rounded_pixel(selection.height() * target_y),
    )
    if output_size.isEmpty():
        raise ScreenCaptureError(tr("The selected screen region is empty."))

    result = QImage(output_size, QImage.Format.Format_RGB32)
    if result.isNull():
        raise ScreenCaptureError(
            tr("Not enough memory for the selected screen region.")
        )
    result.fill(Qt.GlobalColor.black)
    painter = QPainter(result)
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for snapshot, intersection in parts:
            source = _source_rect(snapshot, intersection)
            dest_x0 = _rounded_pixel((intersection.x() - selection.x()) * target_x)
            dest_y0 = _rounded_pixel((intersection.y() - selection.y()) * target_y)
            dest_x1 = _rounded_pixel(
                (intersection.x() + intersection.width() - selection.x()) * target_x
            )
            dest_y1 = _rounded_pixel(
                (intersection.y() + intersection.height() - selection.y()) * target_y
            )
            destination = QRect(
                dest_x0, dest_y0, dest_x1 - dest_x0, dest_y1 - dest_y0
            )
            painter.drawImage(destination, snapshot.image, source)
    finally:
        painter.end()
    result.setDevicePixelRatio(1.0)
    return result


def compose_desktop_preview(snapshots: Sequence[ScreenSnapshot]) -> QImage:
    """Build a one-logical-pixel preview used as the selection background."""

    geometry = virtual_desktop_geometry(snapshots)
    result = QImage(geometry.size(), QImage.Format.Format_RGB32)
    if result.isNull():
        raise ScreenCaptureError(tr("Not enough memory for the screen preview."))
    result.fill(Qt.GlobalColor.black)
    painter = QPainter(result)
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for snapshot in snapshots:
            destination = QRect(snapshot.geometry)
            destination.translate(-geometry.topLeft())
            painter.drawImage(destination, snapshot.image)
    finally:
        painter.end()
    result.setDevicePixelRatio(1.0)
    return result


class ScreenCaptureDialog(QDialog):
    """Frameless, topmost screenshot-style region selection overlay.

    Connect to :attr:`image_captured` and :attr:`cancelled`, or call ``exec()``
    and read :attr:`captured_image` after an accepted result.
    """

    image_captured = pyqtSignal(QImage)
    cancelled = pyqtSignal()

    def __init__(
        self,
        snapshots: Sequence[ScreenSnapshot] | None = None,
        parent: QWidget | None = None,
        *,
        minimum_selection_size: QSize | int = QSize(4, 4),
    ) -> None:
        super().__init__(parent)
        self._snapshots = list(
            capture_screen_snapshots() if snapshots is None else snapshots
        )
        if isinstance(minimum_selection_size, int):
            minimum_selection_size = QSize(
                minimum_selection_size, minimum_selection_size
            )
        if (
            minimum_selection_size.width() <= 0
            or minimum_selection_size.height() <= 0
        ):
            raise ValueError(
                tr("The minimum selection size must be greater than zero.")
            )
        self._minimum_selection_size = QSize(minimum_selection_size)
        self._virtual_geometry = virtual_desktop_geometry(self._snapshots)
        self._preview = compose_desktop_preview(self._snapshots)
        self._drag_start: QPoint | None = None
        self._drag_end: QPoint | None = None
        self._cursor_position: QPoint | None = None
        self._captured_image: QImage | None = None
        self._completed = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setGeometry(self._virtual_geometry)
        self.setWindowTitle(tr("Select screen region"))

    @property
    def captured_image(self) -> QImage | None:
        """Return an implicitly shared, copy-on-write image, if any."""

        if self._captured_image is None:
            return None
        return QImage(self._captured_image)

    def release_resources(self) -> None:
        """Release monitor snapshots after an asynchronous selection ends."""

        self._snapshots.clear()
        self._preview = QImage()
        self._captured_image = None

    @property
    def selection_rect(self) -> QRect:
        """Current selection in global logical desktop coordinates."""

        local = self._local_selection_rect()
        if local.isEmpty():
            return QRect()
        return local.translated(self._virtual_geometry.topLeft())

    @property
    def minimum_selection_size(self) -> QSize:
        return QSize(self._minimum_selection_size)

    def _local_selection_rect(self) -> QRect:
        if self._drag_start is None or self._drag_end is None:
            return QRect()
        return normalized_drag_rect(self._drag_start, self._drag_end).intersected(
            self.rect()
        )

    def _selection_is_large_enough(self, selection: QRect) -> bool:
        return (
            selection.width() >= self._minimum_selection_size.width()
            and selection.height() >= self._minimum_selection_size.height()
        )

    def _complete_selection(self) -> bool:
        selection = self.selection_rect
        if not self._selection_is_large_enough(selection):
            self._drag_start = None
            self._drag_end = None
            self.update()
            return False
        try:
            self._captured_image = compose_selection(self._snapshots, selection)
        except ScreenCaptureError:
            # Staggered monitor arrangements can contain holes inside the
            # rectangular virtual geometry.  Such a drag is simply ignored.
            self._drag_start = None
            self._drag_end = None
            self.update()
            return False
        self._completed = True
        self.image_captured.emit(QImage(self._captured_image))
        super().accept()
        return True

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        try:
            painter.drawImage(self.rect(), self._preview)
            painter.fillRect(self.rect(), QColor(0, 0, 0, 120))

            selection = self._local_selection_rect()
            if not selection.isEmpty():
                painter.drawImage(selection, self._preview, selection)
                painter.setPen(QPen(QColor(0, 210, 255), 2))
                painter.drawRect(selection.adjusted(0, 0, -1, -1))
                self._paint_dimensions(painter, selection)

            if self._cursor_position is not None and selection.isEmpty():
                painter.setPen(QPen(QColor(255, 255, 255, 150), 1, Qt.PenStyle.DotLine))
                painter.drawLine(
                    self._cursor_position.x(),
                    0,
                    self._cursor_position.x(),
                    self.height(),
                )
                painter.drawLine(
                    0,
                    self._cursor_position.y(),
                    self.width(),
                    self._cursor_position.y(),
                )
        finally:
            painter.end()

    def _paint_dimensions(self, painter: QPainter, selection: QRect) -> None:
        pixels = selection_pixel_size(self._snapshots, self.selection_rect)
        label = f"{pixels.width()} x {pixels.height()} px"
        metrics = painter.fontMetrics()
        text_rect = metrics.boundingRect(label).adjusted(-7, -4, 7, 4)
        x = min(max(selection.left(), 0), max(self.width() - text_rect.width(), 0))
        preferred_y = selection.top() - text_rect.height() - 5
        if preferred_y < 0:
            preferred_y = min(selection.bottom() + 5, self.height() - text_rect.height())
        text_rect.moveTopLeft(QPoint(x, max(preferred_y, 0)))
        painter.fillRect(text_rect, QColor(20, 20, 20, 220))
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self.reject()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position().toPoint()
            self._drag_start = point
            self._drag_end = point
            self._cursor_position = point
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        self._cursor_position = point
        if self._drag_start is not None:
            self._drag_end = point
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_start is not None
        ):
            self._drag_end = event.position().toPoint()
            self._complete_selection()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def reject(self) -> None:
        if not self._completed:
            self._completed = True
            self.cancelled.emit()
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._completed:
            self._completed = True
            self.cancelled.emit()
        super().closeEvent(event)


def create_screen_capture_dialog(
    parent: QWidget | None = None,
    *,
    snapshots: Sequence[ScreenSnapshot] | None = None,
    minimum_selection_size: QSize | int = QSize(4, 4),
) -> ScreenCaptureDialog:
    """Create the overlay after the calling window has been hidden.

    The caller should retain the returned dialog until ``image_captured`` or
    ``cancelled`` fires.  Create it inside the delayed callback -- rather than
    before hiding the main window -- so that the application is absent from
    the newly grabbed desktop image.
    """

    return ScreenCaptureDialog(
        snapshots,
        parent,
        minimum_selection_size=minimum_selection_size,
    )


def exec_screen_capture(
    parent: QWidget | None = None,
    *,
    snapshots: Sequence[ScreenSnapshot] | None = None,
    minimum_selection_size: QSize | int = QSize(4, 4),
) -> QImage | None:
    """Run a modal capture and return its image, or ``None`` on cancellation."""

    dialog = create_screen_capture_dialog(
        parent,
        snapshots=snapshots,
        minimum_selection_size=minimum_selection_size,
    )
    release_resources = getattr(dialog, "release_resources", None)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        if callable(release_resources):
            release_resources()
        return None
    image = dialog.captured_image
    if callable(release_resources):
        release_resources()
    return image


__all__ = [
    "ScreenCaptureDialog",
    "ScreenCaptureError",
    "ScreenSnapshot",
    "capture_screen_snapshots",
    "compose_desktop_preview",
    "compose_selection",
    "create_screen_capture_dialog",
    "exec_screen_capture",
    "normalized_drag_rect",
    "selection_pixel_size",
    "virtual_desktop_geometry",
]
