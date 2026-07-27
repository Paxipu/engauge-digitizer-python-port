"""
gui/dialogs.py  –  Engauge Digitizer Python Port
Dialoge: Achsenpunkt-Koordinaten, Filter-Einstellungen, Export, Kurvenanalyse
"""

from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation
import math
import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QValidator
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QCheckBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
)

from core.models import (
    ColorFilterMode,
    CoordsType,
    CoordScale,
    CoordUnitsPolarTheta,
    DocumentAxesPointsRequired,
    ExportDecimalSeparator,
    ExportDelimiter,
    ExportInterpolationMethod,
    ModelColorFilter,
    ModelCoords,
    ModelExport,
    ModelSegments,
)
from .diagnostics import DiagnosticDomain, localize_diagnostic
from .help_content import help_tabs
from .i18n import tr


def _dialog_buttons(
    flags: QDialogButtonBox.StandardButton,
) -> QDialogButtonBox:
    """Creates a button box whose standard labels follow the app language."""

    box = QDialogButtonBox(flags)
    labels = {
        QDialogButtonBox.StandardButton.Ok: "OK",
        QDialogButtonBox.StandardButton.Cancel: "Cancel",
        QDialogButtonBox.StandardButton.Close: "Close",
    }
    for standard_button, source in labels.items():
        button = box.button(standard_button)
        if button is not None:
            button.setText(tr(source))
    return box


_COLOR_FILTER_LABELS = {
    ColorFilterMode.FOREGROUND: "Foreground color",
    ColorFilterMode.HUE: "Hue",
    ColorFilterMode.INTENSITY: "Intensity",
    ColorFilterMode.SATURATION: "Saturation",
    ColorFilterMode.VALUE: "Brightness (value)",
}

_FIT_STRATEGY_LABELS = {
    "auto": "Automatic (AIC-optimal)",
    "poly1": "Polynomial degree 1 (linear)",
    "poly2": "Polynomial degree 2 (quadratic)",
    "poly3": "Polynomial degree 3 (cubic)",
    "poly4": "Polynomial degree 4",
    "poly5": "Polynomial degree 5",
    "poly6": "Polynomial degree 6",
    "poly7": "Polynomial degree 7",
    "exponential": "Exponential (a*e^(bx))",
    "exponential_limit": "Exponential with asymptote",
    "hyperbolic_saturation": "Hyperbolic saturation",
    "theil_sen": "Robust line (Theil–Sen)",
    "power": "Power law (a*x^b)",
    "logarithmic": "Logarithmic (a*ln(x)+b)",
    "sigmoid": "Sigmoid / logistic",
    "sinusoidal": "Sine (a*sin(bx+c)+d)",
    "gaussian": "Gaussian bell curve",
    "spline": "Spline (non-parametric)",
}


def _fit_strategy_label(strategy_or_value) -> str:
    value = getattr(strategy_or_value, "value", strategy_or_value)
    source = _FIT_STRATEGY_LABELS.get(str(value))
    return tr(source) if source is not None else str(value)


class ScientificDoubleSpinBox(QDoubleSpinBox):
    """Double-Spinbox mit wissenschaftlicher Schreibweise fuer Extremwerte."""

    _PARTIAL_NUMBER = re.compile(
        r"^[+-]?(?:(?:\d+(?:\.\d*)?)|(?:\.\d*))?(?:[eE][+-]?\d*)?$"
    )

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # QDoubleSpinBox rundet Wert und Grenzen auf ``decimals``. Der hohe
        # Wert bewahrt daher auch legitime Log-Achsenwerte weit unter 1e-12;
        # die Anzeige selbst bleibt dank textFromValue kompakt.
        self.setDecimals(323)
        self.setGroupSeparatorShown(False)
        self.setToolTip(
            tr("Scientific notation is supported, for example 1e-12 or -2.5e3.")
        )

    def _normalized_text(self, text: str) -> str:
        decimal = self.locale().decimalPoint()
        normalized = text.strip()
        if decimal and decimal != ".":
            normalized = normalized.replace(decimal, ".")
        # Fuer Messdaten werden Punkt und Komma bewusst unabhaengig von der
        # Betriebssystem-Locale akzeptiert. Gruppierung ist deaktiviert, daher
        # ist das Komma hier eindeutig ein Dezimalzeichen.
        normalized = normalized.replace(",", ".")
        return normalized

    def validate(self, text: str, position: int):  # noqa: N802 - Qt API
        normalized = self._normalized_text(text)
        try:
            decimal_value = Decimal(normalized)
            value = float(normalized)
        except (InvalidOperation, ValueError):
            state = (
                QValidator.State.Intermediate
                if self._PARTIAL_NUMBER.fullmatch(normalized)
                else QValidator.State.Invalid
            )
            return state, text, position
        state = (
            QValidator.State.Acceptable
            if (
                decimal_value.is_finite()
                and math.isfinite(value)
                and (value != 0.0 or decimal_value == 0)
                and self.minimum() <= value <= self.maximum()
            )
            else QValidator.State.Invalid
        )
        return state, text, position

    def valueFromText(self, text: str) -> float:  # noqa: N802 - Qt API
        return float(self._normalized_text(text))

    def textFromValue(self, value: float) -> str:  # noqa: N802 - Qt API
        text = f"{value:.12g}"
        decimal = self.locale().decimalPoint()
        return text.replace(".", decimal) if decimal != "." else text


class AxisPointDialog(QDialog):
    """Dialog zum Eingeben der Graph-Koordinaten eines Achsenpunkts."""

    def __init__(
        self,
        parent=None,
        screen_x: float = 0.0,
        screen_y: float = 0.0,
        is_x_only: bool = False,
        allow_x_only: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Axis point coordinates"))
        self._x: float = 0.0
        self._y: float = 0.0

        layout = QFormLayout(self)

        info = QLabel(
            tr(
                "Screen: ({screen_x:.1f}, {screen_y:.1f})",
                screen_x=screen_x,
                screen_y=screen_y,
            )
        )
        layout.addRow(tr("Position:"), info)

        self._x_spin = ScientificDoubleSpinBox()
        self._x_spin.setRange(-1e300, 1e300)
        layout.addRow(tr("Graph X:"), self._x_spin)

        self._y_spin = ScientificDoubleSpinBox()
        self._y_spin.setRange(-1e300, 1e300)
        layout.addRow(tr("Graph Y:"), self._y_spin)

        self._is_x_only_cb = QCheckBox(
            tr("Only the X coordinate is defined (four-axis-point mode)")
        )
        self._is_x_only_cb.setChecked(is_x_only)
        self._is_x_only_cb.setVisible(allow_x_only)
        self._is_x_only_cb.setEnabled(allow_x_only)
        layout.addRow(self._is_x_only_cb)

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def get_coords(self) -> Tuple[float, float, bool]:
        return (
            self._x_spin.value(),
            self._y_spin.value(),
            self._is_x_only_cb.isChecked(),
        )


class PointEditDialog(QDialog):
    """Dialog zum Bearbeiten eines vorhandenen Punktes (Screen + Graph-Koordinaten)."""

    def __init__(
        self,
        parent=None,
        identifier: str = "",
        screen_x: float = 0.0,
        screen_y: float = 0.0,
        graph_x: Optional[float] = None,
        graph_y: Optional[float] = None,
        is_axis: bool = False,
        is_x_only: bool = False,
        allow_x_only: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Edit point"))
        self._deleted = False
        self._allow_x_only = bool(is_axis and allow_x_only)
        self._original_is_x_only = bool(is_x_only)
        self._original_screen = (screen_x, screen_y)
        self._original_graph = (
            (graph_x, graph_y)
            if is_axis and graph_x is not None and graph_y is not None
            else None
        )
        self._sx_changed = False
        self._sy_changed = False
        self._gx_changed = False
        self._gy_changed = False

        layout = QFormLayout(self)

        layout.addRow(tr("Identifier:"), QLabel(identifier))

        self._sx_spin = QDoubleSpinBox()
        self._sx_spin.setRange(-1e100, 1e100)
        self._sx_spin.setDecimals(6)
        self._sx_spin.setValue(screen_x)
        layout.addRow(tr("Screen X:"), self._sx_spin)

        self._sy_spin = QDoubleSpinBox()
        self._sy_spin.setRange(-1e100, 1e100)
        self._sy_spin.setDecimals(6)
        self._sy_spin.setValue(screen_y)
        layout.addRow(tr("Screen Y:"), self._sy_spin)
        self._sx_spin.valueChanged.connect(
            lambda _value: setattr(self, "_sx_changed", True)
        )
        self._sy_spin.valueChanged.connect(
            lambda _value: setattr(self, "_sy_changed", True)
        )

        # Graphkoordinaten sind nur bei Achsenpunkten unabhaengige Eingaben.
        # Bei Kurvenpunkten werden sie aus der Screenposition neu transformiert.
        if is_axis and graph_x is not None and graph_y is not None:
            self._gx_spin = ScientificDoubleSpinBox()
            self._gx_spin.setRange(-1e300, 1e300)
            self._gx_spin.setValue(graph_x)
            layout.addRow(tr("Graph X:"), self._gx_spin)

            self._gy_spin = ScientificDoubleSpinBox()
            self._gy_spin.setRange(-1e300, 1e300)
            self._gy_spin.setValue(graph_y)
            layout.addRow(tr("Graph Y:"), self._gy_spin)
            self._gx_spin.valueChanged.connect(
                lambda _value: setattr(self, "_gx_changed", True)
            )
            self._gy_spin.valueChanged.connect(
                lambda _value: setattr(self, "_gy_changed", True)
            )
        else:
            self._gx_spin = None
            self._gy_spin = None

        self._is_x_only_cb = QCheckBox(
            tr("Only the X coordinate is defined (four-axis-point mode)")
        )
        self._is_x_only_cb.setChecked(is_x_only)
        self._is_x_only_cb.setVisible(is_axis and allow_x_only)
        self._is_x_only_cb.setEnabled(is_axis and allow_x_only)
        if is_axis:
            layout.addRow(self._is_x_only_cb)

        # Loeschen-Button
        btn_delete = QPushButton(tr("Delete point"))
        btn_delete.setStyleSheet("color: red;")
        btn_delete.clicked.connect(self._on_delete)
        layout.addRow(btn_delete)

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _on_delete(self) -> None:
        self._deleted = True
        self.accept()

    @property
    def deleted(self) -> bool:
        return self._deleted

    def get_screen_pos(self) -> Tuple[float, float]:
        return (
            self._sx_spin.value() if self._sx_changed else self._original_screen[0],
            self._sy_spin.value() if self._sy_changed else self._original_screen[1],
        )

    def get_graph_pos(self) -> Optional[Tuple[float, float]]:
        if self._gx_spin is not None and self._gy_spin is not None:
            assert self._original_graph is not None
            return (
                self._gx_spin.value() if self._gx_changed else self._original_graph[0],
                self._gy_spin.value() if self._gy_changed else self._original_graph[1],
            )
        return None

    def get_is_x_only(self) -> bool:
        if not self._allow_x_only:
            return self._original_is_x_only
        return self._is_x_only_cb.isChecked()


class CoordSystemDialog(QDialog):
    """Dialog für Koordinatensystem-Einstellungen."""

    def __init__(
        self,
        model: ModelCoords,
        parent=None,
        axes_points_required: DocumentAxesPointsRequired = (
            DocumentAxesPointsRequired.REQUIRED_3
        ),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Coordinate system"))
        # Native Einheiten und zukuenftige Modellfelder muessen beim blossen
        # Oeffnen/Bestaetigen des Dialogs unveraendert erhalten bleiben.
        self._model = copy.deepcopy(model)
        self._origin_changed = False

        layout = QFormLayout(self)

        self._axes_required = QComboBox()
        self._axes_required.addItem(
            tr("2 points (angle-preserving, one scale)"),
            DocumentAxesPointsRequired.REQUIRED_2,
        )
        self._axes_required.addItem(
            tr("3 points (affine)"),
            DocumentAxesPointsRequired.REQUIRED_3,
        )
        self._axes_required.addItem(
            tr("4 points (separate X and Y axes)"),
            DocumentAxesPointsRequired.REQUIRED_4,
        )
        for index in range(self._axes_required.count()):
            if self._axes_required.itemData(index) is axes_points_required:
                self._axes_required.setCurrentIndex(index)
                break
        layout.addRow(tr("Axis calibration:"), self._axes_required)

        # Koordinaten-Typ
        self._type_combo = QComboBox()
        self._type_combo.addItems([tr("Cartesian"), tr("Polar")])
        self._type_combo.setCurrentIndex(
            0 if model.coords_type == CoordsType.CARTESIAN else 1
        )
        layout.addRow(tr("Type:"), self._type_combo)

        # X-Skalierung
        self._scale_x = QComboBox()
        self._scale_x.addItems([tr("Linear"), tr("Logarithmic")])
        self._scale_x.setCurrentIndex(
            0 if model.scale_x_theta == CoordScale.LINEAR else 1
        )
        layout.addRow(tr("X / theta scale:"), self._scale_x)

        # Y-Skalierung
        self._scale_y = QComboBox()
        self._scale_y.addItems([tr("Linear"), tr("Logarithmic")])
        self._scale_y.setCurrentIndex(
            0 if model.scale_y_radius == CoordScale.LINEAR else 1
        )
        layout.addRow(tr("Y / radius scale:"), self._scale_y)

        # Polar-Ursprung
        self._origin = ScientificDoubleSpinBox()
        self._origin.setRange(-1e300, 1e300)
        self._origin.setValue(model.origin_radius)
        layout.addRow(tr("Polar origin radius:"), self._origin)

        self._theta_units = QComboBox()
        theta_labels = {
            CoordUnitsPolarTheta.DEGREES: tr("Degrees (decimal)"),
            CoordUnitsPolarTheta.DEGREES_MINUTES: tr("Degrees / minutes"),
            CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS: tr(
                "Degrees / minutes / seconds"
            ),
            CoordUnitsPolarTheta.DEGREES_MINUTES_SECONDS_NSEW: tr(
                "Degrees / minutes / seconds (NSEW)"
            ),
            CoordUnitsPolarTheta.GRADIANS: tr("Gradians"),
            CoordUnitsPolarTheta.RADIANS: tr("Radians"),
            CoordUnitsPolarTheta.TURNS: tr("Turns"),
        }
        for unit in CoordUnitsPolarTheta:
            self._theta_units.addItem(theta_labels[unit], unit)
        self._theta_units.setCurrentIndex(
            list(CoordUnitsPolarTheta).index(model.units_theta)
        )
        layout.addRow(tr("Theta unit:"), self._theta_units)

        self._type_combo.currentIndexChanged.connect(self._sync_polar_controls)
        self._scale_y.currentIndexChanged.connect(self._sync_polar_controls)
        self._sync_polar_controls()
        self._origin_changed = bool(
            model.coords_type is CoordsType.POLAR
            and model.scale_y_radius is CoordScale.LOG
            and model.origin_radius <= 0
        )
        self._origin.valueChanged.connect(self._mark_origin_changed)

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _accept(self) -> None:
        self._model.coords_type = (
            CoordsType.CARTESIAN
            if self._type_combo.currentIndex() == 0
            else CoordsType.POLAR
        )
        self._model.scale_x_theta = (
            CoordScale.LINEAR if self._scale_x.currentIndex() == 0 else CoordScale.LOG
        )
        self._model.scale_y_radius = (
            CoordScale.LINEAR if self._scale_y.currentIndex() == 0 else CoordScale.LOG
        )
        if self._origin_changed:
            self._model.origin_radius = self._origin.value()
        self._model.units_theta = self._theta_units.currentData()
        self.accept()

    def _sync_polar_controls(self) -> None:
        is_polar = self._type_combo.currentIndex() == 1
        is_log_radius = is_polar and self._scale_y.currentIndex() == 1
        self._origin.setMinimum(1e-300 if is_log_radius else -1e300)
        if is_log_radius and self._origin.value() <= 0:
            self._origin.setValue(1.0)
        self._origin.setEnabled(is_polar)
        self._theta_units.setEnabled(is_polar)

    def _mark_origin_changed(self, _value: float) -> None:
        self._origin_changed = True

    def get_model(self) -> ModelCoords:
        return self._model

    def get_axes_points_required(self) -> DocumentAxesPointsRequired:
        return self._axes_required.currentData()


class FilterDialog(QDialog):
    """Dialog für Color-Filter-Einstellungen mit Live-Vorschau."""

    preview_changed = pyqtSignal(object)
    _SLIDER_SCALE = 1_000_000

    def __init__(self, model: ModelColorFilter, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Image filter"))
        self.setMinimumWidth(400)
        # Foreground-Farbe und native, aktuell inaktive Grenzwerte bewahren.
        self._model = copy.deepcopy(model)

        layout = QVBoxLayout(self)

        # Filter-Modus
        mode_group = QGroupBox(tr("Filter mode"))
        mode_layout = QFormLayout(mode_group)
        self._mode_combo = QComboBox()
        for m in ColorFilterMode:
            self._mode_combo.addItem(tr(_COLOR_FILTER_LABELS[m]), m)
        idx = list(ColorFilterMode).index(model.mode)
        self._mode_combo.setCurrentIndex(idx)
        self._active_mode = model.mode
        self._mode_ranges = self._initial_mode_ranges(model)
        self._initial_active_mode = model.mode
        self._initial_mode_ranges = copy.deepcopy(self._mode_ranges)
        self._range_touched = set()
        self._loading_range = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(50)
        self._preview_timer.timeout.connect(self._emit_preview)
        mode_layout.addRow(tr("Mode:"), self._mode_combo)
        layout.addWidget(mode_group)

        # Bereich
        range_group = QGroupBox(tr("Range"))
        range_layout = QFormLayout(range_group)

        self._low_slider = self._make_slider(model.low)
        self._high_slider = self._make_slider(model.high)
        self._low_label = QLabel(f"{model.low:.4f}")
        self._high_label = QLabel(f"{model.high:.4f}")

        low_row = QHBoxLayout()
        low_row.addWidget(self._low_slider)
        low_row.addWidget(self._low_label)
        high_row = QHBoxLayout()
        high_row.addWidget(self._high_slider)
        high_row.addWidget(self._high_label)

        range_layout.addRow(tr("Lower limit:"), low_row)
        range_layout.addRow(tr("Upper limit:"), high_row)
        layout.addWidget(range_group)

        self._low_slider.valueChanged.connect(self._on_low_changed)
        self._high_slider.valueChanged.connect(self._on_high_changed)
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @classmethod
    def _make_slider(cls, value: float) -> QSlider:
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(0, cls._SLIDER_SCALE)
        s.setValue(math.floor(value * cls._SLIDER_SCALE + 0.5))
        return s

    def _accept(self) -> None:
        self._preview_timer.stop()
        self._store_current_range()
        self._model.mode = self._mode_combo.currentData()
        self._model.low, self._model.high = self._mode_ranges[self._model.mode]
        changed_modes = {
            mode
            for mode in self._range_touched
            if self._mode_ranges[mode] != self._initial_mode_ranges[mode]
        }
        if self._model.mode is not self._initial_active_mode:
            # Beim Verlassen des urspruenglich aktiven Modus muessen dessen
            # Python-Grenzen in die nativen modusspezifischen Attribute zurueck.
            changed_modes.add(self._initial_active_mode)
        for mode in changed_modes:
            low_name, high_name, scale, _, _ = self._range_specs()[mode]
            low, high = self._mode_ranges[mode]
            self._model.raw_attributes[low_name] = str(math.floor(low * scale + 0.5))
            self._model.raw_attributes[high_name] = str(math.floor(high * scale + 0.5))
        self.accept()

    def reject(self) -> None:
        self._preview_timer.stop()
        super().reject()

    def done(self, result: int) -> None:
        """Stoppt auch beim Schliessen ueber das Titelleisten-X den Debounce."""
        self._preview_timer.stop()
        super().done(result)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        # Einige Plattform-Plugins rufen beim Fenster-X closeEvent auf, ohne
        # zuvor den Python-Override von reject() zu durchlaufen.
        self._preview_timer.stop()
        super().closeEvent(event)

    def _on_mode_changed(self) -> None:
        self._store_current_range()
        self._active_mode = self._mode_combo.currentData()
        low, high = self._mode_ranges[self._active_mode]
        self._loading_range = True
        try:
            self._low_slider.setValue(math.floor(low * self._SLIDER_SCALE + 0.5))
            self._high_slider.setValue(math.floor(high * self._SLIDER_SCALE + 0.5))
        finally:
            self._loading_range = False
        self._schedule_preview()

    def _store_current_range(self) -> None:
        if self._active_mode in self._range_touched:
            self._mode_ranges[self._active_mode] = (
                self._low_slider.value() / self._SLIDER_SCALE,
                self._high_slider.value() / self._SLIDER_SCALE,
            )

    def _on_low_changed(self, value: int) -> None:
        self._low_label.setText(f"{value / self._SLIDER_SCALE:.4f}")
        if not self._loading_range:
            self._range_touched.add(self._active_mode)
            self._schedule_preview()

    def _on_high_changed(self, value: int) -> None:
        self._high_label.setText(f"{value / self._SLIDER_SCALE:.4f}")
        if not self._loading_range:
            self._range_touched.add(self._active_mode)
            self._schedule_preview()

    def _schedule_preview(self) -> None:
        self._preview_timer.start()

    def _emit_preview(self) -> None:
        self.preview_changed.emit(self.preview_model())

    def preview_model(self) -> ModelColorFilter:
        """Momentaner Dialogzustand, ohne das Dokumentmodell zu veraendern."""
        model = copy.deepcopy(self._model)
        model.mode = self._mode_combo.currentData()
        model.low = self._low_slider.value() / self._SLIDER_SCALE
        model.high = self._high_slider.value() / self._SLIDER_SCALE
        return model

    @classmethod
    def _initial_mode_ranges(cls, model: ModelColorFilter):
        ranges = {}
        for mode, (
            low_name,
            high_name,
            scale,
            default_low,
            default_high,
        ) in cls._range_specs().items():
            try:
                low = float(model.raw_attributes.get(low_name, default_low)) / scale
                high = float(model.raw_attributes.get(high_name, default_high)) / scale
            except (TypeError, ValueError):
                low, high = default_low / scale, default_high / scale
            if not (math.isfinite(low) and 0.0 <= low <= 1.0):
                low = default_low / scale
            if not (math.isfinite(high) and 0.0 <= high <= 1.0):
                high = default_high / scale
            ranges[mode] = (low, high)
        ranges[model.mode] = (model.low, model.high)
        return ranges

    @staticmethod
    def _range_specs():
        return {
            ColorFilterMode.FOREGROUND: ("ForegroundLow", "ForegroundHigh", 100, 0, 10),
            ColorFilterMode.HUE: ("HueLow", "HueHigh", 360, 180, 360),
            ColorFilterMode.INTENSITY: ("IntensityLow", "IntensityHigh", 100, 0, 50),
            ColorFilterMode.SATURATION: (
                "SaturationLow",
                "SaturationHigh",
                100,
                50,
                100,
            ),
            ColorFilterMode.VALUE: ("ValueLow", "ValueHigh", 100, 0, 50),
        }

    def get_model(self) -> ModelColorFilter:
        return self._model


class ExportDialog(QDialog):
    """Dialog für Export-Einstellungen."""

    def __init__(self, model: ModelExport, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Export settings"))
        # Auch Fit- und zukuenftige Exportfelder muessen einen Dialog-Roundtrip
        # unveraendert ueberstehen.
        self._model = copy.deepcopy(model)

        layout = QFormLayout(self)

        # Dezimalzeichen
        self._decimal_combo = QComboBox()
        self._decimal_combo.addItem(
            tr("Comma (,) — German number format"),
            ExportDecimalSeparator.COMMA,
        )
        self._decimal_combo.addItem(
            tr("Point (.) — international number format"),
            ExportDecimalSeparator.POINT,
        )
        for i in range(self._decimal_combo.count()):
            if self._decimal_combo.itemData(i) == model.decimal_separator:
                self._decimal_combo.setCurrentIndex(i)
                break
        self._decimal_combo.setToolTip(
            tr(
                "When the decimal separator is a comma, the comma field "
                "delimiter is disabled automatically so Excel can identify "
                "the columns unambiguously."
            )
        )
        layout.addRow(tr("Decimal separator:"), self._decimal_combo)

        # Trennzeichen
        self._delim_combo = QComboBox()
        self._delim_combo.addItem(tr("Comma  (,)"), ExportDelimiter.COMMA)
        self._delim_combo.addItem(tr("Semicolon (;)"), ExportDelimiter.SEMICOLON)
        self._delim_combo.addItem(tr("Tab  (\\t)"), ExportDelimiter.TAB)
        self._delim_combo.addItem(tr("Space"), ExportDelimiter.SPACE)
        for i in range(self._delim_combo.count()):
            if self._delim_combo.itemData(i) == model.delimiter:
                self._delim_combo.setCurrentIndex(i)
                break
        layout.addRow(tr("Field delimiter:"), self._delim_combo)
        self._decimal_combo.currentIndexChanged.connect(self._sync_delimiter_options)
        self._sync_delimiter_options()

        # Header
        self._header_cb = QCheckBox(tr("Write header row"))
        self._header_cb.setChecked(model.header)
        layout.addRow(self._header_cb)

        # Interpolation: Ziel-x-Werte und Berechnungsmethode sind getrennt.
        self._interp_cb = QCheckBox(
            tr("Generate an evenly spaced X grid with intermediate values")
        )
        self._interp_cb.setChecked(model.interpolate_on)
        layout.addRow(self._interp_cb)

        self._interp_count = QSpinBox()
        self._interp_count.setRange(2, 10000)
        self._interp_count.setValue(model.interpolate_count)
        self._interp_count_changed = False
        self._interp_count.valueChanged.connect(
            lambda _value: setattr(self, "_interp_count_changed", True)
        )
        layout.addRow(tr("Points in X grid:"), self._interp_count)

        self._cross_curve_cb = QCheckBox(
            tr("Align the existing X values of all curves")
        )
        self._cross_curve_cb.setChecked(model.interpolate_across_curves)
        self._cross_curve_cb.setToolTip(
            tr(
                "Fills in the other curves' Y values for every measured X "
                "value when X lies within each curve's measured range."
            )
        )
        layout.addRow(self._cross_curve_cb)

        self._interp_method_combo = QComboBox()
        self._interp_method_combo.addItem(
            tr("Linear between adjacent measured points"),
            ExportInterpolationMethod.LINEAR,
        )
        self._interp_method_combo.addItem(
            tr("Using a fitted curve"),
            ExportInterpolationMethod.FIT,
        )
        method_index = self._interp_method_combo.findData(model.interpolation_method)
        if method_index >= 0:
            self._interp_method_combo.setCurrentIndex(method_index)
        layout.addRow(tr("Missing Y values:"), self._interp_method_combo)

        from core.curve_analyzer import FitStrategy

        self._fit_strategy_combo = QComboBox()
        for strategy, _label in FitStrategy.display_names():
            self._fit_strategy_combo.addItem(
                _fit_strategy_label(strategy),
                strategy.value,
            )
        strategy_index = self._fit_strategy_combo.findData(model.fit_strategy_value)
        if strategy_index < 0:
            strategy_index = self._fit_strategy_combo.findData(FitStrategy.AUTO.value)
        self._fit_strategy_combo.setCurrentIndex(strategy_index)
        self._fit_strategy_combo.setToolTip(
            tr("The fit is calculated separately from each curve's data points.")
        )
        layout.addRow(tr("Fit method:"), self._fit_strategy_combo)

        interpolation_note = QLabel(
            tr(
                "At existing X values, the measured Y value is preserved. "
                "Intermediate values are calculated only within each curve's "
                "range; fields outside that range remain empty."
            )
        )
        interpolation_note.setWordWrap(True)
        layout.addRow(interpolation_note)

        self._interp_cb.toggled.connect(self._sync_interpolation_options)
        self._cross_curve_cb.toggled.connect(self._sync_interpolation_options)
        self._interp_method_combo.currentIndexChanged.connect(
            self._sync_interpolation_options
        )
        self._sync_interpolation_options()

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _sync_delimiter_options(self) -> None:
        """Verhindert die mehrdeutige Kombination Komma/Komma sofort."""
        decimal_comma = (
            self._decimal_combo.currentData() is ExportDecimalSeparator.COMMA
        )
        comma_index = self._delim_combo.findData(ExportDelimiter.COMMA)
        semicolon_index = self._delim_combo.findData(ExportDelimiter.SEMICOLON)
        if (
            decimal_comma
            and self._delim_combo.currentData() is ExportDelimiter.COMMA
            and semicolon_index >= 0
        ):
            self._delim_combo.setCurrentIndex(semicolon_index)

        # QComboBox verwendet standardmaessig ein QStandardItemModel. Der
        # defensive getattr-Fallback haelt den Dialog auch mit einem spaeter
        # ausgetauschten Model funktionsfaehig.
        item_getter = getattr(self._delim_combo.model(), "item", None)
        item = item_getter(comma_index) if item_getter and comma_index >= 0 else None
        if item is not None:
            item.setEnabled(not decimal_comma)
            item.setToolTip(
                tr("Unavailable when the decimal separator is a comma.")
                if decimal_comma
                else ""
            )

    def _sync_interpolation_options(self) -> None:
        interpolation_active = (
            self._interp_cb.isChecked() or self._cross_curve_cb.isChecked()
        )
        self._interp_count.setEnabled(self._interp_cb.isChecked())
        self._interp_method_combo.setEnabled(interpolation_active)
        self._fit_strategy_combo.setEnabled(
            interpolation_active
            and self._interp_method_combo.currentData() is ExportInterpolationMethod.FIT
        )

    def _accept(self) -> None:
        self._model.decimal_separator = self._decimal_combo.currentData()
        self._model.delimiter = self._delim_combo.currentData()
        if (
            self._model.decimal_separator is ExportDecimalSeparator.COMMA
            and self._model.delimiter is ExportDelimiter.COMMA
        ):
            self._model.delimiter = ExportDelimiter.SEMICOLON
        self._model.header = self._header_cb.isChecked()
        self._model.interpolate_on = self._interp_cb.isChecked()
        self._model.interpolate_across_curves = self._cross_curve_cb.isChecked()
        self._model.interpolation_method = self._interp_method_combo.currentData()
        self._model.fit_strategy_value = self._fit_strategy_combo.currentData()
        if self._interp_count_changed:
            self._model.interpolate_count = self._interp_count.value()
        self.accept()

    def get_model(self) -> ModelExport:
        return self._model


class SegmentsDialog(QDialog):
    """Dialog für Segment-Erkennungs-Parameter."""

    def __init__(self, model: ModelSegments, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Segment detection"))
        # Nicht im vereinfachten Dialog sichtbare Engauge-Parameter (Ecken,
        # Linienbreiten, Farben) duerfen beim Bestaetigen nicht verschwinden.
        self._model = copy.deepcopy(model)
        self._min_len_changed = False
        self._point_separation_changed = False

        layout = QFormLayout(self)

        self._min_len = QDoubleSpinBox()
        self._min_len.setRange(1, 10000)
        self._min_len.setDecimals(6)
        self._min_len.setValue(model.min_length)
        self._min_len.valueChanged.connect(
            lambda _value: setattr(self, "_min_len_changed", True)
        )
        layout.addRow(tr("Minimum number of points:"), self._min_len)

        self._pt_sep = QDoubleSpinBox()
        self._pt_sep.setRange(1, 10000)
        self._pt_sep.setDecimals(6)
        self._pt_sep.setValue(model.point_separation)
        self._pt_sep.valueChanged.connect(
            lambda _value: setattr(self, "_point_separation_changed", True)
        )
        self._pt_sep.setToolTip(
            tr("Distance between generated support points along the traced curve.")
        )
        layout.addRow(tr("Point spacing:"), self._pt_sep)

        automatic_width = QLabel(tr("detected automatically from the clicked line"))
        automatic_width.setToolTip(
            tr(
                "Color and thickness are determined locally from the image "
                "for every click."
            )
        )
        layout.addRow(tr("Curve thickness:"), automatic_width)

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _accept(self) -> None:
        if self._min_len_changed:
            self._model.min_length = self._min_len.value()
        if self._point_separation_changed:
            self._model.point_separation = self._pt_sep.value()
        self.accept()

    def get_model(self) -> ModelSegments:
        return self._model


class _SortableValueItem(QTableWidgetItem):
    """Tabellenzelle mit echter Zahlensortierung trotz Dezimalkomma."""

    _NUMBER = re.compile(
        r"^[+-]?(?:(?:\d+(?:[.,]\d*)?)|(?:[.,]\d+))"
        r"(?:[eE][+-]?\d+)?$"
    )

    @classmethod
    def _number(cls, text: str) -> Optional[float]:
        stripped = text.strip()
        if not cls._NUMBER.fullmatch(stripped):
            return None
        try:
            value = float(stripped.replace(",", "."))
        except ValueError:
            return None
        return value if math.isfinite(value) else None

    def __lt__(self, other) -> bool:
        if not isinstance(other, QTableWidgetItem):
            return super().__lt__(other)
        left = self._number(self.text())
        right = self._number(other.text())
        if left is not None and right is not None:
            return left < right
        if self.text() == "" or other.text() == "":
            return self.text() != ""
        return self.text().casefold() < other.text().casefold()


class DataValuesDialog(QDialog):
    """Zeigt und kopiert exakt die aus den Exportoptionen gebildeten Werte."""

    def __init__(self, document, transform, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Digitized values"))
        self.resize(900, 540)
        self._document = document
        self._transform = transform
        self._headers: list[str] = []
        self._rows: list[list[str]] = []
        self._sort_column: Optional[int] = None
        self._sort_order = Qt.SortOrder.AscendingOrder

        layout = QVBoxLayout(self)
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel(tr("Show:")))
        self._curve_combo = QComboBox()
        self._curve_combo.addItem(tr("All curves"), None)
        for curve_name in document.curve_names():
            self._curve_combo.addItem(curve_name, curve_name)
        selected = document.coord_system.selected_curve_name
        selected_index = self._curve_combo.findData(selected)
        if selected_index >= 0:
            self._curve_combo.setCurrentIndex(selected_index)
        filter_row.addWidget(self._curve_combo)
        filter_row.addStretch()
        layout.addLayout(filter_row)

        self._format_label = QLabel()
        self._format_label.setWordWrap(True)
        layout.addWidget(self._format_label)

        self._table = QTableWidget(0, 0)
        header = self._table.horizontalHeader()
        header.setStretchLastSection(True)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(False)
        header.sectionClicked.connect(self._sort_by_column)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

        self._count_label = QLabel()
        layout.addWidget(self._count_label)

        button_row = QHBoxLayout()
        self._btn_copy_selected = QPushButton(tr("Copy selected rows"))
        self._btn_copy_selected.clicked.connect(self._copy_selected)
        button_row.addWidget(self._btn_copy_selected)
        self._btn_copy_all = QPushButton(tr("Copy all displayed values"))
        self._btn_copy_all.clicked.connect(self._copy_all)
        button_row.addWidget(self._btn_copy_all)
        button_row.addStretch()
        close_button = QPushButton(tr("Close"))
        close_button.clicked.connect(self.accept)
        button_row.addWidget(close_button)
        layout.addLayout(button_row)

        self._curve_combo.currentIndexChanged.connect(self._refresh)
        self._table.itemSelectionChanged.connect(self._update_copy_state)
        self._refresh()

    def _refresh(self) -> None:
        from core.export import Exporter

        selected_curve = self._curve_combo.currentData()
        curve_names = [selected_curve] if selected_curve else None
        self._sort_column = None
        self._table.horizontalHeader().setSortIndicatorShown(False)
        try:
            export_table = Exporter(
                self._document, self._transform
            ).build_display_table(
                curve_names,
                self._document.model_export,
            )
        except Exception as exc:
            self._headers = []
            self._rows = []
            self._populate_table()
            self._count_label.setText(
                tr(
                    "The values could not be generated: {error}",
                    error=localize_diagnostic(
                        exc,
                        DiagnosticDomain.EXPORT,
                    ),
                )
            )
            self._btn_copy_all.setEnabled(False)
            self._update_format_label()
            self._update_copy_state()
            return

        self._headers = [str(value) for value in export_table.headers]
        self._rows = [
            ["" if value is None else str(value) for value in row]
            for row in export_table.rows
        ]
        self._populate_table()
        self._update_format_label()
        rows_text = tr(
            "{count} row" if len(self._rows) == 1 else "{count} rows",
            count=len(self._rows),
        )
        columns_text = tr(
            "{count} column" if len(self._headers) == 1 else "{count} columns",
            count=len(self._headers),
        )
        self._count_label.setText(
            tr(
                "{rows}, {columns} displayed",
                rows=rows_text,
                columns=columns_text,
            )
        )
        self._btn_copy_all.setEnabled(bool(self._rows))
        self._update_copy_state()

    def _populate_table(self) -> None:
        self._table.setUpdatesEnabled(False)
        try:
            self._table.clearContents()
            self._table.setColumnCount(len(self._headers))
            self._table.setHorizontalHeaderLabels(self._headers)
            self._table.setRowCount(len(self._rows))
            for row_index, row in enumerate(self._rows):
                for column, value in enumerate(row):
                    self._table.setItem(row_index, column, _SortableValueItem(value))
        finally:
            self._table.setUpdatesEnabled(True)
        self._table.resizeColumnsToContents()

    def _update_format_label(self) -> None:
        model = self._document.model_export
        decimal = (
            tr("comma")
            if model.decimal_separator is ExportDecimalSeparator.COMMA
            else tr("point")
        )
        delimiters = {
            ExportDelimiter.COMMA: tr("comma"),
            ExportDelimiter.SEMICOLON: tr("semicolon"),
            ExportDelimiter.TAB: tr("tab"),
            ExportDelimiter.SPACE: tr("space"),
        }
        interpolation_parts = []
        if model.interpolate_on:
            interpolation_parts.append(
                tr(
                    "evenly spaced X grid with {count} points",
                    count=model.interpolate_count,
                )
            )
        if model.interpolate_across_curves:
            interpolation_parts.append(tr("alignment of all measured curve X values"))
        if interpolation_parts:
            method = (
                tr("linear")
                if model.interpolation_method is ExportInterpolationMethod.LINEAR
                else tr(
                    "using fit ({strategy})",
                    strategy=model.fit_strategy_value,
                )
            )
            targets = (
                interpolation_parts[0]
                if len(interpolation_parts) == 1
                else tr(
                    "{first} plus {second}",
                    first=interpolation_parts[0],
                    second=interpolation_parts[1],
                )
            )
            interpolation = tr(
                "{method}: {targets}; no extrapolation",
                method=method,
                targets=targets,
            )
        else:
            interpolation = tr("Point selection as in CSV export")
        self._format_label.setText(
            tr(
                "Applied export settings: decimal {decimal}, field delimiter "
                "{delimiter}, {interpolation}. Click a column header to sort "
                "ascending or descending.",
                decimal=decimal,
                delimiter=delimiters.get(
                    model.delimiter,
                    model.delimiter.value,
                ),
                interpolation=interpolation,
            )
        )

    def _sort_by_column(self, column: int) -> None:
        if not 0 <= column < self._table.columnCount():
            return
        if self._sort_column == column:
            self._sort_order = (
                Qt.SortOrder.DescendingOrder
                if self._sort_order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            self._sort_column = column
            self._sort_order = Qt.SortOrder.AscendingOrder
        self._table.sortItems(column, self._sort_order)
        header = self._table.horizontalHeader()
        header.setSortIndicator(column, self._sort_order)
        header.setSortIndicatorShown(True)
        self._rows = self._visible_rows()

    def _visible_rows(self, indexes: Optional[list[int]] = None) -> list[list[str]]:
        row_indexes = (
            indexes if indexes is not None else list(range(self._table.rowCount()))
        )
        return [
            [
                self._table.item(row, column).text()
                if self._table.item(row, column) is not None
                else ""
                for column in range(self._table.columnCount())
            ]
            for row in row_indexes
        ]

    def _update_copy_state(self) -> None:
        self._btn_copy_selected.setEnabled(
            bool(self._table.selectionModel().selectedRows())
        )

    def _copy_rows(self, rows: list[list[str]]) -> None:
        from core.export import ExportTable, Exporter

        if not rows:
            return
        text = Exporter.serialize_table(
            ExportTable(list(self._headers), rows),
            self._document.model_export,
        )
        QApplication.clipboard().setText(text)

    def _copy_selected(self) -> None:
        indexes = sorted(
            {index.row() for index in self._table.selectionModel().selectedRows()}
        )
        rows = self._visible_rows(indexes)
        if rows:
            self._copy_rows(rows)
            self._count_label.setText(
                tr(
                    "{count} selected row copied to the clipboard"
                    if len(rows) == 1
                    else "{count} selected rows copied to the clipboard",
                    count=len(rows),
                )
            )

    def _copy_all(self) -> None:
        rows = self._visible_rows()
        if rows:
            self._rows = rows
            self._copy_rows(rows)
            self._count_label.setText(
                tr(
                    "{count} row copied to the clipboard"
                    if len(rows) == 1
                    else "{count} rows copied to the clipboard",
                    count=len(rows),
                )
            )


@dataclass(frozen=True)
class ExtrapolationSpec:
    """Optionale Grenzen fuer die rein visuelle Fortsetzung eines Fits."""

    left_x: Optional[float] = None
    right_x: Optional[float] = None


class ExtrapolationDialog(QDialog):
    """Waehlt getrennte, auf das Bild begrenzte Fit-Extrapolationen."""

    def __init__(
        self,
        document,
        transform,
        fit_results,
        fit_curve_map,
        image_size: Tuple[int, int],
        existing_specs=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Display extrapolation"))
        self.resize(720, 480)
        self._document = document
        self._transform = transform
        self._fit_results = fit_results
        self._fit_curve_map = fit_curve_map
        self._image_size = image_size
        self._specs: Dict[str, ExtrapolationSpec] = {}
        for key, spec in (existing_specs or {}).items():
            if key in fit_results:
                self._specs[key] = ExtrapolationSpec(
                    getattr(spec, "left_x", None),
                    getattr(spec, "right_x", None),
                )
        self._current_ranges: Optional[Tuple[float, float, float, float]] = None

        layout = QVBoxLayout(self)
        warning = QLabel(
            tr(
                "Extrapolation only extends the formula that has already "
                "been determined. It creates no measured points, changes "
                "neither the fit nor the export, and is drawn as a dashed "
                "line only within the image."
            )
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)

        form = QFormLayout()
        self._fit_combo = QComboBox()
        for fit_key in fit_results:
            self._fit_combo.addItem(fit_key, fit_key)
        form.addRow(tr("Fit curve:"), self._fit_combo)

        self._formula_label = QLabel()
        self._formula_label.setWordWrap(True)
        self._formula_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(tr("Determined formula:"), self._formula_label)

        self._range_label = QLabel()
        self._range_label.setWordWrap(True)
        form.addRow(tr("Available range:"), self._range_label)

        left_row = QHBoxLayout()
        self._left_check = QCheckBox(tr("to the left up to X ="))
        self._left_spin = self._make_range_spin()
        left_row.addWidget(self._left_check)
        left_row.addWidget(self._left_spin)
        form.addRow(tr("Left side:"), left_row)

        right_row = QHBoxLayout()
        self._right_check = QCheckBox(tr("to the right up to X ="))
        self._right_spin = self._make_range_spin()
        right_row.addWidget(self._right_check)
        right_row.addWidget(self._right_spin)
        form.addRow(tr("Right side:"), right_row)
        layout.addLayout(form)

        self._error_label = QLabel()
        self._error_label.setStyleSheet("color: #b00020")
        self._error_label.setWordWrap(True)
        layout.addWidget(self._error_label)

        edit_buttons = QHBoxLayout()
        self._btn_apply = QPushButton(tr("Apply to this fit"))
        self._btn_apply.clicked.connect(self._store_current)
        edit_buttons.addWidget(self._btn_apply)
        self._btn_remove = QPushButton(tr("Remove from this fit"))
        self._btn_remove.clicked.connect(self._remove_current)
        edit_buttons.addWidget(self._btn_remove)
        edit_buttons.addStretch()
        layout.addLayout(edit_buttons)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(
            [
                tr("Fit curve"),
                tr("Left extrapolation up to"),
                tr("Right extrapolation up to"),
            ]
        )
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.cellClicked.connect(self._select_table_fit)
        layout.addWidget(self._table)

        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_dialog)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._fit_combo.currentIndexChanged.connect(self._load_current)
        self._left_check.toggled.connect(self._left_spin.setEnabled)
        self._right_check.toggled.connect(self._right_spin.setEnabled)
        self._refresh_table()
        self._load_current()

    @staticmethod
    def _make_range_spin() -> ScientificDoubleSpinBox:
        spin = ScientificDoubleSpinBox()
        spin.setRange(-1e100, 1e100)
        spin.setKeyboardTracking(False)
        return spin

    @staticmethod
    def _fmt(value: Optional[float]) -> str:
        return "-" if value is None else f"{value:.12g}"

    @staticmethod
    def _range_tolerance(*values: float) -> float:
        finite = [value for value in values if math.isfinite(value)]
        if not finite:
            return 0.0
        scale = max(abs(value) for value in finite)
        span = max(finite) - min(finite)
        ulp = math.ulp(scale) if scale else math.ulp(0.0)
        return max(span * 1e-12, ulp * 8.0)

    def _curve_name(self, fit_key: str) -> str:
        curve_name = self._fit_curve_map.get(fit_key)
        if curve_name:
            return curve_name
        return fit_key[: fit_key.rfind(" [")] if " [" in fit_key else fit_key

    def _measured_range(self, fit_key: str) -> Tuple[float, float]:
        curve = self._document.coord_system.graph_curves.get(self._curve_name(fit_key))
        values = []
        if curve is not None:
            for point in curve.points_sorted_by_ordinal():
                try:
                    gx, _ = self._transform.screen_to_graph(*point.pos_screen)
                except Exception:
                    continue
                if math.isfinite(gx):
                    values.append(float(gx))
        if not values:
            raise ValueError(tr("The fit curve has no valid measured values."))
        return min(values), max(values)

    def _visible_x_range(self) -> Tuple[float, float]:
        width, height = self._image_size
        right = max(0.0, float(width - 1))
        bottom = max(0.0, float(height - 1))
        screen_points = []
        # Neben den vier Ecken wird der Rand abgetastet. Das ist besonders
        # fuer gedrehte und polare Kalibrierungen stabiler.
        for index in range(33):
            fraction = index / 32.0
            screen_points.extend(
                [
                    (fraction * right, 0.0),
                    (fraction * right, bottom),
                    (0.0, fraction * bottom),
                    (right, fraction * bottom),
                ]
            )
        values = []
        for sx, sy in screen_points:
            try:
                gx, _ = self._transform.screen_to_graph(sx, sy)
            except Exception:
                continue
            if math.isfinite(gx):
                values.append(float(gx))
        if not values:
            raise ValueError(tr("The image's X range could not be determined."))
        return min(values), max(values)

    def _load_current(self) -> None:
        fit_key = self._fit_combo.currentData()
        self._error_label.clear()
        if not fit_key:
            self._current_ranges = None
            self._formula_label.clear()
            self._btn_apply.setEnabled(False)
            return
        fit_result = self._fit_results.get(fit_key)
        self._formula_label.setText(getattr(fit_result, "formula", ""))
        try:
            measured_min, measured_max = self._measured_range(fit_key)
            visible_min, visible_max = self._visible_x_range()
        except ValueError as exc:
            self._current_ranges = None
            self._range_label.setText(str(exc))
            self._btn_apply.setEnabled(False)
            return

        # Messwerte koennen durch Rundung wenige ULP ausserhalb des aus den
        # Bildraendern bestimmten Intervalls liegen.
        visible_min = min(visible_min, measured_min)
        visible_max = max(visible_max, measured_max)
        self._current_ranges = (measured_min, measured_max, visible_min, visible_max)
        self._range_label.setText(
            tr(
                "Measured values: {measured_min} to {measured_max}; "
                "image: {visible_min} to {visible_max}",
                measured_min=self._fmt(measured_min),
                measured_max=self._fmt(measured_max),
                visible_min=self._fmt(visible_min),
                visible_max=self._fmt(visible_max),
            )
        )

        span = abs(visible_max - visible_min)
        tolerance = self._range_tolerance(
            measured_min, measured_max, visible_min, visible_max
        )
        left_available = visible_min < measured_min - tolerance
        right_available = visible_max > measured_max + tolerance
        self._left_check.setEnabled(left_available)
        self._right_check.setEnabled(right_available)
        self._left_spin.setRange(visible_min, measured_min)
        self._right_spin.setRange(measured_max, visible_max)
        step = span / 100.0
        if not math.isfinite(step) or step <= 0.0:
            scale = max(
                abs(visible_min),
                abs(visible_max),
                abs(measured_min),
                abs(measured_max),
            )
            step = math.ulp(scale) if scale else 1.0
        self._left_spin.setSingleStep(step)
        self._right_spin.setSingleStep(step)

        spec = self._specs.get(fit_key, ExtrapolationSpec())
        has_left = left_available and spec.left_x is not None
        has_right = right_available and spec.right_x is not None
        self._left_check.setChecked(has_left)
        self._right_check.setChecked(has_right)
        left_value = visible_min if spec.left_x is None else spec.left_x
        right_value = visible_max if spec.right_x is None else spec.right_x
        self._left_spin.setValue(min(measured_min, max(visible_min, left_value)))
        self._right_spin.setValue(max(measured_max, min(visible_max, right_value)))
        self._left_spin.setEnabled(has_left)
        self._right_spin.setEnabled(has_right)
        self._btn_apply.setEnabled(left_available or right_available)
        self._btn_remove.setEnabled(fit_key in self._specs)

    def _store_current(self) -> bool:
        fit_key = self._fit_combo.currentData()
        if not fit_key or self._current_ranges is None:
            return False
        measured_min, measured_max, visible_min, visible_max = self._current_ranges
        tolerance = self._range_tolerance(
            measured_min, measured_max, visible_min, visible_max
        )
        left_x = self._left_spin.value() if self._left_check.isChecked() else None
        right_x = self._right_spin.value() if self._right_check.isChecked() else None
        if left_x is not None and left_x >= measured_min - tolerance:
            self._error_label.setText(
                tr(
                    "The left limit must lie to the left of the smallest "
                    "measured value."
                )
            )
            return False
        if right_x is not None and right_x <= measured_max + tolerance:
            self._error_label.setText(
                tr(
                    "The right limit must lie to the right of the largest "
                    "measured value."
                )
            )
            return False
        if left_x is None and right_x is None:
            self._specs.pop(fit_key, None)
        else:
            self._specs[fit_key] = ExtrapolationSpec(left_x, right_x)
        self._error_label.clear()
        self._refresh_table()
        self._btn_remove.setEnabled(fit_key in self._specs)
        return True

    def _remove_current(self) -> None:
        fit_key = self._fit_combo.currentData()
        if fit_key:
            self._specs.pop(fit_key, None)
        self._refresh_table()
        self._load_current()

    def _refresh_table(self) -> None:
        keys = [key for key in self._fit_results if key in self._specs]
        self._table.setRowCount(len(keys))
        for row, fit_key in enumerate(keys):
            spec = self._specs[fit_key]
            values = [fit_key, self._fmt(spec.left_x), self._fmt(spec.right_x)]
            for column, value in enumerate(values):
                self._table.setItem(row, column, QTableWidgetItem(value))
        self._table.resizeColumnsToContents()

    def _select_table_fit(self, row: int, _column: int) -> None:
        item = self._table.item(row, 0)
        if item is None:
            return
        index = self._fit_combo.findData(item.text())
        if index >= 0:
            self._fit_combo.setCurrentIndex(index)

    def _accept_dialog(self) -> None:
        if self._store_current() or self._current_ranges is None:
            self.accept()

    def get_specs(self) -> Dict[str, ExtrapolationSpec]:
        return dict(self._specs)


class LicenseDialog(QDialog):
    """Kopierbare Anzeige der vollstaendigen GNU-Lizenzdatei."""

    def __init__(self, license_text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("GNU General Public License"))
        self.resize(820, 650)
        layout = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setPlainText(license_text)
        layout.addWidget(browser)
        buttons = _dialog_buttons(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class HelpDialog(QDialog):
    """Integrierte, nach Themen gegliederte Bedienhilfe."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Help for program features"))
        self.resize(860, 650)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        for title, html in help_tabs():
            self._add_tab(tabs, title, html)

        buttons = _dialog_buttons(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _add_tab(tabs: QTabWidget, title: str, html: str) -> None:
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(html)
        tabs.addTab(browser, title)


class FitAnalysisDialog(QDialog):
    """
    Dialog fuer Kurvenanalyse / Mathematische Funktions-Extraktion.

    Ermoeglicht:
      - Mehrere Fits gleichzeitig (verschiedene Strategien, verschiedene Kurven)
      - Liste aller berechneten Fits mit Loeschen-Funktion
      - Anzeige der Formel, R2-Balken und Guete-Tabelle
      - Konfiguration der Export-Optionen
    """

    def __init__(
        self, document, transform, existing_fits: Optional[Dict] = None, parent=None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Curve analysis / curve fitting"))
        self.setMinimumWidth(600)
        self.setMinimumHeight(500)
        self._document = document
        self._transform = transform
        # fit_key -> CurveFitResult  (key = "Curve1 [poly2]")
        self._fit_results: Dict[str, object] = (
            dict(existing_fits) if existing_fits else {}
        )
        # fit_key -> curve_name (damit Export weiss, welche Kurve gemeint ist)
        self._fit_curve_map: Dict[str, str] = {}
        # Bestehende Mappings rekonstruieren
        for key in self._fit_results:
            # Key-Format: "CurveName [strategy]"
            if " [" in key:
                curve_name = key[: key.rfind(" [")]
                self._fit_curve_map[key] = curve_name

        self._build_ui()
        self._refresh_fit_list()

    @staticmethod
    def make_fit_key(curve_name: str, strategy_value: str) -> str:
        return f"{curve_name} [{strategy_value}]"

    # -- UI-Aufbau --------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # -- Kurven-Auswahl + Strategie -----------------------------------
        sel_group = QGroupBox(tr("Calculate a new fit"))
        sel_form = QFormLayout(sel_group)

        self._curve_combo = QComboBox()
        curve_names = self._document.curve_names() if self._document else []
        self._curve_combo.addItems(curve_names)
        selected_curve_name = (
            self._document.coord_system.selected_curve_name if self._document else ""
        )
        selected_index = self._curve_combo.findText(selected_curve_name)
        if selected_index >= 0:
            self._curve_combo.setCurrentIndex(selected_index)
        sel_form.addRow(tr("Curve:"), self._curve_combo)

        from core.curve_analyzer import FitStrategy

        self._strategy_combo = QComboBox()
        for strat, _label in FitStrategy.display_names():
            self._strategy_combo.addItem(_fit_strategy_label(strat), strat)
        sel_form.addRow(tr("Strategy:"), self._strategy_combo)

        self._btn_compute = QPushButton(tr("Calculate and add"))
        self._btn_compute.clicked.connect(self._on_compute)
        sel_form.addRow(self._btn_compute)

        layout.addWidget(sel_group)

        # -- Aktuelles Ergebnis -------------------------------------------
        self._result_group = QGroupBox(tr("Latest result"))
        result_layout = QVBoxLayout(self._result_group)

        self._formula_label = QLabel("")
        self._formula_label.setWordWrap(True)
        font = self._formula_label.font()
        font.setBold(True)
        font.setPointSize(12)
        self._formula_label.setFont(font)
        result_layout.addWidget(self._formula_label)

        copy_row = QHBoxLayout()
        self._btn_copy = QPushButton(tr("Copy formula"))
        self._btn_copy.clicked.connect(self._on_copy_formula)
        self._btn_copy.setEnabled(False)
        copy_row.addWidget(self._btn_copy)
        copy_row.addStretch()
        result_layout.addLayout(copy_row)

        r2_row = QHBoxLayout()
        r2_row.addWidget(QLabel(tr("R²:")))
        self._r2_bar = QProgressBar()
        self._r2_bar.setRange(0, 1000)
        self._r2_bar.setValue(0)
        self._r2_bar.setFormat("%v\u2030")
        r2_row.addWidget(self._r2_bar)
        self._r2_label = QLabel("")
        r2_row.addWidget(self._r2_label)
        result_layout.addLayout(r2_row)

        self._quality_table = QTableWidget(4, 2)
        self._quality_table.setHorizontalHeaderLabels([tr("Metric"), tr("Value")])
        self._quality_table.verticalHeader().setVisible(False)
        self._quality_table.horizontalHeader().setStretchLastSection(True)
        self._quality_table.setMaximumHeight(130)
        for i, label in enumerate(
            [tr("RMSE"), tr("AIC"), tr("Points"), tr("Parameters")]
        ):
            self._quality_table.setItem(i, 0, QTableWidgetItem(label))
            self._quality_table.setItem(i, 1, QTableWidgetItem(""))
        result_layout.addWidget(self._quality_table)

        self._result_group.setVisible(False)
        layout.addWidget(self._result_group)

        # -- Liste aller Fits ---------------------------------------------
        fits_group = QGroupBox(tr("All calculated fit curves"))
        fits_layout = QVBoxLayout(fits_group)

        self._fit_table = QTableWidget(0, 4)
        self._fit_table.setHorizontalHeaderLabels(
            [tr("Curve"), tr("Strategy"), tr("R²"), tr("Formula")]
        )
        self._fit_table.horizontalHeader().setStretchLastSection(True)
        self._fit_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._fit_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._fit_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        fits_layout.addWidget(self._fit_table)

        btn_row = QHBoxLayout()
        self._btn_remove = QPushButton(tr("Remove selected fit"))
        self._btn_remove.clicked.connect(self._on_remove_fit)
        self._btn_remove.setEnabled(False)
        btn_row.addWidget(self._btn_remove)

        self._btn_remove_all = QPushButton(tr("Remove all"))
        self._btn_remove_all.clicked.connect(self._on_remove_all)
        self._btn_remove_all.setEnabled(False)
        btn_row.addWidget(self._btn_remove_all)

        btn_row.addStretch()
        fits_layout.addLayout(btn_row)

        layout.addWidget(fits_group)

        self._fit_table.itemSelectionChanged.connect(self._on_fit_selection_changed)

        # -- Export-Optionen ----------------------------------------------
        export_group = QGroupBox(tr("Export options"))
        export_form = QFormLayout(export_group)

        export_model = self._document.coord_system.model_export

        self._cb_fit_cols = QCheckBox(tr("Export fit values as columns"))
        self._cb_fit_cols.setChecked(export_model.fit_on)
        export_form.addRow(self._cb_fit_cols)

        self._cb_residuals = QCheckBox(tr("Export residuals"))
        self._cb_residuals.setChecked(export_model.fit_include_residuals)
        export_form.addRow(self._cb_residuals)

        eval_row = QHBoxLayout()
        self._cb_eval_count = QCheckBox(tr("N evenly spaced X values for the fit:"))
        self._cb_eval_count.setChecked(export_model.fit_eval_count > 0)
        self._spin_eval_count = QSpinBox()
        self._spin_eval_count.setRange(2, 10000)
        self._spin_eval_count.setValue(
            export_model.fit_eval_count if export_model.fit_eval_count > 0 else 100
        )
        self._spin_eval_count.setEnabled(export_model.fit_eval_count > 0)
        self._original_fit_eval_count = export_model.fit_eval_count
        self._fit_eval_count_changed = False
        self._cb_eval_count.toggled.connect(self._spin_eval_count.setEnabled)
        self._spin_eval_count.valueChanged.connect(
            lambda _value: setattr(self, "_fit_eval_count_changed", True)
        )
        eval_row.addWidget(self._cb_eval_count)
        eval_row.addWidget(self._spin_eval_count)
        eval_row.addStretch()
        export_form.addRow(eval_row)

        layout.addWidget(export_group)

        # -- OK / Abbrechen -----------------------------------------------
        buttons = _dialog_buttons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # -- Ereignis-Handler -------------------------------------------------

    def _on_compute(self) -> None:
        """Berechnet einen neuen Fit und fuegt ihn zur Liste hinzu."""
        curve_name = self._curve_combo.currentText()
        if not curve_name:
            return

        strategy = self._strategy_combo.currentData()

        try:
            from core.curve_analyzer import CurveAnalyzer
            from core.export import Exporter

            exp = Exporter(self._document, self._transform)
            points = exp._get_graph_points(curve_name)

            if len(points) < 2:
                self._formula_label.setText(
                    tr(
                        "Too few points: {count} (at least 2 required)",
                        count=len(points),
                    )
                )
                self._result_group.setVisible(True)
                return

            xs = [p[0] for p in points]
            ys = [p[1] for p in points]

            analyzer = CurveAnalyzer()
            result = analyzer.fit(xs, ys, strategy)

            # Eindeutiger Key: "Curve1 [poly2]" bzw. "Curve1 [auto: poly3]"
            if (
                result.strategy == strategy
                and strategy.value == "auto"
                and result.chosen_strategy
            ):
                key_label = f"auto: {result.chosen_strategy.value}"
            else:
                key_label = result.strategy.value
            fit_key = self.make_fit_key(curve_name, key_label)

            # Falls gleicher Key existiert: ueberschreiben (gleiche Kurve + Strategie)
            self._fit_results[fit_key] = result
            self._fit_curve_map[fit_key] = curve_name

            self._show_result(result)
            self._refresh_fit_list()

        except Exception as exc:
            source = str(exc)
            error = localize_diagnostic(
                source,
                DiagnosticDomain.CURVE_ANALYZER,
            )
            if error == source:
                error = localize_diagnostic(
                    source,
                    DiagnosticDomain.EXPORT,
                )
            self._formula_label.setText(tr("Error: {error}", error=error))
            self._result_group.setVisible(True)

    def _show_result(self, result) -> None:
        """Zeigt Formel, R2-Balken und Guete-Tabelle fuer das letzte Ergebnis."""
        self._formula_label.setText(result.formula)
        self._btn_copy.setEnabled(True)

        q = result.quality
        r2_pct = int(q.r_squared * 1000)
        self._r2_bar.setValue(r2_pct)
        self._r2_label.setText(f"{q.r_squared:.4f}")

        if q.r_squared >= 0.99:
            color = "#22aa22"
        elif q.r_squared >= 0.95:
            color = "#aaaa00"
        else:
            color = "#cc2222"
        self._r2_bar.setStyleSheet(
            f"QProgressBar::chunk {{ background-color: {color}; }}"
        )

        values = [f"{q.rmse:.4g}", f"{q.aic:.2f}", str(q.n_points), str(q.n_params)]
        for i, val in enumerate(values):
            self._quality_table.setItem(i, 1, QTableWidgetItem(val))

        self._result_group.setVisible(True)

    def _refresh_fit_list(self) -> None:
        """Aktualisiert die Tabelle aller Fits."""
        self._fit_table.setRowCount(0)
        keys = list(self._fit_results.keys())

        for row, key in enumerate(keys):
            result = self._fit_results[key]
            curve_name = self._fit_curve_map.get(key, key)

            self._fit_table.insertRow(row)
            self._fit_table.setItem(row, 0, QTableWidgetItem(curve_name))
            # Bei AUTO: gewaehltes Verfahren anzeigen
            if result.strategy.value == "auto" and result.chosen_strategy:
                strat_label = tr(
                    "automatic: {strategy}",
                    strategy=_fit_strategy_label(result.chosen_strategy),
                )
            else:
                strat_label = _fit_strategy_label(result.strategy)
            self._fit_table.setItem(row, 1, QTableWidgetItem(strat_label))
            self._fit_table.setItem(
                row, 2, QTableWidgetItem(f"{result.quality.r_squared:.4f}")
            )
            self._fit_table.setItem(row, 3, QTableWidgetItem(result.formula))

        has_fits = len(keys) > 0
        self._btn_remove_all.setEnabled(has_fits)
        self._on_fit_selection_changed()

    def _on_fit_selection_changed(self) -> None:
        self._btn_remove.setEnabled(len(self._fit_table.selectedItems()) > 0)

    def _on_remove_fit(self) -> None:
        """Entfernt den ausgewaehlten Fit."""
        row = self._fit_table.currentRow()
        if row < 0:
            return
        keys = list(self._fit_results.keys())
        if row < len(keys):
            key = keys[row]
            del self._fit_results[key]
            self._fit_curve_map.pop(key, None)
            self._refresh_fit_list()

    def _on_remove_all(self) -> None:
        """Entfernt alle Fits."""
        self._fit_results.clear()
        self._fit_curve_map.clear()
        self._refresh_fit_list()
        self._result_group.setVisible(False)

    def _on_copy_formula(self) -> None:
        text = self._formula_label.text()
        QApplication.clipboard().setText(text)

    # -- Ergebnis-Abfrage -------------------------------------------------

    def get_fit_results(self) -> Dict[str, object]:
        """Gibt alle berechneten CurveFitResult-Objekte zurueck (key -> result)."""
        return dict(self._fit_results)

    def get_fit_curve_map(self) -> Dict[str, str]:
        """Gibt die Zuordnung fit_key -> curve_name zurueck."""
        return dict(self._fit_curve_map)

    def get_export_options(self) -> Dict:
        if not self._cb_eval_count.isChecked():
            fit_eval_count = 0
        elif self._original_fit_eval_count > 0 and not self._fit_eval_count_changed:
            fit_eval_count = self._original_fit_eval_count
        else:
            fit_eval_count = self._spin_eval_count.value()
        return {
            "fit_on": self._cb_fit_cols.isChecked(),
            "fit_include_residuals": self._cb_residuals.isChecked(),
            "fit_eval_count": fit_eval_count,
        }
