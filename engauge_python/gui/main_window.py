"""
gui/main_window.py  –  Engauge Digitizer Python Port
Haupt-Anwendungsfenster (PyQt6)
"""

from __future__ import annotations

from collections.abc import Iterable
import copy
import math
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QImage,
    QKeySequence,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QInputDialog,
)
from PIL import Image

from core.models import (
    AXIS_CURVE_NAME,
    CoordSystem,
    Document,
    DocumentAxesPointsRequired,
    Point,
    reset_identifier_counter,
)
from core.transform import Transformation, TransformError
from core.filter_image import apply_image_filter
from core.curve_tracer import ClickLineTracer, TraceStopReason
from core.export import Exporter
from fileio.dig_parser import DigParser, DigParseError
from .canvas import (
    DigitizeCanvas,
    DigitizeMode,
    PointMarker,
    FitCurveOverlay,
    AXIS_COLOR,
    CURVE_COLOR,
    CANDIDATE_COLOR,
    FIT_CURVE_COLORS,
)
from .app_preferences import AppPreferences
from .dialogs import (
    AxisPointDialog,
    CoordSystemDialog,
    PointEditDialog,
    DataValuesDialog,
    ExtrapolationDialog,
    ExportDialog,
    FilterDialog,
    FitAnalysisDialog,
    HelpDialog,
    LicenseDialog,
    SegmentsDialog,
)
from .diagnostics import (
    DiagnosticDomain,
    localize_diagnostic,
    localize_diagnostic_lines,
)
from .global_hotkey import (
    CAPTURE_HOTKEY_QT,
    GlobalHotkeyService,
    HotkeyResult,
    capture_hotkey_text,
)
from .i18n import (
    LanguageController,
    available_languages,
    tr,
)
from .screen_capture import create_screen_capture_dialog


def _localized_diagnostic_for_domains(
    diagnostic: object,
    *domains: DiagnosticDomain,
) -> str:
    """Localize a known backend error without guessing its subsystem."""

    source = str(diagnostic)
    for domain in domains:
        translated = localize_diagnostic(source, domain)
        if translated != source:
            return translated
    return source


def _localized_parser_warnings(warnings: Iterable[object]) -> str:
    """Format parser warnings for a one-line status message."""

    return "; ".join(
        localize_diagnostic(warning, DiagnosticDomain.DIG_PARSER)
        for warning in warnings
    )


class UndoStack:
    """Einfacher Undo-Stack fuer CoordSystem-Snapshots (max. 5 Schritte)."""

    def __init__(self, max_size: int = 5) -> None:
        self._stack: List[Tuple[CoordSystem, bool]] = []
        self._max_size = max_size

    def save(self, coord_system: CoordSystem, was_dirty: bool) -> None:
        """Speichert einen Snapshot (deepcopy) des CoordSystems."""
        self._stack.append((copy.deepcopy(coord_system), bool(was_dirty)))
        if len(self._stack) > self._max_size:
            self._stack.pop(0)

    def undo(self) -> Optional[Tuple[CoordSystem, bool]]:
        """Gibt den letzten Snapshot zurueck oder None."""
        if self._stack:
            return self._stack.pop()
        return None

    @property
    def can_undo(self) -> bool:
        return len(self._stack) > 0

    def clear(self) -> None:
        self._stack.clear()

    def discard_latest(self) -> None:
        """Verwirft den neuesten Snapshot ohne den Dokumentzustand zu aendern."""
        if self._stack:
            self._stack.pop()


class _VolatileSettings:
    """Kleiner In-Memory-Ersatz, wenn Qt noch keine App-Kennung besitzt."""

    def __init__(self) -> None:
        self._values = {}

    def value(self, key, default=None):
        return self._values.get(key, default)

    def setValue(self, key, value) -> None:  # noqa: N802 - QSettings API
        self._values[key] = value

    def sync(self) -> None:
        pass


def _stop_hotkey_service_safely(service) -> None:
    """Begrenzt Fehler beim spaeten QObject-Abbau auf den Cleanup-Pfad."""

    try:
        service.stop()
    except (AttributeError, RuntimeError):
        pass


class MainWindow(QMainWindow):
    """Haupt-Anwendungsfenster des Python-Ports von Engauge Digitizer."""

    def __init__(
        self,
        settings=None,
        global_hotkey_service=None,
        *,
        preferences: AppPreferences | None = None,
        language_controller: LanguageController | None = None,
    ) -> None:
        super().__init__()
        self.resize(1280, 800)

        self._document: Optional[Document] = None
        self._pil_image: Optional[Image.Image] = None
        self._transform: Transformation = Transformation()
        self._axis_count: int = 0
        # fit_key -> CurveFitResult  (key = "Curve1 [poly2]")
        self._fit_results: Dict[str, object] = {}
        # fit_key -> curve_name (fuer Export)
        self._fit_curve_map: Dict[str, str] = {}
        # Rein visuelle, sitzungsbezogene Extrapolationen. Sie veraendern
        # weder Messpunkte noch Fit, Export oder .dig-Dokument.
        self._extrapolation_specs: Dict[str, object] = {}
        self._undo_stack: UndoStack = UndoStack(max_size=5)
        self._dirty: bool = False
        self._transform_error_message: str | None = None
        # Alle Eingabedateien des aktuellen Dokuments werden vor einem
        # versehentlichen CSV-Export auf genau denselben Pfad geschuetzt.
        self._source_paths: set[str] = set()
        if settings is not None and preferences is not None:
            raise TypeError("settings and preferences are mutually exclusive")
        if preferences is None:
            if settings is None and (
                QApplication.organizationName() != AppPreferences.ORGANIZATION
                or QApplication.applicationName() != AppPreferences.APPLICATION
            ):
                settings = _VolatileSettings()
            preferences = AppPreferences(settings)
        self._preferences = preferences
        saved_language = self._preferences.ui_language()
        if language_controller is None:
            language_controller = LanguageController(saved_language, self)
        else:
            language_controller.set_language(saved_language)
        self._language_controller = language_controller
        self._global_hotkey = (
            global_hotkey_service
            if global_hotkey_service is not None
            else GlobalHotkeyService(self)
        )
        # Der Service stellt bereits selbst sicher, dass ``activated`` im
        # GUI-Thread emittiert wird. Eine zweite Queue-Stufe koennte nach einem
        # zwischenzeitlichen Stop noch verspätet eine Aufnahme starten.
        self._global_hotkey.activated.connect(self._on_global_capture_hotkey)
        self.destroyed.connect(
            lambda _object=None, service=self._global_hotkey: (
                _stop_hotkey_service_safely(service)
            )
        )

        # Die Bildschirmaufnahme wird erst nach dem Verbergen dieses Fensters
        # erzeugt. Die Referenz haelt das nichtmodale Auswahl-Overlay am Leben.
        self._screen_capture_dialog = None
        self._screen_capture_in_progress = False
        self._screen_capture_restore_state = Qt.WindowState.WindowNoState
        self._screen_capture_triggered_globally = False
        self._screen_capture_was_active = False
        self._screen_capture_was_visible = False
        self._last_hotkey_result: HotkeyResult | None = None

        # Point-Match-Zustand
        self._pm_candidates: List[Tuple[float, float]] = []
        self._pm_index: int = 0
        self._pm_candidate_id: str = ""  # Marker-ID des aktuellen Kandidaten
        self._pm_accepted_count: int = 0
        self._pm_undo_saved: bool = False

        self._build_ui()
        self._build_menus()
        self._build_toolbar()
        self._language_controller.language_changed.connect(self._on_language_changed)
        self._retranslate_ui()
        self._preferences.restore_window(self, self._splitter)
        self._update_ui_state()

    # -- UI-Aufbau --------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        # Haupt-Splitter
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self._splitter)

        # Canvas
        self._canvas = DigitizeCanvas()
        self._canvas.setMinimumWidth(400)
        self._canvas.setMinimumHeight(300)
        self._splitter.addWidget(self._canvas)

        # Rechte Seitenleiste
        sidebar = self._build_sidebar()
        self._splitter.addWidget(sidebar)

        # Splitter-Verhaeltnis: Canvas 80%, Sidebar 20%
        self._splitter.setStretchFactor(0, 4)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([1000, 250])

        # Status-Bar
        self._status_bar = QStatusBar()
        self._coord_label = QLabel(tr("Ready"))
        self._status_bar.addPermanentWidget(self._coord_label)
        self.setStatusBar(self._status_bar)

        # Signale
        self._canvas.axis_point_clicked.connect(self._on_axis_click)
        self._canvas.curve_point_clicked.connect(self._on_curve_click)
        self._canvas.segment_point_clicked.connect(self._on_segment_click)
        self._canvas.point_right_clicked.connect(self._on_point_right_click)
        self._canvas.point_edit_requested.connect(self._on_point_edit)
        self._canvas.point_drag_finished.connect(self._on_point_drag_finished)
        self._canvas.cursor_moved.connect(self._on_cursor_moved)
        self._canvas.point_match_clicked.connect(self._on_point_match_click)
        self._canvas.point_match_accept.connect(self._on_pm_accept)
        self._canvas.point_match_reject.connect(self._on_pm_reject)
        self._canvas.point_match_cancel.connect(self._on_pm_cancel)

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setMinimumWidth(200)
        sidebar.setMaximumWidth(350)
        layout = QVBoxLayout(sidebar)

        # Modus-Buttons
        self._sidebar_mode_heading = QLabel(tr("<b>Mode</b>"))
        layout.addWidget(self._sidebar_mode_heading)
        self._btn_select = QPushButton(tr("Select / move"))
        self._btn_axis = QPushButton(tr("Set axis points"))
        self._btn_curve = QPushButton(tr("Set curve points"))
        self._btn_segment = QPushButton(tr("Segment mode"))
        self._btn_point_match = QPushButton(tr("Point match"))
        for btn in (
            self._btn_select,
            self._btn_axis,
            self._btn_curve,
            self._btn_segment,
            self._btn_point_match,
        ):
            btn.setCheckable(True)
            layout.addWidget(btn)
        self._btn_select.setChecked(True)

        self._btn_select.clicked.connect(lambda: self._set_mode(DigitizeMode.SELECT))
        self._btn_axis.clicked.connect(lambda: self._set_mode(DigitizeMode.AXIS))
        self._btn_curve.clicked.connect(lambda: self._set_mode(DigitizeMode.CURVE))
        self._btn_segment.clicked.connect(lambda: self._set_mode(DigitizeMode.SEGMENT))
        self._btn_point_match.clicked.connect(
            lambda: self._set_mode(DigitizeMode.POINT_MATCH)
        )
        # Die experimentelle Funktion bleibt fuer Dokumente und Tests intern
        # erreichbar, wird in der regulaeren Oberflaeche aber nicht angeboten.
        self._btn_point_match.hide()

        layout.addSpacing(10)

        # Kurven-Liste
        self._sidebar_curves_heading = QLabel(tr("<b>Curves</b>"))
        layout.addWidget(self._sidebar_curves_heading)
        self._curve_list = QListWidget()
        self._curve_list.currentTextChanged.connect(self._on_curve_selected)
        layout.addWidget(self._curve_list)

        self._btn_add_curve = QPushButton(tr("+ New curve"))
        self._btn_add_curve.clicked.connect(self._on_add_curve)
        layout.addWidget(self._btn_add_curve)

        layout.addSpacing(10)

        # Achsenpunkt-Info
        self._sidebar_status_heading = QLabel(tr("<b>Status</b>"))
        layout.addWidget(self._sidebar_status_heading)
        self._axis_info = QLabel(tr("Axis points set: {count}", count=0))
        self._axis_info.setWordWrap(True)
        layout.addWidget(self._axis_info)

        self._axis_scale_info = QLabel(tr("<b>Coordinate system:</b> no document"))
        self._axis_scale_info.setWordWrap(True)
        self._axis_scale_info.setStyleSheet(
            "QLabel { background: #fff6cf; border: 1px solid #b9a34a; "
            "border-radius: 3px; padding: 5px; }"
        )
        self._axis_scale_info.setToolTip(
            tr("Axis scaling is changed under Settings > Coordinate system.")
        )
        layout.addWidget(self._axis_scale_info)

        self._transform_info = QLabel(tr("Transformation: not defined"))
        self._transform_info.setWordWrap(True)
        layout.addWidget(self._transform_info)

        layout.addStretch()

        # Filter-Vorschau-Button
        self._btn_filter_preview = QPushButton(tr("Filter preview"))
        self._btn_filter_preview.setCheckable(True)
        self._btn_filter_preview.clicked.connect(self._on_filter_preview)
        layout.addWidget(self._btn_filter_preview)

        return sidebar

    def _build_menus(self) -> None:
        mb = self.menuBar()

        # File
        self._menu_file = mb.addMenu(tr("&File"))
        self._act_open_image = QAction(tr("Open image..."), self)
        self._act_open_image.setShortcut(QKeySequence.StandardKey.Open)
        self._act_open_image.triggered.connect(self._on_open_image)
        self._menu_file.addAction(self._act_open_image)

        self._act_capture_screen = QAction(tr("Capture screen region..."), self)
        self._act_capture_screen.setShortcut(QKeySequence(CAPTURE_HOTKEY_QT))
        self._act_capture_screen.triggered.connect(self._on_capture_screen_region)
        self._menu_file.addAction(self._act_capture_screen)

        self._menu_file.addSeparator()

        self._act_open_dig = QAction(tr("Open .dig file..."), self)
        self._act_open_dig.triggered.connect(self._on_open_dig)
        self._menu_file.addAction(self._act_open_dig)

        self._act_save_dig = QAction(tr("Save .dig file..."), self)
        self._act_save_dig.setShortcut(QKeySequence.StandardKey.Save)
        self._act_save_dig.triggered.connect(self._on_save_dig)
        self._menu_file.addAction(self._act_save_dig)

        self._menu_file.addSeparator()

        self._act_export_csv = QAction(tr("Export as CSV..."), self)
        self._act_export_csv.triggered.connect(self._on_export_csv)
        self._menu_file.addAction(self._act_export_csv)

        self._menu_file.addSeparator()

        self._act_quit = QAction(tr("Quit"), self)
        self._act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self._act_quit.triggered.connect(self.close)
        self._menu_file.addAction(self._act_quit)

        # Edit
        self._menu_edit = mb.addMenu(tr("&Edit"))

        self._act_undo = QAction(tr("Undo"), self)
        self._act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self._act_undo.triggered.connect(self._on_undo)
        self._act_undo.setEnabled(False)
        self._menu_edit.addAction(self._act_undo)

        self._menu_edit.addSeparator()

        self._act_paste_image = QAction(tr("Paste image"), self)
        self._act_paste_image.setShortcut(QKeySequence.StandardKey.Paste)
        self._act_paste_image.triggered.connect(self._on_paste_image)
        self._menu_edit.addAction(self._act_paste_image)

        # Settings
        self._menu_settings = mb.addMenu(tr("&Settings"))

        self._act_coords = QAction(tr("Coordinate system..."), self)
        self._act_coords.triggered.connect(self._on_settings_coords)
        self._menu_settings.addAction(self._act_coords)

        self._act_filter = QAction(tr("Image filter..."), self)
        self._act_filter.triggered.connect(self._on_settings_filter)
        self._menu_settings.addAction(self._act_filter)

        self._act_segments = QAction(tr("Segment detection..."), self)
        self._act_segments.triggered.connect(self._on_settings_segments)
        self._menu_settings.addAction(self._act_segments)

        self._act_export = QAction(tr("Export options..."), self)
        self._act_export.triggered.connect(self._on_settings_export)
        self._menu_settings.addAction(self._act_export)

        self._menu_settings.addSeparator()
        self._menu_language = self._menu_settings.addMenu(tr("Language"))
        self._language_action_group = QActionGroup(self)
        self._language_action_group.setExclusive(True)
        self._language_actions: dict[str, QAction] = {}
        for language in available_languages():
            action = QAction(language.native_name, self)
            action.setCheckable(True)
            action.setChecked(
                language.code == self._language_controller.current_language
            )
            action.triggered.connect(
                lambda _checked=False, code=language.code: (
                    self._on_ui_language_selected(code)
                )
            )
            self._language_action_group.addAction(action)
            self._menu_language.addAction(action)
            self._language_actions[language.code] = action

        self._menu_settings.addSeparator()
        self._act_global_capture_hotkey = QAction(
            tr(
                "Enable system-wide capture hotkey ({shortcut})",
                shortcut=capture_hotkey_text(),
            ),
            self,
        )
        self._act_global_capture_hotkey.setCheckable(True)
        self._act_global_capture_hotkey.setChecked(
            self._preferences.global_capture_hotkey_enabled()
        )
        self._act_global_capture_hotkey.triggered.connect(
            self._on_global_capture_hotkey_toggled
        )
        self._menu_settings.addAction(self._act_global_capture_hotkey)

        # Analysis
        self._menu_analysis = mb.addMenu(tr("&Analysis"))
        self._act_values = QAction(tr("Show and copy values..."), self)
        self._act_values.triggered.connect(self._on_show_values)
        self._menu_analysis.addAction(self._act_values)

        self._menu_analysis.addSeparator()
        self._act_analyse = QAction(tr("Curve analysis / curve fitting..."), self)
        self._act_analyse.triggered.connect(self._on_analyse)
        self._menu_analysis.addAction(self._act_analyse)

        self._act_extrapolate = QAction(tr("Show extrapolation..."), self)
        self._act_extrapolate.triggered.connect(self._on_extrapolate)
        self._menu_analysis.addAction(self._act_extrapolate)

        self._act_clear_extrapolations = QAction(tr("Remove extrapolations"), self)
        self._act_clear_extrapolations.triggered.connect(self._on_clear_extrapolations)
        self._menu_analysis.addAction(self._act_clear_extrapolations)

        self._menu_analysis.addSeparator()
        self._act_clear_fits = QAction(tr("Remove fit curves"), self)
        self._act_clear_fits.triggered.connect(self._on_clear_fits)
        self._menu_analysis.addAction(self._act_clear_fits)

        # Help
        self._menu_help = mb.addMenu(tr("&Help"))
        self._act_help = QAction(tr("Program features..."), self)
        self._act_help.setShortcut(QKeySequence("F1"))
        self._act_help.triggered.connect(self._on_help)
        self._menu_help.addAction(self._act_help)

        self._menu_help.addSeparator()
        self._act_license = QAction(tr("Show license..."), self)
        self._act_license.triggered.connect(self._on_license)
        self._menu_help.addAction(self._act_license)

        self._act_about = QAction(tr("About..."), self)
        self._act_about.triggered.connect(self._on_about)
        self._menu_help.addAction(self._act_about)

    def _build_toolbar(self) -> None:
        self._toolbar = QToolBar(tr("Tools"))
        # QMainWindow.saveState benoetigt einen stabilen Namen, sonst kann die
        # Werkzeugleistenposition nicht fehlerfrei gespeichert werden.
        self._toolbar.setObjectName("main_toolbar")
        self._toolbar.setMovable(False)
        self.addToolBar(self._toolbar)
        self._toolbar.addAction(self._act_open_image)
        self._toolbar.addAction(self._act_capture_screen)
        self._toolbar.addAction(self._act_save_dig)
        self._toolbar.addAction(self._act_export_csv)

    def _on_ui_language_selected(self, code: str) -> None:
        """Aktiviert eine Sprache aus dem persistenten Einstellungsmenue."""

        self._language_controller.set_language(code)

    def _on_language_changed(self, code: str) -> None:
        """Uebersetzt vorhandene Widgets ohne Dokument- oder Aktionsumbau."""

        self._preferences.set_ui_language(code)
        self._retranslate_ui()

    def _retranslate_ui(self) -> None:
        """Uebersetzt alle langlebigen Hauptfenster-Widgets an Ort und Stelle."""

        # Kurzlebige Statusmeldungen enthalten bereits formatierten Text und
        # damit keinen stabilen Übersetzungsschlüssel mehr. Beim Sprachwechsel
        # werden sie verworfen, damit kein Text der vorigen Sprache sichtbar
        # bleibt; der permanente Statusbereich wird unten neu aufgebaut.
        self._status_bar.clearMessage()
        self._menu_file.setTitle(tr("&File"))
        self._menu_edit.setTitle(tr("&Edit"))
        self._menu_settings.setTitle(tr("&Settings"))
        self._menu_language.setTitle(tr("Language"))
        self._menu_analysis.setTitle(tr("&Analysis"))
        self._menu_help.setTitle(tr("&Help"))

        self._act_open_image.setText(tr("Open image..."))
        self._act_capture_screen.setText(tr("Capture screen region..."))
        self._act_open_dig.setText(tr("Open .dig file..."))
        self._act_save_dig.setText(tr("Save .dig file..."))
        self._act_export_csv.setText(tr("Export as CSV..."))
        self._act_quit.setText(tr("Quit"))
        self._act_undo.setText(tr("Undo"))
        self._act_paste_image.setText(tr("Paste image"))
        self._act_coords.setText(tr("Coordinate system..."))
        self._act_filter.setText(tr("Image filter..."))
        self._act_segments.setText(tr("Segment detection..."))
        self._act_export.setText(tr("Export options..."))
        self._act_values.setText(tr("Show and copy values..."))
        self._act_analyse.setText(tr("Curve analysis / curve fitting..."))
        self._act_extrapolate.setText(tr("Show extrapolation..."))
        self._act_clear_extrapolations.setText(tr("Remove extrapolations"))
        self._act_clear_fits.setText(tr("Remove fit curves"))
        self._act_help.setText(tr("Program features..."))
        self._act_license.setText(tr("Show license..."))
        self._act_about.setText(tr("About..."))

        self._sidebar_mode_heading.setText(tr("<b>Mode</b>"))
        self._btn_select.setText(tr("Select / move"))
        self._btn_axis.setText(tr("Set axis points"))
        self._btn_curve.setText(tr("Set curve points"))
        self._btn_segment.setText(tr("Segment mode"))
        self._btn_point_match.setText(tr("Point match"))
        self._sidebar_curves_heading.setText(tr("<b>Curves</b>"))
        self._btn_add_curve.setText(tr("+ New curve"))
        self._sidebar_status_heading.setText(tr("<b>Status</b>"))
        self._axis_scale_info.setToolTip(
            tr("Axis scaling is changed under Settings > Coordinate system.")
        )
        self._btn_filter_preview.setText(tr("Filter preview"))
        self._toolbar.setWindowTitle(tr("Tools"))
        self._coord_label.setText(tr("Ready"))

        for code, action in self._language_actions.items():
            action.blockSignals(True)
            action.setChecked(code == self._language_controller.current_language)
            action.blockSignals(False)

        self._refresh_hotkey_action_text()
        self._update_window_title()
        self._update_ui_state()
        self._update_transform_info_label()
        self._update_fit_overlays()

    def _update_window_title(self) -> None:
        marker = " *" if self._dirty else ""
        self.setWindowTitle(tr("Engauge Digitizer \u2013 Python Port") + marker)

    def _refresh_hotkey_action_text(self) -> None:
        result = self._last_hotkey_result
        if result is None:
            text = tr(
                "Enable system-wide capture hotkey ({shortcut})",
                shortcut=capture_hotkey_text(),
            )
            self._act_global_capture_hotkey.setStatusTip("")
            self._act_global_capture_hotkey.setToolTip("")
        else:
            desired = self._preferences.global_capture_hotkey_enabled()
            if desired:
                state = tr("active") if result.active else tr("not active")
            else:
                state = tr("disabled")
            text = tr(
                "Enable system-wide capture hotkey ({shortcut}) [{state}]",
                shortcut=capture_hotkey_text(),
                state=state,
            )
            status_message = result.localized_message()
            self._act_global_capture_hotkey.setStatusTip(status_message)
            self._act_global_capture_hotkey.setToolTip(status_message)
        self._act_global_capture_hotkey.setText(text)

    # -- Ereignis-Handler -------------------------------------------------

    def start_global_capture_hotkey(self) -> HotkeyResult:
        """Aktiviert den gewuenschten globalen Hotkey im Produktionspfad."""

        if not self._preferences.global_capture_hotkey_enabled():
            result = HotkeyResult.from_source(
                False,
                sys.platform == "win32",
                "The system-wide capture hotkey is disabled in the settings.",
            )
            self._apply_global_hotkey_status(result)
            return result

        result = self._global_hotkey.start(QApplication.instance())
        self._apply_global_hotkey_status(result)
        return result

    def stop_global_capture_hotkey(self) -> None:
        """Gibt die betriebssystemweite Registrierung idempotent frei."""

        self._global_hotkey.stop()

    def _on_global_capture_hotkey_toggled(
        self,
        enabled: bool,
        *,
        show_error: bool = True,
    ) -> None:
        self._preferences.set_global_capture_hotkey_enabled(enabled)
        if not enabled:
            self._global_hotkey.stop()
            self._apply_global_hotkey_status(
                HotkeyResult.from_source(
                    False,
                    sys.platform == "win32",
                    "The system-wide capture hotkey is disabled.",
                )
            )
            return

        result = self._global_hotkey.start(QApplication.instance())
        self._apply_global_hotkey_status(result)
        if show_error and not result.active:
            QMessageBox.warning(
                self,
                tr("System-wide capture hotkey"),
                result.localized_message(),
            )

    def _apply_global_hotkey_status(self, result: HotkeyResult) -> None:
        self._last_hotkey_result = result
        desired = self._preferences.global_capture_hotkey_enabled()
        self._act_global_capture_hotkey.blockSignals(True)
        self._act_global_capture_hotkey.setChecked(desired)
        self._act_global_capture_hotkey.blockSignals(False)
        self._refresh_hotkey_action_text()
        timeout = 8000 if result.active else 12000
        self._status_bar.showMessage(result.localized_message(), timeout)

    def _on_global_capture_hotkey(self) -> None:
        """Leitet die OS-Nachricht ausschliesslich im Qt-GUI-Thread weiter."""

        modal = QApplication.activeModalWidget()
        if modal is not None and modal is not self._screen_capture_dialog:
            QApplication.beep()
            self._status_bar.showMessage(
                tr(
                    "Screen capture can only be started after the open "
                    "dialog has been closed."
                ),
                8000,
            )
            return
        self._on_capture_screen_region(triggered_globally=True)

    def _on_open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Open image"),
            self._preferences.directory("image"),
            tr("Images (*.png *.jpg *.jpeg *.bmp *.tiff *.gif);;All files (*)"),
        )
        if not path:
            return
        if self._load_image(path):
            self._preferences.remember_file("image", path)

    def _on_capture_screen_region(
        self,
        _checked: bool = False,
        *,
        triggered_globally: bool = False,
    ) -> None:
        """Verbirgt das Programm und startet danach die Bereichsauswahl."""
        if self._screen_capture_in_progress:
            return

        self._screen_capture_in_progress = True
        self._screen_capture_restore_state = self.windowState()
        self._screen_capture_triggered_globally = triggered_globally
        self._screen_capture_was_active = self.isActiveWindow()
        self._screen_capture_was_visible = self.isVisible()
        self._act_capture_screen.setEnabled(False)
        self._status_bar.showMessage(
            tr(
                "Screen region: drag out an area with the mouse; "
                "Esc or right-click cancels."
            )
        )
        self.hide()
        # Erst nach dem naechsten Paint-Zyklus aufnehmen, damit das
        # Hauptfenster garantiert nicht im Screenshot enthalten ist.
        QTimer.singleShot(180, self._begin_screen_capture)

    def _begin_screen_capture(self) -> None:
        """Erzeugt das Mehrmonitor-Overlay nach der kurzen Ausblendpause."""
        if not self._screen_capture_in_progress:
            return
        try:
            dialog = create_screen_capture_dialog(None)
        except Exception as exc:
            # Diese Grenze muss auch Speicher-/Plattformfehler abfangen:
            # andernfalls bliebe das zuvor versteckte Hauptfenster unsichtbar.
            self._finish_screen_capture(error=exc)
            return

        self._screen_capture_dialog = dialog
        dialog.image_captured.connect(self._on_screen_capture_ready)
        dialog.cancelled.connect(self._on_screen_capture_cancelled)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _on_screen_capture_ready(self, image: QImage) -> None:
        """Uebernimmt das Bild erst, nachdem sich das Overlay geschlossen hat."""
        captured = QImage(image)
        QTimer.singleShot(
            0,
            lambda captured=captured: self._finish_screen_capture(image=captured),
        )

    def _on_screen_capture_cancelled(self) -> None:
        """Stellt das Programm nach Escape, Rechtsklick oder Schliessen her."""
        QTimer.singleShot(0, self._finish_screen_capture)

    def _restore_after_screen_capture(self, *, activate: bool = True) -> None:
        state = self._screen_capture_restore_state
        if not activate and not self._screen_capture_was_visible:
            self.hide()
            return

        previous_show_without_activation = self.testAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating
        )
        if not activate:
            self.setAttribute(
                Qt.WidgetAttribute.WA_ShowWithoutActivating,
                True,
            )
        try:
            if not activate and state & Qt.WindowState.WindowMinimized:
                self.showMinimized()
            elif state & Qt.WindowState.WindowFullScreen:
                self.showFullScreen()
            elif state & Qt.WindowState.WindowMaximized:
                self.showMaximized()
            else:
                self.showNormal()
        finally:
            if not activate:
                self.setAttribute(
                    Qt.WidgetAttribute.WA_ShowWithoutActivating,
                    previous_show_without_activation,
                )
        if activate:
            self.raise_()
            self.activateWindow()

    def _finish_screen_capture(
        self,
        *,
        image: Optional[QImage] = None,
        error: Optional[Exception] = None,
    ) -> None:
        """Raeumt die Aufnahme auf und installiert optional das Ergebnis."""
        if not self._screen_capture_in_progress:
            return

        dialog = self._screen_capture_dialog
        self._screen_capture_dialog = None
        self._screen_capture_in_progress = False
        triggered_globally = self._screen_capture_triggered_globally
        was_active = self._screen_capture_was_active
        if dialog is not None:
            dialog.hide()
            release_resources = getattr(dialog, "release_resources", None)
            if callable(release_resources):
                release_resources()
            dialog.deleteLater()
        successful_selection = error is None and image is not None
        activate = not triggered_globally or was_active or successful_selection
        self._restore_after_screen_capture(activate=activate)
        self._screen_capture_triggered_globally = False
        self._screen_capture_was_active = False
        self._screen_capture_was_visible = False
        self._act_capture_screen.setEnabled(True)

        if error is not None:
            message = tr(
                "Screen capture failed: {error}",
                error=error,
            )
            if activate:
                QMessageBox.warning(
                    self,
                    tr("Screen region"),
                    message,
                )
            self._act_capture_screen.setToolTip(message)
            self._status_bar.showMessage(message)
            return
        if image is None:
            self._status_bar.showMessage(tr("Screen capture cancelled."))
            return
        if image.isNull():
            QMessageBox.warning(
                self,
                tr("Screen region"),
                tr("The selected screen region is empty."),
            )
            return

        # Erst nach einer erfolgreichen Auswahl nach ungespeicherten Daten
        # fragen. Ein Abbruch der Aufnahme laesst das Dokument unangetastet.
        if not self._confirm_discard_changes():
            self._status_bar.showMessage(
                tr("Screen region discarded; the document was not changed.")
            )
            return
        try:
            pil_image = self._qimage_to_pil(image)
        except (MemoryError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(
                self,
                tr("Screen region"),
                tr(
                    "The screen region could not be imported:\n{error}",
                    error=exc,
                ),
            )
            return
        self._install_new_image(
            pil_image,
            name=tr("Screen capture"),
            status_prefix=tr("Screen region imported"),
        )

    def _on_open_dig(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Open .dig file"),
            self._preferences.directory("dig_open"),
            tr(".dig files (*.dig);;All files (*)"),
        )
        if not path:
            return
        if not self._confirm_discard_changes():
            return
        try:
            parser = DigParser()
            new_document = parser.load(path)
            self._document = new_document
            self._rebuild_from_document()
            self._remember_source_path(path)
            self._preferences.remember_file("dig_open", path)
            self._set_dirty(False)
            message = tr(
                "Opened: {name}",
                name=os.path.basename(path),
            )
            warnings = getattr(new_document, "read_warnings", [])
            if warnings:
                message += tr(
                    " | Warning: {warnings}",
                    warnings=_localized_parser_warnings(warnings),
                )
            self._status_bar.showMessage(message)
        except DigParseError as exc:
            QMessageBox.critical(
                self,
                tr("Error"),
                tr(
                    "Could not read .dig file:\n{error}",
                    error=localize_diagnostic(
                        exc,
                        DiagnosticDomain.DIG_PARSER,
                    ),
                ),
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Error"),
                localize_diagnostic(exc, DiagnosticDomain.DIG_PARSER),
            )

    def _on_save_dig(self) -> bool:
        if self._document is None:
            QMessageBox.information(
                self,
                tr("No document"),
                tr("No document is open."),
            )
            return False
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Save .dig file"),
            self._preferences.directory("dig_save"),
            tr(".dig files (*.dig)"),
        )
        if not path:
            return False
        if not path.lower().endswith(".dig"):
            path += ".dig"
        try:
            parser = DigParser()
            parser.save(self._document, path)
            self._remember_source_path(path)
            self._preferences.remember_file("dig_save", path)
            self._undo_stack.clear()
            self._set_dirty(False)
            self._update_ui_state()
            self._status_bar.showMessage(
                tr("Saved: {name}", name=os.path.basename(path))
            )
            return True
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Error"),
                tr(
                    "Save failed:\n{error}",
                    error=localize_diagnostic(
                        exc,
                        DiagnosticDomain.DIG_PARSER,
                    ),
                ),
            )
            return False

    def _on_export_csv(self) -> None:
        if self._document is None or not self._transform.is_defined:
            QMessageBox.information(
                self,
                tr("Action unavailable"),
                tr("No document is open or the transformation is not defined."),
            )
            return
        if not self._document.successful_read:
            reason = (
                localize_diagnostic_lines(
                    self._document.read_error,
                    DiagnosticDomain.DIG_PARSER,
                )
                if self._document.read_error
                else tr("The file was only partially imported.")
            )
            QMessageBox.warning(
                self,
                tr("Export blocked"),
                tr(
                    "Export was blocked to prevent non-imported project "
                    "content from being lost:\n{reason}",
                    reason=reason,
                ),
            )
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export as CSV"),
            self._preferences.directory("csv_export"),
            tr("CSV files (*.csv);;TSV files (*.tsv)"),
        )
        if not path:
            return
        if self._is_source_path(path):
            QMessageBox.warning(
                self,
                tr("Export blocked"),
                tr(
                    "The export file must not overwrite an input file of "
                    "the current document."
                ),
            )
            return
        try:
            exp = Exporter(self._document, self._transform)
            # fit_result_map fuer Exporter: braucht fit_key -> result
            # plus curve_map: fit_key -> curve_name
            use_fits = self._document.model_export.fit_on
            fit_map = self._fit_results if use_fits and self._fit_results else None
            curve_map = (
                self._fit_curve_map if use_fits and self._fit_curve_map else None
            )
            exp.to_file(path, fit_result_map=fit_map, fit_curve_map=curve_map)
            self._preferences.remember_file("csv_export", path)
            self._status_bar.showMessage(
                tr("Exported: {name}", name=os.path.basename(path))
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Error"),
                tr(
                    "Export failed:\n{error}",
                    error=localize_diagnostic(
                        exc,
                        DiagnosticDomain.EXPORT,
                    ),
                ),
            )

    def _on_show_values(self) -> None:
        """Zeigt die transformierten Messwerte ohne einen Dateiexport."""
        if self._document is None or not self._transform.is_defined:
            QMessageBox.information(
                self,
                tr("Action unavailable"),
                tr("No document is open or the transformation is not defined."),
            )
            return
        if not self._document.successful_read:
            reason = (
                localize_diagnostic_lines(
                    self._document.read_error,
                    DiagnosticDomain.DIG_PARSER,
                )
                if self._document.read_error
                else tr("Incomplete import.")
            )
            QMessageBox.warning(
                self,
                tr("Value display blocked"),
                tr(
                    "The value display was blocked to prevent incomplete "
                    "project data from being copied:\n{reason}",
                    reason=reason,
                ),
            )
            return
        DataValuesDialog(self._document, self._transform, self).exec()

    def _on_analyse(self) -> None:
        """Oeffnet den Kurvenanalyse-Dialog mit allen bestehenden Fits."""
        if self._document is None:
            QMessageBox.information(
                self,
                tr("Action unavailable"),
                tr("No document is open or the transformation is not defined."),
            )
            return
        # Vor Berechnung und Darstellung dieselbe Transformation frisch aus
        # den Achsenpunkten herstellen. Damit kann ein Fit nie gegen einen
        # aelteren Canvas-Zustand gezeichnet werden.
        self._update_transform()
        if not self._transform.is_defined:
            QMessageBox.information(
                self,
                tr("Action unavailable"),
                tr("No document is open or the transformation is not defined."),
            )
            return
        if not self._document.successful_read:
            reason = (
                localize_diagnostic_lines(
                    self._document.read_error,
                    DiagnosticDomain.DIG_PARSER,
                )
                if self._document.read_error
                else tr("Incomplete import.")
            )
            QMessageBox.warning(
                self,
                tr("Analysis blocked"),
                tr(
                    "Analysis was blocked to prevent incomplete project "
                    "data from being evaluated:\n{reason}",
                    reason=reason,
                ),
            )
            return
        # Bestehende Fits an Dialog uebergeben
        dlg = FitAnalysisDialog(
            self._document,
            self._transform,
            existing_fits=self._fit_results,
            parent=self,
        )
        if dlg.exec() == FitAnalysisDialog.DialogCode.Accepted:
            # Komplettes Ergebnis uebernehmen (nicht mergen, sondern ersetzen)
            new_fit_results = dlg.get_fit_results()
            new_fit_curve_map = dlg.get_fit_curve_map()
            opts = dlg.get_export_options()
            export_model = self._document.coord_system.model_export
            persistent_changed = (
                export_model.fit_on != opts["fit_on"]
                or export_model.fit_include_residuals != opts["fit_include_residuals"]
                or export_model.fit_eval_count != opts["fit_eval_count"]
            )
            if persistent_changed:
                self._save_undo()
                export_model.fit_on = opts["fit_on"]
                export_model.fit_include_residuals = opts["fit_include_residuals"]
                export_model.fit_eval_count = opts["fit_eval_count"]
                self._set_dirty(True)
            self._fit_results = new_fit_results
            self._fit_curve_map = new_fit_curve_map
            self._extrapolation_specs = {
                key: spec
                for key, spec in self._extrapolation_specs.items()
                if key in self._fit_results
            }
            n = len(self._fit_results)
            self._status_bar.showMessage(tr("Active fit curves: {count}.", count=n))
            self._update_fit_overlays()
            self._update_ui_state()

    def _on_extrapolate(self) -> None:
        """Konfiguriert getrennte, rein visuelle Fit-Extrapolationen."""
        if (
            self._document is None
            or self._pil_image is None
            or not self._transform.is_defined
            or not self._fit_results
        ):
            QMessageBox.information(
                self,
                tr("Action unavailable"),
                tr("At least one fit curve must be calculated first."),
            )
            return
        dlg = ExtrapolationDialog(
            self._document,
            self._transform,
            self._fit_results,
            self._fit_curve_map,
            (self._pil_image.width, self._pil_image.height),
            existing_specs=self._extrapolation_specs,
            parent=self,
        )
        if dlg.exec() == ExtrapolationDialog.DialogCode.Accepted:
            self._extrapolation_specs = dlg.get_specs()
            self._update_fit_overlays()
            self._update_ui_state()
            count = len(self._extrapolation_specs)
            self._status_bar.showMessage(
                tr(
                    "Fit curves with extrapolation: {count}.",
                    count=count,
                )
            )

    def _on_clear_extrapolations(self) -> None:
        """Entfernt nur die optionalen Extrapolationen, nicht die Fits."""
        self._extrapolation_specs.clear()
        self._update_fit_overlays()
        self._update_ui_state()
        self._status_bar.showMessage(tr("All extrapolations removed."))

    def _on_clear_fits(self) -> None:
        """Entfernt alle Fit-Kurven."""
        self._fit_results.clear()
        self._fit_curve_map.clear()
        self._extrapolation_specs.clear()
        self._canvas.clear_fit_overlays()
        self._update_ui_state()
        self._status_bar.showMessage(tr("All fit curves removed."))

    def _on_axis_click(self, sx: float, sy: float) -> None:
        if self._document is None:
            return
        required_count = self._required_axis_count()
        if self._document.coord_system.axis_point_count() >= required_count:
            self._status_bar.showMessage(
                tr(
                    "The current calibration mode uses exactly {count} axis "
                    "points. Edit or delete an existing axis point before "
                    "adding another one.",
                    count=required_count,
                )
            )
            self._set_mode(DigitizeMode.SELECT)
            return
        four_axis = (
            self._document.coord_system.axes_points_required
            is DocumentAxesPointsRequired.REQUIRED_4
        )
        dlg = AxisPointDialog(
            self,
            sx,
            sy,
            allow_x_only=four_axis,
        )
        if dlg.exec() != AxisPointDialog.DialogCode.Accepted:
            return
        gx, gy, is_x_only = dlg.get_coords()

        self._save_undo()
        ordinal = self._next_ordinal(self._document.coord_system.axes_curve)
        pt = Point.make_axis_point(
            curve_name=AXIS_CURVE_NAME,
            pos_screen=(sx, sy),
            pos_graph=(gx, gy),
            ordinal=ordinal,
            is_x_only=is_x_only,
        )
        self._document.coord_system.axes_curve.add_point(pt)
        self._set_dirty(True)
        self._axis_count += 1

        self._canvas.add_marker(
            PointMarker(
                sx,
                sy,
                AXIS_COLOR,
                identifier=pt.identifier,
                label=f"A{self._axis_count}",
            )
        )
        self._invalidate_fits()
        self._update_transform()
        self._update_ui_state()
        # Nach dem letzten benoetigten Punkt nicht unbemerkt weitere, von der
        # Transformation ignorierte Kalibrierpunkte erzeugen.
        if self._axis_count >= required_count:
            self._set_mode(DigitizeMode.SELECT)

    def _on_curve_click(self, sx: float, sy: float) -> None:
        if self._document is None or not self._transform.is_defined:
            return
        curve = self._document.coord_system.selected_curve()
        if curve is None:
            return

        self._save_undo()
        ordinal = self._next_ordinal(curve)
        pt = Point.make_graph_point(curve.name, (sx, sy), ordinal)
        curve.add_point(pt)
        self._set_dirty(True)

        self._canvas.add_marker(
            PointMarker(sx, sy, CURVE_COLOR, identifier=pt.identifier)
        )
        self._invalidate_fits()
        try:
            gx, gy = self._transform.screen_to_graph(sx, sy)
            self._status_bar.showMessage(
                tr(
                    "Point: Screen({sx:.1f}, {sy:.1f}) -> Graph({gx:.4g}, {gy:.4g})",
                    sx=sx,
                    sy=sy,
                    gx=gx,
                    gy=gy,
                )
            )
        except TransformError:
            pass

    def _on_segment_click(self, sx: float, sy: float) -> None:
        """Startet automatische Segment-Verfolgung vom geklickten Punkt aus."""
        if (
            self._document is None
            or self._pil_image is None
            or not self._transform.is_defined
        ):
            return
        self._status_bar.showMessage(tr("Segment detection is running..."))

        try:
            mask = apply_image_filter(
                self._pil_image,
                self._document.model_color_filter,
                self._document.model_grid_removal,
                self._transform if self._transform.is_defined else None,
            )
            tracer = ClickLineTracer(
                axis_directions=self._transform.screen_axis_directions()
            )
            traced = tracer.trace(self._pil_image, mask, (sx, sy))
        except Exception as exc:
            self._show_automation_error(
                "Segment detection",
                exc,
                DiagnosticDomain.IMAGE_FILTER,
                DiagnosticDomain.CURVE_TRACER,
            )
            return

        if traced is None:
            self._status_bar.showMessage(
                tr("No unambiguous traceable line was found near the clicked point.")
            )
            return

        curve = self._document.coord_system.selected_curve()
        if curve is None:
            return
        try:
            filled = traced.fill_points(self._document.model_segments)
        except Exception as exc:
            self._show_automation_error(
                "Segment detection",
                exc,
                DiagnosticDomain.SEGMENT,
            )
            return
        minimum = max(1, math.ceil(self._document.model_segments.min_length))
        if len(filled) < minimum:
            self._status_bar.showMessage(
                tr(
                    "Support points found: {count}; at least {minimum} are required.",
                    count=len(filled),
                    minimum=minimum,
                )
            )
            return
        self._save_undo()
        for px, py in filled:
            ordinal = self._next_ordinal(curve)
            pt = Point.make_graph_point(curve.name, (float(px), float(py)), ordinal)
            curve.add_point(pt)
            self._canvas.add_marker(
                PointMarker(float(px), float(py), CURVE_COLOR, identifier=pt.identifier)
            )

        self._set_dirty(True)
        self._invalidate_fits()
        stop_note = ""
        stop_reasons = {traced.stop_backward, traced.stop_forward}
        if TraceStopReason.MERGE in stop_reasons:
            stop_note = tr(" A merge was detected and tracing stopped there.")
        elif TraceStopReason.AMBIGUOUS in stop_reasons:
            stop_note = tr(" Tracing stopped at an ambiguous location.")
        self._status_bar.showMessage(
            tr(
                "Curve traced: {count} points; automatically detected "
                "width approx. {width:.1f}.{stop_note}",
                count=len(filled),
                width=traced.estimated_width,
                stop_note=stop_note,
            )
        )

    def _on_point_right_click(self, identifier: str, save_undo: bool = True) -> None:
        """Loescht einen Punkt per Rechtsklick (oder Kontextmenue)."""
        if self._document is None:
            return
        cs = self._document.coord_system
        if self._find_point_by_identifier(identifier) is None:
            return
        if save_undo:
            self._save_undo()
        removed = cs.axes_curve.remove_point(identifier)
        if removed:
            self._axis_count = cs.axis_point_count()
        else:
            for curve in cs.graph_curves.values():
                if curve.remove_point(identifier):
                    break
        self._canvas.remove_marker(identifier)
        self._set_dirty(True)
        self._invalidate_fits()
        self._update_transform()
        self._update_ui_state()

    def _on_point_edit(self, identifier: str) -> None:
        """Oeffnet den Bearbeitungs-Dialog fuer einen Punkt."""
        if self._document is None:
            return
        point = self._find_point_by_identifier(identifier)
        if point is None:
            return

        graph_x = point.pos_graph[0] if point.pos_graph else None
        graph_y = point.pos_graph[1] if point.pos_graph else None

        # Wenn kein pos_graph, aber Transform definiert, berechnen
        if graph_x is None and self._transform.is_defined:
            try:
                graph_x, graph_y = self._transform.screen_to_graph(
                    point.pos_screen[0], point.pos_screen[1]
                )
            except TransformError:
                pass

        dlg = PointEditDialog(
            self,
            identifier=identifier,
            screen_x=point.pos_screen[0],
            screen_y=point.pos_screen[1],
            graph_x=graph_x,
            graph_y=graph_y,
            is_axis=point.is_axis,
            is_x_only=point.is_x_only,
            allow_x_only=(
                self._document.coord_system.axes_points_required
                is DocumentAxesPointsRequired.REQUIRED_4
            ),
        )
        if dlg.exec() != PointEditDialog.DialogCode.Accepted:
            return

        if dlg.deleted:
            self._save_undo()
            self._on_point_right_click(identifier, save_undo=False)
            return

        new_sx, new_sy = dlg.get_screen_pos()
        new_graph = dlg.get_graph_pos()
        new_is_x_only = dlg.get_is_x_only() if point.is_axis else point.is_x_only

        if (
            point.pos_screen == (new_sx, new_sy)
            and (not point.is_axis or point.pos_graph == new_graph)
            and point.is_x_only == new_is_x_only
        ):
            return

        self._save_undo()
        point.pos_screen = (new_sx, new_sy)
        point.pos_graph = new_graph if point.is_axis else None
        if point.is_axis:
            point.is_x_only = new_is_x_only

        self._canvas.update_marker_pos(identifier, new_sx, new_sy)
        self._set_dirty(True)
        self._invalidate_fits()
        self._update_transform()
        self._update_ui_state()

    def _on_point_drag_finished(
        self, identifier: str, new_sx: float, new_sy: float
    ) -> None:
        """Wird aufgerufen, wenn ein Punkt per Drag verschoben wurde."""
        if self._document is None:
            return
        point = self._find_point_by_identifier(identifier)
        if point is None:
            return
        if point.pos_screen == (new_sx, new_sy):
            return

        self._save_undo()
        point.pos_screen = (new_sx, new_sy)

        # Achsenpunkte: Graph-Koordinaten beibehalten, nur Screen aendern
        # Kurvenpunkte: pos_graph wird bei Export neu berechnet
        if not point.is_axis:
            point.pos_graph = None  # wird bei Bedarf neu berechnet

        self._set_dirty(True)
        self._invalidate_fits()
        self._update_transform()
        self._update_ui_state()

        try:
            gx, gy = self._transform.screen_to_graph(new_sx, new_sy)
            self._status_bar.showMessage(
                tr(
                    "Point moved: Screen({sx:.1f}, {sy:.1f}) -> "
                    "Graph({gx:.4g}, {gy:.4g})",
                    sx=new_sx,
                    sy=new_sy,
                    gx=gx,
                    gy=gy,
                )
            )
        except TransformError:
            self._status_bar.showMessage(
                tr(
                    "Point moved: Screen({sx:.1f}, {sy:.1f})",
                    sx=new_sx,
                    sy=new_sy,
                )
            )

    def _on_cursor_moved(self, sx: float, sy: float) -> None:
        if not self._transform.is_defined:
            self._coord_label.setText(tr("Screen: ({sx:.0f}, {sy:.0f})", sx=sx, sy=sy))
            return
        try:
            gx, gy = self._transform.screen_to_graph(sx, sy)
            self._coord_label.setText(
                tr(
                    "Screen ({sx:.0f}, {sy:.0f}) -> Graph ({gx:.4g}, {gy:.4g})",
                    sx=sx,
                    sy=sy,
                    gx=gx,
                    gy=gy,
                )
            )
        except TransformError:
            self._coord_label.setText(tr("Screen: ({sx:.0f}, {sy:.0f})", sx=sx, sy=sy))

    def _on_curve_selected(self, name: str) -> None:
        if self._document and name in self._document.coord_system.graph_curves:
            self._document.coord_system.selected_curve_name = name
            if self._btn_filter_preview.isChecked():
                self._refresh_filter_preview()

    def _on_add_curve(self) -> None:
        if self._document is None:
            return
        name, ok = QInputDialog.getText(
            self,
            tr("New curve"),
            tr("Curve name:"),
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        if name.casefold() == AXIS_CURVE_NAME.casefold() or any(
            ord(ch) < 32 for ch in name
        ):
            QMessageBox.information(
                self,
                tr("Invalid name"),
                tr(
                    "The curve name must not be 'Axes' and must not contain "
                    "tabs or control characters."
                ),
            )
            return
        if name in self._document.coord_system.graph_curves:
            QMessageBox.information(
                self,
                tr("Already exists"),
                tr("Curve '{name}' already exists.", name=name),
            )
            return
        self._save_undo()
        self._document.coord_system.add_graph_curve(name)
        self._document.coord_system.selected_curve_name = name
        self._set_dirty(True)
        self._refresh_curve_list()
        matches = self._curve_list.findItems(name, Qt.MatchFlag.MatchExactly)
        if matches:
            self._curve_list.setCurrentItem(matches[0])

    def _on_filter_preview(self, checked: bool = False) -> None:
        if not checked:
            self._canvas.set_filtered_overlay(None)
            return
        self._refresh_filter_preview()

    def _refresh_filter_preview(
        self,
        filter_model=None,
        *,
        temporary: bool = False,
    ) -> bool:
        if self._document is None or self._pil_image is None:
            if not temporary:
                self._btn_filter_preview.setChecked(False)
            self._canvas.set_filtered_overlay(None)
            return False
        try:
            mask = apply_image_filter(
                self._pil_image,
                filter_model or self._document.model_color_filter,
                self._document.model_grid_removal,
                self._transform if self._transform.is_defined else None,
            )
            import numpy as np

            mask_img = (mask * 255).astype(np.uint8)
            h, w = mask_img.shape
            qimg = QImage(
                mask_img.data,
                w,
                h,
                w,
                QImage.Format.Format_Grayscale8,
            )
            self._canvas.set_filtered_overlay(QPixmap.fromImage(qimg.copy()))
            return True
        except Exception as exc:
            self._canvas.set_filtered_overlay(None)
            error = localize_diagnostic(
                exc,
                DiagnosticDomain.IMAGE_FILTER,
            )
            if temporary:
                self._status_bar.showMessage(
                    tr(
                        "Live filter preview failed: {error}",
                        error=error,
                    )
                )
            else:
                self._btn_filter_preview.setChecked(False)
                QMessageBox.warning(
                    self,
                    tr("Filter preview"),
                    tr("Preview failed:\n{error}", error=error),
                )
            return False

    def _on_settings_coords(self) -> None:
        if self._document is None:
            return
        dlg = CoordSystemDialog(
            self._document.model_coords,
            self,
            axes_points_required=(self._document.coord_system.axes_points_required),
        )
        if dlg.exec() == CoordSystemDialog.DialogCode.Accepted:
            new_model = dlg.get_model()
            new_required = dlg.get_axes_points_required()
            if (
                new_model == self._document.coord_system.model_coords
                and new_required is self._document.coord_system.axes_points_required
            ):
                self._preferences.save_document_defaults(self._document)
                return
            self._save_undo()
            self._document.coord_system.model_coords = new_model
            self._document.coord_system.axes_points_required = new_required
            self._set_dirty(True)
            self._invalidate_fits()
            self._update_transform()
            if self._btn_filter_preview.isChecked():
                self._refresh_filter_preview()
            self._preferences.save_document_defaults(self._document)

    def _on_settings_filter(self) -> None:
        if self._document is None:
            return
        preview_was_enabled = self._btn_filter_preview.isChecked()
        dlg = FilterDialog(self._document.model_color_filter, self)
        preview_connected = False
        if self._pil_image is not None:
            self._btn_filter_preview.setChecked(True)
            dlg.preview_changed.connect(
                lambda model: self._refresh_filter_preview(model, temporary=True)
            )
            preview_connected = True
            self._refresh_filter_preview(dlg.preview_model(), temporary=True)

        accepted = dlg.exec() == FilterDialog.DialogCode.Accepted
        # Ein eventuell noch zugestelltes Timersignal darf nach dem Schliessen
        # nicht die gleich anschliessend wiederhergestellte Ansicht ersetzen.
        if preview_connected:
            dlg.preview_changed.disconnect()
        if accepted:
            new_model = dlg.get_model()
            if new_model != self._document.model_color_filter:
                self._save_undo()
                self._document.coord_system.model_color_filter = new_model
                self._set_dirty(True)
            self._preferences.save_document_defaults(self._document)

        self._btn_filter_preview.setChecked(preview_was_enabled)
        if preview_was_enabled:
            self._refresh_filter_preview()
        else:
            self._canvas.set_filtered_overlay(None)

    def _on_settings_segments(self) -> None:
        if self._document is None:
            return
        dlg = SegmentsDialog(self._document.model_segments, self)
        if dlg.exec() == SegmentsDialog.DialogCode.Accepted:
            new_model = dlg.get_model()
            if new_model == self._document.model_segments:
                self._preferences.save_document_defaults(self._document)
                return
            self._save_undo()
            self._document.coord_system.model_segments = new_model
            self._set_dirty(True)
            self._preferences.save_document_defaults(self._document)

    def _on_settings_export(self) -> None:
        if self._document is None:
            return
        dlg = ExportDialog(self._document.model_export, self)
        if dlg.exec() == ExportDialog.DialogCode.Accepted:
            new_model = dlg.get_model()
            if new_model == self._document.model_export:
                self._preferences.save_document_defaults(self._document)
                return
            self._save_undo()
            self._document.coord_system.model_export = new_model
            self._set_dirty(True)
            self._preferences.save_document_defaults(self._document)

    def _on_help(self) -> None:
        """Oeffnet die integrierte Bedienhilfe; funktioniert auch ohne Bild."""
        HelpDialog(self).exec()

    @staticmethod
    def _license_file_path() -> Optional[Path]:
        """Findet LICENSE sowohl im Quellbaum als auch in PyInstaller-Builds."""
        candidates = []
        bundle_root = getattr(sys, "_MEIPASS", None)
        if bundle_root:
            candidates.append(Path(bundle_root) / "LICENSE")
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).resolve().parent / "LICENSE")
        candidates.append(Path(__file__).resolve().parents[2] / "LICENSE")
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    def _on_license(self) -> None:
        """Zeigt den vollstaendigen Text der weitergeltenden Originallizenz."""
        path = self._license_file_path()
        if path is None:
            QMessageBox.warning(
                self,
                tr("License"),
                tr("The bundled LICENSE file was not found."),
            )
            return
        try:
            license_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            QMessageBox.warning(
                self,
                tr("License"),
                tr("The license file could not be read:\n{error}", error=exc),
            )
            return
        LicenseDialog(license_text, self).exec()

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            tr("About Engauge Digitizer Python Port"),
            tr(
                "<b>Engauge Digitizer \u2013 modified Python port</b><br><br>"
                "This port is based on the original version "
                "<b>Engauge Digitizer 13.0</b> by <b>Mark Mitchell</b> "
                "included in the source tree.<br>"
                "Copyright &copy; Mark Mitchell<br>"
                "Original project: "
                "<a href='https://github.com/markummitchell/engauge-digitizer'>"
                "github.com/markummitchell/engauge-digitizer</a><br><br>"
                "Like the original, this modified version is free software "
                "under the <b>GNU General Public License Version 2</b> or "
                "(at your option) any later version "
                "(<b>GPL-2.0-or-later</b>).<br>"
                "This program is provided without any warranty. The complete "
                "license text is available under "
                "<i>Help \u2192 Show license</i> and in the LICENSE file.<br><br>"
                "Dependencies: PyQt6, Pillow, NumPy, SciPy, tzdata"
            ),
        )

    # -- Point Match -------------------------------------------------------

    def _on_point_match_click(self, sx: float, sy: float) -> None:
        """User hat im Point-Match-Modus auf einen repraesentativen Punkt geklickt."""
        if self._document is None or self._pil_image is None:
            return
        curve = self._document.coord_system.selected_curve()
        if curve is None:
            return

        # Wie im Original ist der Musterklick selbst bereits ein regulaerer
        # Kurvenpunkt. Er gehoert dadurch zur Ausschlussmaske und erscheint
        # nicht noch einmal als erster Match-Kandidat. Musterpunkt und alle
        # danach angenommenen Kandidaten teilen sich genau einen Undo-Schritt.
        self._pm_clear_candidates()
        sample_point = Point.make_graph_point(
            curve.name,
            (sx, sy),
            self._next_ordinal(curve),
        )
        dirty_before_sample = self._dirty
        fits_before_sample = dict(self._fit_results)
        fit_map_before_sample = dict(self._fit_curve_map)
        extrapolations_before_sample = dict(self._extrapolation_specs)
        self._save_undo()
        self._pm_undo_saved = True
        curve.add_point(sample_point)
        self._canvas.add_marker(
            PointMarker(sx, sy, CURVE_COLOR, identifier=sample_point.identifier)
        )
        self._set_dirty(True)
        self._invalidate_fits()

        self._status_bar.showMessage(tr("Point match: calculating FFT correlation..."))

        try:
            mask = apply_image_filter(
                self._pil_image,
                self._document.model_color_filter,
                self._document.model_grid_removal,
                self._transform if self._transform.is_defined else None,
            )

            from core.point_match import extract_sample, find_points

            point_size = max(
                1,
                math.floor(self._document.model_point_match.max_point_size),
            )
            click_x = min(
                self._pil_image.width - 1,
                max(0, math.floor(sx)),
            )
            click_y = min(
                self._pil_image.height - 1,
                max(0, math.floor(sy)),
            )
            result = extract_sample(mask, click_x, click_y, point_size)
        except Exception as exc:
            self._rollback_point_match_sample(
                sample_point.identifier,
                dirty_before_sample,
                fits_before_sample,
                fit_map_before_sample,
                extrapolations_before_sample,
            )
            self._show_automation_error("Point match", exc)
            return
        if result is None:
            self._status_bar.showMessage(
                tr("Point match: no pattern found at the clicked point.")
            )
            return

        sample, com_x, com_y = result

        # Nur Punkte der aktiven Kurve ausmaskieren. Punkte anderer Kurven
        # duerfen legitime Treffer dieser Kurve nicht unterdruecken.
        existing = [point.pos_screen for point in curve.points()]

        try:
            candidates = find_points(
                sample,
                com_x,
                com_y,
                mask,
                existing,
                point_size,
            )
        except Exception as exc:
            self._rollback_point_match_sample(
                sample_point.identifier,
                dirty_before_sample,
                fits_before_sample,
                fit_map_before_sample,
                extrapolations_before_sample,
            )
            self._show_automation_error("Point match", exc)
            return

        if not candidates:
            self._status_bar.showMessage(tr("Point match: no matching points found."))
            return

        self._pm_candidates = candidates
        self._pm_index = 0
        self._pm_accepted_count = 0
        self._pm_show_candidate()
        self._status_bar.showMessage(
            tr(
                "Point match: {count} candidates found. "
                "Right arrow = accept, Space = reject.",
                count=len(candidates),
            )
        )

    def _pm_show_candidate(self) -> None:
        """Zeigt den aktuellen Kandidaten als gelben Marker."""
        # Vorherigen Kandidaten-Marker entfernen
        if self._pm_candidate_id:
            self._canvas.remove_marker(self._pm_candidate_id)
            self._pm_candidate_id = ""

        if self._pm_index >= len(self._pm_candidates):
            self._status_bar.showMessage(
                tr(
                    "Point match finished: {count} points accepted.",
                    count=self._pm_accepted_count,
                )
            )
            self._pm_candidates.clear()
            return

        cx, cy = self._pm_candidates[self._pm_index]
        self._pm_candidate_id = "_pm_candidate_"
        self._canvas.add_marker(
            PointMarker(
                cx,
                cy,
                CANDIDATE_COLOR,
                identifier=self._pm_candidate_id,
                label=f"?{self._pm_index + 1}",
            )
        )

        remaining = len(self._pm_candidates) - self._pm_index
        self._status_bar.showMessage(
            tr(
                "Candidate {current}/{total} ({remaining} remaining) | "
                "Right arrow = accept, Space = reject, Esc = finish",
                current=self._pm_index + 1,
                total=len(self._pm_candidates),
                remaining=remaining,
            )
        )

    def _on_pm_accept(self) -> None:
        """Nimmt den aktuellen Kandidaten an und fuegt ihn als Kurvenpunkt hinzu."""
        if not self._pm_candidates or self._pm_index >= len(self._pm_candidates):
            return
        if self._document is None:
            return

        cx, cy = self._pm_candidates[self._pm_index]

        # Kandidaten-Marker entfernen
        if self._pm_candidate_id:
            self._canvas.remove_marker(self._pm_candidate_id)
            self._pm_candidate_id = ""

        # Als Kurvenpunkt hinzufuegen
        curve = self._document.coord_system.selected_curve()
        if curve is None:
            return

        if not self._pm_undo_saved:
            self._save_undo()
            self._pm_undo_saved = True
        ordinal = self._next_ordinal(curve)
        pt = Point.make_graph_point(curve.name, (cx, cy), ordinal)
        curve.add_point(pt)
        self._set_dirty(True)

        self._canvas.add_marker(
            PointMarker(cx, cy, CURVE_COLOR, identifier=pt.identifier)
        )

        self._pm_accepted_count += 1
        self._invalidate_fits()
        self._pm_index += 1
        self._pm_show_candidate()

    def _on_pm_reject(self) -> None:
        """Lehnt den aktuellen Kandidaten ab und zeigt den naechsten."""
        if not self._pm_candidates or self._pm_index >= len(self._pm_candidates):
            return

        self._pm_index += 1
        self._pm_show_candidate()

    def _on_pm_cancel(self) -> None:
        """Beendet einen laufenden Punkt-Abgleich."""
        self._pm_clear_candidates()
        self._set_mode(DigitizeMode.SELECT)
        self._status_bar.showMessage(tr("Point match finished."))

    def _pm_clear_candidates(self) -> None:
        """Verwirft alle Kandidaten und raeumt auf."""
        if self._pm_candidate_id:
            self._canvas.remove_marker(self._pm_candidate_id)
            self._pm_candidate_id = ""
        self._pm_candidates.clear()
        self._pm_index = 0
        self._pm_undo_saved = False

    def _rollback_point_match_sample(
        self,
        identifier: str,
        dirty_before: bool,
        fit_results_before: Dict[str, object],
        fit_curve_map_before: Dict[str, str],
        extrapolation_specs_before: Dict[str, object],
    ) -> None:
        """Rollt nur den Musterpunkt nach einem technischen Fehler zurueck."""
        if self._document is not None:
            for curve in self._document.coord_system.graph_curves.values():
                if curve.remove_point(identifier):
                    break
        self._canvas.remove_marker(identifier)
        self._undo_stack.discard_latest()
        self._fit_results = fit_results_before
        self._fit_curve_map = fit_curve_map_before
        self._extrapolation_specs = extrapolation_specs_before
        self._set_dirty(dirty_before)
        self._pm_clear_candidates()
        self._update_fit_overlays()
        self._update_ui_state()

    # -- Undo / Paste -----------------------------------------------------

    def _save_undo(self) -> None:
        """Speichert den aktuellen CoordSystem-Zustand auf dem Undo-Stack."""
        if self._document is not None:
            self._undo_stack.save(self._document.coord_system, self._dirty)
            self._act_undo.setEnabled(True)

    def _on_undo(self) -> None:
        """Stellt den letzten CoordSystem-Zustand wieder her."""
        if self._document is None:
            return
        undo_state = self._undo_stack.undo()
        if undo_state is None:
            return
        snapshot, was_dirty = undo_state

        if self._pm_candidates or self._pm_candidate_id or self._pm_undo_saved:
            self._set_mode(DigitizeMode.SELECT)

        self._document.coord_system = snapshot
        self._set_dirty(was_dirty)
        self._axis_count = snapshot.axis_point_count()
        self._invalidate_fits()

        # Marker komplett neu aufbauen
        self._canvas.clear_markers()
        for pt in self._document.coord_system.all_axis_points():
            self._canvas.add_marker(
                PointMarker(
                    pt.pos_screen[0],
                    pt.pos_screen[1],
                    AXIS_COLOR,
                    identifier=pt.identifier,
                    label="A",
                )
            )

        for name in self._document.curve_names():
            for pt in self._document.coord_system.all_graph_points(name):
                self._canvas.add_marker(
                    PointMarker(
                        pt.pos_screen[0],
                        pt.pos_screen[1],
                        CURVE_COLOR,
                        identifier=pt.identifier,
                    )
                )

        self._update_transform()
        self._refresh_curve_list()
        self._update_ui_state()
        if self._btn_filter_preview.isChecked():
            self._refresh_filter_preview()
        warnings = getattr(self._document, "read_warnings", [])
        self._act_undo.setEnabled(self._undo_stack.can_undo)
        message = tr("Undone.")
        if warnings:
            message += tr(
                " Import warning: {warnings}",
                warnings=_localized_parser_warnings(warnings),
            )
        self._status_bar.showMessage(message)

    def _on_paste_image(self) -> None:
        """Fuegt ein Bild aus der Zwischenablage ein."""
        clipboard = QApplication.clipboard()
        qimg = clipboard.image()
        if qimg.isNull():
            # Versuch ueber Pixmap
            pixmap = clipboard.pixmap()
            if pixmap.isNull():
                QMessageBox.information(
                    self,
                    tr("No image"),
                    tr("No image was found on the clipboard."),
                )
                return
            qimg = pixmap.toImage()

        if not self._confirm_discard_changes():
            return
        pil_img = self._qimage_to_pil(qimg)
        self._install_new_image(
            pil_img,
            name=tr("Clipboard"),
            status_prefix=tr("Image pasted from clipboard"),
        )

    # -- Hilfsmethoden ----------------------------------------------------

    def _find_point_by_identifier(self, identifier: str) -> Optional[Point]:
        """Sucht einen Punkt (Achse oder Kurve) anhand des Identifiers."""
        if self._document is None:
            return None
        cs = self._document.coord_system

        # In Achsenpunkten suchen
        for pt in cs.axes_curve.points():
            if pt.identifier == identifier:
                return pt

        # In Kurvenpunkten suchen
        for curve in cs.graph_curves.values():
            for pt in curve.points():
                if pt.identifier == identifier:
                    return pt

        return None

    def _load_image(self, path: str) -> bool:
        """Laedt ein Bild und erstellt ein neues Dokument."""
        if not self._confirm_discard_changes():
            return False
        try:
            pil_image = Image.open(path).convert("RGB")
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Error"),
                tr("Image could not be loaded:\n{error}", error=exc),
            )
            return False

        self._install_new_image(
            pil_image,
            name=os.path.splitext(os.path.basename(path))[0],
            source_path=path,
            status_prefix=tr(
                "Image opened: {name}",
                name=os.path.basename(path),
            ),
        )
        return True

    def _install_new_image(
        self,
        pil_image: Image.Image,
        *,
        name: str,
        status_prefix: str,
        source_path: Optional[str] = None,
    ) -> None:
        """Installiert ein bereits geladenes Bild als neues Dokument."""
        if self._document is not None:
            self._preferences.save_document_defaults(self._document)
        self._reset_transient_state(clear_image=True)
        self._pil_image = pil_image.convert("RGB")
        self._document = Document()
        self._preferences.apply_document_defaults(self._document)
        if source_path:
            self._remember_source_path(source_path)
        self._document.name = name
        self._document.image_width = self._pil_image.width
        self._document.image_height = self._pil_image.height
        import io as _io

        buffer = _io.BytesIO()
        self._pil_image.save(buffer, format="PNG")
        self._document.image_data = buffer.getvalue()

        reset_identifier_counter()
        qimg = self._pil_to_qimage(self._pil_image)
        self._canvas.set_image(QPixmap.fromImage(qimg))
        self._canvas.clear_markers()
        self._canvas.clear_fit_overlays()
        self._refresh_curve_list()
        self._update_ui_state()
        self._set_dirty(True)
        self._status_bar.showMessage(
            tr(
                "{status} ({width}x{height})",
                status=status_prefix,
                width=self._pil_image.width,
                height=self._pil_image.height,
            )
        )

    def _rebuild_from_document(self) -> None:
        """Stellt GUI aus einem geladenen Dokument wieder her."""
        if self._document is None:
            return

        self._reset_transient_state(clear_image=True)
        if self._document.image_data:
            import io as _io

            try:
                self._pil_image = Image.open(_io.BytesIO(self._document.image_data))
                self._pil_image = self._pil_image.convert("RGB")
                qimg = self._pil_to_qimage(self._pil_image)
                pixmap = QPixmap.fromImage(qimg)
                self._canvas.set_image(pixmap)
            except Exception as exc:
                self._pil_image = None
                self._status_bar.showMessage(
                    tr(
                        "Embedded image could not be loaded: {error}",
                        error=exc,
                    )
                )

        self._canvas.clear_markers()
        for pt in self._document.coord_system.all_axis_points():
            self._canvas.add_marker(
                PointMarker(
                    pt.pos_screen[0],
                    pt.pos_screen[1],
                    AXIS_COLOR,
                    identifier=pt.identifier,
                    label="A",
                )
            )
        self._axis_count = self._document.coord_system.axis_point_count()

        for name in self._document.curve_names():
            for pt in self._document.coord_system.all_graph_points(name):
                self._canvas.add_marker(
                    PointMarker(
                        pt.pos_screen[0],
                        pt.pos_screen[1],
                        CURVE_COLOR,
                        identifier=pt.identifier,
                    )
                )

        self._update_transform()
        self._refresh_curve_list()
        self._update_ui_state()

    def _update_transform(self) -> None:
        """Berechnet die Transformation neu."""
        if self._document is None:
            return
        axis_pts = self._document.coord_system.all_axis_points()
        self._transform_error_message = None
        try:
            self._transform.update_from_axis_points(
                axis_pts,
                self._document.coord_system.model_coords,
                self._document.coord_system.axes_points_required,
            )
        except (TransformError, ValueError, ArithmeticError) as exc:
            self._transform = Transformation()
            self._canvas.set_graph_to_screen(None)
            self._transform_error_message = str(exc)
            self._update_transform_info_label()
            self._update_fit_overlays()
            self._update_ui_state()
            return
        if self._transform.is_defined:
            # Graph->Screen Funktion fuer Canvas setzen
            self._canvas.set_graph_to_screen(self._graph_to_screen_fn())
        else:
            self._canvas.set_graph_to_screen(None)
        self._update_transform_info_label()
        self._update_fit_overlays()
        self._update_ui_state()

    def _update_transform_info_label(self) -> None:
        """Aktualisiert den uebersetzbaren Transformationstext."""

        if self._transform_error_message is not None:
            error = localize_diagnostic(
                self._transform_error_message,
                DiagnosticDomain.TRANSFORMATION,
            )
            self._transform_info.setText(
                tr(
                    "Transformation: <font color='red'>invalid ({error})</font>",
                    error=error,
                )
            )
        elif self._transform.is_defined:
            self._transform_info.setText(
                tr("Transformation: <font color='green'>OK</font>")
            )
        elif self._document is not None:
            axis_points = self._document.coord_system.all_axis_points()
            current = len([point for point in axis_points if point.has_pos_graph()])
            self._transform_info.setText(
                tr(
                    "Transformation: <font color='red'>"
                    "{current}/{needed} axis points</font>",
                    current=current,
                    needed=self._required_axis_count(),
                )
            )
        else:
            self._transform_info.setText(tr("Transformation: not defined"))

    def _graph_to_screen_fn(self):
        """Gibt eine Closure zurueck, die (gx, gy) -> (sx, sy) berechnet."""

        def fn(gx, gy):
            # Absichtlich dynamisch ueber MainWindow aufloesen. Falls ein
            # Fehlerpfad das Transformation-Objekt ersetzt, bleibt der Canvas
            # dadurch nicht an der alten Instanz haengen.
            return self._transform.graph_to_screen(gx, gy)

        return fn

    def _update_fit_overlays(self) -> None:
        """Aktualisiert die Fit-Kurven-Overlays auf dem Canvas."""
        if not self._fit_results or not self._transform.is_defined:
            self._canvas.clear_fit_overlays()
            return

        # Analyse/Exporter und Canvas muessen garantiert dieselbe aktuelle
        # Transformation verwenden. Undo tat dies bereits implizit; hier wird
        # es nun bei jedem Overlay-Aufbau explizit synchronisiert.
        self._canvas.set_graph_to_screen(self._graph_to_screen_fn())

        overlays = []
        color_idx = 0
        exp = Exporter(self._document, self._transform)
        log_x_sampling = self._document.coord_system.model_coords.is_log_x()

        for fit_key, fit_result in self._fit_results.items():
            # curve_name aus der Zuordnung holen
            curve_name = self._fit_curve_map.get(fit_key)
            if not curve_name:
                # Fallback: Key-Format "CurveName [strategy]"
                if " [" in fit_key:
                    curve_name = fit_key[: fit_key.rfind(" [")]
                else:
                    curve_name = fit_key

            points = exp._get_graph_points(curve_name)
            if not points:
                continue

            xs = [p[0] for p in points]
            x_min, x_max = min(xs), max(xs)

            color = FIT_CURVE_COLORS[color_idx % len(FIT_CURVE_COLORS)]
            color_idx += 1

            overlays.append(
                FitCurveOverlay(
                    name=fit_key,
                    evaluate=fit_result.evaluate,
                    color=color,
                    x_min=x_min,
                    x_max=x_max,
                    log_x_sampling=log_x_sampling,
                )
            )

            # Die Extrapolation bleibt ein eigener, gestrichelter Overlay.
            # Der normale Fit endet exakt am ersten bzw. letzten Messwert.
            spec = self._extrapolation_specs.get(fit_key)
            if spec is None:
                continue
            extrapolation_parts = []
            left_x = getattr(spec, "left_x", None)
            right_x = getattr(spec, "right_x", None)
            if left_x is not None and math.isfinite(left_x) and left_x < x_min:
                extrapolation_parts.append((left_x, x_min, True))
            if right_x is not None and math.isfinite(right_x) and right_x > x_max:
                extrapolation_parts.append((x_max, right_x, False))
            for part_index, (part_min, part_max, reverse_sampling) in enumerate(
                extrapolation_parts
            ):
                overlays.append(
                    FitCurveOverlay(
                        name=tr("Extrapolation: {fit}", fit=fit_key),
                        evaluate=fit_result.evaluate,
                        color=color,
                        x_min=part_min,
                        x_max=part_max,
                        pen_style=Qt.PenStyle.DashLine,
                        clip_to_image=True,
                        show_in_legend=part_index == 0,
                        log_x_sampling=log_x_sampling,
                        reverse_sampling=reverse_sampling,
                        stop_after_exit=True,
                    )
                )

        self._canvas.set_fit_overlays(overlays)

    def _refresh_curve_list(self) -> None:
        """Aktualisiert die Kurven-Liste in der Seitenleiste."""
        if self._document is None:
            return
        current = self._curve_list.currentItem()
        current_name = current.text() if current else None
        self._curve_list.clear()
        for name in self._document.curve_names():
            item = QListWidgetItem(name)
            self._curve_list.addItem(item)
            if name == current_name:
                self._curve_list.setCurrentItem(item)
        if not self._curve_list.currentItem() and self._curve_list.count() > 0:
            self._curve_list.setCurrentRow(0)

    def _update_ui_state(self) -> None:
        """Aktiviert/deaktiviert Buttons je nach Zustand."""
        has_doc = self._document is not None
        has_transform = self._transform.is_defined

        self._act_save_dig.setEnabled(has_doc)
        self._act_capture_screen.setEnabled(not self._screen_capture_in_progress)
        self._act_export_csv.setEnabled(has_doc and has_transform)
        self._act_values.setEnabled(has_doc and has_transform)
        self._act_analyse.setEnabled(has_doc and has_transform)
        self._act_extrapolate.setEnabled(
            bool(self._fit_results) and has_transform and self._pil_image is not None
        )
        self._act_clear_extrapolations.setEnabled(bool(self._extrapolation_specs))
        self._act_clear_fits.setEnabled(bool(self._fit_results))
        self._act_undo.setEnabled(self._undo_stack.can_undo)
        axis_slots_available = bool(
            self._document is not None
            and self._document.coord_system.axis_point_count()
            < self._required_axis_count()
        )
        self._btn_axis.setEnabled(has_doc and axis_slots_available)
        self._btn_curve.setEnabled(has_doc and has_transform)
        self._btn_segment.setEnabled(
            has_doc and has_transform and self._pil_image is not None
        )
        self._btn_point_match.setEnabled(has_doc and self._pil_image is not None)
        self._btn_filter_preview.setEnabled(has_doc and self._pil_image is not None)

        if self._document:
            needed = self._required_axis_count()
            current = self._document.coord_system.axis_point_count()
            self._axis_info.setText(
                tr(
                    "Axis points set: {current}/{needed}",
                    current=current,
                    needed=needed,
                )
            )
            coords = self._document.model_coords
            x_scale = tr("Logarithmic") if coords.is_log_x() else tr("Linear")
            y_scale = tr("Logarithmic") if coords.is_log_y() else tr("Linear")
            if coords.is_polar():
                self._axis_scale_info.setText(
                    tr(
                        "<b>Coordinates: Polar</b><br>"
                        "Theta: {theta_scale} | Radius: {radius_scale}",
                        theta_scale=x_scale,
                        radius_scale=y_scale,
                    )
                )
            else:
                self._axis_scale_info.setText(
                    tr(
                        "<b>Coordinates: Cartesian</b><br>"
                        "X axis: {x_scale} | Y axis: {y_scale}",
                        x_scale=x_scale,
                        y_scale=y_scale,
                    )
                )
        else:
            self._axis_info.setText(tr("Axis points set: {count}", count=0))
            self._axis_scale_info.setText(tr("<b>Coordinate system:</b> no document"))

    def _set_mode(self, mode: DigitizeMode) -> None:
        for btn, m in [
            (self._btn_select, DigitizeMode.SELECT),
            (self._btn_axis, DigitizeMode.AXIS),
            (self._btn_curve, DigitizeMode.CURVE),
            (self._btn_segment, DigitizeMode.SEGMENT),
            (self._btn_point_match, DigitizeMode.POINT_MATCH),
        ]:
            btn.setChecked(m == mode)
        # Point-Match-Kandidaten verwerfen bei Moduswechsel
        if mode != DigitizeMode.POINT_MATCH:
            self._pm_clear_candidates()
        self._canvas.set_mode(mode)
        self._canvas.setFocus(Qt.FocusReason.OtherFocusReason)

    def _reset_transient_state(self, clear_image: bool) -> None:
        """Setzt alle dokumentabhaengigen GUI-Zustaende zentral zurueck."""
        self._pm_clear_candidates()
        self._fit_results.clear()
        self._fit_curve_map.clear()
        self._extrapolation_specs.clear()
        self._undo_stack.clear()
        self._transform = Transformation()
        self._transform_error_message = None
        self._axis_count = 0
        self._pil_image = None
        self._source_paths.clear()
        self._btn_filter_preview.setChecked(False)
        if clear_image:
            self._canvas.clear_image()
        else:
            self._canvas.clear_markers()
            self._canvas.clear_fit_overlays()
        self._set_mode(DigitizeMode.SELECT)

    def _set_dirty(self, dirty: bool) -> None:
        """Markiert ungespeicherte Dokumentaenderungen sichtbar im Fenstertitel."""
        self._dirty = bool(dirty)
        self._update_window_title()

    def _confirm_discard_changes(self) -> bool:
        """Fragt vor Dokumentwechsel oder Beenden nach ungespeicherten Daten."""
        if not self._dirty or self._document is None:
            return True
        answer = QMessageBox.warning(
            self,
            tr("Unsaved changes"),
            tr("The current document contains unsaved changes."),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self._on_save_dig()
        return answer == QMessageBox.StandardButton.Discard

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._confirm_discard_changes():
            if self._document is not None:
                self._preferences.save_document_defaults(self._document)
            self._preferences.save_window(self, self._splitter)
            self.stop_global_capture_hotkey()
            event.accept()
        else:
            event.ignore()

    def _invalidate_fits(self) -> None:
        """Verwirft Fits, sobald ihre zugrunde liegenden Daten geaendert wurden."""
        if self._fit_results or self._fit_curve_map or self._extrapolation_specs:
            self._fit_results.clear()
            self._fit_curve_map.clear()
            self._extrapolation_specs.clear()
            self._canvas.clear_fit_overlays()
        self._update_ui_state()

    def _show_automation_error(
        self,
        operation: str,
        exc: Exception,
        *domains: DiagnosticDomain,
    ) -> None:
        translated_operation = tr(operation)
        error = _localized_diagnostic_for_domains(exc, *domains)
        self._status_bar.showMessage(
            tr(
                "{operation} failed: {error}",
                operation=translated_operation,
                error=error,
            )
        )
        QMessageBox.warning(
            self,
            translated_operation,
            tr(
                "{operation} failed:\n{error}",
                operation=translated_operation,
                error=error,
            ),
        )

    @staticmethod
    def _canonical_path(path: str) -> str:
        return os.path.normcase(os.path.realpath(os.path.abspath(path)))

    def _remember_source_path(self, path: str) -> None:
        if path:
            self._source_paths.add(self._canonical_path(path))

    def _is_source_path(self, path: str) -> bool:
        candidate = self._canonical_path(path)
        if candidate in self._source_paths:
            return True
        if not os.path.exists(candidate):
            return False
        for source in self._source_paths:
            try:
                if os.path.exists(source) and os.path.samefile(candidate, source):
                    return True
            except OSError:
                continue
        return False

    @staticmethod
    def _distance_to_polyline(
        px: float,
        py: float,
        points: List[Tuple[float, float]],
    ) -> float:
        """Kleinster Abstand eines Klicks zu einer vereinfachten Polylinie."""
        if not points:
            return float("inf")
        if len(points) == 1:
            return math.hypot(px - points[0][0], py - points[0][1])

        best = float("inf")
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            dx = x2 - x1
            dy = y2 - y1
            length_squared = dx * dx + dy * dy
            if length_squared <= 1e-15:
                distance = math.hypot(px - x1, py - y1)
            else:
                fraction = ((px - x1) * dx + (py - y1) * dy) / length_squared
                fraction = min(1.0, max(0.0, fraction))
                nearest_x = x1 + fraction * dx
                nearest_y = y1 + fraction * dy
                distance = math.hypot(px - nearest_x, py - nearest_y)
            best = min(best, distance)
        return best

    @staticmethod
    def _next_ordinal(curve) -> float:
        next_ordinal = getattr(curve, "next_ordinal", None)
        if callable(next_ordinal):
            return float(next_ordinal())
        return float(
            max((point.ordinal for point in curve.points()), default=-1.0) + 1.0
        )

    def _required_axis_count(self) -> int:
        if self._document is None:
            return 0
        required = self._document.coord_system.axes_points_required
        count = getattr(required, "point_count", required.value)
        return int(count() if callable(count) else count)

    @staticmethod
    def _qimage_to_pil(qimg: QImage) -> Image.Image:
        """Konvertiert QImage zeilenlaengen-sicher in ein RGB-Pillow-Bild."""
        import numpy as np

        converted = qimg.convertToFormat(QImage.Format.Format_RGB888)
        width, height = converted.width(), converted.height()
        pointer = converted.bits()
        stride = converted.bytesPerLine()
        pointer.setsize(height * stride)
        rows = np.frombuffer(pointer, dtype=np.uint8).reshape((height, stride))
        pixels = rows[:, : width * 3].reshape((height, width, 3))
        return Image.fromarray(pixels.copy())

    @staticmethod
    def _pil_to_qimage(pil_img: Image.Image) -> QImage:
        """Konvertiert PIL Image -> QImage (RGB)."""
        import numpy as np

        arr = np.array(pil_img.convert("RGB"), dtype=np.uint8)
        h, w, _ = arr.shape
        image = QImage(
            arr.data.tobytes(),
            w,
            h,
            w * 3,
            QImage.Format.Format_RGB888,
        )
        # QImage darf nicht auf den temporaeren Python-Puffer verweisen.
        return image.copy()
