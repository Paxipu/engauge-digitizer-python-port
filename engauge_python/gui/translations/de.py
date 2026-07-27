"""Vollständiger deutscher Katalog der Python-Oberfläche."""

from __future__ import annotations

from .de_dialogs import CATALOG as DIALOGS
from .de_main_window import CATALOG as MAIN_WINDOW
from .de_runtime import CATALOG as RUNTIME


def _merge_catalogs(*catalogs: dict[str, str]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for catalog in catalogs:
        conflicts = {
            source
            for source in merged.keys() & catalog.keys()
            if merged[source] != catalog[source]
        }
        if conflicts:
            names = ", ".join(sorted(conflicts))
            raise RuntimeError(
                f"Widersprüchliche deutsche Übersetzungsschlüssel: {names}"
            )
        merged.update(catalog)
    return merged


CATALOG = _merge_catalogs(MAIN_WINDOW, DIALOGS, RUNTIME)
