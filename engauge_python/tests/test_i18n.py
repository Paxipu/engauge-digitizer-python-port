from __future__ import annotations

import ast
import os
from pathlib import Path
from string import Formatter
import sys
from types import ModuleType

from hypothesis import given, strategies as st
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QObject, QSettings, pyqtSignal  # noqa: E402
from PyQt6.QtTest import QSignalSpy  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QDialogButtonBox,
    QTabWidget,
)

from gui.app_preferences import AppPreferences  # noqa: E402
from gui.canvas import DigitizeMode  # noqa: E402
from gui.dialogs import (  # noqa: E402
    _COLOR_FILTER_LABELS,
    _FIT_STRATEGY_LABELS,
    AxisPointDialog,
    HelpDialog,
)
from gui.help_content import help_tabs  # noqa: E402
from gui.global_hotkey import HotkeyResult  # noqa: E402
from gui.i18n import (  # noqa: E402
    DEFAULT_LANGUAGE,
    LanguageController,
    LanguageInfo,
    available_languages,
    catalog_for,
    current_language,
    normalize_language_code,
    set_language,
    tr,
)
from gui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture(autouse=True)
def reset_language():
    set_language(DEFAULT_LANGUAGE)
    yield
    set_language(DEFAULT_LANGUAGE)


def _settings(path) -> QSettings:
    return QSettings(str(path), QSettings.Format.IniFormat)


def _placeholders(text: str) -> set[str]:
    return {
        field_name
        for _, field_name, _, _ in Formatter().parse(text)
        if field_name is not None
    }


def _literal_translation_sources() -> set[str]:
    def string_literals(node: ast.expr):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.IfExp):
            yield from string_literals(node.body)
            yield from string_literals(node.orelse)

    project_root = Path(__file__).resolve().parents[1]
    paths = [
        project_root / "main.py",
        *(project_root / "gui").glob("*.py"),
    ]
    sources: set[str] = set()
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            source_index: int | None = None
            if isinstance(node.func, ast.Name) and node.func.id in {
                "tr",
                "_localized_source",
            }:
                source_index = 0
            elif (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "from_source"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "HotkeyResult"
            ):
                source_index = 2
            if source_index is None or len(node.args) <= source_index:
                continue
            sources.update(string_literals(node.args[source_index]))
    return sources


def test_language_registry_has_stable_native_names_and_default():
    languages = available_languages()

    assert DEFAULT_LANGUAGE == "de"
    assert [(item.code, item.native_name) for item in languages] == [
        ("de", "Deutsch"),
        ("en", "English"),
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("de", "de"),
        ("DE", "de"),
        ("de-DE", "de"),
        ("de_DE", "de"),
        ("en", "en"),
        ("EN_us", "en"),
        (" en-GB ", "en"),
        ("", None),
        ("fr", None),
        (None, None),
        (1, None),
        (b"en", None),
    ],
)
def test_language_code_normalization(raw, expected):
    assert normalize_language_code(raw) == expected


@given(st.one_of(st.none(), st.text(), st.integers(), st.binary()))
def test_language_normalization_never_returns_an_unknown_code(raw):
    assert normalize_language_code(raw) in {None, "de", "en"}


def test_translation_switches_and_formats_without_placeholder_drift():
    assert set_language("en")
    assert tr("Open image...") == "Open image..."
    assert tr("Axis points set: {count}", count=3) == "Axis points set: 3"

    assert set_language("de")
    assert tr("Open image...") == "Bild öffnen..."
    assert tr("Axis points set: {count}", count=3) == "Gesetzte Achsenpunkte: 3"


def test_german_catalog_is_complete_and_preserves_placeholders():
    catalog = catalog_for("de")

    assert catalog
    assert all(key and value for key, value in catalog.items())
    for source, translation in catalog.items():
        assert _placeholders(source) == _placeholders(translation), source


def test_every_literal_gui_translation_has_a_german_catalog_entry():
    missing = _literal_translation_sources() - set(catalog_for("de"))

    assert not missing, "Deutsche Übersetzungen fehlen für: " + ", ".join(
        sorted(missing)
    )


def test_every_dynamic_gui_translation_source_has_a_german_catalog_entry():
    dynamic_sources = {
        *_COLOR_FILTER_LABELS.values(),
        *_FIT_STRATEGY_LABELS.values(),
        "OK",
        "Cancel",
        "Close",
        "Segment detection",
        "Point match",
    }

    missing = dynamic_sources - set(catalog_for("de"))
    assert not missing, "Deutsche dynamische Übersetzungen fehlen für: " + ", ".join(
        sorted(missing)
    )


def test_language_controller_emits_once_and_rejects_unknown_language(app):
    controller = LanguageController("de")
    spy = QSignalSpy(controller.language_changed)

    assert controller.set_language("en")
    assert controller.current_language == "en"
    assert current_language() == "en"
    assert len(spy) == 1
    assert spy[0] == ["en"]

    assert not controller.set_language("EN_us")
    assert len(spy) == 1

    with pytest.raises(ValueError):
        controller.set_language("fr")
    assert controller.current_language == "en"
    assert current_language() == "en"


def test_controller_repairs_process_language_drift(app):
    controller = LanguageController("en")
    spy = QSignalSpy(controller.language_changed)
    set_language("de")

    assert controller.set_language("en")
    assert controller.current_language == "en"
    assert current_language() == "en"
    assert list(spy) == [["en"]]


@pytest.mark.parametrize(
    "invalid_catalog",
    [
        None,
        [],
        {"Source": 1},
        {1: "Übersetzung"},
        {"Value: {value}": "Wert"},
        {"Value: {value": "Wert: {value}"},
        {"Value: {value:.2f}": "Wert: {value!r}"},
        {"Values: {value} / {value}": "Werte: {value}"},
    ],
)
def test_invalid_extension_catalog_is_rejected_atomically(
    monkeypatch,
    invalid_catalog,
):
    import gui.i18n as i18n

    module_name = "tests._invalid_translation_catalog"
    module = ModuleType(module_name)
    if invalid_catalog is not None:
        module.CATALOG = invalid_catalog
    monkeypatch.setitem(sys.modules, module_name, module)
    monkeypatch.setitem(
        i18n._LANGUAGE_BY_CODE,
        "xx",
        LanguageInfo("xx", "Test", module_name, None),
    )
    i18n._CATALOG_CACHE.pop("xx", None)
    set_language("de")

    with pytest.raises(RuntimeError):
        set_language("xx")

    assert current_language() == "de"
    assert "xx" not in i18n._CATALOG_CACHE


def test_extension_catalog_may_reorder_but_not_reformat_placeholders(monkeypatch):
    import gui.i18n as i18n

    module_name = "tests._valid_reordered_translation_catalog"
    module = ModuleType(module_name)
    module.CATALOG = {
        "Pair: {first} / {second:.2f}": "Paar: {second:.2f} / {first}",
    }
    monkeypatch.setitem(sys.modules, module_name, module)
    monkeypatch.setitem(
        i18n._LANGUAGE_BY_CODE,
        "xx",
        LanguageInfo("xx", "Test", module_name, None),
    )
    i18n._CATALOG_CACHE.pop("xx", None)

    try:
        assert catalog_for("xx") == module.CATALOG
    finally:
        i18n._CATALOG_CACHE.pop("xx", None)


def test_diagnostic_catalog_preflight_is_atomic_for_controller_and_qt(
    app,
    monkeypatch,
):
    import gui.diagnostics as diagnostics
    import gui.i18n as i18n

    controller = LanguageController("de")
    spy = QSignalSpy(controller.language_changed)
    qt_calls: list[str] = []

    def reject_diagnostics(language: str) -> None:
        raise RuntimeError(f"broken diagnostic catalog: {language}")

    monkeypatch.setattr(
        diagnostics,
        "validate_diagnostic_catalog",
        reject_diagnostics,
    )
    monkeypatch.setattr(
        i18n,
        "_apply_qt_translation",
        qt_calls.append,
    )

    with pytest.raises(RuntimeError, match="broken diagnostic catalog: en"):
        controller.set_language("en")

    assert controller.current_language == "de"
    assert current_language() == "de"
    assert list(spy) == []
    assert qt_calls == []


def test_ui_language_preference_defaults_normalizes_and_roundtrips(tmp_path):
    path = tmp_path / "language.ini"
    preferences = AppPreferences(_settings(path))

    assert preferences.ui_language() == "de"
    assert preferences.set_ui_language("en-US")
    assert not preferences.set_ui_language("EN")
    assert AppPreferences(_settings(path)).ui_language() == "en"

    with pytest.raises(ValueError):
        preferences.set_ui_language("fr")
    assert AppPreferences(_settings(path)).ui_language() == "en"


@pytest.mark.parametrize("corrupt", [None, "", "fr", 1, b"en", [], {}])
def test_corrupt_ui_language_preference_falls_back_without_overwriting(
    tmp_path,
    corrupt,
):
    settings = _settings(tmp_path / "corrupt-language.ini")
    settings.setValue("ui/language", corrupt)
    settings.sync()

    assert AppPreferences(settings).ui_language() == "de"
    assert settings.value("ui/language") == corrupt


def test_point_match_is_hidden_but_implementation_remains_reachable(app):
    window = MainWindow()
    try:
        assert window._btn_point_match.isHidden()
        assert not window._btn_segment.isHidden()
        assert hasattr(window, "_on_point_match_click")

        window._set_mode(DigitizeMode.POINT_MATCH)
        assert window._canvas._mode == DigitizeMode.POINT_MATCH
    finally:
        window.close()


def test_saved_english_is_active_on_first_main_window_paint(app, tmp_path):
    settings = _settings(tmp_path / "startup-language.ini")
    settings.setValue("ui/language", "en")
    settings.sync()

    window = MainWindow(settings=settings)
    try:
        assert window.windowTitle().startswith("Engauge Digitizer")
        assert window._menu_file.title() == "&File"
        assert window._btn_select.text() == "Select / move"
        assert window._sidebar_mode_heading.text() == "<b>Mode</b>"
        assert window._language_actions["en"].isChecked()
    finally:
        window.close()


def test_live_language_switch_preserves_document_state(app):
    window = MainWindow()
    document_before = window._document
    undo_stack_before = window._undo_stack
    fit_results_before = window._fit_results
    dirty_before = window._dirty
    action_count_before = len(window.findChildren(type(window._act_open_image)))

    try:
        window._status_bar.showMessage("Gespeichert: beispiel.dig")
        window._language_actions["en"].trigger()
        app.processEvents()

        assert window._menu_file.title() == "&File"
        assert window._btn_axis.text() == "Set axis points"
        assert window._act_values.text() == "Show and copy values..."
        assert window._document is document_before
        assert window._undo_stack is undo_stack_before
        assert window._fit_results is fit_results_before
        assert window._dirty is dirty_before
        assert len(window.findChildren(type(window._act_open_image))) == (
            action_count_before
        )
        assert window._status_bar.currentMessage() == ""

        window._language_actions["de"].trigger()
        app.processEvents()
        assert window._menu_file.title() == "&Datei"
        assert window._btn_axis.text() == "Achsenpunkte setzen"
    finally:
        window.close()


def test_live_language_switch_relocalizes_a_stored_hotkey_status(app, tmp_path):
    class HotkeyStub(QObject):
        activated = pyqtSignal()

        def start(self, _application):
            return HotkeyResult.from_source(
                False,
                True,
                "The keyboard shortcut is already in use by another program "
                "or a second Engauge instance.",
            )

        def stop(self):
            return None

    settings = _settings(tmp_path / "hotkey-language.ini")
    settings.setValue("global_hotkey/enabled", True)
    settings.sync()
    window = MainWindow(
        settings=settings,
        global_hotkey_service=HotkeyStub(),
    )
    try:
        window.start_global_capture_hotkey()
        german_status = window._act_global_capture_hotkey.statusTip()
        assert "Tastenkombination" in german_status
        assert "belegt" in german_status

        window._language_actions["en"].trigger()
        app.processEvents()

        expected = (
            "The keyboard shortcut is already in use by another program "
            "or a second Engauge instance."
        )
        assert window._act_global_capture_hotkey.statusTip() == expected
        assert window._act_global_capture_hotkey.toolTip() == expected
        assert "Tastenkombination" not in window._status_bar.currentMessage()
    finally:
        window.close()


def test_new_dialogs_and_help_follow_active_language(app):
    set_language("en")
    axis_dialog = AxisPointDialog()
    help_dialog = HelpDialog()
    try:
        assert axis_dialog.windowTitle() == "Axis point coordinates"
        assert help_dialog.windowTitle() == "Help for program features"
        tabs = help_dialog.findChild(QTabWidget)
        assert tabs is not None
        assert tabs.tabText(0) == "Getting started and files"
    finally:
        axis_dialog.close()
        help_dialog.close()


def test_qt_standard_dialog_buttons_follow_active_language(app):
    set_language("de")
    german_dialog = AxisPointDialog()
    try:
        buttons = german_dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        assert (
            buttons.button(QDialogButtonBox.StandardButton.Cancel).text() == "Abbrechen"
        )
    finally:
        german_dialog.close()

    set_language("en")
    english_dialog = AxisPointDialog()
    try:
        buttons = english_dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        assert buttons.button(QDialogButtonBox.StandardButton.Cancel).text() == "Cancel"
    finally:
        english_dialog.close()


@pytest.mark.parametrize("language", ["de", "en"])
def test_help_is_complete_but_no_longer_exposes_point_match(language):
    tabs = help_tabs(language)
    combined = "\n".join(title + html for title, html in tabs)

    assert len(tabs) >= 7
    assert "Punkt-Abgleich" not in combined
    assert "Point match" not in combined
    if language == "de":
        assert "Segmentmodus" in combined
        assert "Systemweiter Aufnahme-Hotkey" in combined
    else:
        assert "Segment mode" in combined
        assert "System-wide capture hotkey" in combined


def test_help_rejects_an_unsupported_language():
    with pytest.raises(ValueError):
        help_tabs("fr")


def test_new_registered_language_falls_back_to_english_help(monkeypatch):
    import gui.i18n as i18n

    monkeypatch.setitem(
        i18n._LANGUAGE_BY_CODE,
        "xx",
        LanguageInfo("xx", "Test", None, None),
    )

    assert help_tabs("xx") == help_tabs("en")
