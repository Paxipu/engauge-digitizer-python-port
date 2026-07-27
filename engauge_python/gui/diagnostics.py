"""Localize structured diagnostics at the GUI boundary.

Core algorithms and file I/O deliberately keep their established German
exception strings so command-line behavior and serialized compatibility stay
unchanged.  The GUI calls :func:`localize_diagnostic` only when it presents
such an exception to a user.

Rules are complete, anchored templates and are scoped to an explicit
:class:`DiagnosticDomain`.  This prevents accidental word-by-word translation
of third-party or otherwise unknown errors.  Captured values are copied
verbatim, and unknown messages are returned without any modification.

To add diagnostics for another UI language, create
``gui.diagnostic_translations.<language>`` with a ``RULES`` mapping matching
the structure of the English catalog.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from importlib import import_module
import re
from string import Formatter
from threading import RLock
from types import MappingProxyType, ModuleType
from typing import Mapping

from gui.i18n import current_language, normalize_language_code


class DiagnosticDomain(str, Enum):
    """Subsystem that emitted a diagnostic presented by the GUI."""

    CURVE_ANALYZER = "curve_analyzer"
    CURVE_TRACER = "curve_tracer"
    SEGMENT = "segment"
    IMAGE_FILTER = "image_filter"
    TRANSFORMATION = "transformation"
    DIG_PARSER = "dig_parser"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class _NestedDiagnostic:
    domain: DiagnosticDomain
    lines: bool
    required: bool


@dataclass(frozen=True, slots=True)
class _DiagnosticRule:
    pattern: re.Pattern[str]
    target: str
    nested: Mapping[str, _NestedDiagnostic]


_FORMATTER = Formatter()
_LANGUAGE_MODULE = "gui.diagnostic_translations.{language}"
_MAX_NESTING = 16
_PYTHON_STRING_REPR_PATTERN = r"""(?:'(?:[^'\\]|\\[\s\S])*'|"(?:[^"\\]|\\[\s\S])*")"""
_FIELD_PATTERNS = MappingProxyType(
    {
        "python_string_repr": _PYTHON_STRING_REPR_PATTERN,
    }
)
_CATALOG_CACHE: dict[
    str,
    Mapping[DiagnosticDomain, tuple[_DiagnosticRule, ...]],
] = {}
_CATALOG_LOCK = RLock()


def localize_diagnostic(
    diagnostic: object,
    domain: DiagnosticDomain,
    *,
    language: str | None = None,
) -> str:
    """Return one GUI-localized diagnostic without changing unknown text.

    ``domain`` is intentionally mandatory.  A plain :class:`ValueError` does
    not reveal whether it originated in curve fitting, export, or an external
    library, so guessing would risk translating unrelated messages.
    """

    _require_domain(domain)
    resolved_language = _resolve_language(language)
    text = str(diagnostic)
    if resolved_language == "de":
        return text
    return _localize_text(text, domain, resolved_language, depth=0)


def localize_diagnostic_lines(
    diagnostics: object,
    domain: DiagnosticDomain,
    *,
    language: str | None = None,
) -> str:
    """Localize a newline-separated diagnostic list, preserving separators.

    ``Document.read_error`` is formed by joining individual parser warnings
    with newlines.  This dedicated API handles that representation without
    weakening the exact-match contract of :func:`localize_diagnostic`.
    """

    _require_domain(domain)
    resolved_language = _resolve_language(language)
    text = str(diagnostics)
    if resolved_language == "de" or not text:
        return text
    return _localize_lines(text, domain, resolved_language, depth=0)


def _localize_text(
    text: str,
    domain: DiagnosticDomain,
    language: str,
    *,
    depth: int,
) -> str:
    return _try_localize_text(text, domain, language, depth=depth)[0]


def _try_localize_text(
    text: str,
    domain: DiagnosticDomain,
    language: str,
    *,
    depth: int,
) -> tuple[str, bool]:
    if depth >= _MAX_NESTING:
        return text, False
    for rule in _rules_for(language, domain):
        match = rule.pattern.fullmatch(text)
        if match is None:
            continue
        values = match.groupdict()
        nested_failed = False
        for field, nested in rule.nested.items():
            nested_text = values[field]
            if nested.lines:
                nested_result, nested_matched = _try_localize_lines(
                    nested_text,
                    nested.domain,
                    language,
                    depth=depth + 1,
                )
            else:
                nested_result, nested_matched = _try_localize_text(
                    nested_text,
                    nested.domain,
                    language,
                    depth=depth + 1,
                )
            if nested.required and not nested_matched:
                nested_failed = True
                break
            values[field] = nested_result
        if nested_failed:
            continue
        return rule.target.format_map(values), True
    return text, False


def _localize_lines(
    text: str,
    domain: DiagnosticDomain,
    language: str,
    *,
    depth: int,
) -> str:
    return _try_localize_lines(text, domain, language, depth=depth)[0]


def _try_localize_lines(
    text: str,
    domain: DiagnosticDomain,
    language: str,
    *,
    depth: int,
) -> tuple[str, bool]:
    translated: list[str] = []
    all_matched = True
    has_diagnostic = False
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body) :]
        translated_body, matched = _try_localize_text(
            body,
            domain,
            language,
            depth=depth,
        )
        if body:
            has_diagnostic = True
            all_matched = all_matched and matched
        translated.append(translated_body + ending)
    return "".join(translated), has_diagnostic and all_matched


def _require_domain(domain: object) -> None:
    if not isinstance(domain, DiagnosticDomain):
        raise TypeError("domain must be a DiagnosticDomain")


def _resolve_language(language: str | None) -> str:
    requested = current_language() if language is None else language
    canonical = normalize_language_code(requested)
    if canonical is None:
        raise ValueError(f"Nicht unterstützte Oberflächensprache: {requested!r}")
    return canonical


def _rules_for(
    language: str,
    domain: DiagnosticDomain,
) -> tuple[_DiagnosticRule, ...]:
    if language == "de":
        return ()
    validate_diagnostic_catalog(language)
    return _CATALOG_CACHE[language][domain]


def validate_diagnostic_catalog(language: str) -> None:
    """Load and validate every diagnostic domain before a language is used.

    Validation is atomic: no rules enter the process cache until the complete
    module, every required domain, all placeholders, nested references, and
    constrained field patterns have passed validation. German needs no
    reverse-translation catalog because it is the legacy diagnostic language.
    A newly registered language may initially omit its diagnostic module and
    then uses the fully validated English rules as a deliberate fallback.
    """

    canonical = _resolve_language(language)
    if canonical == "de":
        return
    with _CATALOG_LOCK:
        if canonical in _CATALOG_CACHE:
            return
        module_name = _LANGUAGE_MODULE.format(language=canonical)
        try:
            module = import_module(module_name)
        except ModuleNotFoundError as exc:
            if exc.name != module_name:
                raise
            if canonical != "en":
                validate_diagnostic_catalog("en")
                _CATALOG_CACHE[canonical] = _CATALOG_CACHE["en"]
                return
            raise RuntimeError(
                f"Diagnosekatalog {module_name!r} wurde nicht gefunden."
            ) from exc

        loaded: dict[DiagnosticDomain, tuple[_DiagnosticRule, ...]] = {}
        for domain in DiagnosticDomain:
            rules = _load_rules(module, domain)
            if not rules:
                raise RuntimeError(
                    f"Diagnosedomäne {domain.value!r} in "
                    f"{module.__name__!r} enthält keine Regeln."
                )
            loaded[domain] = rules
        _CATALOG_CACHE[canonical] = MappingProxyType(loaded)


def _load_rules(
    module: ModuleType,
    domain: DiagnosticDomain,
) -> tuple[_DiagnosticRule, ...]:
    raw_catalog = getattr(module, "RULES", None)
    if not isinstance(raw_catalog, dict):
        raise RuntimeError(
            f"Diagnosekatalog {module.__name__!r} enthält kein RULES-Dictionary."
        )
    if domain.value not in raw_catalog:
        raise RuntimeError(
            f"Diagnosedomäne {domain.value!r} fehlt in {module.__name__!r}."
        )
    raw_rules = raw_catalog[domain.value]
    if not isinstance(raw_rules, (tuple, list)):
        raise RuntimeError(
            f"Diagnosekatalog {module.__name__!r} enthält keine Regelliste "
            f"für {domain.value!r}."
        )

    result: list[_DiagnosticRule] = []
    seen_sources: set[str] = set()
    for index, raw_rule in enumerate(raw_rules):
        if not isinstance(raw_rule, (tuple, list)) or len(raw_rule) not in (2, 3, 4):
            raise RuntimeError(
                f"Ungültige Diagnoseregel {index} in {module.__name__!r}."
            )
        source, target = raw_rule[:2]
        raw_nested = raw_rule[2] if len(raw_rule) >= 3 else {}
        raw_field_patterns = raw_rule[3] if len(raw_rule) == 4 else {}
        if not isinstance(source, str) or not isinstance(target, str):
            raise RuntimeError(
                f"Ungültige Diagnosetexte in Regel {index} von {module.__name__!r}."
            )
        if source in seen_sources:
            raise RuntimeError(
                f"Doppelte Diagnosequelle {source!r} in {module.__name__!r}."
            )
        seen_sources.add(source)
        pattern, source_fields = _compile_source_template(
            source,
            raw_field_patterns,
            module,
            index,
        )
        target_fields = _template_fields(target, module, index)
        if source_fields != target_fields:
            raise RuntimeError(
                f"Diagnoseregel {index} in {module.__name__!r} verändert "
                "ihre Platzhalter."
            )
        nested = _load_nested_fields(
            raw_nested,
            source_fields,
            module,
            index,
        )
        result.append(_DiagnosticRule(pattern, target, nested))
    return tuple(result)


def _compile_source_template(
    source: str,
    raw_field_patterns: object,
    module: ModuleType,
    index: int,
) -> tuple[re.Pattern[str], frozenset[str]]:
    if not isinstance(raw_field_patterns, dict):
        raise RuntimeError(
            f"Ungültige Feldmuster in Regel {index} von {module.__name__!r}."
        )
    if not all(
        isinstance(field, str) and isinstance(pattern, str)
        for field, pattern in raw_field_patterns.items()
    ):
        raise RuntimeError(
            f"Ungültige Feldmuster in Regel {index} von {module.__name__!r}."
        )
    pieces: list[str] = []
    fields: list[str] = []
    try:
        parsed = tuple(_FORMATTER.parse(source))
    except ValueError as exc:
        raise RuntimeError(
            f"Ungültige Quellvorlage in Regel {index} von {module.__name__!r}."
        ) from exc
    for literal, field, format_spec, conversion in parsed:
        pieces.append(re.escape(literal))
        if field is None:
            continue
        _validate_field(field, format_spec, conversion, module, index)
        if field in fields:
            raise RuntimeError(
                f"Doppelter Platzhalter {field!r} in Regel {index} von "
                f"{module.__name__!r}."
            )
        fields.append(field)
        field_pattern_name = raw_field_patterns.get(field)
        if field_pattern_name is None:
            field_pattern = ".*?"
        elif (
            not isinstance(field_pattern_name, str)
            or field_pattern_name not in _FIELD_PATTERNS
        ):
            raise RuntimeError(
                f"Unbekanntes Feldmuster {field_pattern_name!r} in Regel "
                f"{index} von {module.__name__!r}."
            )
        else:
            field_pattern = _FIELD_PATTERNS[field_pattern_name]
        pieces.append(f"(?P<{field}>{field_pattern})")
    unknown_fields = set(raw_field_patterns).difference(fields)
    if unknown_fields:
        raise RuntimeError(
            f"Feldmuster ohne Platzhalter {sorted(unknown_fields)!r} in Regel "
            f"{index} von {module.__name__!r}."
        )
    return re.compile("".join(pieces), re.DOTALL), frozenset(fields)


def _template_fields(
    target: str,
    module: ModuleType,
    index: int,
) -> frozenset[str]:
    fields: list[str] = []
    try:
        parsed = tuple(_FORMATTER.parse(target))
    except ValueError as exc:
        raise RuntimeError(
            f"Ungültige Zielvorlage in Regel {index} von {module.__name__!r}."
        ) from exc
    for _literal, field, format_spec, conversion in parsed:
        if field is None:
            continue
        _validate_field(field, format_spec, conversion, module, index)
        if field in fields:
            raise RuntimeError(
                f"Doppelter Platzhalter {field!r} in Regel {index} von "
                f"{module.__name__!r}."
            )
        fields.append(field)
    return frozenset(fields)


def _validate_field(
    field: str,
    format_spec: str,
    conversion: str | None,
    module: ModuleType,
    index: int,
) -> None:
    if (
        not field.isidentifier()
        or not field.isascii()
        or format_spec
        or conversion is not None
    ):
        raise RuntimeError(
            f"Ungültiger Platzhalter {field!r} in Regel {index} von "
            f"{module.__name__!r}."
        )


def _load_nested_fields(
    raw_nested: object,
    source_fields: frozenset[str],
    module: ModuleType,
    index: int,
) -> Mapping[str, _NestedDiagnostic]:
    if not isinstance(raw_nested, dict):
        raise RuntimeError(
            f"Ungültige Verschachtelung in Regel {index} von {module.__name__!r}."
        )
    nested: dict[str, _NestedDiagnostic] = {}
    for field, specification in raw_nested.items():
        if (
            not isinstance(field, str)
            or field not in source_fields
            or not isinstance(specification, (tuple, list))
            or len(specification) not in (2, 3)
            or not isinstance(specification[0], str)
            or not isinstance(specification[1], bool)
            or (len(specification) == 3 and not isinstance(specification[2], bool))
        ):
            raise RuntimeError(
                f"Ungültiges verschachteltes Diagnosefeld in Regel {index} "
                f"von {module.__name__!r}."
            )
        try:
            nested_domain = DiagnosticDomain(specification[0])
        except ValueError as exc:
            raise RuntimeError(
                f"Unbekannte Diagnosedomäne {specification[0]!r} in Regel "
                f"{index} von {module.__name__!r}."
            ) from exc
        required = specification[2] if len(specification) == 3 else True
        nested[field] = _NestedDiagnostic(
            nested_domain,
            specification[1],
            required,
        )
    return nested


__all__ = [
    "DiagnosticDomain",
    "localize_diagnostic",
    "localize_diagnostic_lines",
    "validate_diagnostic_catalog",
]
