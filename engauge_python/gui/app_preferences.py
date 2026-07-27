"""Persistente, anwendungsweite Einstellungen fuer die Qt-Oberflaeche.

Der Wrapper haelt :class:`QSettings` von Dokument- und Fensterlogik getrennt.
Dokumentvorgaben werden als versioniertes JSON gespeichert. Dabei kommt
absichtlich eine feste Positivliste zum Einsatz: dateispezifische Daten,
unbekannte XML-Attribute und ausgeblendete Kurven werden nie zu globalen
Vorgaben.
"""
from __future__ import annotations

import json
import math
import os
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

from PyQt6.QtCore import QByteArray, QSettings, QStandardPaths

from core.models import (
    ColorFilterMode,
    CoordScale,
    CoordsType,
    CoordUnitsPolarTheta,
    DocumentAxesPointsRequired,
    ExportDecimalSeparator,
    ExportDelimiter,
    ExportInterpolationMethod,
)
from .i18n import DEFAULT_LANGUAGE, normalize_language_code


_DOCUMENT_DEFAULTS_KEY = "defaults/document"
_DOCUMENT_DEFAULTS_VERSION = 1
_GLOBAL_CAPTURE_HOTKEY_ENABLED_KEY = "global_hotkey/enabled"
_UI_LANGUAGE_KEY = "ui/language"

_COORD_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "coords_type": CoordsType,
    "scale_x_theta": CoordScale,
    "scale_y_radius": CoordScale,
    "origin_radius": float,
    "units_theta": CoordUnitsPolarTheta,
    "units_theta_string": str,
    "units_x": int,
    "units_x_string": str,
    "units_y": int,
    "units_y_string": str,
    "units_radius": int,
    "units_radius_string": str,
    "units_date": int,
    "units_date_string": str,
    "units_time": int,
    "units_time_string": str,
}

_GENERAL_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "cursor_size": int,
    "extra_precision": int,
}

_SEGMENT_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "min_length": float,
    "point_separation": float,
    "fill_corners": bool,
    "line_width_active": float,
    "line_width_inactive": float,
    "line_color": int,
    "inactive_opacity": int,
}

_POINT_MATCH_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "max_point_size": float,
    "color_accepted": int,
    "color_candidate": int,
    "color_rejected": int,
}

_COLOR_FILTER_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "mode": ColorFilterMode,
    "low": float,
    "high": float,
    "foreground_r": int,
    "foreground_g": int,
    "foreground_b": int,
}

_GRID_REMOVAL_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "remove_grid": bool,
    "start_x": float,
    "start_y": float,
    "step_x": float,
    "step_y": float,
    "count_x": int,
    "count_y": int,
    "stable": bool,
    "close_distance": float,
    "coord_disable_x": int,
    "coord_disable_y": int,
    "stop_x": (float, type(None)),
    "stop_y": (float, type(None)),
}

_EXPORT_FIELDS: Mapping[str, type | tuple[type, ...]] = {
    "delimiter": ExportDelimiter,
    "decimal_separator": ExportDecimalSeparator,
    "header": bool,
    "interpolate_on": bool,
    "interpolate_count": int,
    "interpolation_method": ExportInterpolationMethod,
    "interpolate_across_curves": bool,
    "fit_on": bool,
    "fit_strategy_value": str,
    "fit_include_residuals": bool,
    "fit_eval_count": int,
    "points_selection_functions": int,
    "points_interval_functions": float,
    "points_interval_units_functions": int,
    "points_selection_relations": int,
    "points_interval_relations": float,
    "points_interval_units_relations": int,
    "layout_functions": int,
    "override_csv_tsv": bool,
    "extrapolate_outside_endpoints": bool,
    "header_style": int,
    "x_label": str,
}

# Die Namen und Skalen sind Bestandteil des bekannten Engauge-Formats. Nur
# diese Werte duerfen aus dem sonst freien ``raw_attributes``-Bereich in die
# anwendungsweiten Vorgaben gelangen.
_COLOR_RANGE_SPECS = {
    ColorFilterMode.FOREGROUND: (
        "ForegroundLow",
        "ForegroundHigh",
        100,
        0.0,
        0.1,
    ),
    ColorFilterMode.HUE: ("HueLow", "HueHigh", 360, 0.5, 1.0),
    ColorFilterMode.INTENSITY: (
        "IntensityLow",
        "IntensityHigh",
        100,
        0.0,
        0.5,
    ),
    ColorFilterMode.SATURATION: (
        "SaturationLow",
        "SaturationHigh",
        100,
        0.5,
        1.0,
    ),
    ColorFilterMode.VALUE: ("ValueLow", "ValueHigh", 100, 0.0, 0.5),
}

_PICTURE_DIRECTORY_KINDS = {
    "bild",
    "image",
    "images",
    "screen_capture",
    "screenshot",
}

_SKIP = object()


class AppPreferences:
    """Sicherer, injizierbarer Wrapper um :class:`QSettings`.

    Wird kein ``settings``-Objekt uebergeben, verwendet Qt den normalen
    benutzerspezifischen Speicher der Anwendung. Fuer Tests kann stattdessen
    beispielsweise eine temporaere INI-Instanz injiziert werden.
    """

    ORGANIZATION = "Engauge"
    APPLICATION = "Engauge Digitizer Python Port"

    def __init__(
        self,
        settings: QSettings | None = None,
        *,
        fallback_directory: str | os.PathLike[str] | None = None,
    ) -> None:
        self._settings = (
            settings
            if settings is not None
            else QSettings(self.ORGANIZATION, self.APPLICATION)
        )
        self._fallback_override = (
            Path(fallback_directory).expanduser()
            if fallback_directory is not None
            else None
        )

    @property
    def settings(self) -> QSettings:
        """Liefert die verwendete Instanz, etwa fuer kontrolliertes ``sync``."""

        return self._settings

    def global_capture_hotkey_enabled(self) -> bool:
        """Liefert die gewuenschte systemweite Hotkey-Aktivierung.

        Der Standard ist aktiviert. Beschädigte oder typfalsche gespeicherte
        Werte werden nicht als stilles Abschalten interpretiert.
        """

        value = self._settings.value(
            _GLOBAL_CAPTURE_HOTKEY_ENABLED_KEY,
            True,
        )
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().casefold()
            if normalized in {"true", "1"}:
                return True
            if normalized in {"false", "0"}:
                return False
        return True

    def set_global_capture_hotkey_enabled(self, enabled: bool) -> None:
        """Speichert, ob Engauge den Aufnahme-Hotkey systemweit registriert."""

        self._settings.setValue(
            _GLOBAL_CAPTURE_HOTKEY_ENABLED_KEY,
            bool(enabled),
        )
        self._settings.sync()

    def ui_language(self) -> str:
        """Liefert den kanonischen Code der gewählten Oberflächensprache.

        Unbekannte Werte werden nur beim Lesen auf Deutsch zurückgeführt. Der
        gespeicherte Rohwert bleibt unangetastet, damit ein älterer Build keine
        Spracheinstellung einer zukünftigen Version zerstört.
        """

        value = self._settings.value(_UI_LANGUAGE_KEY, DEFAULT_LANGUAGE)
        return normalize_language_code(value) or DEFAULT_LANGUAGE

    def set_ui_language(self, code: str) -> bool:
        """Speichert eine unterstützte Sprache und meldet echte Änderungen."""

        canonical = normalize_language_code(code)
        if canonical is None:
            raise ValueError(f"Nicht unterstützte Oberflächensprache: {code!r}")
        changed = self.ui_language() != canonical
        if changed or self._settings.value(_UI_LANGUAGE_KEY) != canonical:
            self._settings.setValue(_UI_LANGUAGE_KEY, canonical)
            self._settings.sync()
        return changed

    def directory(self, kind: str) -> str:
        """Liefert den letzten noch vorhandenen Ordner fuer ``kind``.

        Geloeschte, leere oder typfalsche QSettings-Werte werden ignoriert.
        Bild- und Screenshot-Aktionen fallen auf den Bilderordner zurueck,
        sonstige Dateiaktionen auf den Dokumentordner.
        """

        normalized = self._normalized_kind(kind)
        stored = self._settings.value(f"directories/{normalized}")
        if isinstance(stored, str) and stored.strip():
            candidate = Path(stored).expanduser()
            if candidate.is_dir():
                return str(candidate.resolve())
        return str(self._fallback_directory(normalized))

    def remember_file(
        self,
        kind: str,
        path: str | os.PathLike[str] | None,
    ) -> None:
        """Merkt sich den vorhandenen Elternordner einer Datei.

        Ein bereits als Ordner uebergebener Pfad wird direkt gespeichert.
        Nicht vorhandene Elternordner sowie leere Pfade aendern die bisherige
        Einstellung nicht.
        """

        if path is None:
            return
        try:
            text = os.fspath(path).strip()
        except (AttributeError, TypeError):
            return
        if not text:
            return

        candidate = Path(text).expanduser()
        directory = candidate if candidate.is_dir() else candidate.parent
        if not directory.is_dir():
            return
        self._settings.setValue(
            f"directories/{self._normalized_kind(kind)}",
            str(directory.resolve()),
        )
        self._settings.sync()

    def save_window(self, window: Any, splitter: Any | None = None) -> None:
        """Speichert Geometrie, QMainWindow-Zustand und optionalen Splitter."""

        self._save_qt_state("window/geometry", window, "saveGeometry")
        self._save_qt_state("window/state", window, "saveState")
        if splitter is not None:
            self._save_qt_state("window/splitter", splitter, "saveState")
        self._settings.sync()

    def restore_window(self, window: Any, splitter: Any | None = None) -> bool:
        """Stellt vorhandene Fensterdaten wieder her.

        Fehlerhafte oder typfalsche Werte werden einzeln ausgelassen. Der
        Rueckgabewert ist ``True``, sobald mindestens ein Zustand erfolgreich
        angewendet wurde.
        """

        restored = self._restore_qt_state(
            "window/geometry",
            window,
            "restoreGeometry",
        )
        restored = self._restore_qt_state(
            "window/state",
            window,
            "restoreState",
        ) or restored
        if splitter is not None:
            restored = self._restore_qt_state(
                "window/splitter",
                splitter,
                "restoreState",
            ) or restored
        return restored

    def save_document_defaults(self, document: Any) -> None:
        """Speichert ausschliesslich bekannte, globale Dokumenteinstellungen."""

        color_filter = document.model_color_filter
        color_payload = self._model_payload(
            color_filter,
            _COLOR_FILTER_FIELDS,
        )
        color_payload["mode_ranges"] = self._color_mode_ranges(color_filter)

        payload = {
            "version": _DOCUMENT_DEFAULTS_VERSION,
            "coords": self._model_payload(document.model_coords, _COORD_FIELDS),
            "axes_points_required": self._encode_value(
                document.coord_system.axes_points_required
            ),
            "color_filter": color_payload,
            "grid_removal": self._model_payload(
                document.model_grid_removal,
                _GRID_REMOVAL_FIELDS,
            ),
            "segments": self._model_payload(
                document.model_segments,
                _SEGMENT_FIELDS,
            ),
            "point_match": self._model_payload(
                document.model_point_match,
                _POINT_MATCH_FIELDS,
            ),
            "general": self._model_payload(
                document.model_general,
                _GENERAL_FIELDS,
            ),
            "export": self._model_payload(
                document.model_export,
                _EXPORT_FIELDS,
            ),
        }
        serialized = json.dumps(
            payload,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        self._settings.setValue(_DOCUMENT_DEFAULTS_KEY, serialized)
        self._settings.sync()

    def apply_document_defaults(self, document: Any) -> bool:
        """Wendet gueltige gespeicherte Vorgaben feldweise auf ``document`` an.

        Ein beschaedigtes Feld verhindert nicht, dass andere gueltige Felder
        geladen werden. Unbekannte Schluessel werden vollstaendig ignoriert.
        """

        payload = self._document_payload()
        if payload is None:
            return False

        applied = self._apply_model_payload(
            document.model_coords,
            payload.get("coords"),
            _COORD_FIELDS,
        )
        applied += self._apply_axes_points_required(
            document,
            payload.get("axes_points_required"),
        )
        applied += self._apply_model_payload(
            document.model_color_filter,
            payload.get("color_filter"),
            _COLOR_FILTER_FIELDS,
        )
        applied += self._apply_color_mode_ranges(
            document.model_color_filter,
            payload.get("color_filter"),
        )
        applied += self._apply_model_payload(
            document.model_grid_removal,
            payload.get("grid_removal"),
            _GRID_REMOVAL_FIELDS,
        )
        applied += self._apply_model_payload(
            document.model_segments,
            payload.get("segments"),
            _SEGMENT_FIELDS,
        )
        applied += self._apply_model_payload(
            document.model_point_match,
            payload.get("point_match"),
            _POINT_MATCH_FIELDS,
        )
        applied += self._apply_model_payload(
            document.model_general,
            payload.get("general"),
            _GENERAL_FIELDS,
        )
        applied += self._apply_model_payload(
            document.model_export,
            payload.get("export"),
            _EXPORT_FIELDS,
        )
        return applied > 0

    @staticmethod
    def _normalized_kind(kind: str) -> str:
        text = str(kind).strip().casefold().replace("-", "_")
        normalized = "".join(
            character if character.isalnum() or character == "_" else "_"
            for character in text
        ).strip("_")
        return normalized or "files"

    def _fallback_directory(self, kind: str) -> Path:
        if self._fallback_override is not None:
            candidate = self._fallback_override
        else:
            location = (
                QStandardPaths.StandardLocation.PicturesLocation
                if kind in _PICTURE_DIRECTORY_KINDS
                else QStandardPaths.StandardLocation.DocumentsLocation
            )
            standard_path = QStandardPaths.writableLocation(location)
            candidate = Path(standard_path) if standard_path else Path.home()

        for path in (candidate, Path.home(), Path.cwd()):
            if path.is_dir():
                return path.resolve()
        return Path.cwd().resolve()

    def _save_qt_state(self, key: str, owner: Any, method_name: str) -> None:
        method = getattr(owner, method_name, None)
        if not callable(method):
            return
        try:
            state = method()
        except Exception:
            return
        byte_array = self._as_byte_array(state)
        if byte_array is not None and not byte_array.isEmpty():
            self._settings.setValue(key, byte_array)

    def _restore_qt_state(
        self,
        key: str,
        owner: Any,
        method_name: str,
    ) -> bool:
        method = getattr(owner, method_name, None)
        if not callable(method):
            return False
        byte_array = self._as_byte_array(self._settings.value(key))
        if byte_array is None or byte_array.isEmpty():
            return False
        try:
            result = method(byte_array)
        except Exception:
            return False
        return result is not False

    @staticmethod
    def _as_byte_array(value: Any) -> QByteArray | None:
        if isinstance(value, QByteArray):
            return QByteArray(value)
        if isinstance(value, (bytes, bytearray)):
            return QByteArray(bytes(value))
        return None

    @classmethod
    def _model_payload(
        cls,
        model: Any,
        fields: Mapping[str, type | tuple[type, ...]],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for name in fields:
            encoded = cls._encode_value(getattr(model, name, _SKIP))
            if encoded is not _SKIP:
                payload[name] = encoded
        return payload

    @staticmethod
    def _encode_value(value: Any) -> Any:
        if isinstance(value, Enum):
            return {
                "enum": type(value).__name__,
                "value": value.value,
            }
        if value is None or isinstance(value, (bool, int, str)):
            return value
        if isinstance(value, float) and math.isfinite(value):
            return value
        return _SKIP

    def _document_payload(self) -> dict[str, Any] | None:
        raw = self._settings.value(_DOCUMENT_DEFAULTS_KEY)
        if not isinstance(raw, str):
            return None
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        if payload.get("version") != _DOCUMENT_DEFAULTS_VERSION:
            return None
        return payload

    @classmethod
    def _apply_model_payload(
        cls,
        target: Any,
        payload: Any,
        fields: Mapping[str, type | tuple[type, ...]],
    ) -> int:
        if not isinstance(payload, dict):
            return 0
        applied = 0
        for name, expected_type in fields.items():
            if name not in payload:
                continue
            value = cls._decode_value(payload[name], expected_type)
            if value is _SKIP or not cls._valid_field_value(
                target,
                name,
                value,
            ):
                continue
            setattr(target, name, value)
            applied += 1
        return applied

    @classmethod
    def _decode_value(
        cls,
        value: Any,
        expected_type: type | tuple[type, ...],
    ) -> Any:
        types = expected_type if isinstance(expected_type, tuple) else (expected_type,)
        enum_type = next(
            (
                candidate
                for candidate in types
                if isinstance(candidate, type) and issubclass(candidate, Enum)
            ),
            None,
        )
        if enum_type is not None:
            return cls._decode_enum(value, enum_type)
        if value is None:
            return None if type(None) in types else _SKIP
        if bool in types:
            return value if type(value) is bool else _SKIP
        if int in types:
            return value if type(value) is int else _SKIP
        if float in types:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                numeric = float(value)
                return numeric if math.isfinite(numeric) else _SKIP
            return _SKIP
        if str in types:
            return value if isinstance(value, str) else _SKIP
        return _SKIP

    @staticmethod
    def _decode_enum(value: Any, enum_type: type[Enum]) -> Any:
        if isinstance(value, dict):
            if value.get("enum") != enum_type.__name__:
                return _SKIP
            raw_value = value.get("value", _SKIP)
        else:
            # Akzeptiert einfache Werte aus moeglichen fruehen Vorabversionen.
            raw_value = value
        try:
            return enum_type(raw_value)
        except (TypeError, ValueError):
            return _SKIP

    @staticmethod
    def _valid_field_value(target: Any, name: str, value: Any) -> bool:
        if name in {"low", "high"}:
            return 0.0 <= value <= 1.0
        if name in {"foreground_r", "foreground_g", "foreground_b"}:
            return 0 <= value <= 255
        if name in {"count_x", "count_y", "fit_eval_count"}:
            return value >= 0
        if name == "interpolate_count":
            return value >= 2
        if name in {
            "min_length",
            "point_separation",
            "line_width_active",
            "line_width_inactive",
            "max_point_size",
        }:
            return value > 0
        if name in {"cursor_size", "extra_precision"}:
            return value >= 0
        if name in {"step_x", "step_y"}:
            return value != 0
        if name == "origin_radius":
            coords_type = getattr(target, "coords_type", None)
            scale = getattr(target, "scale_y_radius", None)
            if coords_type is CoordsType.POLAR and scale is CoordScale.LOG:
                return value > 0
        return True

    @classmethod
    def _apply_axes_points_required(cls, document: Any, payload: Any) -> int:
        value = cls._decode_value(payload, DocumentAxesPointsRequired)
        if value is _SKIP:
            return 0
        document.coord_system.axes_points_required = value
        return 1

    @classmethod
    def _color_mode_ranges(cls, model: Any) -> dict[str, dict[str, float]]:
        result: dict[str, dict[str, float]] = {}
        raw_attributes = getattr(model, "raw_attributes", {})
        if not isinstance(raw_attributes, dict):
            raw_attributes = {}

        for mode, spec in _COLOR_RANGE_SPECS.items():
            low_name, high_name, scale, default_low, default_high = spec
            low = cls._normalized_raw_range(
                raw_attributes.get(low_name),
                scale,
                default_low,
            )
            high = cls._normalized_raw_range(
                raw_attributes.get(high_name),
                scale,
                default_high,
            )
            if mode is getattr(model, "mode", None):
                active_low = cls._normalized_range_value(
                    getattr(model, "low", _SKIP)
                )
                active_high = cls._normalized_range_value(
                    getattr(model, "high", _SKIP)
                )
                if active_low is not _SKIP:
                    low = active_low
                if active_high is not _SKIP:
                    high = active_high
            result[mode.value] = {"low": low, "high": high}
        return result

    @classmethod
    def _apply_color_mode_ranges(cls, model: Any, payload: Any) -> int:
        if not isinstance(payload, dict):
            return 0
        ranges = payload.get("mode_ranges")
        if not isinstance(ranges, dict):
            return 0
        raw_attributes = getattr(model, "raw_attributes", None)
        if not isinstance(raw_attributes, dict):
            raw_attributes = {}
            model.raw_attributes = raw_attributes

        applied = 0
        active_range: tuple[float, float] | None = None
        for mode, spec in _COLOR_RANGE_SPECS.items():
            entry = ranges.get(mode.value)
            if not isinstance(entry, dict):
                continue
            low = cls._normalized_range_value(entry.get("low", _SKIP))
            high = cls._normalized_range_value(entry.get("high", _SKIP))
            if low is _SKIP or high is _SKIP:
                continue
            low_name, high_name, scale, _, _ = spec
            raw_attributes[low_name] = str(cls._round_scaled(low, scale))
            raw_attributes[high_name] = str(cls._round_scaled(high, scale))
            if mode is getattr(model, "mode", None):
                active_range = (low, high)
            applied += 1

        if active_range is not None:
            model.low, model.high = active_range
        return applied

    @staticmethod
    def _normalized_raw_range(value: Any, scale: int, fallback: float) -> float:
        try:
            normalized = float(value) / scale
        except (TypeError, ValueError):
            return fallback
        if not math.isfinite(normalized) or not 0.0 <= normalized <= 1.0:
            return fallback
        return normalized

    @staticmethod
    def _normalized_range_value(value: Any) -> float | object:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numeric = float(value)
            if math.isfinite(numeric) and 0.0 <= numeric <= 1.0:
                return numeric
        return _SKIP

    @staticmethod
    def _round_scaled(value: float, scale: int) -> int:
        return math.floor(value * scale + 0.5)


__all__ = ["AppPreferences"]
