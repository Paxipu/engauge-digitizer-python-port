"""Kleine, erweiterbare Laufzeitlokalisierung für die Python-Oberfläche.

Englische Texte sind die kanonischen Quelltexte. Ein Sprachmodul übersetzt
diese Texte in die gewählte Zielsprache. Die anwendungseigenen Übersetzungen
benötigen dadurch weder binäre ``.qm``-Dateien noch ein zusätzliches
Build-Werkzeug; ein weiterer Katalog besteht aus einem normalen Python-Mapping
und einem Registry-Eintrag. Für Qt-eigene Standardtexte wird der mit PyQt
ausgelieferte Basiskatalog verwendet.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from string import Formatter
from types import MappingProxyType
from typing import Mapping

from PyQt6 import sip
from PyQt6.QtCore import (
    QCoreApplication,
    QLibraryInfo,
    QObject,
    QTranslator,
    pyqtSignal,
)


DEFAULT_LANGUAGE = "de"


@dataclass(frozen=True, slots=True)
class LanguageInfo:
    """Metadaten einer auswählbaren Oberflächensprache."""

    code: str
    native_name: str
    catalog_module: str | None
    qt_locale: str | None


_LANGUAGES = (
    LanguageInfo("de", "Deutsch", "gui.translations.de", "de"),
    LanguageInfo("en", "English", None, None),
)
_LANGUAGE_BY_CODE = {item.code: item for item in _LANGUAGES}
_EMPTY_CATALOG: Mapping[str, str] = MappingProxyType({})
_CATALOG_CACHE: dict[str, Mapping[str, str]] = {"en": _EMPTY_CATALOG}
_current_language = DEFAULT_LANGUAGE
_qt_translator: QTranslator | None = None
_qt_translator_language: str | None = None
_FORMATTER = Formatter()


def available_languages() -> tuple[LanguageInfo, ...]:
    """Liefert die stabil sortierten, in diesem Build verfügbaren Sprachen."""

    return _LANGUAGES


def normalize_language_code(value: object) -> str | None:
    """Normalisiert unterstützte Sprach- und Regionscodes.

    Unbekannte oder typfalsche Werte liefern ``None``. Dadurch kann der
    Einstellungs-Wrapper bei beschädigten oder zukünftigen Werten sicher auf
    die Standardsprache zurückfallen, ohne den gespeicherten Wert zu löschen.
    """

    if not isinstance(value, str):
        return None
    normalized = value.strip().casefold().replace("-", "_")
    if not normalized:
        return None
    if normalized in _LANGUAGE_BY_CODE:
        return normalized
    primary = normalized.split("_", 1)[0]
    return primary if primary in _LANGUAGE_BY_CODE else None


def catalog_for(code: str) -> Mapping[str, str]:
    """Lädt den schreibgeschützten Katalog eines gültigen Sprachcodes."""

    canonical = normalize_language_code(code)
    if canonical is None:
        raise ValueError(f"Nicht unterstützte Oberflächensprache: {code!r}")
    cached = _CATALOG_CACHE.get(canonical)
    if cached is not None:
        return cached
    module_name = _LANGUAGE_BY_CODE[canonical].catalog_module
    if module_name is None:
        catalog = _EMPTY_CATALOG
    else:
        module = import_module(module_name)
        raw_catalog = getattr(module, "CATALOG", None)
        if not isinstance(raw_catalog, dict):
            raise RuntimeError(
                f"Sprachkatalog {module_name!r} enthält kein CATALOG-Dictionary."
            )
        if not all(
            isinstance(source, str) and isinstance(target, str)
            for source, target in raw_catalog.items()
        ):
            raise RuntimeError(
                f"Sprachkatalog {module_name!r} enthält ungültige Einträge."
            )
        for source, target in raw_catalog.items():
            try:
                source_fields = Counter(
                    (field, conversion, format_spec)
                    for _literal, field, format_spec, conversion in _FORMATTER.parse(
                        source
                    )
                    if field is not None
                )
                target_fields = Counter(
                    (field, conversion, format_spec)
                    for _, field, format_spec, conversion in _FORMATTER.parse(target)
                    if field is not None
                )
            except ValueError as exc:
                raise RuntimeError(
                    f"Sprachkatalog {module_name!r} enthält ungültige "
                    f"Platzhalter in {source!r}."
                ) from exc
            if source_fields != target_fields:
                raise RuntimeError(
                    f"Sprachkatalog {module_name!r} verändert die "
                    f"Platzhalter in {source!r}."
                )
        catalog = MappingProxyType(dict(raw_catalog))
    _CATALOG_CACHE[canonical] = catalog
    return catalog


def current_language() -> str:
    """Liefert den aktuell prozessweit verwendeten Sprachcode."""

    return _current_language


def set_language(code: str) -> bool:
    """Aktiviert eine unterstützte Sprache und meldet eine echte Änderung."""

    canonical = normalize_language_code(code)
    if canonical is None:
        raise ValueError(f"Nicht unterstützte Oberflächensprache: {code!r}")
    # Katalogfehler müssen auftreten, bevor der bisherige Zustand verändert
    # wird. So bleibt die Oberfläche bei defekten Erweiterungskatalogen stabil.
    catalog_for(canonical)
    # Funktionslokaler Import vermeidet den Modulzyklus: ``diagnostics`` nutzt
    # seinerseits ``current_language`` und ``normalize_language_code``. Auch
    # sämtliche strukturierten Backend-Diagnosen werden vorab validiert, damit
    # ein unvollständiges Sprachpaket nicht erst in einem Fehlerdialog auffällt.
    from .diagnostics import validate_diagnostic_catalog

    validate_diagnostic_catalog(canonical)
    _apply_qt_translation(canonical)
    global _current_language
    if canonical == _current_language:
        return False
    _current_language = canonical
    return True


def _apply_qt_translation(language: str) -> None:
    """Übersetzt Qt-eigene Standardtexte wie Cancel, Close und Save."""

    application = QCoreApplication.instance()
    if application is None:
        return
    global _qt_translator, _qt_translator_language
    translator_is_alive = _qt_translator is not None and not sip.isdeleted(
        _qt_translator
    )
    if not translator_is_alive:
        # QApplication besitzt installierte Übersetzer auf der C++-Seite.
        # Wird die Anwendung beendet (beispielsweise zwischen getrennten
        # GUI-Tests), kann der Python-Wrapper deshalb noch existieren, obwohl
        # sein C++-Objekt bereits freigegeben wurde.
        _qt_translator = None
        _qt_translator_language = None
    wanted_locale = _LANGUAGE_BY_CODE[language].qt_locale
    if (
        wanted_locale is not None
        and translator_is_alive
        and _qt_translator_language == language
    ):
        return
    if _qt_translator is not None:
        try:
            application.removeTranslator(_qt_translator)
        except RuntimeError:
            # Defensive Absicherung für einen QApplication-Wechsel zwischen
            # Lebensdauerprüfung und Aufruf.
            pass
        _qt_translator = None
        _qt_translator_language = None
    if wanted_locale is None:
        return
    translations_path = Path(
        QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    )
    translator = QTranslator()
    if translator.load(str(translations_path / f"qtbase_{wanted_locale}.qm")):
        application.installTranslator(translator)
        _qt_translator = translator
        _qt_translator_language = language


def tr(source: str, /, **values: object) -> str:
    """Übersetzt einen englischen Quelltext und setzt benannte Platzhalter."""

    translated = catalog_for(_current_language).get(source, source)
    return translated.format_map(values) if values else translated


class LanguageController(QObject):
    """Qt-Signalgrenze für eine atomare, live wirksame Sprachumschaltung."""

    language_changed = pyqtSignal(str)

    def __init__(self, language: str = DEFAULT_LANGUAGE, parent=None) -> None:
        super().__init__(parent)
        canonical = normalize_language_code(language)
        if canonical is None:
            canonical = DEFAULT_LANGUAGE
        set_language(canonical)
        self._current_language = canonical

    @property
    def current_language(self) -> str:
        return self._current_language

    def set_language(self, code: str) -> bool:
        canonical = normalize_language_code(code)
        if canonical is None:
            raise ValueError(f"Nicht unterstützte Oberflächensprache: {code!r}")
        controller_changed = canonical != self._current_language
        process_changed = set_language(canonical)
        if not controller_changed and not process_changed:
            return False
        self._current_language = canonical
        self.language_changed.emit(canonical)
        return True


__all__ = [
    "DEFAULT_LANGUAGE",
    "LanguageController",
    "LanguageInfo",
    "available_languages",
    "catalog_for",
    "current_language",
    "normalize_language_code",
    "set_language",
    "tr",
]
