from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw


PYTHON_ROOT = Path(__file__).resolve().parents[1]
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

from core.curve_tracer import (  # noqa: E402
    ClickLineTracer,
    TraceResult,
    TraceStopReason,
)


WHITE = (255, 255, 255)


def _foreground_mask(image: Image.Image) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return np.any(rgb != np.asarray(WHITE, dtype=np.uint8), axis=2)


def _distance(first: tuple[float, float],
              second: tuple[float, float]) -> float:
    return math.hypot(first[0] - second[0], first[1] - second[1])


def _point_to_polyline_distance(
    point: tuple[float, float],
    polyline: list[tuple[float, float]],
) -> float:
    px, py = point
    closest = math.inf
    for (x1, y1), (x2, y2) in zip(polyline, polyline[1:]):
        dx, dy = x2 - x1, y2 - y1
        length_squared = dx * dx + dy * dy
        if length_squared <= 1e-12:
            candidate = math.hypot(px - x1, py - y1)
        else:
            fraction = ((px - x1) * dx + (py - y1) * dy) / length_squared
            fraction = max(0.0, min(1.0, fraction))
            nearest = (x1 + fraction * dx, y1 + fraction * dy)
            candidate = math.hypot(px - nearest[0], py - nearest[1])
        closest = min(closest, candidate)
    return closest


def _sample_polyline(
    polyline: list[tuple[float, float]],
    maximum_step: float = 2.0,
) -> list[tuple[float, float]]:
    samples: list[tuple[float, float]] = []
    for start, stop in zip(polyline, polyline[1:]):
        length = _distance(start, stop)
        intervals = max(1, math.ceil(length / maximum_step))
        for index in range(intervals):
            fraction = index / intervals
            samples.append((
                start[0] + fraction * (stop[0] - start[0]),
                start[1] + fraction * (stop[1] - start[1]),
            ))
    samples.append(polyline[-1])
    return samples


def _assert_complete_geometry(
    result: TraceResult,
    expected: list[tuple[float, float]],
    tolerance: float,
) -> None:
    actual = [(float(x), float(y)) for x, y in result.centerline]
    assert max(
        _point_to_polyline_distance(point, expected) for point in actual
    ) <= tolerance
    assert max(
        _point_to_polyline_distance(point, actual)
        for point in _sample_polyline(expected)
    ) <= tolerance


def _assert_width(result: TraceResult, stroke_width: float) -> None:
    assert result.estimated_width == pytest.approx(stroke_width, abs=2.0)


def _trace(
    image: Image.Image,
    mask: np.ndarray,
    click: tuple[float, float],
) -> TraceResult:
    result = ClickLineTracer().trace(image, mask, click)
    assert result is not None
    return result


def test_traces_thick_colored_diagonal_through_black_axes() -> None:
    image = Image.new("RGB", (161, 121), WHITE)
    draw = ImageDraw.Draw(image)
    expected = [(10.0, 105.0), (150.0, 15.0)]
    target_color = (220, 30, 30)

    draw.line(expected, fill=target_color, width=7)
    # Die Achsen werden absichtlich zuletzt gezeichnet. Dadurch unterbrechen
    # sie die Farblinie physisch und der Tracer muss die Luecke ueberbruecken.
    draw.line((80, 5, 80, 115), fill=(0, 0, 0), width=3)
    draw.line((5, 60, 155, 60), fill=(0, 0, 0), width=3)

    result = _trace(image, _foreground_mask(image), (30.0, 92.0))

    _assert_complete_geometry(result, expected, tolerance=5.0)
    assert _distance(result.centerline[0], expected[0]) <= 5.0
    assert _distance(result.centerline[-1], expected[-1]) <= 5.0
    assert result.length() == pytest.approx(_distance(*expected), rel=0.07)
    assert _point_to_polyline_distance((80.0, 60.0), result.centerline) <= 3.0
    _assert_width(result, 7.0)
    assert result.target_color == target_color
    assert result.stop_backward is TraceStopReason.ENDPOINT
    assert result.stop_forward is TraceStopReason.ENDPOINT


def test_traces_curve_that_bends_into_horizontal_without_axis_switch() -> None:
    image = Image.new("RGB", (161, 121), WHITE)
    draw = ImageDraw.Draw(image)
    draw.line((80, 5, 80, 115), fill=(0, 0, 0), width=3)
    draw.line((5, 60, 155, 60), fill=(0, 0, 0), width=3)
    expected = [
        (10.0, 100.0),
        (50.0, 60.0),
        (90.0, 40.0),
        (150.0, 40.0),
    ]
    target_color = (20, 190, 30)
    draw.line(expected, fill=target_color, width=7, joint="curve")

    result = _trace(image, _foreground_mask(image), (25.0, 85.0))

    _assert_complete_geometry(result, expected, tolerance=5.0)
    expected_length = sum(
        _distance(start, stop) for start, stop in zip(expected, expected[1:])
    )
    assert result.length() == pytest.approx(expected_length, rel=0.07)
    assert _point_to_polyline_distance((90.0, 40.0), result.centerline) <= 3.0
    for point in _sample_polyline([(95.0, 40.0), (145.0, 40.0)], 5.0):
        assert _point_to_polyline_distance(point, result.centerline) <= 2.0
    assert _distance(result.centerline[-1], expected[-1]) <= 5.0
    _assert_width(result, 7.0)
    assert result.target_color == target_color
    assert result.stop_backward is TraceStopReason.ENDPOINT
    assert result.stop_forward is TraceStopReason.ENDPOINT


def test_tracing_is_rotation_independent_from_vertical_to_horizontal() -> None:
    image = Image.new("RGB", (151, 131), WHITE)
    draw = ImageDraw.Draw(image)
    expected = [
        (25.0, 115.0),
        (25.0, 75.0),
        (75.0, 40.0),
        (135.0, 40.0),
    ]
    target_color = (35, 100, 225)
    draw.line(expected, fill=target_color, width=7, joint="curve")

    result = _trace(image, _foreground_mask(image), (25.0, 95.0))

    _assert_complete_geometry(result, expected, tolerance=5.0)
    expected_length = sum(
        _distance(start, stop) for start, stop in zip(expected, expected[1:])
    )
    assert result.length() == pytest.approx(expected_length, rel=0.07)
    for point in ((25.0, 95.0), (25.0, 80.0), (90.0, 40.0), (125.0, 40.0)):
        assert _point_to_polyline_distance(point, result.centerline) <= 2.0
    assert _distance(result.centerline[0], expected[0]) <= 5.0
    assert _distance(result.centerline[-1], expected[-1]) <= 5.0
    _assert_width(result, 7.0)
    assert result.target_color == target_color


def test_upper_branch_stops_before_same_color_curves_merge() -> None:
    image = Image.new("RGB", (141, 121), WHITE)
    draw = ImageDraw.Draw(image)
    target_color = (220, 30, 30)
    merge = (70.0, 60.0)
    upper = [(10.0, 20.0), merge]
    draw.line(upper, fill=target_color, width=5)
    draw.line([(10.0, 60.0), merge], fill=target_color, width=5)
    draw.line([(10.0, 100.0), merge], fill=target_color, width=5)
    draw.line([merge, (130.0, 60.0)], fill=target_color, width=5)

    result = _trace(image, _foreground_mask(image), (30.0, 33.0))
    actual = [(float(x), float(y)) for x, y in result.centerline]

    assert max(_point_to_polyline_distance(point, upper) for point in actual) <= 3.0
    assert _distance(actual[0], upper[0]) <= 4.0
    distance_from_merge = _distance(actual[-1], merge)
    assert 5.0 <= distance_from_merge <= 12.0
    assert 60.0 <= max(x for x, _ in actual) <= 66.0
    assert 55.0 <= result.length() <= 68.0
    assert TraceStopReason.MERGE in (result.stop_backward, result.stop_forward)
    _assert_width(result, 5.0)
    assert result.target_color == target_color


def test_bright_colored_line_ignores_empty_or_unsuitable_base_mask() -> None:
    image = Image.new("RGB", (131, 91), WHITE)
    draw = ImageDraw.Draw(image)
    draw.line((5, 12, 125, 12), fill=(0, 0, 0), width=3)
    expected = [(8.0, 75.0), (60.0, 30.0), (122.0, 30.0)]
    target_color = (255, 180, 70)
    draw.line(expected, fill=target_color, width=5, joint="curve")

    rgb = np.asarray(image, dtype=np.uint8)
    empty_mask = np.zeros(rgb.shape[:2], dtype=bool)
    unsuitable_mask = np.all(rgb == 0, axis=2)
    assert np.any(unsuitable_mask)
    assert not np.any(unsuitable_mask & np.all(rgb == target_color, axis=2))

    for base_mask in (empty_mask, unsuitable_mask):
        result = _trace(image, base_mask, (35.0, 52.0))
        _assert_complete_geometry(result, expected, tolerance=5.0)
        expected_length = sum(
            _distance(start, stop)
            for start, stop in zip(expected, expected[1:])
        )
        assert result.length() == pytest.approx(expected_length, rel=0.07)
        assert _distance(result.centerline[0], expected[0]) <= 5.0
        assert _distance(result.centerline[-1], expected[-1]) <= 5.0
        _assert_width(result, 5.0)
        assert result.target_color == target_color
        assert result.stop_backward is TraceStopReason.ENDPOINT
        assert result.stop_forward is TraceStopReason.ENDPOINT
