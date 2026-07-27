from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import threading

import pytest
from hypothesis import given, strategies as st

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main as main_module  # noqa: E402
from gui import global_hotkey as global_hotkey_module  # noqa: E402
from gui import main_window as main_window_module  # noqa: E402
from PyQt6.QtCore import QThread  # noqa: E402
from PyQt6.QtTest import QSignalSpy  # noqa: E402
from PyQt6 import QtWidgets, sip  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from gui.global_hotkey import (  # noqa: E402
    CAPTURE_HOTKEY_QT,
    CAPTURE_HOTKEY_TEXT,
    GLOBAL_HOTKEY_ID,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    VK_X,
    WM_HOTKEY,
    GlobalHotkeyService,
    HotkeyResult,
    _WindowsGlobalHotkeyBackend,
    _WindowsHotkeyApi,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


class _FakeApplication:
    def __init__(self) -> None:
        self.installed: list[object] = []
        self.removed: list[object] = []

    def installNativeEventFilter(self, event_filter) -> None:  # noqa: N802
        self.installed.append(event_filter)

    def removeNativeEventFilter(self, event_filter) -> None:  # noqa: N802
        self.removed.append(event_filter)


class _FakeWindowsApi:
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
        self.register_calls: list[tuple[object, int, int, int]] = []
        self.unregister_calls: list[tuple[object, int]] = []

    def register_hot_key(
        self,
        hwnd,
        hotkey_id: int,
        modifiers: int,
        virtual_key: int,
    ) -> bool:
        self.register_calls.append((hwnd, hotkey_id, modifiers, virtual_key))
        return self.register_result

    def unregister_hot_key(self, hwnd, hotkey_id: int) -> bool:
        self.unregister_calls.append((hwnd, hotkey_id))
        return self.unregister_result

    def last_error(self) -> int:
        return self.error_code


def _message(message: int, hotkey_id: int) -> wintypes.MSG:
    native = wintypes.MSG()
    native.message = message
    native.wParam = hotkey_id
    return native


def test_windows_backend_registers_exact_non_repeating_shortcut_and_stops_once():
    api = _FakeWindowsApi()
    application = _FakeApplication()
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=application,
    )

    first = backend.start()
    second = backend.start()

    assert first == HotkeyResult(
        active=True,
        supported=True,
        message=f"Systemweiter Hotkey aktiv: {CAPTURE_HOTKEY_TEXT}.",
    )
    assert second == first
    assert backend.is_active
    assert api.register_calls == [
        (
            None,
            GLOBAL_HOTKEY_ID,
            MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT,
            VK_X,
        )
    ]
    assert application.installed == [backend]

    backend.stop()
    backend.stop()

    assert not backend.is_active
    assert api.unregister_calls == [(None, GLOBAL_HOTKEY_ID)]
    assert application.removed == [backend]


def test_windows_backend_registration_collision_is_nonfatal_and_cleans_filter():
    api = _FakeWindowsApi(register_result=False, error_code=1409)
    application = _FakeApplication()
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=application,
    )

    result = backend.start()

    assert not result.active
    assert result.supported
    assert "bereits" in result.message
    assert "Menüpunkt" in result.message
    assert "abgefangen" in result.message
    assert not backend.is_active
    assert application.installed == [backend]
    assert application.removed == [backend]
    assert api.unregister_calls == []


def test_real_windows_api_registers_and_releases_an_isolated_test_hotkey():
    if os.name != "nt":
        pytest.skip("Win32-Laufzeitpruefung")
    api = _WindowsHotkeyApi()
    test_id = GLOBAL_HOTKEY_ID + 1
    vk_f24 = 0x87

    registered = api.register_hot_key(
        None,
        test_id,
        MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT,
        vk_f24,
    )
    error_code = api.last_error()
    try:
        assert registered, f"RegisterHotKey schlug fehl: {error_code}"
    finally:
        if registered:
            assert api.unregister_hot_key(None, test_id)


def test_real_windows_native_filter_survives_qwidget_message_dispatch():
    """Regression: ``None`` as native result crashed QtCore with widgets.

    The native ABI failure terminates the interpreter, so it must be exercised
    in an isolated child process.  A fake registration API avoids reserving a
    real user shortcut while the Windows message dispatcher itself stays real.
    """

    if os.name != "nt":
        pytest.skip("Win32-/QWidget-Laufzeitpruefung")

    script = textwrap.dedent(
        """
        import ctypes
        from ctypes import wintypes

        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QApplication, QMainWindow

        from gui.global_hotkey import (
            GLOBAL_HOTKEY_ID,
            WM_HOTKEY,
            _WindowsGlobalHotkeyBackend,
        )


        class FakeApi:
            def register_hot_key(self, *_arguments):
                return True

            def unregister_hot_key(self, *_arguments):
                return True

            @staticmethod
            def last_error():
                return 0


        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.PostThreadMessageW.argtypes = (
            wintypes.DWORD,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        user32.PostThreadMessageW.restype = wintypes.BOOL
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD

        application = QApplication([])
        window = QMainWindow()
        window.resize(40, 40)
        window.move(-30_000, -30_000)
        window.show()
        activations = []
        backend = _WindowsGlobalHotkeyBackend(
            lambda: activations.append(True),
            api=FakeApi(),
            application=application,
        )
        assert backend.start().active
        thread_id = kernel32.GetCurrentThreadId()

        def post_hotkey():
            posted = user32.PostThreadMessageW(
                thread_id,
                WM_HOTKEY,
                GLOBAL_HOTKEY_ID,
                (ord("X") << 16) | 0x0006,
            )
            if not posted:
                application.exit(8)

        QTimer.singleShot(50, post_hotkey)
        QTimer.singleShot(400, application.quit)
        exit_code = application.exec()
        backend.stop()
        window.close()
        if exit_code:
            raise SystemExit(exit_code)
        if activations != [True]:
            raise SystemExit(9)
        """
    )
    environment = dict(os.environ)
    environment["QT_QPA_PLATFORM"] = "windows"
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=os.fspath(PROJECT_ROOT),
        env=environment,
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
    )

    assert completed.returncode == 0, (
        f"Kindprozess endete mit {completed.returncode}.\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )


def test_windows_backend_reports_missing_application_wrong_thread_and_api(
    monkeypatch,
):
    class _NoApplication:
        @staticmethod
        def instance():
            return None

    monkeypatch.setattr(
        global_hotkey_module,
        "QCoreApplication",
        _NoApplication,
    )
    missing = _WindowsGlobalHotkeyBackend(lambda: None)
    assert "ohne laufende Qt-Anwendung" in missing.start().message

    wrong_thread_app = _FakeApplication()
    wrong_thread_app.thread = lambda: object()
    wrong_thread = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=_FakeWindowsApi(),
        application=wrong_thread_app,
    )
    assert "GUI-Hauptthread" in wrong_thread.start().message

    def fail_api():
        raise OSError("kein user32")

    monkeypatch.setattr(global_hotkey_module, "_WindowsHotkeyApi", fail_api)
    no_api = _WindowsGlobalHotkeyBackend(
        lambda: None,
        application=_FakeApplication(),
    )
    result = no_api.start()
    assert not result.active
    assert not result.supported
    assert "kein user32" in result.message


def test_windows_backend_handles_filter_and_registration_exceptions():
    class _BrokenApplication(_FakeApplication):
        def installNativeEventFilter(self, event_filter) -> None:  # noqa: N802
            raise RuntimeError("Filter kaputt")

    broken_filter = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=_FakeWindowsApi(),
        application=_BrokenApplication(),
    )
    assert "Filter kaputt" in broken_filter.start().message

    class _BrokenRegisterApi(_FakeWindowsApi):
        def register_hot_key(self, *_arguments) -> bool:
            raise OSError("Registrierung kaputt")

    application = _FakeApplication()
    broken_register = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=_BrokenRegisterApi(),
        application=application,
    )
    result = broken_register.start()
    assert not result.active
    assert "Registrierung kaputt" in result.message
    assert application.removed == [broken_register]


def test_windows_backend_formats_other_errors_and_tolerates_cleanup_failures(
    monkeypatch,
):
    other_error = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=_FakeWindowsApi(register_result=False, error_code=5),
        application=_FakeApplication(),
    )
    assert "Windows hat die Registrierung abgelehnt" in other_error.start().message

    assert _WindowsGlobalHotkeyBackend._windows_error_text(0) == ""
    monkeypatch.setattr(
        global_hotkey_module.ctypes,
        "FormatError",
        lambda _code: (_ for _ in ()).throw(ValueError("kaputt")),
    )
    assert _WindowsGlobalHotkeyBackend._windows_error_text(999) == "Windows-Fehler 999"

    class _BrokenCleanupApi(_FakeWindowsApi):
        def unregister_hot_key(self, *_arguments) -> bool:
            raise OSError("bereits weg")

    class _BrokenRemoveApplication(_FakeApplication):
        def removeNativeEventFilter(self, _event_filter) -> None:  # noqa: N802
            raise RuntimeError("Qt bereits weg")

    cleanup = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=_BrokenCleanupApi(),
        application=_BrokenRemoveApplication(),
    )
    assert cleanup.start().active
    assert cleanup.stop().active
    assert cleanup.is_active


def test_windows_backend_keeps_registration_when_unregister_fails():
    api = _FakeWindowsApi(unregister_result=False, error_code=5)
    application = _FakeApplication()
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=application,
    )
    assert backend.start().active

    failed = backend.stop()

    assert failed.active
    assert "freigegeben" in failed.message
    assert backend.is_active
    assert application.removed == []

    api.unregister_result = True
    released = backend.stop()
    assert not released.active
    assert not backend.is_active
    assert application.removed == [backend]


def test_windows_backend_refuses_unregister_from_foreign_thread():
    api = _FakeWindowsApi()
    application = _FakeApplication()
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=api,
        application=application,
    )
    assert backend.start().active
    results: list[HotkeyResult] = []

    worker = threading.Thread(target=lambda: results.append(backend.stop()))
    worker.start()
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert results and results[0].active
    assert "GUI-Hauptthread" in results[0].message
    assert api.unregister_calls == []
    assert backend.is_active
    assert not backend.stop().active


def test_windows_backend_dispatches_only_its_own_registered_message():
    api = _FakeWindowsApi()
    application = _FakeApplication()
    activations: list[str] = []
    backend = _WindowsGlobalHotkeyBackend(
        lambda: activations.append("capture"),
        api=api,
        application=application,
    )
    assert backend.start().active

    wrong_type = _message(WM_HOTKEY, GLOBAL_HOTKEY_ID)
    wrong_message = _message(WM_HOTKEY + 1, GLOBAL_HOTKEY_ID)
    wrong_id = _message(WM_HOTKEY, GLOBAL_HOTKEY_ID + 1)
    correct = _message(WM_HOTKEY, GLOBAL_HOTKEY_ID)

    assert backend.nativeEventFilter(
        b"xcb_generic_event_t", ctypes.addressof(wrong_type)
    ) == (False, 0)
    assert backend.nativeEventFilter(
        b"windows_dispatcher_MSG", ctypes.addressof(wrong_message)
    ) == (False, 0)
    assert backend.nativeEventFilter(
        b"windows_dispatcher_MSG", ctypes.addressof(wrong_id)
    ) == (False, 0)
    assert backend.nativeEventFilter(b"windows_dispatcher_MSG", 0) == (False, 0)
    assert activations == []

    assert backend.nativeEventFilter(
        b"windows_dispatcher_MSG", ctypes.addressof(correct)
    ) == (True, 0)
    assert activations == ["capture"]

    backend.stop()
    assert backend.nativeEventFilter(
        b"windows_dispatcher_MSG", ctypes.addressof(correct)
    ) == (False, 0)
    assert activations == ["capture"]


def test_windows_filter_contains_callback_failures_at_native_boundary():
    backend = _WindowsGlobalHotkeyBackend(
        lambda: (_ for _ in ()).throw(RuntimeError("QObject geloescht")),
        api=_FakeWindowsApi(),
        application=_FakeApplication(),
    )
    assert backend.start().active
    correct = _message(WM_HOTKEY, GLOBAL_HOTKEY_ID)

    assert backend.nativeEventFilter(
        b"windows_dispatcher_MSG",
        ctypes.addressof(correct),
    ) == (True, 0)
    assert backend.stop().active is False


def test_windows_filter_rejects_malformed_wrapper_objects():
    backend = _WindowsGlobalHotkeyBackend(
        lambda: None,
        api=_FakeWindowsApi(),
        application=_FakeApplication(),
    )
    assert backend.start().active

    class _BadEventType:
        def __bytes__(self):
            raise ValueError("ungueltig")

    class _BadPointer:
        def __int__(self):
            raise TypeError("ungueltig")

    assert backend.nativeEventFilter(_BadEventType(), 1) == (False, 0)
    assert backend.nativeEventFilter(b"windows_dispatcher_MSG", -1) == (
        False,
        0,
    )
    assert backend.nativeEventFilter(b"windows_dispatcher_MSG", _BadPointer()) == (
        False,
        0,
    )
    assert _WindowsGlobalHotkeyBackend._safe_last_error(object()) == 0
    backend.stop()


@given(
    event_type=st.sampled_from(
        [
            b"windows_dispatcher_MSG",
            b"windows_generic_MSG",
            b"xcb_generic_event_t",
            b"",
        ]
    ),
    message_code=st.integers(min_value=0, max_value=0xFFFF),
    hotkey_id=st.integers(min_value=0, max_value=0xBFFF),
)
def test_windows_filter_property_accepts_only_exact_hotkey(
    event_type: bytes,
    message_code: int,
    hotkey_id: int,
) -> None:
    activations: list[None] = []
    backend = _WindowsGlobalHotkeyBackend(
        lambda: activations.append(None),
        api=_FakeWindowsApi(),
        application=_FakeApplication(),
    )
    assert backend.start().active
    native = _message(message_code, hotkey_id)

    handled, result = backend.nativeEventFilter(
        event_type,
        ctypes.addressof(native),
    )

    expected = (
        event_type in {b"windows_dispatcher_MSG", b"windows_generic_MSG"}
        and message_code == WM_HOTKEY
        and hotkey_id == GLOBAL_HOTKEY_ID
    )
    assert handled is expected
    assert result == 0
    assert len(activations) == int(expected)
    backend.stop()


class _FakeBackend:
    def __init__(
        self,
        callback,
        application,
        *,
        result: HotkeyResult | None = None,
    ) -> None:
        self.callback = callback
        self.application = application
        self.result = result or HotkeyResult(True, True, "aktiv")
        self.start_count = 0
        self.stop_count = 0

    def start(self) -> HotkeyResult:
        self.start_count += 1
        return self.result

    def stop(self) -> None:
        self.stop_count += 1

    def fire(self) -> None:
        self.callback()


def test_service_delivers_backend_callback_on_qt_thread(app):
    created: list[_FakeBackend] = []

    def factory(callback, application):
        backend = _FakeBackend(callback, application)
        created.append(backend)
        return backend

    service = GlobalHotkeyService(
        backend_factory=factory,
        platform="win32",
    )
    spy = QSignalSpy(service.activated)
    delivery_threads: list[QThread] = []
    service.activated.connect(lambda: delivery_threads.append(QThread.currentThread()))

    assert service.start(app).active
    worker = threading.Thread(target=created[0].fire)
    worker.start()
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert spy.wait(1000)
    assert len(spy) == 1
    assert delivery_threads == [app.thread()]
    service.stop()


def test_service_drops_queued_activation_after_stop(app):
    created: list[_FakeBackend] = []

    def factory(callback, application):
        backend = _FakeBackend(callback, application)
        created.append(backend)
        return backend

    service = GlobalHotkeyService(
        backend_factory=factory,
        platform="win32",
    )
    spy = QSignalSpy(service.activated)
    assert service.start(app).active

    created[0].fire()
    service.stop()
    app.processEvents()

    assert len(spy) == 0
    assert created[0].stop_count == 1
    service.stop()
    assert created[0].stop_count == 1


def test_service_marshals_foreign_thread_stop_to_owner_thread(app):
    stop_threads: list[QThread] = []
    created: list[_FakeBackend] = []

    class _ThreadRecordingBackend(_FakeBackend):
        def stop(self) -> HotkeyResult:
            self.stop_count += 1
            stop_threads.append(QThread.currentThread())
            return HotkeyResult(False, True, "deaktiviert")

    def factory(callback, application):
        backend = _ThreadRecordingBackend(callback, application)
        created.append(backend)
        return backend

    service = GlobalHotkeyService(
        backend_factory=factory,
        platform="win32",
    )
    assert service.start(app).active

    worker = threading.Thread(target=service.stop)
    worker.start()
    worker.join(timeout=2)
    assert not worker.is_alive()
    assert not service.is_active

    app.processEvents()

    assert created[0].stop_count == 1
    assert stop_threads == [app.thread()]


def test_service_retains_failed_release_for_a_later_retry(app):
    created: list[_FakeBackend] = []

    class _RetryBackend(_FakeBackend):
        def stop(self) -> HotkeyResult:
            self.stop_count += 1
            if self.stop_count == 1:
                return HotkeyResult(
                    True,
                    True,
                    "Windows-Freigabe vorlaeufig fehlgeschlagen.",
                )
            return HotkeyResult(False, True, "freigegeben")

    def factory(callback, application):
        backend = _RetryBackend(callback, application)
        created.append(backend)
        return backend

    service = GlobalHotkeyService(
        backend_factory=factory,
        platform="win32",
    )
    assert service.start(app).active

    service.stop()
    assert not service.is_active
    assert "fehlgeschlagen" in service.status.message

    service.stop()
    assert created[0].stop_count == 2
    assert "deaktiviert" in service.status.message


def test_service_stop_is_safe_after_qobject_was_already_deleted():
    service = GlobalHotkeyService(platform="win32")
    sip.delete(service)

    service.stop()


def test_service_is_idempotent_and_reports_unsupported_platform(app):
    created: list[_FakeBackend] = []

    def factory(callback, application):
        backend = _FakeBackend(callback, application)
        created.append(backend)
        return backend

    service = GlobalHotkeyService(
        backend_factory=factory,
        platform="win32",
    )
    first = service.start(app)
    second = service.start(app)

    assert first == second
    assert service.is_active
    assert len(created) == 1
    assert created[0].start_count == 1
    service.stop()

    unsupported = GlobalHotkeyService(platform="linux")
    result = unsupported.start(app)
    assert not result.active
    assert not result.supported
    assert "Windows" in result.message
    assert not unsupported.is_active


def test_service_covers_default_backend_failures_and_platform_messages(
    app,
    monkeypatch,
):
    created: list[_FakeBackend] = []

    def default_backend(callback, *, application):
        backend = _FakeBackend(callback, application)
        created.append(backend)
        return backend

    monkeypatch.setattr(
        global_hotkey_module,
        "_WindowsGlobalHotkeyBackend",
        default_backend,
    )
    service = GlobalHotkeyService(platform="win32")
    assert service.start(app).active
    assert service.status.active
    service.stop()

    class _NoApplication:
        @staticmethod
        def instance():
            return None

    monkeypatch.setattr(
        global_hotkey_module,
        "QCoreApplication",
        _NoApplication,
    )
    without_app = GlobalHotkeyService(platform="win32")
    assert "laufende Qt-Anwendung" in without_app.start().message

    for platform, expected in (
        ("darwin", "macOS"),
        ("linux-wayland", "Linux"),
        ("freebsd", "freebsd"),
    ):
        result = GlobalHotkeyService(platform=platform).start(app)
        assert expected in result.message


def test_service_handles_backend_start_stop_and_inactive_result_errors(app):
    def raising_factory(_callback, _application):
        raise RuntimeError("Backend kaputt")

    failed = GlobalHotkeyService(
        backend_factory=raising_factory,
        platform="win32",
    )
    result = failed.start(app)
    assert not result.active
    assert "Backend kaputt" in result.message

    class _FailingBackend(_FakeBackend):
        def stop(self) -> None:
            self.stop_count += 1
            raise RuntimeError("Stop kaputt")

    inactive_created: list[_FailingBackend] = []

    def inactive_factory(callback, application):
        backend = _FailingBackend(
            callback,
            application,
            result=HotkeyResult(False, True, "nicht aktiv"),
        )
        inactive_created.append(backend)
        return backend

    inactive = GlobalHotkeyService(
        backend_factory=inactive_factory,
        platform="win32",
    )
    assert not inactive.start(app).active
    assert inactive_created[0].stop_count == 1

    active_created: list[_FailingBackend] = []

    def active_factory(callback, application):
        backend = _FailingBackend(callback, application)
        active_created.append(backend)
        return backend

    active = GlobalHotkeyService(
        backend_factory=active_factory,
        platform="win32",
    )
    assert active.start(app).active
    active.stop()
    assert active_created[0].stop_count == 1
    assert not active.is_active


def test_capture_hotkey_labels_remain_consistent():
    assert CAPTURE_HOTKEY_QT == "Ctrl+Shift+X"
    assert CAPTURE_HOTKEY_TEXT == "Strg+Umschalt+X"


def test_run_gui_owns_global_hotkey_lifecycle(monkeypatch):
    class _Signal:
        def __init__(self) -> None:
            self.callbacks: list[object] = []

        def connect(self, callback) -> None:
            self.callbacks.append(callback)

        def emit(self) -> None:
            for callback in tuple(self.callbacks):
                callback()

    class _Application:
        instance: "_Application | None" = None

        def __init__(self, _arguments) -> None:
            type(self).instance = self
            self.aboutToQuit = _Signal()

        def setApplicationName(self, _name: str) -> None:  # noqa: N802
            pass

        def setOrganizationName(self, _name: str) -> None:  # noqa: N802
            pass

        def exec(self) -> int:
            self.aboutToQuit.emit()
            return 23

    class _Window:
        instance: "_Window | None" = None

        def __init__(self, **kwargs) -> None:
            type(self).instance = self
            self.init_kwargs = kwargs
            self.shown = False
            self.start_count = 0
            self.stop_count = 0

        def show(self) -> None:
            self.shown = True

        def start_global_capture_hotkey(self) -> HotkeyResult:
            self.start_count += 1
            return HotkeyResult(True, True, "aktiv")

        def stop_global_capture_hotkey(self) -> None:
            self.stop_count += 1

    monkeypatch.setattr(QtWidgets, "QApplication", _Application)
    monkeypatch.setattr(main_window_module, "MainWindow", _Window)

    assert main_module.run_gui() == 23
    assert _Window.instance is not None
    assert set(_Window.instance.init_kwargs) == {
        "preferences",
        "language_controller",
    }
    assert (
        _Window.instance.init_kwargs["language_controller"].current_language
        == _Window.instance.init_kwargs["preferences"].ui_language()
    )
    assert _Window.instance.shown
    assert _Window.instance.start_count == 1
    assert _Window.instance.stop_count == 2
