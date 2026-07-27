from __future__ import annotations

import os

from hypothesis import given, strategies as st
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from gui.global_hotkey import (  # noqa: E402
    ERROR_HOTKEY_ALREADY_REGISTERED,
    GlobalHotkeyService,
    HotkeyResult,
    _WindowsGlobalHotkeyBackend,
)
from gui.i18n import set_language  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def german_language():
    set_language("de")
    yield
    set_language("de")


class _Application:
    def __init__(self) -> None:
        self.installed: list[object] = []
        self.removed: list[object] = []

    def installNativeEventFilter(self, event_filter) -> None:  # noqa: N802
        self.installed.append(event_filter)

    def removeNativeEventFilter(self, event_filter) -> None:  # noqa: N802
        self.removed.append(event_filter)


class _Api:
    def __init__(
        self,
        *,
        register_result: bool = True,
        unregister_result: bool = True,
        error_code: int = 0,
    ) -> None:
        self.register_result = register_result
        self.unregister_result = unregister_result
        self.error_code = error_code
        self.register_count = 0
        self.unregister_count = 0

    def register_hot_key(self, *_arguments) -> bool:
        self.register_count += 1
        return self.register_result

    def unregister_hot_key(self, *_arguments) -> bool:
        self.unregister_count += 1
        return self.unregister_result

    def last_error(self) -> int:
        return self.error_code


def _assert_structured(result: HotkeyResult) -> None:
    assert result.message_source
    assert isinstance(result.message_parameters, tuple)


def test_legacy_three_argument_result_falls_back_to_original_text():
    result = HotkeyResult(False, True, "Fremder unveränderlicher Text")

    assert result == HotkeyResult(False, True, "Fremder unveränderlicher Text")
    assert result.message_source is None
    assert result.message_parameters == ()

    set_language("en")
    assert result.localized_message() == "Fremder unveränderlicher Text"
    set_language("de")
    assert result.localized_message() == "Fremder unveränderlicher Text"


@given(st.text(max_size=512))
def test_legacy_fallback_preserves_arbitrary_unicode_message(message):
    result = HotkeyResult(False, False, message)

    set_language("en")
    assert result.localized_message() == message
    set_language("de")
    assert result.localized_message() == message


def test_structured_result_renders_current_language_without_mutating_snapshot():
    result = HotkeyResult.from_source(
        False,
        True,
        "The system-wide hotkey could not be started: {error}",
        error="Win32 87",
    )

    assert result.message == (
        "Systemweiter Hotkey konnte nicht gestartet werden: Win32 87"
    )
    assert result.message_source == (
        "The system-wide hotkey could not be started: {error}"
    )
    assert result.message_parameters == (("error", "Win32 87"),)

    set_language("en")
    assert result.localized_message() == (
        "The system-wide hotkey could not be started: Win32 87"
    )
    assert result.message == (
        "Systemweiter Hotkey konnte nicht gestartet werden: Win32 87"
    )


def test_malformed_injected_metadata_falls_back_without_raising():
    malformed_results = (
        HotkeyResult(
            False,
            True,
            "safe legacy fallback",
            "Missing parameter: {detail}",
        ),
        HotkeyResult(
            False,
            True,
            "safe legacy fallback",
            123,  # type: ignore[arg-type]
        ),
    )

    set_language("en")
    assert all(
        result.localized_message() == "safe legacy fallback"
        for result in malformed_results
    )


def test_collision_keeps_reason_shortcut_and_fallback_after_live_switch():
    api = _Api(
        register_result=False,
        error_code=ERROR_HOTKEY_ALREADY_REGISTERED,
    )
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=_Application(),
    )

    result = backend.start()
    _assert_structured(result)
    assert "bereits durch ein anderes Programm" in result.localized_message()
    assert "Menüpunkt Datei" in result.localized_message()
    assert "Strg+Umschalt+X" in result.localized_message()
    assert "abgefangen" in result.localized_message()

    set_language("en")
    english = result.localized_message()

    assert "already in use by another program" in english
    assert "File > Capture screen region" in english
    assert "Ctrl+Shift+X" in english
    assert "intercept it" in english
    assert api.register_count == 1


@pytest.mark.parametrize(
    ("build_backend", "german_detail", "english_detail"),
    [
        (
            lambda: _WindowsGlobalHotkeyBackend(lambda: None),
            "ohne laufende Qt-Anwendung",
            "without a running Qt application",
        ),
        (
            lambda: _WindowsGlobalHotkeyBackend(
                lambda: None,
                api=_Api(),
                application=type(
                    "WrongThreadApplication",
                    (_Application,),
                    {"thread": lambda _self: object()},
                )(),
            ),
            "GUI-Hauptthread",
            "GUI main thread",
        ),
    ],
)
def test_start_preconditions_keep_structured_thread_details(
    monkeypatch,
    build_backend,
    german_detail,
    english_detail,
):
    if "laufende Qt-Anwendung" in german_detail:
        monkeypatch.setattr(
            "gui.global_hotkey.QCoreApplication.instance",
            lambda: None,
        )

    result = build_backend().start()

    _assert_structured(result)
    assert german_detail in result.localized_message()
    set_language("en")
    assert english_detail in result.localized_message()


def test_win32_registration_detail_survives_live_switch(monkeypatch):
    monkeypatch.setattr(
        _WindowsGlobalHotkeyBackend,
        "_windows_error_detail",
        staticmethod(lambda _code: "Access denied (5)"),
    )
    api = _Api(register_result=False, error_code=5)
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=_Application(),
    )

    result = backend.start()
    _assert_structured(result)
    assert "Windows hat die Registrierung abgelehnt (Access denied (5))." in (
        result.localized_message()
    )

    set_language("en")
    assert "Windows rejected the registration (Access denied (5))." in (
        result.localized_message()
    )
    assert api.register_count == 1


def test_win32_fallback_error_detail_is_retranslated(monkeypatch):
    monkeypatch.setattr(
        "gui.global_hotkey.ctypes.FormatError",
        lambda _code: (_ for _ in ()).throw(ValueError("unavailable")),
    )
    api = _Api(register_result=False, error_code=999)
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=_Application(),
    )

    result = backend.start()

    assert "Windows-Fehler 999" in result.localized_message()
    set_language("en")
    assert "Windows error 999" in result.localized_message()
    assert api.register_count == 1


@pytest.mark.parametrize("release_mode", ["wrong_thread", "exception", "rejected"])
def test_release_failures_keep_specific_details_after_live_switch(
    monkeypatch,
    release_mode,
):
    class ReleaseApi(_Api):
        def unregister_hot_key(self, *_arguments) -> bool:
            self.unregister_count += 1
            if release_mode == "exception":
                raise OSError("Release detail 170")
            return release_mode != "rejected"

    api = ReleaseApi(error_code=5)
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=_Application(),
    )
    assert backend.start().active

    if release_mode == "wrong_thread":
        monkeypatch.setattr("gui.global_hotkey.threading.get_ident", lambda: -1)
    elif release_mode == "rejected":
        monkeypatch.setattr(
            _WindowsGlobalHotkeyBackend,
            "_windows_error_detail",
            staticmethod(lambda _code: "Release detail 5"),
        )

    result = backend.stop()

    _assert_structured(result)
    german = result.localized_message()
    if release_mode == "wrong_thread":
        assert "außerhalb des GUI-Hauptthreads" in german
    else:
        assert "Release detail" in german

    set_language("en")
    english = result.localized_message()
    if release_mode == "wrong_thread":
        assert "outside the GUI main thread" in english
    else:
        assert "Release detail" in english


def test_platform_fallback_keeps_platform_and_shortcut_after_live_switch(app):
    service = GlobalHotkeyService(platform="linux")

    result = service.start(app)

    _assert_structured(result)
    assert "Linux" in result.localized_message()
    assert "Strg+Umschalt+X" in result.localized_message()

    set_language("en")
    assert "Linux" in result.localized_message()
    assert "Ctrl+Shift+X" in result.localized_message()


def test_service_delegation_preserves_backend_metadata_without_reregistering(app):
    backend_result = HotkeyResult.from_source(
        False,
        True,
        "The system-wide hotkey could not be started: {error}",
        error="delegated Win32 detail",
    )

    class Backend:
        def __init__(self) -> None:
            self.start_count = 0
            self.stop_count = 0

        def start(self) -> HotkeyResult:
            self.start_count += 1
            return backend_result

        def stop(self) -> HotkeyResult:
            self.stop_count += 1
            return HotkeyResult.from_source(
                False,
                True,
                "The system-wide capture hotkey is disabled.",
            )

    backend = Backend()
    service = GlobalHotkeyService(
        platform="win32",
        backend_factory=lambda _callback, _application: backend,
    )

    result = service.start(app)

    assert result is backend_result
    _assert_structured(service.status)
    assert "delegated Win32 detail" in service.status.localized_message()
    set_language("en")
    assert service.status.localized_message() == (
        "The system-wide hotkey could not be started: delegated Win32 detail"
    )
    assert backend.start_count == 1


def test_service_cleanup_wrapper_preserves_structured_release_detail(app):
    release_result = HotkeyResult.from_source(
        True,
        True,
        "Hotkey release failed: {error}",
        error="backend release detail",
    )

    class Backend:
        def stop(self) -> HotkeyResult:
            return release_result

    service = GlobalHotkeyService(
        platform="win32",
        backend_factory=lambda _callback, _application: Backend(),
    )
    service._backend = Backend()

    result = service.start(app)

    assert not result.active
    _assert_structured(result)
    assert "backend release detail" in result.localized_message()
    set_language("en")
    assert result.localized_message() == (
        "Hotkey release failed: backend release detail"
    )


def test_service_stop_wrapper_preserves_structured_release_detail(app):
    class Backend:
        def __init__(self) -> None:
            self.start_count = 0

        def start(self) -> HotkeyResult:
            self.start_count += 1
            return HotkeyResult.from_source(
                True,
                True,
                "System-wide hotkey active: {hotkey}.",
                hotkey="Ctrl+Shift+X",
            )

        def stop(self) -> HotkeyResult:
            return HotkeyResult.from_source(
                True,
                True,
                "Hotkey release failed: {error}",
                error="service stop detail",
            )

    backend = Backend()
    service = GlobalHotkeyService(
        platform="win32",
        backend_factory=lambda _callback, _application: backend,
    )
    assert service.start(app).active

    service.stop()

    assert not service.status.active
    _assert_structured(service.status)
    assert "service stop detail" in service.status.localized_message()
    set_language("en")
    assert service.status.localized_message() == (
        "Hotkey release failed: service stop detail"
    )
    assert backend.start_count == 1


def test_service_keeps_unknown_injected_legacy_release_text(app):
    class LegacyBackend:
        def stop(self) -> HotkeyResult:
            return HotkeyResult(True, True, "legacy backend detail")

    service = GlobalHotkeyService(
        platform="win32",
        backend_factory=lambda _callback, _application: LegacyBackend(),
    )
    service._backend = LegacyBackend()

    result = service.start(app)

    assert not result.active
    assert result.message_source is None
    set_language("en")
    assert result.localized_message() == "legacy backend detail"
