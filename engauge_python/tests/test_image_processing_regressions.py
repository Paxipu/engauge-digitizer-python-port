from __future__ import annotations

from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image

from core.filter_image import ColorFilter, GridRemoval, detect_background_color
from core.models import (
    ColorFilterMode,
    DocumentAxesPointsRequired,
    ModelColorFilter,
    ModelCoords,
    ModelGridRemoval,
    ModelSegments,
    Point,
)
from core import point_match
from core.point_match import PIXEL_OFF, PIXEL_ON, extract_sample
from core.segment import Segment
from core.transform import Transformation
from fileio.dig_parser import DigParser


def _identity_transform() -> Transformation:
    axis_points = [
        Point.make_axis_point("Axes", (0.0, 0.0), (0.0, 0.0), 0.0),
        Point.make_axis_point("Axes", (9.0, 0.0), (9.0, 0.0), 1.0),
        Point.make_axis_point("Axes", (0.0, 9.0), (0.0, 9.0), 2.0),
    ]
    transform = Transformation()
    transform.update_from_axis_points(
        axis_points,
        ModelCoords(),
        DocumentAxesPointsRequired.REQUIRED_3,
    )
    assert transform.is_defined
    return transform


def test_grid_removal_respects_configured_line_extents() -> None:
    transform = _identity_transform()
    scenarios = [
        (
            ModelGridRemoval(
                remove_grid=True,
                start_x=5.0,
                start_y=2.0,
                count_x=1,
                count_y=0,
                stop_x=5.0,
                stop_y=4.0,
                close_distance=3.0,
            ),
            (3, 5),
            (8, 5),
        ),
        (
            ModelGridRemoval(
                remove_grid=True,
                start_x=2.0,
                start_y=5.0,
                count_x=0,
                count_y=1,
                stop_x=4.0,
                stop_y=5.0,
                close_distance=3.0,
            ),
            (5, 3),
            (5, 8),
        ),
    ]

    for model, removed_pixel, preserved_pixel in scenarios:
        mask = np.ones((10, 10), dtype=bool)
        result = GridRemoval(model).apply(mask, transform, 10, 10)

        assert not result[removed_pixel]
        assert result[preserved_pixel]


def test_grid_removal_does_not_extend_line_along_its_axis() -> None:
    transform = _identity_transform()
    vertical = ModelGridRemoval(
        remove_grid=True,
        start_x=5.0,
        start_y=2.0,
        count_x=1,
        stop_x=5.0,
        stop_y=4.0,
        close_distance=3.0,
    )
    horizontal = ModelGridRemoval(
        remove_grid=True,
        start_x=2.0,
        start_y=5.0,
        count_y=1,
        stop_x=4.0,
        stop_y=5.0,
        close_distance=3.0,
    )

    vertical_result = GridRemoval(vertical).apply(
        np.ones((10, 10), dtype=bool), transform, 10, 10
    )
    horizontal_result = GridRemoval(horizontal).apply(
        np.ones((10, 10), dtype=bool), transform, 10, 10
    )

    assert vertical_result[1, 5]
    assert vertical_result[5, 5]
    assert horizontal_result[5, 1]
    assert horizontal_result[5, 5]


def test_grid_healing_restores_long_curve_across_vertical_line() -> None:
    mask = np.zeros((31, 31), dtype=bool)
    mask[15, 2:29] = True
    model = ModelGridRemoval(
        remove_grid=True,
        start_x=15.0,
        start_y=2.0,
        count_x=1,
        stop_x=15.0,
        stop_y=28.0,
        close_distance=10.0,
    )

    result = GridRemoval(model).apply(mask, _identity_transform(), 31, 31)

    assert np.all(result[15, 2:29])


def test_grid_healing_restores_long_curve_across_horizontal_line() -> None:
    mask = np.zeros((31, 31), dtype=bool)
    mask[2:29, 15] = True
    model = ModelGridRemoval(
        remove_grid=True,
        start_x=2.0,
        start_y=15.0,
        count_y=1,
        stop_x=28.0,
        stop_y=15.0,
        close_distance=10.0,
    )

    result = GridRemoval(model).apply(mask, _identity_transform(), 31, 31)

    assert np.all(result[2:29, 15])


def test_grid_healing_does_not_connect_short_artifacts() -> None:
    mask = np.zeros((31, 31), dtype=bool)
    mask[15, 10:21] = True
    model = ModelGridRemoval(
        remove_grid=True,
        start_x=15.0,
        start_y=2.0,
        count_x=1,
        stop_x=15.0,
        stop_y=28.0,
        close_distance=10.0,
    )

    result = GridRemoval(model).apply(mask, _identity_transform(), 31, 31)

    assert not np.any(result[15, 14:17])


def test_grid_healing_respects_close_distance_smaller_than_gap() -> None:
    mask = np.zeros((31, 31), dtype=bool)
    mask[15, 2:29] = True
    model = ModelGridRemoval(
        remove_grid=True,
        start_x=15.0,
        start_y=2.0,
        count_x=1,
        stop_x=15.0,
        stop_y=28.0,
        close_distance=3.0,
    )

    result = GridRemoval(model).apply(mask, _identity_transform(), 31, 31)

    assert not np.any(result[15, 14:17])


def test_grid_healing_handles_crossing_grid_lines_and_diagonal_curve() -> None:
    mask = np.zeros((31, 31), dtype=bool)
    diagonal = np.arange(2, 29)
    mask[diagonal, diagonal] = True
    model = ModelGridRemoval(
        remove_grid=True,
        start_x=0.0,
        start_y=0.0,
        step_x=15.0,
        step_y=15.0,
        count_x=2,
        count_y=2,
        stop_x=30.0,
        stop_y=30.0,
        close_distance=10.0,
    )

    result = GridRemoval(model).apply(mask, _identity_transform(), 31, 31)

    assert np.all(result[diagonal, diagonal])


def test_point_match_sample_keeps_background_outside_image() -> None:
    mask = np.zeros((4, 4), dtype=bool)
    mask[0, 0] = True

    extracted = extract_sample(mask, 0, 0, max_point_size=2)

    assert extracted is not None
    sample, center_x, center_y = extracted
    assert sample.shape == (5, 5)
    assert (center_x, center_y) == (2, 2)
    assert np.count_nonzero(sample == PIXEL_ON) == 1
    assert np.count_nonzero(sample == PIXEL_OFF) == 24

    decimal = extract_sample(mask, 0, 0, max_point_size=17.5)
    assert decimal is not None
    assert decimal[0].shape == (19, 19)


def test_color_filter_keeps_near_background_curve_color() -> None:
    pixels = np.full((3, 3, 3), (240, 240, 240), dtype=np.uint8)
    pixels[1, 1] = (241, 240, 240)
    image = Image.fromarray(pixels, "RGB")
    model = ModelColorFilter(
        mode=ColorFilterMode.FOREGROUND,
        low=0.001,
        high=1.0,
    )

    mask = ColorFilter(model).apply(image)

    assert mask[1, 1]
    assert np.count_nonzero(mask) == 1


def test_hue_filter_accepts_weakly_saturated_pixels() -> None:
    pixels = np.full((3, 3, 3), (255, 255, 255), dtype=np.uint8)
    pixels[1, 1] = (255, 250, 250)
    image = Image.fromarray(pixels, "RGB")
    model = ModelColorFilter(
        mode=ColorFilterMode.HUE,
        low=0.95,
        high=0.05,
    )

    mask = ColorFilter(model).apply(image)

    assert mask[1, 1]
    assert np.count_nonzero(mask) == 1


def test_background_cluster_tie_uses_native_border_order() -> None:
    color_c = (1, 1, 1)
    color_a = (20, 20, 20)
    color_b = (40, 40, 40)
    color_d = (60, 60, 60)
    pixels = np.array(
        [
            [color_c, color_b, color_d],
            [(80, 80, 80), (0, 0, 0), color_a],
            [color_a, (100, 100, 100), color_b],
        ],
        dtype=np.uint8,
    )

    assert detect_background_color(pixels) == color_a


def test_segment_fill_points_respects_fill_corners_setting() -> None:
    segment = Segment(0, 0)
    disabled = ModelSegments(
        min_length=1,
        point_separation=100,
        fill_corners=False,
    )
    segment.append_column(1, 1, disabled)
    segment.append_column(2, 1, disabled)

    assert segment.fill_points(disabled) == [(0, 0)]

    enabled = ModelSegments(
        min_length=1,
        point_separation=100,
        fill_corners=True,
    )
    assert segment.fill_points(enabled) == [(0, 0), (1, 1)]


def test_segment_defaults_match_native_automation() -> None:
    model = ModelSegments()

    assert model.min_length == 2.0
    assert model.point_separation == 25.0
    assert model.line_width_active == 6.0
    assert model.line_width_inactive == 4.0
    assert model.inactive_opacity == 4


def test_point_match_settings_are_loaded_and_written() -> None:
    xml = """<Document VersionNumber="13" AxesPointsRequired="0">
      <Image Width="0" Height="0"/>
      <CoordSystem><PointMatch PointSize="17.5" ColorAccepted="1"
          ColorCandidate="2" ColorRejected="3" FutureOption="kept"/>
        <CurvesGraphs/></CoordSystem>
    </Document>"""
    parser = DigParser()

    document = parser.loads(xml)

    assert document.model_point_match.max_point_size == 17.5
    assert document.model_point_match.color_accepted == 1
    assert document.model_point_match.color_candidate == 2
    assert document.model_point_match.color_rejected == 3
    saved = ET.fromstring(parser.dumps(document)).find(
        "./CoordSystem/PointMatch"
    )
    assert saved is not None
    assert saved.get("PointSize") == "17.5"
    assert saved.get("FutureOption") == "kept"


def test_point_match_does_not_discard_candidates_after_sorting(
    monkeypatch,
) -> None:
    convolution = np.ones((75, 75), dtype=float)
    convolution[::3, ::3] = 100.0
    monkeypatch.setattr(
        point_match,
        "fftconvolve",
        lambda *_args, **_kwargs: convolution.copy(),
    )

    matches = point_match.find_points(
        np.ones((1, 1), dtype=float),
        0,
        0,
        np.zeros((75, 75), dtype=bool),
        [],
        1,
    )

    assert len(matches) == 625
