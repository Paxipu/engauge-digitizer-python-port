from __future__ import annotations

from types import ModuleType

from hypothesis import given, strategies as st
import pytest

from core.curve_analyzer import CurveAnalyzer
from core.export import Exporter
from core.models import Document
from core.transform import Transformation
from fileio.dig_parser import DigParser
from gui import diagnostics
from gui.diagnostics import (
    DiagnosticDomain,
    localize_diagnostic,
    localize_diagnostic_lines,
)
from gui.i18n import LanguageInfo, set_language


@pytest.fixture(autouse=True)
def reset_language() -> None:
    set_language("de")
    yield
    set_language("de")


def test_german_diagnostics_and_cli_facing_source_errors_stay_unchanged() -> None:
    error = ValueError("Mindestens 2 Punkte erforderlich, 1 gegeben.")

    assert localize_diagnostic(
        error,
        DiagnosticDomain.CURVE_ANALYZER,
        language="de",
    ) == str(error)
    # Die Kernschicht selbst wird nicht verändert; CLI-Ausgaben bleiben deutsch.
    with pytest.raises(ValueError, match="Mindestens 2 Punkte"):
        CurveAnalyzer().fit([1.0], [2.0])


def test_current_gui_language_is_used_when_no_language_is_passed() -> None:
    set_language("en")

    assert (
        localize_diagnostic(
            ValueError("Transformation ist nicht definiert."),
            DiagnosticDomain.TRANSFORMATION,
        )
        == "The transformation is not defined."
    )


@pytest.mark.parametrize(
    ("domain", "factory", "expected"),
    [
        (
            DiagnosticDomain.CURVE_ANALYZER,
            lambda: _captured_error(lambda: CurveAnalyzer().fit([1.0], [2.0])),
            "At least 2 points are required; 1 was provided.",
        ),
        (
            DiagnosticDomain.TRANSFORMATION,
            lambda: _captured_error(lambda: Transformation().screen_to_graph(1.0, 2.0)),
            "The transformation is not defined.",
        ),
        (
            DiagnosticDomain.DIG_PARSER,
            lambda: _captured_error(lambda: DigParser().loads("<Document>")),
            "XML parse error: no element found: line 1, column 10",
        ),
        (
            DiagnosticDomain.EXPORT,
            lambda: _captured_error(
                lambda: Exporter(
                    _incomplete_document("Der Import war nicht verlustfrei."),
                    Transformation(),
                )
            ),
            (
                "Export was refused to prevent incomplete data: "
                "The import was not lossless."
            ),
        ),
    ],
)
def test_real_errors_from_each_legacy_family_are_localized(
    domain: DiagnosticDomain,
    factory,
    expected: str,
) -> None:
    assert localize_diagnostic(factory(), domain, language="en") == expected


def test_dynamic_transform_values_are_preserved_exactly() -> None:
    source = "Log-Skalierung: X-Wert -1e-12 ≤ 0 ist ungültig."

    assert (
        localize_diagnostic(
            source,
            DiagnosticDomain.TRANSFORMATION,
            language="en",
        )
        == "Log scaling: X value -1e-12 ≤ 0 is invalid."
    )


@pytest.mark.parametrize(
    ("domain", "source", "expected"),
    [
        (
            DiagnosticDomain.CURVE_TRACER,
            "Bild und Segmentmaske muessen dieselbe Groesse haben.",
            "The image and segment mask must have the same dimensions.",
        ),
        (
            DiagnosticDomain.CURVE_TRACER,
            "Der Segment-Klick muss endliche Koordinaten haben.",
            "The segment click must have finite coordinates.",
        ),
        (
            DiagnosticDomain.SEGMENT,
            "Die Segmentmaske muss zweidimensional sein.",
            "The segment mask must be two-dimensional.",
        ),
        (
            DiagnosticDomain.IMAGE_FILTER,
            "Das Bildarray muss mindestens drei Farbkanäle besitzen.",
            "The image array must have at least three color channels.",
        ),
        (
            DiagnosticDomain.IMAGE_FILTER,
            "Aus einem leeren Bild kann kein Hintergrund bestimmt werden.",
            "A background cannot be determined from an empty image.",
        ),
        (
            DiagnosticDomain.IMAGE_FILTER,
            "Filtergrenzen müssen endlich sein.",
            "Filter limits must be finite.",
        ),
        (
            DiagnosticDomain.IMAGE_FILTER,
            "Die Gittermaske muss zweidimensional sein.",
            "The grid mask must be two-dimensional.",
        ),
    ],
)
def test_visible_automation_errors_are_localized_in_scoped_domains(
    domain: DiagnosticDomain,
    source: str,
    expected: str,
) -> None:
    assert localize_diagnostic(source, domain, language="en") == expected


def test_nested_export_diagnostics_are_localized_by_their_declared_domain() -> None:
    source = (
        "Kurve 'rot', Punkt '7' konnte nicht transformiert werden: "
        "Log-Skalierung: Y-Wert -2.5 ≤ 0 ist ungültig."
    )

    assert localize_diagnostic(
        source,
        DiagnosticDomain.EXPORT,
        language="en",
    ) == (
        "Curve 'rot', point '7' could not be transformed: "
        "Log scaling: Y value -2.5 ≤ 0 is invalid."
    )


def test_nested_fit_interpolation_error_is_fully_localized() -> None:
    source = (
        "Fit-Interpolation fuer Kurve 'K1' fehlgeschlagen: "
        "Mindestens 2 Punkte erforderlich, 1 gegeben."
    )

    assert localize_diagnostic(
        source,
        DiagnosticDomain.EXPORT,
        language="en",
    ) == (
        "Fit interpolation for curve 'K1' failed: "
        "At least 2 points are required; 1 was provided."
    )


def test_repr_curve_name_cannot_impersonate_export_field_delimiters() -> None:
    source = (
        "Kurve 'foo, Punkt bar', Punkt '7' konnte nicht transformiert werden: "
        "Transformation ist nicht definiert."
    )

    assert localize_diagnostic(
        source,
        DiagnosticDomain.EXPORT,
        language="en",
    ) == (
        "Curve 'foo, Punkt bar', point '7' could not be transformed: "
        "The transformation is not defined."
    )


def test_repr_curve_name_cannot_impersonate_nested_error_delimiter() -> None:
    source = (
        "Fit-Interpolation fuer Kurve 'foo fehlgeschlagen: bar' fehlgeschlagen: "
        "Mindestens 2 Punkte erforderlich, 1 gegeben."
    )

    assert localize_diagnostic(
        source,
        DiagnosticDomain.EXPORT,
        language="en",
    ) == (
        "Fit interpolation for curve 'foo fehlgeschlagen: bar' failed: "
        "At least 2 points are required; 1 was provided."
    )


def test_unknown_nested_fit_error_preserves_payload_but_localizes_safe_wrapper() -> (
    None
):
    source = (
        "Fit-Interpolation fuer Kurve 'K1' fehlgeschlagen: "
        "Optimal parameters not found: Number of calls reached maxfev."
    )

    assert localize_diagnostic(
        source,
        DiagnosticDomain.EXPORT,
        language="en",
    ) == (
        "Fit interpolation for curve 'K1' failed: "
        "Optimal parameters not found: Number of calls reached maxfev."
    )


def test_malformed_repr_field_fails_closed() -> None:
    source = (
        "Kurve 'nicht geschlossen kann ohne definierte Transformation "
        "nicht exportiert werden."
    )

    assert (
        localize_diagnostic(
            source,
            DiagnosticDomain.EXPORT,
            language="en",
        )
        == source
    )


def test_dig_parser_warning_lines_preserve_separators_and_unknown_lines() -> None:
    source = (
        "Kurve ohne CurveName wurde übersprungen.\r\n"
        "Vendor-specific diagnostic {x}: unverändert\n"
        "Unbekannter Farbfiltermodus 99."
    )

    assert localize_diagnostic_lines(
        source,
        DiagnosticDomain.DIG_PARSER,
        language="en",
    ) == (
        "A curve without CurveName was skipped.\r\n"
        "Vendor-specific diagnostic {x}: unverändert\n"
        "Unknown color filter mode 99."
    )


def test_curve_count_warning_uses_count_neutral_english() -> None:
    source = "17 Kurve(n) in einer unbekannten XML-Struktur wurden nicht importiert."

    assert (
        localize_diagnostic(
            source,
            DiagnosticDomain.DIG_PARSER,
            language="en",
        )
        == "Curves not imported from an unknown XML structure: 17."
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "Achsenkurve muss 'Axes' heißen, nicht 'Axis data'",
            "The axis curve must be named 'Axes', not 'Axis data'.",
        ),
        (
            "Kurvenschlüssel 'K1' stimmt nicht mit Curve.name 'K2' überein",
            "Curve key 'K1' does not match Curve.name 'K2'.",
        ),
        (
            "Doppelter Kurvenname: 'K1'",
            "Duplicate curve name: 'K1'.",
        ),
        (
            "Punkt-Identifier darf nicht leer sein",
            "The point identifier must not be empty.",
        ),
        (
            "Doppelter Punkt-Identifier: '7'",
            "Duplicate point identifier: '7'.",
        ),
        (
            "Punkt '7' besitzt einen widersprüchlichen Achsenstatus",
            "Point '7' has a conflicting axis status.",
        ),
    ],
)
def test_save_time_model_invariants_are_localized(
    source: str,
    expected: str,
) -> None:
    assert (
        localize_diagnostic(
            source,
            DiagnosticDomain.DIG_PARSER,
            language="en",
        )
        == expected
    )


@pytest.mark.parametrize("source", ["", "\n", "Unbekannte Meldung"])
def test_german_or_empty_diagnostic_lists_are_unchanged(source: str) -> None:
    assert (
        localize_diagnostic_lines(
            source,
            DiagnosticDomain.DIG_PARSER,
            language="de",
        )
        == source
    )


@pytest.mark.parametrize(
    "source",
    [
        "",
        "third-party failure: {code}",
        "Mindestens zwei Monde erforderlich.",
        "XML-Parse-Fehler ist nur ein Satzfragment",
        "Kurve 'x' konnte eventuell nicht transformiert werden.",
    ],
)
def test_unknown_or_external_errors_remain_byte_for_byte_unchanged(
    source: str,
) -> None:
    assert (
        localize_diagnostic(
            source,
            DiagnosticDomain.CURVE_ANALYZER,
            language="en",
        )
        == source
    )


def test_rules_are_scoped_to_the_explicit_error_family() -> None:
    source = "Transformation ist nicht definiert."

    assert localize_diagnostic(source, DiagnosticDomain.EXPORT, language="en") == source


@pytest.mark.parametrize("language", ["xx", "", "english", object()])
def test_invalid_languages_are_rejected_without_modifying_the_message(
    language: object,
) -> None:
    source = "Transformation ist nicht definiert."

    with pytest.raises(ValueError, match="Oberflächensprache"):
        localize_diagnostic(
            source,
            DiagnosticDomain.TRANSFORMATION,
            language=language,  # type: ignore[arg-type]
        )

    assert source == "Transformation ist nicht definiert."


@pytest.mark.parametrize("domain", ["export", None, object()])
def test_invalid_domains_are_rejected(domain: object) -> None:
    with pytest.raises(TypeError, match="DiagnosticDomain"):
        localize_diagnostic(
            "Exportwert ist nicht endlich",
            domain,  # type: ignore[arg-type]
            language="en",
        )


def test_all_english_catalog_sections_are_nonempty_and_valid() -> None:
    for domain in DiagnosticDomain:
        assert diagnostics._rules_for("en", domain)


def test_catalog_validation_accepts_german_without_a_diagnostic_module() -> None:
    assert diagnostics.validate_diagnostic_catalog("de") is None


def test_catalog_validation_atomically_preloads_every_english_domain() -> None:
    diagnostics._CATALOG_CACHE.pop("en", None)

    assert diagnostics.validate_diagnostic_catalog("en") is None
    assert set(diagnostics._CATALOG_CACHE["en"]) == set(DiagnosticDomain)


def test_missing_english_language_catalog_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_catalog(module_name: str):
        raise ModuleNotFoundError(name=module_name)

    diagnostics._CATALOG_CACHE.pop("en", None)
    monkeypatch.setattr(diagnostics, "import_module", missing_catalog)
    with pytest.raises(RuntimeError, match="Diagnosekatalog"):
        diagnostics.validate_diagnostic_catalog("en")
    assert "en" not in diagnostics._CATALOG_CACHE


def test_future_language_without_diagnostic_module_uses_english_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import gui.i18n as i18n

    monkeypatch.setitem(
        i18n._LANGUAGE_BY_CODE,
        "xx",
        LanguageInfo("xx", "Test", None, None),
    )
    diagnostics._CATALOG_CACHE.pop("xx", None)

    try:
        assert (
            localize_diagnostic(
                "Transformation ist nicht definiert.",
                DiagnosticDomain.TRANSFORMATION,
                language="xx",
            )
            == "The transformation is not defined."
        )
        assert diagnostics._CATALOG_CACHE["xx"] is diagnostics._CATALOG_CACHE["en"]
    finally:
        diagnostics._CATALOG_CACHE.pop("xx", None)


def test_dependency_import_errors_inside_a_catalog_are_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_catalog(_module_name: str):
        raise ModuleNotFoundError(name="catalog_dependency")

    diagnostics._CATALOG_CACHE.pop("en", None)
    monkeypatch.setattr(diagnostics, "import_module", broken_catalog)
    with pytest.raises(ModuleNotFoundError) as caught:
        diagnostics.validate_diagnostic_catalog("en")
    assert caught.value.name == "catalog_dependency"
    assert "en" not in diagnostics._CATALOG_CACHE


def test_missing_domain_fails_atomically_and_does_not_poison_next_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gui.diagnostic_translations.en import RULES

    incomplete = ModuleType("incomplete_diagnostic_catalog")
    incomplete.RULES = {
        key: value
        for key, value in RULES.items()
        if key != DiagnosticDomain.EXPORT.value
    }
    diagnostics._CATALOG_CACHE.pop("en", None)
    with monkeypatch.context() as context:
        context.setattr(diagnostics, "import_module", lambda _name: incomplete)
        with pytest.raises(RuntimeError, match="Diagnosedomäne.*export"):
            diagnostics.validate_diagnostic_catalog("en")
    assert "en" not in diagnostics._CATALOG_CACHE

    diagnostics.validate_diagnostic_catalog("en")
    assert diagnostics._rules_for("en", DiagnosticDomain.EXPORT)


@pytest.mark.parametrize(
    ("rules", "message"),
    [
        (None, "kein RULES-Dictionary"),
        ({"export": object()}, "keine Regelliste"),
        ({"export": [("one",)]}, "Ungültige Diagnoseregel"),
        ({"export": [(1, "one")]}, "Ungültige Diagnosetexte"),
        (
            {"export": [("one", "one"), ("one", "one")]},
            "Doppelte Diagnosequelle",
        ),
        (
            {"export": [("{value}", "without value")]},
            "verändert ihre Platzhalter",
        ),
        (
            {"export": [("broken {", "broken")]},
            "Ungültige Quellvorlage",
        ),
        (
            {"export": [("plain", "broken {")]},
            "Ungültige Zielvorlage",
        ),
        (
            {"export": [("{value}{value}", "{value}")]},
            "Doppelter Platzhalter",
        ),
        (
            {"export": [("{value}", "{value}{value}")]},
            "Doppelter Platzhalter",
        ),
        (
            {"export": [("{value!r}", "{value}")]},
            "Ungültiger Platzhalter",
        ),
        (
            {"export": [("{value}", "{value}", [])]},
            "Ungültige Verschachtelung",
        ),
        (
            {"export": [("{value}", "{value}", {}, [])]},
            "Ungültige Feldmuster",
        ),
        (
            {"export": [("{value}", "{value}", {}, {1: "python_string_repr"})]},
            "Ungültige Feldmuster",
        ),
        (
            {
                "export": [
                    (
                        "{value}",
                        "{value}",
                        {},
                        {"value": "unknown_pattern"},
                    )
                ]
            },
            "Unbekanntes Feldmuster",
        ),
        (
            {
                "export": [
                    (
                        "{value}",
                        "{value}",
                        {},
                        {"missing": "python_string_repr"},
                    )
                ]
            },
            "Feldmuster ohne Platzhalter",
        ),
        (
            {"export": [("{value}", "{value}", {"missing": ("export", False)})]},
            "verschachteltes Diagnosefeld",
        ),
        (
            {"export": [("{value}", "{value}", {"value": ("unknown", False)})]},
            "Unbekannte Diagnosedomäne",
        ),
    ],
)
def test_malformed_extension_catalogs_fail_closed(rules: object, message: str) -> None:
    module = ModuleType("test_diagnostic_catalog")
    if rules is not None:
        module.RULES = rules

    with pytest.raises(RuntimeError, match=message):
        diagnostics._load_rules(module, DiagnosticDomain.EXPORT)


def test_recursion_guard_preserves_the_remaining_diagnostic() -> None:
    source = "Transformation ist nicht definiert."

    assert (
        diagnostics._localize_text(
            source,
            DiagnosticDomain.TRANSFORMATION,
            "en",
            depth=diagnostics._MAX_NESTING,
        )
        == source
    )


@given(
    st.text(
        alphabet=st.characters(
            blacklist_categories=("Cc", "Cs"),
            blacklist_characters="\n\r",
        ),
        min_size=1,
        max_size=100,
    )
)
def test_dynamic_curve_names_survive_localization_without_information_loss(
    curve_name: str,
) -> None:
    displayed_name = repr(curve_name)
    source = (
        f"Kurve {displayed_name} kann ohne definierte Transformation "
        "nicht exportiert werden."
    )

    translated = localize_diagnostic(
        source,
        DiagnosticDomain.EXPORT,
        language="en",
    )

    assert translated == (
        f"Curve {displayed_name} cannot be exported without a defined transformation."
    )


def _captured_error(operation) -> Exception:
    try:
        operation()
    except Exception as exc:
        return exc
    raise AssertionError("The operation did not raise")


def _incomplete_document(reason: str) -> Document:
    document = Document()
    document.successful_read = False
    document.read_error = reason
    return document
