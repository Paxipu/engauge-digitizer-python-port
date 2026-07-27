"""Systemweiter Aufnahme-Hotkey mit sicherem plattformspezifischem Backend.

Qt-Kuerzel sind nur innerhalb der Anwendung aktiv. Unter Windows registriert
dieses Modul deshalb dieselbe Kombination zusaetzlich mit ``RegisterHotKey``.
Dabei wird kein Tastatur-Hook installiert und es werden keine sonstigen
Tastatureingaben beobachtet oder gespeichert.

Andere Plattformen bleiben absichtlich bei einem klar gemeldeten lokalen
Fallback, bis deren jeweilige native Hotkey- und Aufnahme-Portale separat
gebaut und auf dem Zielsystem getestet werden koennen.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import sys
import threading
from typing import Any, Callable

from PyQt6.QtCore import (
    QAbstractNativeEventFilter,
    QCoreApplication,
    QObject,
    QThread,
    Qt,
    pyqtSignal,
    pyqtSlot,
)

from .i18n import tr


CAPTURE_HOTKEY_QT = "Ctrl+Shift+X"
# Kompatibilitaetskonstante fuer bestehende Aufrufer. Neue GUI-Texte muessen
# ``capture_hotkey_text()`` verwenden, damit ein Sprachwechsel live greift.
CAPTURE_HOTKEY_TEXT = "Strg+Umschalt+X"


def capture_hotkey_text() -> str:
    """Liefert die lokalisierte, nur zur Anzeige bestimmte Tastenkombination."""

    return tr("Ctrl+Shift+X")


WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_X = ord("X")

# Anwendungsinterne Kennung im von Microsoft vorgesehenen Bereich
# 0x0000..0xBFFF. Sie muss nur innerhalb dieses Prozesses eindeutig sein.
GLOBAL_HOTKEY_ID = 0x4547
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_WINDOWS_MESSAGE_TYPES = {
    b"windows_dispatcher_MSG",
    b"windows_generic_MSG",
}


@dataclass(frozen=True, slots=True)
class _LocalizedSource:
    """Sprachneutral gespeicherte Textquelle für verschachtelte Parameter."""

    source: str
    parameters: tuple[tuple[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class _MessageSequence:
    """Verkettet literale und lokalisierbare Meldungsteile."""

    parts: tuple[object, ...]


def _localized_source(source: str, /, **parameters: object) -> _LocalizedSource:
    return _LocalizedSource(source, tuple(parameters.items()))


def _message_sequence(*parts: object) -> _MessageSequence:
    return _MessageSequence(parts)


def _render_message_value(value: object) -> object:
    if isinstance(value, _LocalizedSource):
        return _render_message_source(value.source, value.parameters)
    if isinstance(value, _MessageSequence):
        return "".join(str(_render_message_value(part)) for part in value.parts)
    return value


def _render_message_source(
    source: str,
    parameters: tuple[tuple[str, object], ...],
) -> str:
    values = {name: _render_message_value(value) for name, value in parameters}
    return tr(source).format_map(values)


@dataclass(frozen=True, slots=True)
class HotkeyResult:
    """Ergebnis einer Hotkey-Registrierung mit live lokalisierbarer Meldung.

    Die ersten drei Felder bleiben die bisherige API. ``message`` ist weiterhin
    der beim Erzeugen fertige Text. Produktive Ergebnisse speichern zusätzlich
    die englische Textquelle samt Parametern; ``localized_message()`` kann
    denselben konkreten Zustand dadurch nach einem Sprachwechsel neu ausgeben.
    Fremde ältere Drei-Argument-Ergebnisse fallen sicher auf ``message`` zurück.
    """

    active: bool
    supported: bool
    message: str
    message_source: str | None = field(default=None, compare=False)
    message_parameters: tuple[tuple[str, object], ...] = field(
        default=(),
        compare=False,
        repr=False,
    )

    @classmethod
    def from_source(
        cls,
        active: bool,
        supported: bool,
        message_source: str,
        /,
        **message_parameters: object,
    ) -> HotkeyResult:
        """Erzeugt ein Ergebnis aus stabiler Quelle und stabilen Parametern."""

        parameters = tuple(
            (
                name,
                str(value) if isinstance(value, BaseException) else value,
            )
            for name, value in message_parameters.items()
        )
        message = _render_message_source(message_source, parameters)
        return cls(
            active,
            supported,
            message,
            message_source,
            parameters,
        )

    def localized_message(self) -> str:
        """Gibt diese Meldung in der aktuell aktiven Sprache aus."""

        if self.message_source is None:
            return self.message
        try:
            return _render_message_source(
                self.message_source,
                self.message_parameters,
            )
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            # Injizierte Erweiterungen dürfen auch bei fehlerhaften optionalen
            # Metadaten nicht die Oberfläche beschädigen.
            return self.message

    def with_state(
        self,
        *,
        active: bool | None = None,
        supported: bool | None = None,
    ) -> HotkeyResult:
        """Ändert Zustandsflags, ohne die Meldungsmetadaten zu verlieren."""

        return HotkeyResult(
            self.active if active is None else active,
            self.supported if supported is None else supported,
            self.message,
            self.message_source,
            self.message_parameters,
        )


class _WindowsHotkeyApi:
    """Kleine, injizierbare Grenze zur Win32-API."""

    def __init__(self) -> None:
        win_dll = getattr(ctypes, "WinDLL", None)
        if win_dll is None:
            raise OSError(tr("The Windows user interface is unavailable."))
        self._user32 = win_dll("user32", use_last_error=True)
        self._register = self._user32.RegisterHotKey
        self._register.argtypes = (
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        )
        self._register.restype = wintypes.BOOL
        self._unregister = self._user32.UnregisterHotKey
        self._unregister.argtypes = (wintypes.HWND, ctypes.c_int)
        self._unregister.restype = wintypes.BOOL

    def register_hot_key(
        self,
        hwnd: object,
        hotkey_id: int,
        modifiers: int,
        virtual_key: int,
    ) -> bool:
        ctypes.set_last_error(0)
        return bool(self._register(hwnd, hotkey_id, modifiers, virtual_key))

    def unregister_hot_key(self, hwnd: object, hotkey_id: int) -> bool:
        ctypes.set_last_error(0)
        return bool(self._unregister(hwnd, hotkey_id))

    @staticmethod
    def last_error() -> int:
        return int(ctypes.get_last_error())


class _WindowsGlobalHotkeyBackend(QAbstractNativeEventFilter):
    """Registriert und verarbeitet genau einen Win32-Hotkey."""

    def __init__(
        self,
        callback: Callable[[], None],
        *,
        api: Any | None = None,
        application: Any | None = None,
    ) -> None:
        super().__init__()
        self._callback = callback
        self._api = api
        self._application = application
        self._running = False
        self._registration_thread_id: int | None = None
        self._last_result = HotkeyResult.from_source(
            False,
            True,
            "The system-wide hotkey is not active.",
        )

    @property
    def is_active(self) -> bool:
        return self._running

    def start(self) -> HotkeyResult:
        """Installiert den Qt-Filter und registriert die Kombination atomar."""

        if self._running:
            return self._last_result

        application = self._application or QCoreApplication.instance()
        if application is None:
            self._last_result = HotkeyResult.from_source(
                False,
                True,
                "The system-wide hotkey could not be registered without "
                "a running Qt application.",
            )
            return self._last_result

        application_thread = getattr(application, "thread", None)
        if callable(application_thread) and (
            QThread.currentThread() != application_thread()
        ):
            self._last_result = HotkeyResult.from_source(
                False,
                True,
                "The system-wide hotkey must be started in the GUI main thread.",
            )
            return self._last_result

        try:
            api = self._api or _WindowsHotkeyApi()
        except (AttributeError, OSError, RuntimeError) as exc:
            self._last_result = HotkeyResult.from_source(
                False,
                False,
                "Windows hotkey interface unavailable: {error}",
                error=exc,
            )
            return self._last_result

        self._api = api
        try:
            application.installNativeEventFilter(self)
        except (AttributeError, RuntimeError) as exc:
            self._last_result = HotkeyResult.from_source(
                False,
                True,
                "The native event filter could not be installed: {error}",
                error=exc,
            )
            return self._last_result

        try:
            registered = api.register_hot_key(
                None,
                GLOBAL_HOTKEY_ID,
                MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT,
                VK_X,
            )
        except (OSError, RuntimeError) as exc:
            self._remove_filter(application)
            self._last_result = HotkeyResult.from_source(
                False,
                True,
                "The system-wide hotkey could not be registered: {error}. "
                "Capture remains available from File > Capture screen region.",
                error=exc,
            )
            return self._last_result

        if not registered:
            error_code = self._safe_last_error(api)
            self._remove_filter(application)
            reason: object
            if error_code == ERROR_HOTKEY_ALREADY_REGISTERED:
                reason = _localized_source(
                    "The keyboard shortcut is already in use by another "
                    "program or a second Engauge instance."
                )
            else:
                detail = self._windows_error_detail(error_code)
                reason_parts: list[object] = [
                    _localized_source("Windows rejected the registration")
                ]
                if detail:
                    reason_parts.extend((" (", detail, ")"))
                reason_parts.append(".")
                reason = _message_sequence(*reason_parts)
            self._last_result = HotkeyResult.from_source(
                False,
                True,
                "{reason} Capture remains available from File > Capture "
                "screen region. The local shortcut {hotkey} remains "
                "configured, but another global assignment may intercept it.",
                reason=reason,
                hotkey=_localized_source("Ctrl+Shift+X"),
            )
            return self._last_result

        self._application = application
        self._running = True
        self._registration_thread_id = threading.get_ident()
        self._last_result = HotkeyResult.from_source(
            True,
            True,
            "System-wide hotkey active: {hotkey}.",
            hotkey=_localized_source("Ctrl+Shift+X"),
        )
        return self._last_result

    def stop(self) -> HotkeyResult:
        """Gibt Registrierung und Filter im registrierenden Thread frei."""

        if not self._running:
            return self._last_result
        if (
            self._registration_thread_id is not None
            and threading.get_ident() != self._registration_thread_id
        ):
            self._last_result = HotkeyResult.from_source(
                True,
                True,
                "The system-wide hotkey could not be released outside "
                "the GUI main thread.",
            )
            return self._last_result

        api = self._api
        application = self._application
        try:
            released = bool(
                api is not None and api.unregister_hot_key(None, GLOBAL_HOTKEY_ID)
            )
        except (OSError, RuntimeError) as exc:
            self._last_result = HotkeyResult.from_source(
                True,
                True,
                "The system-wide hotkey could not be released: {error}",
                error=exc,
            )
            return self._last_result
        if not released:
            error_code = self._safe_last_error(api)
            detail = self._windows_error_detail(error_code)
            suffix = _message_sequence(" (", detail, ")") if detail else ""
            self._last_result = HotkeyResult.from_source(
                True,
                True,
                "The system-wide hotkey could not be released{detail}.",
                detail=suffix,
            )
            return self._last_result

        self._running = False
        self._registration_thread_id = None
        if application is not None:
            self._remove_filter(application)
        self._last_result = HotkeyResult.from_source(
            False,
            True,
            "The system-wide capture hotkey is disabled.",
        )
        return self._last_result

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt API
        """Filtert ausschliesslich die eigene ``WM_HOTKEY``-Nachricht."""

        # PyQt akzeptiert ``None`` laut Signatur als optionales Ergebnis.
        # Mit einem realen QWidget-Nachrichtenstrom kann dies unter Windows
        # jedoch in QtCore zu einer Zugriffsverletzung fuehren.  Die native
        # qintptr-Ausgabe wird deshalb auf allen Pfaden explizit mit 0 belegt.
        if not self._running or not message:
            return False, 0
        try:
            normalized_type = bytes(event_type)
        except (TypeError, ValueError):
            return False, 0
        if normalized_type not in _WINDOWS_MESSAGE_TYPES:
            return False, 0
        try:
            address = int(message)
            if address <= 0:
                return False, 0
            native_message = wintypes.MSG.from_address(address)
        except (TypeError, ValueError, OSError):
            return False, 0
        if (
            int(native_message.message) != WM_HOTKEY
            or int(native_message.wParam) != GLOBAL_HOTKEY_ID
        ):
            return False, 0

        try:
            self._callback()
        except Exception:
            # Aus einer nativen Ereignisgrenze darf niemals eine Ausnahme in
            # den Windows-/Qt-Dispatcher entweichen (etwa bei QObject-Abbau).
            pass
        return True, 0

    @staticmethod
    def _safe_last_error(api: Any) -> int:
        try:
            return int(api.last_error())
        except (AttributeError, TypeError, ValueError, OSError):
            return 0

    @staticmethod
    def _windows_error_detail(error_code: int) -> object:
        if error_code <= 0:
            return ""
        try:
            return ctypes.FormatError(error_code).strip()
        except (AttributeError, OSError, ValueError):
            return _localized_source("Windows error {code}", code=error_code)

    @classmethod
    def _windows_error_text(cls, error_code: int) -> str:
        """Kompatible Textansicht des intern strukturierten Win32-Details."""

        return str(_render_message_value(cls._windows_error_detail(error_code)))

    def _remove_filter(self, application: Any) -> None:
        try:
            application.removeNativeEventFilter(self)
        except (AttributeError, RuntimeError):
            pass


class GlobalHotkeyService(QObject):
    """Lebenszyklus- und Threadgrenze fuer den systemweiten Hotkey."""

    activated = pyqtSignal()
    status_changed = pyqtSignal(bool, str)
    _dispatch_requested = pyqtSignal(int)
    _stop_requested = pyqtSignal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        backend_factory: Callable[[Callable[[], None], Any], Any] | None = None,
        platform: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._platform = platform or sys.platform
        self._backend_factory = backend_factory
        self._backend: Any | None = None
        self._generation = 0
        self._active = False
        self._status = HotkeyResult.from_source(
            False,
            self._platform == "win32",
            "The system-wide capture hotkey is not active.",
        )
        self._dispatch_requested.connect(
            self._deliver_activation,
            Qt.ConnectionType.QueuedConnection,
        )
        self._stop_requested.connect(
            self._stop_on_owner_thread,
            Qt.ConnectionType.QueuedConnection,
        )

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def status(self) -> HotkeyResult:
        return self._status

    def start(self, application: Any | None = None) -> HotkeyResult:
        """Startet das passende Backend, ohne einen Fehler fatal zu machen."""

        if self._active:
            return self._status

        if self._backend is not None:
            try:
                cleanup_result = self._backend.stop()
            except (AttributeError, OSError, RuntimeError, TypeError) as exc:
                cleanup_result = HotkeyResult.from_source(
                    True,
                    self._platform == "win32",
                    "The previous hotkey registration remained active: {error}",
                    error=exc,
                )
            if isinstance(cleanup_result, HotkeyResult) and cleanup_result.active:
                self._status = cleanup_result.with_state(active=False)
                self.status_changed.emit(
                    False,
                    self._status.localized_message(),
                )
                return self._status
            self._backend = None

        if self._platform != "win32" and self._backend_factory is None:
            self._status = self._unsupported_platform_result()
            self.status_changed.emit(False, self._status.localized_message())
            return self._status

        application = application or QCoreApplication.instance()
        if application is None:
            self._status = HotkeyResult.from_source(
                False,
                self._platform == "win32",
                "The system-wide hotkey requires a running Qt application.",
            )
            self.status_changed.emit(False, self._status.localized_message())
            return self._status

        self._generation += 1
        generation = self._generation

        def request_dispatch() -> None:
            self._dispatch_requested.emit(generation)

        try:
            if self._backend_factory is not None:
                backend = self._backend_factory(request_dispatch, application)
            else:
                backend = _WindowsGlobalHotkeyBackend(
                    request_dispatch,
                    application=application,
                )
            result = backend.start()
        except (AttributeError, OSError, RuntimeError, TypeError) as exc:
            result = HotkeyResult.from_source(
                False,
                self._platform == "win32",
                "The system-wide hotkey could not be started: {error}",
                error=exc,
            )
            backend = None

        if result.active:
            self._backend = backend
            self._active = True
        else:
            if backend is not None:
                try:
                    backend.stop()
                except (AttributeError, OSError, RuntimeError):
                    pass
            self._backend = None
            self._active = False
        self._status = result
        status_message = (
            result.localized_message()
            if isinstance(result, HotkeyResult)
            else result.message
        )
        self.status_changed.emit(result.active, status_message)
        return result

    def stop(self) -> None:
        """Stoppt das Backend; bereits gequeuete Ausloesungen verfallen."""

        try:
            owner_thread = self.thread()
        except RuntimeError:
            return
        if QThread.currentThread() != owner_thread:
            if self._active:
                self._active = False
                self._generation += 1
            try:
                self._stop_requested.emit()
            except RuntimeError:
                pass
            return
        self._stop_on_owner_thread()

    @pyqtSlot()
    def _stop_on_owner_thread(self) -> None:
        """Fuehrt die OS-Freigabe garantiert im QObject-/GUI-Thread aus."""

        backend = self._backend
        if backend is None and not self._active:
            return
        if self._active:
            self._active = False
            self._generation += 1
        release_result: HotkeyResult | None = None
        if backend is not None:
            try:
                candidate = backend.stop()
                if isinstance(candidate, HotkeyResult):
                    release_result = candidate
            except (AttributeError, OSError, RuntimeError, TypeError) as exc:
                release_result = HotkeyResult.from_source(
                    True,
                    self._platform == "win32",
                    "Hotkey release failed: {error}",
                    error=exc,
                )
        if release_result is not None and release_result.active:
            # Ausloesungen sind durch Generation und ``_active`` bereits
            # gesperrt. Das Backend bleibt fuer einen spaeteren Retry erhalten.
            self._backend = backend
            self._status = release_result.with_state(active=False)
        else:
            self._backend = None
            self._status = HotkeyResult.from_source(
                False,
                self._platform == "win32",
                "The system-wide capture hotkey is disabled.",
            )
        self.status_changed.emit(False, self._status.localized_message())

    @pyqtSlot(int)
    def _deliver_activation(self, generation: int) -> None:
        if self._active and generation == self._generation:
            self.activated.emit()

    def _unsupported_platform_result(self) -> HotkeyResult:
        if self._platform == "darwin":
            platform_name = "macOS"
        elif self._platform.startswith("linux"):
            platform_name = "Linux"
        else:
            platform_name = self._platform
        return HotkeyResult.from_source(
            False,
            False,
            "The system-wide capture hotkey is not yet available in this "
            "build on {platform}; the verified native registration is "
            "currently limited to Windows. {hotkey} still works while the "
            "Engauge window is active.",
            platform=platform_name,
            hotkey=_localized_source("Ctrl+Shift+X"),
        )


__all__ = [
    "CAPTURE_HOTKEY_QT",
    "CAPTURE_HOTKEY_TEXT",
    "capture_hotkey_text",
    "GlobalHotkeyService",
    "HotkeyResult",
]
