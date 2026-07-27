from __future__ import annotations

import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPainterPath, QPen, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from gui.canvas import DigitizeCanvas, FitCurveOverlay  # noqa: E402


class _PathPainter:
    def __init__(self) -> None:
        self.pen: QPen | None = None
        self.path: QPainterPath | None = None

    def save(self) -> None:
        pass

    def restore(self) -> None:
        pass

    def setPen(self, pen: QPen) -> None:  # noqa: N802 - Qt API name
        self.pen = QPen(pen)

    def drawPath(self, path: QPainterPath) -> None:  # noqa: N802
        self.path = QPainterPath(path)


class _LegendPainter:
    def __init__(self) -> None:
        self.pen: QPen | Qt.PenStyle | None = None
        self.line_styles: list[Qt.PenStyle] = []
        self.texts: list[str] = []

    def save(self) -> None:
        pass

    def restore(self) -> None:
        pass

    def setFont(self, _font) -> None:  # noqa: N802
        pass

    def setPen(self, pen) -> None:  # noqa: N802
        self.pen = pen

    def setBrush(self, _brush) -> None:  # noqa: N802
        pass

    def drawRoundedRect(self, *_args) -> None:  # noqa: N802
        pass

    def drawLine(self, _start: QPointF, _end: QPointF) -> None:  # noqa: N802
        assert isinstance(self.pen, QPen)
        self.line_styles.append(self.pen.style())

    def drawText(self, _position: QPointF, text: str) -> None:  # noqa: N802
        self.texts.append(text)


def _canvas_with_image() -> tuple[QApplication, DigitizeCanvas]:
    app = QApplication.instance() or QApplication([])
    canvas = DigitizeCanvas()
    pixmap = QPixmap(100, 100)
    pixmap.fill()
    canvas.set_image(pixmap)
    canvas.set_graph_to_screen(lambda x, y: (x, y))
    return app, canvas


def test_fit_overlay_new_options_are_backwards_compatible() -> None:
    overlay = FitCurveOverlay("Fit", lambda x: x, QColor("red"), 0.0, 1.0)

    assert overlay.n_samples == 200
    assert overlay.pen_style == Qt.PenStyle.SolidLine
    assert not overlay.clip_to_image
    assert overlay.show_in_legend
    assert not overlay.log_x_sampling
    assert not overlay.reverse_sampling
    assert not overlay.stop_after_exit


def test_fit_overlay_samples_logarithmic_x_axis_evenly() -> None:
    app, canvas = _canvas_with_image()
    painter = _PathPainter()
    overlay = FitCurveOverlay(
        "Log-Fit",
        lambda _x: 50.0,
        QColor("red"),
        1.0,
        100.0,
        n_samples=2,
        log_x_sampling=True,
    )

    canvas._draw_fit_curve(painter, overlay)  # type: ignore[arg-type]

    assert painter.path is not None
    sampled = [painter.path.elementAt(i).x for i in range(3)]
    assert all(
        math.isclose(actual, expected)
        for actual, expected in zip(sampled, [1.0, 10.0, 100.0])
    )
    canvas.close()
    app.processEvents()


def test_extrapolation_overlay_uses_style_and_stops_outside_pixmap() -> None:
    app, canvas = _canvas_with_image()
    painter = _PathPainter()
    overlay = FitCurveOverlay(
        "Extrapolation",
        lambda _x: 50.0,
        QColor("blue"),
        -40.0,
        120.0,
        n_samples=4,
        pen_style=Qt.PenStyle.DashLine,
        clip_to_image=True,
    )

    canvas._draw_fit_curve(painter, overlay)  # type: ignore[arg-type]

    assert painter.pen is not None
    assert painter.pen.style() == Qt.PenStyle.DashLine
    assert painter.path is not None
    assert painter.path.elementCount() == 4
    assert [painter.path.elementAt(i).x for i in range(4)] == [
        0.0, 40.0, 80.0, 100.0
    ]
    canvas.close()
    app.processEvents()


def test_fit_curve_breaks_path_at_nonfinite_value() -> None:
    app, canvas = _canvas_with_image()
    painter = _PathPainter()
    overlay = FitCurveOverlay(
        "Fit",
        lambda x: math.nan if x == 2.0 else 50.0,
        QColor("red"),
        0.0,
        4.0,
        n_samples=4,
    )

    canvas._draw_fit_curve(painter, overlay)  # type: ignore[arg-type]

    assert painter.path is not None
    assert painter.path.elementCount() == 4
    assert painter.path.elementAt(2).isMoveTo()
    canvas.close()
    app.processEvents()


def test_extrapolation_stops_at_first_exit_and_does_not_draw_reentry() -> None:
    app, canvas = _canvas_with_image()
    painter = _PathPainter()
    overlay = FitCurveOverlay(
        "Extrapolation",
        lambda x: 50.0 if x <= 25.0 or x >= 75.0 else 150.0,
        QColor("blue"),
        0.0,
        100.0,
        n_samples=4,
        clip_to_image=True,
        stop_after_exit=True,
    )

    canvas._draw_fit_curve(painter, overlay)  # type: ignore[arg-type]

    assert painter.path is not None
    xs = [
        painter.path.elementAt(index).x
        for index in range(painter.path.elementCount())
    ]
    assert xs == [0.0, 25.0, 37.5]
    assert max(xs) < 75.0
    canvas.close()
    app.processEvents()


def test_left_extrapolation_can_sample_from_measurement_outward() -> None:
    app, canvas = _canvas_with_image()
    painter = _PathPainter()
    overlay = FitCurveOverlay(
        "Links",
        lambda _x: 50.0,
        QColor("blue"),
        0.0,
        80.0,
        n_samples=4,
        reverse_sampling=True,
    )

    canvas._draw_fit_curve(painter, overlay)  # type: ignore[arg-type]

    assert painter.path is not None
    assert [
        painter.path.elementAt(index).x
        for index in range(painter.path.elementCount())
    ] == [80.0, 60.0, 40.0, 20.0, 0.0]
    canvas.close()
    app.processEvents()


def test_fit_legend_hides_entries_and_preserves_line_styles() -> None:
    _app, canvas = _canvas_with_image()
    solid = FitCurveOverlay("Fit", lambda x: x, QColor("red"), 0.0, 1.0)
    dashed = FitCurveOverlay(
        "Extrapolation",
        lambda x: x,
        QColor("blue"),
        0.0,
        1.0,
        pen_style=Qt.PenStyle.DashLine,
    )
    hidden = FitCurveOverlay(
        "Versteckt",
        lambda x: x,
        QColor("green"),
        0.0,
        1.0,
        pen_style=Qt.PenStyle.DotLine,
        show_in_legend=False,
    )
    canvas.set_fit_overlays([solid, dashed, hidden])
    painter = _LegendPainter()

    canvas._draw_fit_legend(painter, QRectF(0.0, 0.0, 500.0, 500.0))  # type: ignore[arg-type]

    assert painter.texts == ["Fit", "Extrapolation"]
    assert painter.line_styles == [
        Qt.PenStyle.SolidLine,
        Qt.PenStyle.DashLine,
    ]
    canvas.close()
