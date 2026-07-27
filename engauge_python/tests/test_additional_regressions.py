from __future__ import annotations

import io
import os
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtGui import QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from contrib.insert_derived_column import process_csv  # noqa: E402
from gui.canvas import DigitizeCanvas  # noqa: E402


@pytest.mark.parametrize("coordinates", ["1e309,2e309", "nan,inf"])
def test_derived_column_rejects_nonfinite_first_coordinates(
    coordinates: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ValueError, match="endlich"):
        process_csv(
            io.StringIO(f"{coordinates}\n0,0\n"),
            0.0,
            10.0,
            datetime(2020, 1, 1),
        )

    assert capsys.readouterr().out == ""


def test_derived_column_accepts_bom_after_leading_blank_line(capsys) -> None:
    process_csv(
        io.StringIO("\n\ufeff0,0\n"),
        0.0,
        10.0,
        datetime(2020, 1, 1),
    )

    assert ",0,0" in capsys.readouterr().out


class _HorizontalWheelEvent:
    def __init__(self) -> None:
        self.ignored = False
        self.accepted = False

    @staticmethod
    def angleDelta() -> QPoint:
        return QPoint(120, 0)

    @staticmethod
    def pixelDelta() -> QPoint:
        return QPoint(0, 0)

    def ignore(self) -> None:
        self.ignored = True

    def accept(self) -> None:
        self.accepted = True


def test_horizontal_wheel_event_does_not_zoom() -> None:
    app = QApplication.instance() or QApplication([])
    canvas = DigitizeCanvas()
    pixmap = QPixmap(10, 10)
    pixmap.fill()
    canvas.set_image(pixmap)
    event = _HorizontalWheelEvent()

    canvas.wheelEvent(event)  # type: ignore[arg-type]

    assert canvas._zoom_factor == 1.0
    assert event.ignored
    assert not event.accepted
    canvas.close()
    app.processEvents()
