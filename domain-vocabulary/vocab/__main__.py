"""`vocab` -- the command surface an adopting team actually touches.

Commands map one-to-one to the onboarding guide:

    vocab build      compile the YAML source into a pinned registry artifact
    vocab init       baseline an existing repo + write its gap report
    vocab search     find a concept by meaning before inventing a name
    vocab show       full definition, owner, values, aliases, sunsets
    vocab lint       the gate -- same checks CI runs
    vocab baseline   inspect or prune the ratchet
    vocab propose    scaffold a new-concept PR from a field in your spec
    vocab adapter    generate the OXS legacy adapter config
    vocab catalog    render the PM-facing Confluence pages (dry run)
    vocab coverage   compliance across every service
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from . import adapter as adapter_mod
from . import catalog as catalog_mod
from . import diff as diff_mod
from . import report as report_mod
from .baseline import BASELINE_FILENAME, Baseline
from .lint import MODES, lint
from .registry import Registry, compile_registry
from .report import bold, cyan, dim, green, red, yellow
from .specs import read_all

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VOCAB = REPO_ROOT / "vocabulary"
DEFAULT_ARTIFACTS = REPO_ROOT / "artifacts"
DEFAULT_PKG_REGISTRY = DEFAULT_ARTIFACTS / "package-registry"


def _rel(path) -> str:
    """Repo-relative display path, tolerant of relative or absolute input."""
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------
# registry resolution
# --------------------------------------------------------------------------


def resolve_registry(args) -> Registry:
    """Load a local versioned artifact, or compile from source for the demo.

    Production must fetch and verify immutable artifacts before this resolver
    can be used as a service pipeline dependency.
    """
    version = getattr(args, "vocabulary_version", None) or os.environ.get("VOCABULARY_VERSION")
    if version:
        pinned = DEFAULT_PKG_REGISTRY / f"registry-{version}.json"
        if pinned.exists():
            return Registry.load(pinned)
        print(
            red(f"vocabulary {version} is not available in the package registry"),
            file=sys.stderr,
        )
        print(dim(f"  looked in {pinned}"), file=sys.stderr)
        print(dim("  run `vocab build` to publish it"), file=sys.stderr)
        raise SystemExit(2)
    return compile_registry(Path(getattr(args, "vocabulary", None) or DEFAULT_VOCAB))


def service_config(service_dir: Path) -> dict:
    """Read the CI component inputs so the CLI honours the same settings."""
    ci = Path(service_dir) / ".gitlab-ci.yml"
    defaults = {"mode": "strict", "vocabulary-version": None, "specs-path": "specs/"}
    if not ci.exists():
        return defaults
    data = yaml.safe_load(ci.read_text()) or {}
    for entry in data.get("include", []) or []:
        if isinstance(entry, dict) and "inputs" in entry:
            defaults.update(entry["inputs"])
    return defaults


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def cmd_build(args) -> int:
    vocab_root = Path(args.vocabulary or DEFAULT_VOCAB)
    registry = compile_registry(vocab_root)
    if args.as_version:
        # Publish under an explicit version label. A real release process tags
        # the repo; this is the same act without the git ceremony, and it is how
        # the demo materialises the older version datalake-consumer is pinned to.
        registry.version = args.as_version
    out = Path(args.out or DEFAULT_PKG_REGISTRY)
    versioned = registry.write(out / f"registry-{registry.version}.json")
    latest = None if args.as_version else registry.write(out / "registry-latest.json")

    print(f"{green('✓')} compiled vocabulary {bold(registry.version)}")
    print(dim(f"  {len(registry.concepts)} concepts across {len(registry.domains())} domains "
              f"({', '.join(registry.domains())})"))
    print(dim(f"  digest {registry.digest}"))
    print(dim(f"  published {_rel(versioned)}"))
    if latest:
        print(dim(f"            {_rel(latest)}"))
    print(dim("  local demo artifact — production publishing must enforce immutability"))
    return 0


def cmd_lint(args) -> int:
    service_dir = Path(args.path)
    cfg = service_config(service_dir)
    mode = args.mode or cfg.get("mode", "strict")
    if not args.vocabulary_version:
        args.vocabulary_version = cfg.get("vocabulary-version")

    registry = resolve_registry(args)
    specs_path = service_dir / cfg.get("specs-path", "specs/")
    specs = read_all(specs_path)
    if not specs:
        print(red(f"no specs found under {specs_path}"), file=sys.stderr)
        return 2

    baseline = Baseline.load(service_dir / BASELINE_FILENAME)
    result = lint(specs, registry, baseline, mode=mode)

    print(report_mod.render_lint(result))
    return result.exit_code


def cmd_init(args) -> int:
    service_dir = Path(args.path)
    cfg = service_config(service_dir)
    if not args.vocabulary_version:
        args.vocabulary_version = cfg.get("vocabulary-version")
    registry = resolve_registry(args)

    specs_path = service_dir / cfg.get("specs-path", "specs/")
    specs = read_all(specs_path)
    spec_names = ", ".join(s.path.name for s in specs)
    print(dim(f"  scanning {spec_names}"))

    strict = lint(specs, registry, Baseline.empty(), mode="strict")

    unmapped = [f for f in strict.errors if f.rule == "ts-field-must-reference-concept"]
    conflicts = [f for f in strict.errors if f.rule != "ts-field-must-reference-concept"]

    print(f"  {green('✓')} {green(str(strict.matched))} fields matched to canonical concepts")
    if unmapped:
        print(f"  {yellow('!')} {yellow(str(len(unmapped)))} fields unmapped"
              + dim(f"        → {BASELINE_FILENAME}"))
    if conflicts:
        print(f"  {red('✗')} {red(str(len(conflicts)))} fields conflict"
              + dim("         → gap-report.md"))

    baseline = Baseline.from_findings(strict.errors, registry.version)
    baseline_path = baseline.write(service_dir / BASELINE_FILENAME)

    service_name = service_dir.name
    gap = report_mod.gap_report(strict, registry, service_name)
    gap_path = service_dir / "gap-report.md"
    gap_path.write_text(gap)

    print()
    print(dim(f"  wrote {_rel(baseline_path)}   (commit this)"))
    print(dim(f"  wrote {_rel(gap_path)}        (your migration backlog)"))
    return 0


def cmd_search(args) -> int:
    registry = resolve_registry(args)
    hits = registry.search(args.phrase)
    if not hits:
        print(yellow(f'no concept matches "{args.phrase}"'))
        print(dim("  `vocab propose` to add one, or use a local/ provisional to ship now"))
        return 1
    print(dim(f'  {len(hits)} match(es) for "{args.phrase}" in vocabulary {registry.version}\n'))
    for score, c in hits[: args.limit]:
        flag = red("  DEPRECATED") if c.deprecated else ""
        print(f"  {bold(c.canonical_name)}{flag}")
        print(dim(f"    {c.id}  ·  {c.type}  ·  {c.tech_owner}"))
        print(f"    {report_mod.dim(_first_line(c.description))}")
        if c.aliases:
            names = sorted({str(a.field_name) for a in c.aliases})
            print(dim(f"    also known as: {', '.join(names)}"))
        print()
    return 0


def cmd_show(args) -> int:
    registry = resolve_registry(args)
    c = registry.get(args.concept)
    if not c:
        print(red(f"concept '{args.concept}' not found in vocabulary {registry.version}"))
        near = registry.search(args.concept.split("/")[-1].replace("_", " "))
        if near:
            print(dim(f"  did you mean: {near[0][1].id}"))
        return 1

    print()
    print(f"  {bold(c.canonical_name)}   {dim(c.id)}")
    if c.deprecated:
        print(f"  {red('DEPRECATED')} since {c.deprecated_since}, sunset {c.sunset}")
        if c.replacement:
            print(f"  {yellow('→ use')} {c.replacement}")
    print()
    print(f"  {c.description.strip()}")
    print()
    print(f"  {dim('domain'):<20} {c.domain}")
    print(f"  {dim('technical owner'):<20} {c.tech_owner}")
    print(f"  {dim('type'):<20} {c.type}" + (f" / {c.format}" if c.format else ""))
    print(f"  {dim('since'):<20} {c.since or '—'}")
    if c.enum_values:
        print(f"  {dim('values'):<20} {', '.join(c.enum_values)}")
    if c.examples:
        print(f"  {dim('examples'):<20} {', '.join(c.examples)}")
    if c.aliases:
        print()
        print(f"  {bold('legacy names')}")
        for a in c.aliases:
            sunset = cyan("permanent") if a.protected else a.sunset
            print(f"    {a.source:<8} {str(a.field_name):<22} {str(a.value):<14} "
                  f"→ {a.canonical:<10} {dim('sunset')} {sunset}")
            if a.reason:
                print(dim(f"             {a.reason}"))
    print()
    return 0


def cmd_baseline(args) -> int:
    service_dir = Path(args.path)
    path = service_dir / BASELINE_FILENAME
    baseline = Baseline.load(path)

    if not args.prune:
        if not len(baseline):
            print(green("baseline is empty — this service is ready for mode: strict"))
            return 0
        print(f"  {bold(str(len(baseline)))} grandfathered fields"
              + dim(f"   (baselined against vocabulary {baseline.vocabulary_version})"))
        for key, reason in sorted(baseline.entries.items()):
            print(f"    {key}")
            print(dim(f"      {reason}"))
        return 0

    cfg = service_config(service_dir)
    if not args.vocabulary_version:
        args.vocabulary_version = cfg.get("vocabulary-version")
    registry = resolve_registry(args)
    specs = read_all(service_dir / cfg.get("specs-path", "specs/"))
    strict = lint(specs, registry, Baseline.empty(), mode="strict")
    still_failing = {f.field.key for f in strict.errors}

    removed = baseline.prune(still_failing)
    if not removed:
        print(dim("nothing to prune — every baselined field still needs migrating"))
        return 0
    baseline.write(path)
    print(f"{green('✓')} pruned {len(removed)} now-compliant field(s); "
          f"{len(baseline)} remain")
    for key in removed:
        print(dim(f"    - {key}"))
    return 0


def cmd_propose(args) -> int:
    registry = resolve_registry(args)
    name = args.name
    domain = args.domain
    stub = {
        "concept": name,
        "domain": domain,
        "tech_owner": args.tech_owner,
        "status": "active",
        "since": args.since,
        "description": (args.description or
                        "TODO: write a BUSINESS definition. A PM must be able to read this\n"
                        "and agree with it. Not 'string, max 12 chars'.\n"),
        "type": args.type,
    }
    existing = registry.search(name.replace("_", " "))
    print()
    if existing:
        print(yellow("  similar concepts already exist — check before adding a new one:"))
        for _, c in existing[:3]:
            print(dim(f"    {c.id}  ({c.canonical_name})"))
        print()
    target = f"vocabulary/domains/{domain}/v1/concepts.yaml"
    print(f"  {bold('Append to')} {target}:")
    print()
    for line in yaml.safe_dump([stub], sort_keys=False, width=88).splitlines():
        print(f"    {line}")
    print()
    print(dim("  then: git checkout -b vocab/add-" + name))
    print(dim("        open a PR — your domain steward reviews, 5-day SLA"))
    print(dim(f"  need it sooner? use  x-concept: local/{domain}/{name}  and ship today"))
    print()
    return 0



def cmd_diff(args) -> int:
    from .diff import BREAKING_KINDS, compare_versions, diff_spec
    from .specs import discover, read

    specs_path = Path(args.specs)
    paths = discover(specs_path)
    if not paths:
        print(red(f"no specs found under {specs_path}"), file=sys.stderr)
        return 2

    repo = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=specs_path.resolve().parent if specs_path.is_file() else specs_path.resolve(),
        capture_output=True, text=True,
    )
    if repo.returncode:
        print(red(f"cannot locate service Git repository: {repo.stderr.strip()}"), file=sys.stderr)
        return 2
    repo_root = Path(repo.stdout.strip())
    base = subprocess.run(
        ["git", "rev-parse", "--verify", f"{args.base}^{{commit}}"], cwd=repo_root,
        capture_output=True, text=True,
    )
    if base.returncode:
        print(red(f"cannot resolve base ref {args.base}: {base.stderr.strip()}"), file=sys.stderr)
        return 2

    total_breaking = 0
    for path in paths:
        changes, skip, old_spec = diff_spec(path.resolve(), args.base, repo_root)
        if skip:
            print(dim(f"  {path}  —  {skip}"))
            continue
        breaking = [c for c in changes if c.breaking]
        added = [c for c in changes if not c.breaking]

        if not changes:
            print(f"  {green('✓')} {path}" + dim("  no contract change"))
            continue

        print(bold(str(path)))
        for c in added:
            print(f"    {green('+')} {c.schema}.{c.field}  {dim(c.detail)}")
        for c in breaking:
            print(f"    {red('!')} {c.schema}.{c.field}  {red(c.kind)}  {dim(c.detail)}")

        if breaking:
            new_spec = read(path)
            bumped, transition = compare_versions(old_spec, new_spec)
            print()
            if bumped:
                print(f"    {green('✓')} major version bumped ({transition})")
                print(dim("      also required: a deprecation entry in the vocabulary registry"))
                print(dim("      with a sunset at least six months out"))
            else:
                print(f"    {red('✖')} breaking change without a major version bump ({transition})")
                print(dim("      to proceed: bump the major version, add a deprecation entry to"))
                print(dim("      the registry, and set a sunset >= 6 months out"))
                total_breaking += len(breaking)
        print()

    if total_breaking:
        print(red(f"✖ {total_breaking} unapproved breaking change(s)") + dim("    exit 1 — merge blocked"))
        return 1
    print(green("✓ no unapproved breaking changes"))
    return 0


def cmd_adapter(args) -> int:
    registry = resolve_registry(args)
    config = adapter_mod.generate(registry, domain=args.domain)
    out = Path(args.out or DEFAULT_ARTIFACTS / "oxs-adapter.yaml")
    adapter_mod.write(config, out)
    print(f"{green('✓')} generated {bold(str(config['mapping_count']))} legacy mappings "
          + dim(f"from vocabulary {registry.version}"))
    print()
    for line in adapter_mod.summarise(config):
        print(f"    {dim(line)}")
    print()
    print(dim(f"  wrote {_rel(out)}"))
    print(dim("  generated artifact — the vocabulary is the only writable surface"))
    return 0


def cmd_catalog(args) -> int:
    registry = resolve_registry(args)
    if args.with_coverage and not args.services:
        print(red("--with-coverage requires --services with service repository paths"), file=sys.stderr)
        return 2
    rows = _coverage_rows(args) if args.with_coverage else None
    pages = catalog_mod.build_pages(registry, rows)
    out_dir = Path(args.out or DEFAULT_ARTIFACTS / "catalog")

    if args.publish:
        print(red("  --publish is not implemented. Nothing was sent to Confluence."))
        print(dim("  See docs/PRODUCTION-ROLLOUT.md for publisher requirements."))
        return 2

    written = catalog_mod.write_pages(pages, out_dir / "pages")
    preview = catalog_mod.write_preview(pages, out_dir, registry)

    print(f"{green('✓')} rendered {bold(str(len(written)))} Confluence pages "
          + dim(f"(space {catalog_mod.SPACE_KEY}, vocabulary {registry.version})"))
    print(dim(f"  {_rel(out_dir)}/pages/*.xhtml   storage format — the exact publish payload"))
    print(dim(f"  {_rel(preview)}                 browsable preview"))
    print()
    print(f"  {yellow('DRY RUN')} — nothing was sent to Confluence.")
    print(dim("  Publishing to Confluence requires a separate integration."))
    return 0


def _coverage_rows(args) -> list[dict]:
    rows = []
    for service_dir in (Path(path) for path in args.services):
        cfg = service_config(service_dir)
        local = argparse.Namespace(
            vocabulary_version=cfg.get("vocabulary-version"),
            vocabulary=getattr(args, "vocabulary", None),
        )
        registry = resolve_registry(local)
        specs_path = service_dir / cfg.get("specs-path", "specs/")
        specs = read_all(specs_path)
        if not specs:
            print(red(f"no specs found under {specs_path}"), file=sys.stderr)
            raise SystemExit(2)
        baseline = Baseline.load(service_dir / BASELINE_FILENAME)
        result = lint(specs, registry, baseline, mode=cfg.get("mode", "strict"))
        total = result.fields_checked or 1
        rows.append(
            {
                "service": service_dir.name,
                "mode": cfg.get("mode", "strict"),
                "vocabulary": cfg.get("vocabulary-version") or "source",
                "canonical": f"{result.matched}/{result.fields_checked}",
                "canonical_pct": round(100 * result.matched / total),
                "baselined": result.baselined,
                "errors": len(result.errors),
                "warnings": len(result.warnings),
            }
        )
    return rows


def cmd_coverage(args) -> int:
    rows = _coverage_rows(args)
    print()
    print(report_mod.coverage_table(rows))
    print()
    failing = [r for r in rows if r["errors"]]
    if failing:
        names = ", ".join(r["service"] for r in failing)
        print(f"  {red('✖')} {len(failing)} service(s) blocked: {names}")
    else:
        print(f"  {green('✓')} every service passes its own gate")
    print()
    return 1 if failing else 0


def _first_line(text: str) -> str:
    return " ".join(text.strip().split())[:110]


# --------------------------------------------------------------------------
# argument parsing
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vocab", description=__doc__.split("\n")[0])
    p.add_argument("--vocabulary", help="path to the vocabulary source tree")
    p.add_argument("--vocabulary-version", help="pinned registry version to resolve")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="compile the vocabulary into a pinned registry artifact")
    b.add_argument("--out", help="package registry directory")
    b.add_argument("--as-version", help="publish under an explicit version label")
    b.set_defaults(func=cmd_build)

    i = sub.add_parser("init", help="baseline an existing repo and write its gap report")
    i.add_argument("path", nargs="?", default=".", help="service directory")
    i.set_defaults(func=cmd_init)

    l = sub.add_parser("lint", help="run the gate")
    l.add_argument("path", nargs="?", default=".", help="service directory")
    l.add_argument("--mode", choices=MODES, help="override the mode in .gitlab-ci.yml")
    l.set_defaults(func=cmd_lint)

    s = sub.add_parser("search", help="find a concept by meaning")
    s.add_argument("phrase")
    s.add_argument("--limit", type=int, default=5)
    s.set_defaults(func=cmd_search)

    sh = sub.add_parser("show", help="full definition of one concept")
    sh.add_argument("concept", help="e.g. orders/v1/order_status")
    sh.set_defaults(func=cmd_show)

    bl = sub.add_parser("baseline", help="inspect or prune the ratchet")
    bl.add_argument("path", nargs="?", default=".", help="service directory")
    bl.add_argument("--prune", action="store_true", help="drop entries that now pass")
    bl.set_defaults(func=cmd_baseline)

    pr = sub.add_parser("propose", help="scaffold a new-concept PR")
    pr.add_argument("name", help="canonical name, snake_case")
    pr.add_argument("--domain", required=True)
    pr.add_argument("--type", default="string")
    pr.add_argument("--tech-owner", "--owner", dest="tech_owner",
                    default="unassigned@tradestation.com",
                    help="engineering owner (legacy alias: --owner)")
    pr.add_argument("--since", default="2026-Q3")
    pr.add_argument("--description")
    pr.set_defaults(func=cmd_propose)

    df = sub.add_parser("diff", help="breaking-change check against a git ref")
    df.add_argument("--base", default="origin/main", help="git ref to compare against")
    df.add_argument("--specs", default="specs/", help="specs directory")
    df.set_defaults(func=cmd_diff)

    a = sub.add_parser("adapter", help="generate the OXS legacy adapter config")
    a.add_argument("--domain")
    a.add_argument("--out")
    a.set_defaults(func=cmd_adapter)

    c = sub.add_parser("catalog", help="render the PM-facing Confluence pages (dry run)")
    c.add_argument("--out")
    c.add_argument("--publish", action="store_true", help="requires a service account")
    c.add_argument("--with-coverage", action="store_true")
    c.add_argument("--services", nargs="+", help="service repository directories for coverage")
    c.set_defaults(func=cmd_catalog)

    cv = sub.add_parser("coverage", help="compliance across every service")
    cv.add_argument("services", nargs="+", help="service repository directories")
    cv.set_defaults(func=cmd_coverage)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
