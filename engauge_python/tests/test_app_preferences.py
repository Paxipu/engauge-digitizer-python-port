from __future__ import annotations

import json
from pathlib import Path

import pytest
from PyQt6.QtCore import QByteArray, QSettings

from core.models import (
    ColorFilterMode,
    CoordScale,
    CoordsType,
    Document,
    DocumentAxesPointsRequired,
    ExportDecimalSeparator,
    ExportDelimiter,
    ExportInterpolationMethod,
)
from gui import app_preferences as app_preferences_module
from gui.app_preferences import AppPreferences


def _settings(path) -> QSettings:
    return QSettings(str(path), QSettings.Format.IniFormat)


def test_global_capture_hotkey_preference_defaults_true_and_roundtrips(tmp_path):
    ini_path = tmp_path / "hotkey.ini"
    preferences = AppPreferences(_settings(ini_path))

    assert preferences.global_capture_hotkey_enabled()

    preferences.set_global_capture_hotkey_enabled(False)
    assert not AppPreferences(
        _settings(ini_path)
    ).global_capture_hotkey_enabled()

    AppPreferences(_settings(ini_path)).set_global_capture_hotkey_enabled(True)
    assert AppPreferences(
        _settings(ini_path)
    ).global_capture_hotkey_enabled()


@pytest.mark.parametrize("corrupt", [None, "", "vielleicht", 2, -1, [], {}])
def test_corrupt_global_capture_hotkey_preference_falls_back_to_enabled(
    tmp_path,
    corrupt,
):
    settings = _settings(tmp_path / "corrupt-hotkey.ini")
    settings.setValue("global_hotkey/enabled", corrupt)
    settings.sync()

    assert AppPreferences(settings).global_capture_hotkey_enabled()


class _FakeWindow:
    def __init__(self, geometry: bytes = b"geometry", state: bytes = b"state"):
        self.geometry = QByteArray(geometry)
        self.state = QByteArray(state)
        self.restored_geometry: QByteArray | None = None
        self.restored_state: QByteArray | None = None

    def saveGeometry(self) -> QByteArray:
        return self.geometry

    def saveState(self) -> QByteArray:
        return self.state

    def restoreGeometry(self, value: QByteArray) -> bool:
        self.restored_geometry = QByteArray(value)
        return True

    def restoreState(self, value: QByteArray) -> bool:
        self.restored_state = QByteArray(value)
        return True


class _FakeSplitter:
    def __init__(self, state: bytes = b"splitter"):
        self.state = QByteArray(state)
        self.restored_state: QByteArray | None = None

    def saveState(self) -> QByteArray:
        return self.state

    def restoreState(self, value: QByteArray) -> bool:
        self.restored_state = QByteArray(value)
        return True


def test_directories_use_fallback_and_remember_existing_parents(tmp_path) -> None:
    fallback = tmp_path / "fallback"
    fallback.mkdir()
    ini_path = tmp_path / "preferences.ini"
    preferences = AppPreferences(
        _settings(ini_path),
        fallback_directory=fallback,
    )

    assert preferences.directory("open-image") == str(fallback.resolve())

    image_directory = tmp_path / "images"
    image_directory.mkdir()
    image_file = image_directory / "diagram.png"
    image_file.write_bytes(b"not an actual image")
    preferences.remember_file("open-image", image_file)

    reloaded = AppPreferences(
        _settings(ini_path),
        fallback_directory=fallback,
    )
    assert reloaded.directory("open-image") == str(image_directory.resolve())

    export_directory = tmp_path / "exports"
    export_directory.mkdir()
    reloaded.remember_file("CSV export", export_directory / "values.csv")
    assert reloaded.directory("CSV export") == str(export_directory.resolve())

    reloaded.remember_file("CSV export", tmp_path / "missing" / "values.csv")
    assert reloaded.directory("CSV export") == str(export_directory.resolve())

    reloaded.settings.setValue("directories/open_image", str(tmp_path / "gone"))
    assert reloaded.directory("open-image") == str(fallback.resolve())


def test_window_geometry_state_and_splitter_are_independent(tmp_path) -> None:
    ini_path = tmp_path / "window.ini"
    preferences = AppPreferences(_settings(ini_path))
    preferences.save_window(_FakeWindow(), _FakeSplitter())

    restored_window = _FakeWindow(b"new geometry", b"new state")
    restored_splitter = _FakeSplitter(b"new splitter")
    restored = AppPreferences(_settings(ini_path)).restore_window(
        restored_window,
        restored_splitter,
    )

    assert restored
    assert bytes(restored_window.restored_geometry or b"") == b"geometry"
    assert bytes(restored_window.restored_state or b"") == b"state"
    assert bytes(restored_splitter.restored_state or b"") == b"splitter"

    corrupt = _settings(ini_path)
    corrupt.setValue("window/geometry", "not a byte array")
    corrupt.sync()
    partial_window = _FakeWindow()
    assert AppPreferences(_settings(ini_path)).restore_window(partial_window)
    assert partial_window.restored_geometry is None
    assert bytes(partial_window.restored_state or b"") == b"state"


def test_document_defaults_roundtrip_only_known_global_fields(tmp_path) -> None:
    ini_path = tmp_path / "defaults.ini"
    source = Document()
    source.model_coords.coords_type = CoordsType.POLAR
    source.model_coords.scale_x_theta = CoordScale.LOG
    source.model_coords.origin_radius = 2.5
    source.model_coords.units_x_string = "Custom known label"
    source.model_coords.raw_attributes["FutureCoord"] = "source only"
    source.coord_system.axes_points_required = DocumentAxesPointsRequired.REQUIRED_4

    color_filter = source.model_color_filter
    color_filter.mode = ColorFilterMode.HUE
    color_filter.low = 0.2
    color_filter.high = 0.8
    color_filter.foreground_r = 12
    color_filter.foreground_g = 34
    color_filter.foreground_b = 56
    color_filter.raw_attributes.update(
        {
            "IntensityLow": "11",
            "IntensityHigh": "77",
            "SaturationLow": "23",
            "SaturationHigh": "88",
            "FutureFilterOption": "source only",
        }
    )

    source.model_grid_removal.remove_grid = True
    source.model_grid_removal.step_x = 3.25
    source.model_grid_removal.stop_y = 81.5
    source.model_segments.min_length = 9.5
    source.model_segments.fill_corners = True
    source.model_point_match.max_point_size = 64.5
    source.model_general.cursor_size = 7
    source.model_general.extra_precision = 4

    export = source.model_export
    export.delimiter = ExportDelimiter.TAB
    export.decimal_separator = ExportDecimalSeparator.POINT
    export.interpolation_method = ExportInterpolationMethod.FIT
    export.interpolate_across_curves = True
    export.x_label = "frequency"
    export.curve_names_not_exported = ["NeverGlobal"]
    export.raw_attributes["FutureExport"] = "source only"

    preferences = AppPreferences(_settings(ini_path))
    preferences.save_document_defaults(source)

    serialized = preferences.settings.value("defaults/document")
    assert isinstance(serialized, str)
    assert "raw_attributes" not in serialized
    assert "FutureCoord" not in serialized
    assert "FutureFilterOption" not in serialized
    assert "FutureExport" not in serialized
    assert "NeverGlobal" not in serialized

    target = Document()
    target.model_coords.raw_attributes["KeepCoord"] = "unchanged"
    target.model_color_filter.raw_attributes["KeepFilter"] = "unchanged"
    target.model_export.raw_attributes["KeepExport"] = "unchanged"
    target.model_export.curve_names_not_exported = ["KeepCurve"]

    assert AppPreferences(_settings(ini_path)).apply_document_defaults(target)

    assert target.model_coords.coords_type is CoordsType.POLAR
    assert target.model_coords.scale_x_theta is CoordScale.LOG
    assert target.model_coords.origin_radius == pytest.approx(2.5)
    assert target.model_coords.units_x_string == "Custom known label"
    assert target.model_coords.raw_attributes == {"KeepCoord": "unchanged"}
    assert (
        target.coord_system.axes_points_required
        is DocumentAxesPointsRequired.REQUIRED_4
    )

    target_filter = target.model_color_filter
    assert target_filter.mode is ColorFilterMode.HUE
    assert target_filter.low == pytest.approx(0.2)
    assert target_filter.high == pytest.approx(0.8)
    assert (target_filter.foreground_r, target_filter.foreground_g) == (12, 34)
    assert target_filter.foreground_b == 56
    assert target_filter.raw_attributes["HueLow"] == "72"
    assert target_filter.raw_attributes["HueHigh"] == "288"
    assert target_filter.raw_attributes["IntensityLow"] == "11"
    assert target_filter.raw_attributes["IntensityHigh"] == "77"
    assert target_filter.raw_attributes["SaturationLow"] == "23"
    assert target_filter.raw_attributes["SaturationHigh"] == "88"
    assert target_filter.raw_attributes["KeepFilter"] == "unchanged"
    assert "FutureFilterOption" not in target_filter.raw_attributes

    assert target.model_grid_removal.remove_grid
    assert target.model_grid_removal.step_x == pytest.approx(3.25)
    assert target.model_grid_removal.stop_y == pytest.approx(81.5)
    assert target.model_segments.min_length == pytest.approx(9.5)
    assert target.model_segments.fill_corners
    assert target.model_point_match.max_point_size == pytest.approx(64.5)
    assert target.model_general.cursor_size == 7
    assert target.model_general.extra_precision == 4
    assert target.model_export.delimiter is ExportDelimiter.TAB
    assert target.model_export.decimal_separator is ExportDecimalSeparator.POINT
    assert target.model_export.interpolation_method is ExportInterpolationMethod.FIT
    assert target.model_export.interpolate_across_curves
    assert target.model_export.x_label == "frequency"
    assert target.model_export.curve_names_not_exported == ["KeepCurve"]
    assert target.model_export.raw_attributes == {"KeepExport": "unchanged"}


def test_corrupt_json_enums_and_fields_are_ignored_individually(tmp_path) -> None:
    settings = _settings(tmp_path / "corrupt.ini")
    source = Document()
    source.model_coords.scale_x_theta = CoordScale.LOG
    source.model_segments.min_length = 12.0
    source.model_segments.point_separation = 44.0
    source.model_export.header = False
    preferences = AppPreferences(settings)
    preferences.save_document_defaults(source)

    payload = json.loads(settings.value("defaults/document"))
    payload["coords"]["coords_type"] = {
        "enum": "WrongEnum",
        "value": CoordsType.POLAR.value,
    }
    payload["segments"]["min_length"] = -5
    payload["segments"]["point_separation"] = "broken"
    payload["export"]["delimiter"] = {
        "enum": "ExportDelimiter",
        "value": "not-a-delimiter",
    }
    payload["color_filter"]["low"] = 2.0
    payload["color_filter"]["mode_ranges"][ColorFilterMode.HUE.value] = {
        "low": 0.1,
        "high": "broken",
    }
    payload["unknown_future_group"] = {"anything": True}
    settings.setValue("defaults/document", json.dumps(payload))
    settings.sync()

    target = Document()
    assert AppPreferences(_settings(settings.fileName())).apply_document_defaults(
        target
    )
    assert target.model_coords.coords_type is CoordsType.CARTESIAN
    assert target.model_coords.scale_x_theta is CoordScale.LOG
    assert target.model_segments.min_length == pytest.approx(2.0)
    assert target.model_segments.point_separation == pytest.approx(25.0)
    assert target.model_export.delimiter is ExportDelimiter.SEMICOLON
    assert target.model_export.header is False
    assert target.model_color_filter.low == pytest.approx(0.0)
    assert "HueLow" not in target.model_color_filter.raw_attributes

    settings.setValue("defaults/document", "{not valid json")
    settings.sync()
    untouched = Document()
    assert not AppPreferences(_settings(settings.fileName())).apply_document_defaults(
        untouched
    )
    assert untouched.model_segments.min_length == pytest.approx(2.0)


def test_nonfinite_model_values_are_not_serialized(tmp_path) -> None:
    settings = _settings(tmp_path / "nonfinite.ini")
    source = Document()
    source.model_segments.min_length = float("nan")

    AppPreferences(settings).save_document_defaults(source)

    payload = json.loads(settings.value("defaults/document"))
    assert "min_length" not in payload["segments"]


def test_remember_file_ignores_invalid_values_and_normalizes_empty_kind(
    tmp_path,
) -> None:
    fallback = tmp_path / "fallback"
    fallback.mkdir()
    settings = _settings(tmp_path / "directories.ini")
    preferences = AppPreferences(settings, fallback_directory=fallback)

    preferences.remember_file("image", None)
    preferences.remember_file("image", object())
    preferences.remember_file("image", "   ")
    assert settings.allKeys() == []

    preferences.remember_file(" !!! ", fallback)
    assert settings.value("directories/files") == str(fallback.resolve())
    assert preferences.directory(" !!! ") == str(fallback.resolve())


def test_default_fallback_routes_images_and_documents(monkeypatch, tmp_path) -> None:
    pictures = tmp_path / "pictures"
    documents = tmp_path / "documents"
    pictures.mkdir()
    documents.mkdir()
    calls: list[object] = []

    class _FakeStandardPaths:
        class StandardLocation:
            PicturesLocation = object()
            DocumentsLocation = object()

        @staticmethod
        def writableLocation(location):  # noqa: N802
            calls.append(location)
            if location is _FakeStandardPaths.StandardLocation.PicturesLocation:
                return str(pictures)
            return str(documents)

    monkeypatch.setattr(
        app_preferences_module,
        "QStandardPaths",
        _FakeStandardPaths,
    )
    preferences = AppPreferences(_settings(tmp_path / "fallback.ini"))

    assert preferences.directory("screenshot") == str(pictures.resolve())
    assert preferences.directory("dig-save") == str(documents.resolve())
    assert calls == [
        _FakeStandardPaths.StandardLocation.PicturesLocation,
        _FakeStandardPaths.StandardLocation.DocumentsLocation,
    ]


def test_missing_fallback_and_empty_standard_location_use_home(
    monkeypatch, tmp_path
) -> None:
    missing = tmp_path / "does-not-exist"
    preferences = AppPreferences(
        _settings(tmp_path / "missing-fallback.ini"),
        fallback_directory=missing,
    )
    assert preferences.directory("anything") == str(Path.home().resolve())

    class _EmptyStandardPaths:
        class StandardLocation:
            PicturesLocation = object()
            DocumentsLocation = object()

        @staticmethod
        def writableLocation(location):  # noqa: N802
            del location
            return ""

    monkeypatch.setattr(
        app_preferences_module,
        "QStandardPaths",
        _EmptyStandardPaths,
    )
    no_override = AppPreferences(_settings(tmp_path / "empty-standard.ini"))
    assert no_override.directory("image") == str(Path.home().resolve())


def test_window_state_helpers_ignore_missing_raising_empty_and_false_methods(
    tmp_path,
) -> None:
    settings = _settings(tmp_path / "defensive-window.ini")
    preferences = AppPreferences(settings)

    class _MissingMethods:
        pass

    class _RaisingOrEmptySave:
        @staticmethod
        def saveGeometry():  # noqa: N802
            raise RuntimeError("simulated Qt failure")

        @staticmethod
        def saveState():  # noqa: N802
            return b""

    preferences.save_window(_MissingMethods())
    preferences.save_window(_RaisingOrEmptySave())
    assert settings.value("window/geometry") is None
    assert settings.value("window/state") is None
    assert not preferences.restore_window(_MissingMethods())

    class _BytesSave:
        @staticmethod
        def saveGeometry():  # noqa: N802
            return b"bytes-geometry"

        @staticmethod
        def saveState():  # noqa: N802
            return bytearray(b"bytearray-state")

    preferences.save_window(_BytesSave())
    assert bytes(settings.value("window/geometry")) == b"bytes-geometry"
    assert bytes(settings.value("window/state")) == b"bytearray-state"

    class _RaisingOrFalseRestore:
        @staticmethod
        def restoreGeometry(value):  # noqa: N802
            assert bytes(value) == b"bytes-geometry"
            raise RuntimeError("simulated Qt failure")

        @staticmethod
        def restoreState(value):  # noqa: N802
            assert bytes(value) == b"bytearray-state"
            return False

    assert not preferences.restore_window(_RaisingOrFalseRestore())


@pytest.mark.parametrize(
    "stored",
    [
        QByteArray(b"not-json-text"),
        "[]",
        "null",
        json.dumps({"version": 999}),
    ],
)
def test_document_defaults_reject_wrong_storage_type_shape_or_version(
    tmp_path, stored
) -> None:
    settings = _settings(tmp_path / "invalid-payload.ini")
    settings.setValue("defaults/document", stored)
    settings.sync()

    target = Document()
    assert not AppPreferences(_settings(settings.fileName())).apply_document_defaults(
        target
    )
    assert target.model_coords.coords_type is CoordsType.CARTESIAN
    assert target.model_segments.min_length == pytest.approx(2.0)


def test_malformed_groups_are_sanitized_while_legacy_enum_values_load(
    tmp_path,
) -> None:
    settings = _settings(tmp_path / "field-sanitizing.ini")
    payload = {
        "version": 1,
        "coords": {
            "coords_type": CoordsType.POLAR.value,
            "scale_y_radius": CoordScale.LOG.value,
            "origin_radius": -1.0,
            "units_x": True,
            "units_y": 7,
            "units_y_string": 42,
        },
        "axes_points_required": {
            "enum": "WrongAxesEnum",
            "value": DocumentAxesPointsRequired.REQUIRED_4.value,
        },
        "color_filter": {
            "mode": ColorFilterMode.HUE.value,
            "low": float("nan"),
            "high": 0.75,
            "foreground_r": 256,
            "foreground_g": 7.5,
            "foreground_b": 12,
            "mode_ranges": "not-a-mapping",
        },
        "grid_removal": {
            "remove_grid": 1,
            "step_x": 0.0,
            "count_x": -1,
            "count_y": 2,
            "stop_x": None,
        },
        "segments": {
            "min_length": 0.0,
            "point_separation": 3.5,
            "fill_corners": "yes",
        },
        "point_match": {"max_point_size": -5.0, "color_candidate": 99},
        "general": {"cursor_size": -1, "extra_precision": 0},
        "export": {
            "delimiter": ExportDelimiter.TAB.value,
            "header": 1,
            "interpolate_count": 1,
            "fit_eval_count": -1,
            "x_label": 9,
        },
        "unknown": {"future": True},
    }
    settings.setValue("defaults/document", json.dumps(payload))
    settings.sync()

    target = Document()
    assert AppPreferences(_settings(settings.fileName())).apply_document_defaults(
        target
    )
    assert target.model_coords.coords_type is CoordsType.POLAR
    assert target.model_coords.scale_y_radius is CoordScale.LOG
    assert target.model_coords.origin_radius == pytest.approx(0.0)
    assert target.model_coords.units_x == 0
    assert target.model_coords.units_y == 7
    assert target.model_coords.units_y_string == "Number"
    assert (
        target.coord_system.axes_points_required
        is DocumentAxesPointsRequired.REQUIRED_3
    )

    assert target.model_color_filter.mode is ColorFilterMode.HUE
    assert target.model_color_filter.low == pytest.approx(0.0)
    assert target.model_color_filter.high == pytest.approx(0.75)
    assert target.model_color_filter.foreground_r == 0
    assert target.model_color_filter.foreground_g == 0
    assert target.model_color_filter.foreground_b == 12
    assert not target.model_grid_removal.remove_grid
    assert target.model_grid_removal.step_x == pytest.approx(10.0)
    assert target.model_grid_removal.count_x == 0
    assert target.model_grid_removal.count_y == 2
    assert target.model_grid_removal.stop_x is None
    assert target.model_segments.min_length == pytest.approx(2.0)
    assert target.model_segments.point_separation == pytest.approx(3.5)
    assert not target.model_segments.fill_corners
    assert target.model_point_match.max_point_size == pytest.approx(48.0)
    assert target.model_point_match.color_candidate == 99
    assert target.model_general.cursor_size == 3
    assert target.model_general.extra_precision == 0
    assert target.model_export.delimiter is ExportDelimiter.TAB
    assert target.model_export.header
    assert target.model_export.interpolate_count == 100
    assert target.model_export.fit_eval_count == 0
    assert target.model_export.x_label == "x"


def test_nonmapping_groups_apply_nothing(tmp_path) -> None:
    settings = _settings(tmp_path / "invalid-groups.ini")
    settings.setValue(
        "defaults/document",
        json.dumps(
            {
                "version": 1,
                "coords": [],
                "axes_points_required": "invalid",
                "color_filter": None,
                "grid_removal": "invalid",
                "segments": [],
                "point_match": 12,
                "general": False,
                "export": (),
            }
        ),
    )
    settings.sync()

    assert not AppPreferences(_settings(settings.fileName())).apply_document_defaults(
        Document()
    )


def test_color_ranges_recover_from_invalid_attributes_and_entries(tmp_path) -> None:
    settings = _settings(tmp_path / "color-ranges.ini")
    source = Document()
    source.model_color_filter.mode = ColorFilterMode.HUE
    source.model_color_filter.low = float("nan")
    source.model_color_filter.high = 0.75
    source.model_color_filter.raw_attributes = None

    AppPreferences(settings).save_document_defaults(source)
    payload = json.loads(settings.value("defaults/document"))
    assert payload["color_filter"]["mode_ranges"][ColorFilterMode.HUE.value] == {
        "high": 0.75,
        "low": 0.5,
    }

    payload["color_filter"]["mode_ranges"] = {
        ColorFilterMode.HUE.value: {"low": 0.1, "high": 0.9},
        ColorFilterMode.INTENSITY.value: {"low": True, "high": 0.2},
        ColorFilterMode.SATURATION.value: "invalid-entry",
    }
    settings.setValue("defaults/document", json.dumps(payload))
    settings.sync()

    target = Document()
    target.model_color_filter.raw_attributes = None
    assert AppPreferences(_settings(settings.fileName())).apply_document_defaults(
        target
    )
    assert isinstance(target.model_color_filter.raw_attributes, dict)
    assert target.model_color_filter.raw_attributes == {
        "HueLow": "36",
        "HueHigh": "324",
    }
    assert target.model_color_filter.low == pytest.approx(0.1)
    assert target.model_color_filter.high == pytest.approx(0.9)


def test_out_of_range_or_nonfinite_raw_color_ranges_use_safe_defaults(
    tmp_path,
) -> None:
    settings = _settings(tmp_path / "raw-color-ranges.ini")
    source = Document()
    source.model_color_filter.mode = ColorFilterMode.HUE
    source.model_color_filter.raw_attributes.update(
        {
            "IntensityLow": "999",
            "IntensityHigh": "nan",
        }
    )

    AppPreferences(settings).save_document_defaults(source)
    payload = json.loads(settings.value("defaults/document"))
    assert payload["color_filter"]["mode_ranges"][ColorFilterMode.INTENSITY.value] == {
        "high": 0.5,
        "low": 0.0,
    }
