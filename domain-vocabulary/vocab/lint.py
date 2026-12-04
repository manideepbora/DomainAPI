"""The gate. Every rule that can block a merge lives here.

Enforcement is a ratchet, not a switch:

    report   annotate only, never fail        -- week 1, build trust
    ratchet  baselined field keys pass; new
             keys must be canonical
    strict   everything complies              -- end state

The current baseline matches field identity, not content. A changed baselined
field remains exempt; do not rely on this mode as a production drift gate yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .baseline import Baseline
from .registry import Registry
from .specs import Spec, SpecField

MODES = ("report", "ratchet", "strict")

ERROR = "error"
WARNING = "warning"


@dataclass
class Finding:
    severity: str
    rule: str
    field: SpecField
    message: str
    detail: list[str]

    @property
    def location(self) -> str:
        return f"{self.field.spec}:{self.field.line}"


@dataclass
class Result:
    mode: str
    findings: list[Finding]
    fields_checked: int
    baselined: int
    matched: int

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == WARNING]

    @property
    def blocked(self) -> bool:
        """Whether this result should fail the pipeline."""
        return self.mode != "report" and bool(self.errors)

    @property
    def exit_code(self) -> int:
        return 1 if self.blocked else 0


def lint(
    specs: list[Spec],
    registry: Registry,
    baseline: Baseline | None = None,
    mode: str = "strict",
    today: date | None = None,
) -> Result:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")
    baseline = baseline or Baseline.empty()
    today = today or date.today()

    findings: list[Finding] = []
    checked = 0
    baselined = 0
    matched = 0

    for spec in specs:
        for f in spec.fields:
            checked += 1
            if baseline.covers(f) and mode in ("report", "ratchet"):
                baselined += 1
                continue
            field_findings = _check_field(f, registry, today)
            if not field_findings:
                matched += 1
            findings.extend(field_findings)

    return Result(
        mode=mode,
        findings=findings,
        fields_checked=checked,
        baselined=baselined,
        matched=matched,
    )


def _check_field(f: SpecField, registry: Registry, today: date) -> list[Finding]:
    # --- rule: concept reference present -------------------------------
    if not f.concept_ref:
        suggestion = registry.suggest(f.name)
        detail = []
        if suggestion:
            detail.append(f"did you mean: {suggestion.id}  ({suggestion.canonical_name})")
            detail.append("fix: add x-concept, or record it in .vocab-baseline.yaml")
        else:
            detail.append("fix: `vocab propose` to add a new concept, or use a local/ provisional")
        return [
            Finding(
                ERROR,
                "vocab-field-must-reference-concept",
                f,
                f"Field '{f.name}' declares no {'x-concept' if f.kind != 'proto' else 'ts.vocabulary.concept'}",
                detail,
            )
        ]

    # --- rule: provisional concepts expire -----------------------------
    if f.provisional:
        return _check_provisional(f, today)

    concept = registry.get(f.concept_ref)
    if concept is None:
        return [
            Finding(
                ERROR,
                "vocab-concept-must-exist",
                f,
                f"Concept '{f.concept_ref}' is not in the registry",
                [
                    f"registry version: {registry.version}",
                    "fix: check the id, or `vocab propose` to add it",
                ],
            )
        ]

    findings: list[Finding] = []

    # --- rule: no deprecated concepts in new specs ---------------------
    if concept.deprecated:
        detail = [f"deprecated since {concept.deprecated_since}, sunset {concept.sunset}"]
        if concept.replacement:
            detail.append(f"fix: use '{concept.replacement}' instead")
        if concept.reason:
            detail.append(f"reason: {concept.reason}")
        findings.append(
            Finding(ERROR, "vocab-no-deprecated-concepts", f, f"Concept '{concept.id}' is deprecated", detail)
        )

    # --- rule: field name matches canonical name -----------------------
    if f.name != concept.canonical_name:
        detail = [f"concept: {concept.id}"]
        alias = _matching_alias(concept, f.name)
        if alias:
            detail.append(
                f"'{f.name}' is a registered {alias.source} alias (sunset: {alias.sunset})"
            )
            detail.append("fix: emit canonical downstream; the adapter handles the legacy surface")
        else:
            detail.append(f"fix: rename the field to '{concept.canonical_name}'")
        findings.append(
            Finding(
                ERROR,
                "vocab-concept-name-matches-vocabulary",
                f,
                f"Field '{f.name}' must be named '{concept.canonical_name}'",
                detail,
            )
        )

    # --- rule: enum values must be canonical ---------------------------
    if concept.is_enum and f.enum_values:
        extra = [v for v in f.enum_values if v not in concept.enum_values]
        for value in extra:
            detail = [f"expected: [{', '.join(concept.enum_values)}]"]
            alias = _matching_alias_value(concept, value)
            if alias:
                detail.append(
                    f'note: "{value}" is a registered {alias.source} alias (sunset: {alias.sunset})'
                )
                if alias.protected:
                    detail.append(
                        "fix: emit canonical downstream; the legacy adapter maps it on the external surface"
                    )
                else:
                    detail.append(f"fix: migrate to '{_canonical_for_alias(concept, value)}' before {alias.sunset}")
            else:
                detail.append("fix: use a canonical value, or `vocab propose` to add one")
            findings.append(
                Finding(
                    ERROR,
                    "vocab-enums-must-be-canonical",
                    f,
                    f'Enum value "{value}" is not in the canonical set',
                    detail,
                )
            )

    # --- rule: declared type agrees with the concept -------------------
    if f.declared_type and concept.type not in ("enum",):
        if f.declared_type != concept.type:
            findings.append(
                Finding(
                    ERROR,
                    "vocab-type-must-match-concept",
                    f,
                    f"Field '{f.name}' declares type '{f.declared_type}' "
                    f"but concept is '{concept.type}'",
                    [f"concept: {concept.id}", f"fix: declare type '{concept.type}'"],
                )
            )

    return findings


def _check_provisional(f: SpecField, today: date) -> list[Finding]:
    """A local/ concept warns; formalization is currently manual."""
    return [
        Finding(
            WARNING,
            "vocab-provisional-concept",
            f,
            f"Provisional concept '{f.concept_ref}'",
            [
                f"checked {today.isoformat()}; automatic expiry is not enforced",
                "open a vocabulary proposal for business approval; no PR is opened automatically",
            ],
        )
    ]


def _matching_alias(concept, field_name: str):
    for a in concept.aliases:
        if str(a.field_name).lower() == field_name.lower():
            return a
    return None


def _matching_alias_value(concept, value: str):
    for a in concept.aliases:
        if str(a.value) == str(value):
            return a
    return None


def _canonical_for_alias(concept, value: str) -> str:
    """Which canonical enum value a legacy value maps to."""
    alias = _matching_alias_value(concept, value)
    if alias and alias.canonical:
        return alias.canonical
    return "?"
