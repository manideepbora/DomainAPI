"""Terminal output and the gap report.

The gap report is the artifact that wins the adoption meeting: walking in with
a team's own numbers -- "you have 187 unmapped fields, 31 in Orders, here are
the 6 that conflict with canonical" -- turns a policy pitch into a service.
"""

from __future__ import annotations

import os
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

from .lint import ERROR, WARNING, Finding, Result

_NO_COLOR = bool(os.environ.get("NO_COLOR")) or not sys.stdout.isatty()


def _c(code: str, text: str) -> str:
    return text if _NO_COLOR else f"\033[{code}m{text}\033[0m"


def red(t): return _c("31", t)
def green(t): return _c("32", t)
def yellow(t): return _c("33", t)
def cyan(t): return _c("36", t)
def dim(t): return _c("2", t)
def bold(t): return _c("1", t)


# --------------------------------------------------------------------------
# lint output
# --------------------------------------------------------------------------


def render_lint(result: Result, show_ok: bool = True) -> str:
    out: list[str] = []
    by_spec: dict[Path, list[Finding]] = defaultdict(list)
    for f in result.findings:
        by_spec[f.field.spec].append(f)

    for spec_path in sorted(by_spec):
        out.append(bold(str(spec_path)))
        for f in sorted(by_spec[spec_path], key=lambda x: (x.field.line, x.rule)):
            marker = red("error  ") if f.severity == ERROR else yellow("warning")
            loc = f"{f.field.line}:".ljust(6)
            out.append(f"  {dim(loc)} {marker}  {bold(f.rule)}")
            out.append(f"          {f.message}")
            for line in f.detail:
                out.append(dim(f"          {line}"))
            out.append("")

    n_err, n_warn = len(result.errors), len(result.warnings)
    if n_err == 0 and n_warn == 0:
        if show_ok:
            out.append(
                green(f"✓ {result.matched} fields canonical")
                + dim(f"   ({result.baselined} baselined, mode: {result.mode})")
            )
    else:
        parts = []
        if n_err:
            parts.append(red(f"✖ {n_err} error{'s' if n_err != 1 else ''}"))
        if n_warn:
            parts.append(yellow(f"{n_warn} warning{'s' if n_warn != 1 else ''}"))
        summary = ", ".join(parts)
        if result.blocked:
            summary += dim(f"    exit 1 — merge blocked  (mode: {result.mode})")
        elif result.mode == "report":
            summary += dim(f"    exit 0 — report mode, not blocking")
        else:
            summary += dim(f"    exit 0  (mode: {result.mode})")
        out.append(summary)
        if result.baselined:
            out.append(dim(f"  {result.baselined} pre-existing fields grandfathered by .vocab-baseline.yaml"))
    return "\n".join(out)


# --------------------------------------------------------------------------
# gap report
# --------------------------------------------------------------------------


def gap_report(result: Result, registry, service_name: str) -> str:
    unmapped = [f for f in result.findings if f.rule == "vocab-field-must-reference-concept"]
    conflicts = [
        f
        for f in result.findings
        if f.rule in ("vocab-concept-name-matches-vocabulary", "vocab-enums-must-be-canonical", "vocab-type-must-match-concept")
    ]
    deprecated = [f for f in result.findings if f.rule == "vocab-no-deprecated-concepts"]
    provisional = [f for f in result.warnings if f.rule == "vocab-provisional-concept"]

    by_domain: dict[str, list[Finding]] = defaultdict(list)
    for f in unmapped:
        suggestion = registry.suggest(f.field.name)
        by_domain[suggestion.domain if suggestion else "unknown"].append(f)

    lines: list[str] = []
    A = lines.append

    A(f"# Vocabulary gap report — {service_name}")
    A("")
    A(f"Generated {date.today().isoformat()} against vocabulary `{registry.version}`.")
    A("")
    A("## Summary")
    A("")
    A("| | Count |")
    A("|---|---|")
    A(f"| Fields scanned | {result.fields_checked} |")
    A(f"| Already canonical | {result.matched} |")
    A(f"| Unmapped (no concept reference) | {len(unmapped)} |")
    A(f"| **Conflicts with canonical** | **{len(conflicts)}** |")
    A(f"| Referencing deprecated concepts | {len(deprecated)} |")
    A(f"| Provisional concept warnings | {len(provisional)} |")
    A("")

    if conflicts:
        A("## Conflicts — fix these first")
        A("")
        A("These fields actively contradict a definition another team is already using.")
        A("Review each conflict with the business owner and service team before changing a contract.")
        A("")
        A("| Field | Location | Problem | Fix |")
        A("|---|---|---|---|")
        for f in conflicts:
            fix = next((d for d in f.detail if d.startswith("fix:")), "").replace("fix: ", "")
            A(f"| `{f.field.name}` | `{f.location}` | {f.message} | {fix} |")
        A("")

    if unmapped:
        A("## Unmapped fields, by likely domain")
        A("")
        A("In ratchet mode, fields recorded in `.vocab-baseline.yaml` are grandfathered;")
        A("new unmapped fields are not. Review priority with the service and business owners.")
        A("")
        for domain in sorted(by_domain):
            items = by_domain[domain]
            A(f"### {domain} ({len(items)})")
            A("")
            A("| Field | Location | Suggested concept |")
            A("|---|---|---|")
            for f in sorted(items, key=lambda x: x.field.name):
                suggestion = registry.suggest(f.field.name)
                sug = f"`{suggestion.id}`" if suggestion else "_none — may need a new concept_"
                A(f"| `{f.field.name}` | `{f.location}` | {sug} |")
            A("")

    if deprecated:
        A("## Deprecated concept references")
        A("")
        for f in deprecated:
            A(f"- `{f.field.name}` at `{f.location}` — {f.message}")
        A("")

    if provisional:
        A("## Provisional concept references")
        A("")
        A("These `local/` references produce warnings only. The validator does not open a proposal or enforce an expiry.")
        A("Create a reviewed vocabulary change to formalize each concept.")
        A("")
        for f in provisional:
            A(f"- `{f.field.name}` at `{f.location}` — {f.message}")
        A("")

    A("## What to do next")
    A("")
    steps = []
    if conflicts:
        steps.append("Resolve the listed contract conflicts with the business owner and service team.")
    else:
        steps.append("No canonical conflicts were found in this scan.")
    if unmapped:
        steps.append("Review unmapped fields; remove baseline entries only after each field is compliant.")
        steps.append("For staged onboarding, verify CI uses ratchet mode; it blocks new unmapped fields while grandfathering baseline entries.")
    else:
        steps.append("No unmapped fields were found.")
    if provisional:
        steps.append("Submit reviewed vocabulary changes for provisional concepts; they do not expire automatically.")
    if conflicts or unmapped or deprecated or provisional:
        steps.append("Use strict mode after the baseline has been fully retired and validated.")
    else:
        steps.append("No follow-up issues were found in this scan.")
    for number, step in enumerate(steps, start=1):
        A(f"{number}. {step}")
    A("")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# coverage across services
# --------------------------------------------------------------------------


def coverage_table(rows: list[dict]) -> str:
    out = []
    head = f"  {'SERVICE':<28} {'MODE':<9} {'VOCAB':<11} {'CANONICAL':>10} {'BASELINED':>10} {'ERRORS':>7}"
    out.append(bold(head))
    out.append(dim("  " + "─" * (len(head) - 2)))
    for r in rows:
        errs = r["errors"]
        err_cell = green(f"{errs:>7}") if errs == 0 else red(f"{errs:>7}")
        pct = r["canonical"]
        out.append(
            f"  {r['service']:<28} {r['mode']:<9} {r['vocabulary']:<11} "
            f"{pct:>10} {r['baselined']:>10} {err_cell}"
        )
    return "\n".join(out)
