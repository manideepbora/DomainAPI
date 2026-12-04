"""The PM-facing catalog (S4).

Renders the registry into Confluence storage-format pages -- the exact payload
a production sync would POST -- and writes them to disk instead of publishing.
A local HTML preview renders the same content for humans.

Two deliberate decisions:

Approved definitions flow from Git to the catalog. The proposed business
authoring workflow starts drafts in the UI and creates Git merge requests;
Confluence is not an editable source of approved definitions. Rendering works
locally, but publishing is not implemented.
"""

from __future__ import annotations

import html
import os
from datetime import date
from pathlib import Path
from urllib.parse import quote

from .registry import Concept, Registry

SPACE_KEY = "VOCAB"
GENERATED_BANNER = (
    "This page is generated from the vocabulary registry. Do not edit it here — "
    "changes to published definitions require a reviewed proposal in Git. "
    "Comments are discussion, not approval."
)


def _e(text) -> str:
    return html.escape(str(text), quote=False)


def _panel(kind: str, body: str) -> str:
    return (
        f'<ac:structured-macro ac:name="{kind}">'
        f"<ac:rich-text-body><p>{body}</p></ac:rich-text-body>"
        f"</ac:structured-macro>"
    )


# --------------------------------------------------------------------------
# page rendering
# --------------------------------------------------------------------------


def render_index(registry: Registry) -> str:
    rows = []
    for domain in registry.domains():
        concepts = registry.in_domain(domain)
        owners = sorted({c.tech_owner for c in concepts})
        profile = registry.domain_profiles.get(domain, {})
        rows.append(
            "<tr>"
            f'<td><ac:link><ri:page ri:content-title="Vocabulary — {_e(domain)}"/></ac:link></td>'
            f"<td>{_e(profile.get('purpose', 'Vocabulary only; boundary not yet documented'))}</td>"
            f"<td>{len(concepts)}</td>"
            f"<td>{_e(', '.join(owners))}</td>"
            "</tr>"
        )
    return "".join(
        [
            _panel("info", _e(GENERATED_BANNER)),
            f"<p><strong>Vocabulary version:</strong> "
            f'<code>{_e(registry.version)}</code> &#183; '
            f"<strong>Concepts:</strong> {len(registry.concepts)} &#183; "
            f"<strong>Published:</strong> {date.today().isoformat()}</p>",
            "<h2>Domains</h2>",
            "<table><tbody>",
            "<tr><th>Domain</th><th>Purpose</th><th>Concepts</th><th>Engineering owner</th></tr>",
            *rows,
            "</tbody></table>",
            "<p>Domain profiles describe boundaries and interactions. "
            "Concepts describe shared meaning; service-owned specs define the wire contract.</p>",
        ]
    )


def render_domain(registry: Registry, domain: str) -> str:
    concepts = registry.in_domain(domain)
    profile = registry.domain_profiles.get(domain)
    rows = []
    for c in concepts:
        status = (
            '<ac:structured-macro ac:name="status">'
            '<ac:parameter ac:name="colour">Red</ac:parameter>'
            '<ac:parameter ac:name="title">DEPRECATED</ac:parameter>'
            "</ac:structured-macro>"
            if c.deprecated
            else '<ac:structured-macro ac:name="status">'
            '<ac:parameter ac:name="colour">Green</ac:parameter>'
            '<ac:parameter ac:name="title">ACTIVE</ac:parameter>'
            "</ac:structured-macro>"
        )
        rows.append(
            "<tr>"
            f'<td><ac:link><ri:page ri:content-title="{_e(_concept_title(c))}"/></ac:link></td>'
            f"<td>{_e(_first_sentence(c.description))}</td>"
            f"<td><code>{_e(c.type)}</code></td>"
            f"<td>{len(c.aliases)}</td>"
            f"<td>{status}</td>"
            "</tr>"
        )
    parts = [
            _panel("info", _e(GENERATED_BANNER)),
            f"<p><strong>Domain:</strong> {_e(domain)} &#183; "
            f"<strong>Engineering owner:</strong> {_e(concepts[0].tech_owner if concepts else 'unassigned')} &#183; "
            f"<strong>Vocabulary:</strong> <code>{_e(registry.version)}</code></p>",
    ]
    if profile:
        parts.extend([
            f"<p><strong>Purpose:</strong> {_e(profile['purpose'])}</p>",
            f"<p><strong>Business owner:</strong> {_e(profile['business_owner'])}</p>",
            "<h2>Boundary</h2>",
            "<p><strong>Owns:</strong> " + _e("; ".join(profile["owns"])) + "</p>",
            "<p><strong>Does not own:</strong> " + _e("; ".join(profile["does_not_own"])) + "</p>",
            "<h2>How to interact</h2><table><tbody>",
            "<tr><th>Interaction</th><th>Intent</th><th>Protocol</th><th>Operation</th><th>Contract in service repo</th></tr>",
        ])
        for interaction in profile["interactions"]:
            parts.append(
                "<tr>"
                f"<td>{_e(interaction['name'])}</td><td>{_e(interaction['intent'])}</td>"
                f"<td>{_e(interaction['protocol'])}</td><td>{_e(interaction['operation'])}</td>"
                f"<td><code>{_e(interaction['contract'])}</code> ({_e(interaction['status'])})</td>"
                "</tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p>Boundary and interactions are not yet documented for this domain.</p>")
    parts.extend([
            "<h2>Ubiquitous language</h2>",
            "<table><tbody>",
            "<tr><th>Concept</th><th>Means</th><th>Type</th><th>Legacy names</th><th>Status</th></tr>",
            *rows,
            "</tbody></table>",
    ])
    return "".join(parts)


def render_concept(registry: Registry, c: Concept) -> str:
    parts = [_panel("info", _e(GENERATED_BANNER))]

    if c.deprecated:
        parts.append(
            _panel(
                "warning",
                _e(
                    f"Deprecated since {c.deprecated_since}. Sunset {c.sunset}. "
                    + (f"Use {c.replacement} instead. " if c.replacement else "")
                    + (c.reason or "")
                ),
            )
        )

    # Page properties -- gives PMs a filterable report macro for free.
    parts.append(
        '<ac:structured-macro ac:name="details"><ac:rich-text-body>'
        "<table><tbody>"
        f"<tr><th>Concept ID</th><td><code>{_e(c.id)}</code></td></tr>"
        f"<tr><th>Canonical name</th><td><code>{_e(c.canonical_name)}</code></td></tr>"
        f"<tr><th>Domain</th><td>{_e(c.domain)}</td></tr>"
        f"<tr><th>Technical owner</th><td>{_e(c.tech_owner)}</td></tr>"
        f"<tr><th>Business owner</th><td>{_e(c.business_owner or 'not assigned')}</td></tr>"
        f"<tr><th>Type</th><td><code>{_e(c.type)}</code>"
        + (f" / <code>{_e(c.format)}</code>" if c.format else "")
        + "</td></tr>"
        f"<tr><th>Status</th><td>{_e(c.status)}</td></tr>"
        f"<tr><th>Since</th><td>{_e(c.since or '—')}</td></tr>"
        "</tbody></table>"
        "</ac:rich-text-body></ac:structured-macro>"
    )

    parts.append("<h2>What it means</h2>")
    parts.append(f"<p>{_e(c.description.strip())}</p>")

    if c.enum_values:
        parts.append("<h2>Permitted values</h2><table><tbody><tr><th>Value</th><th>Legacy equivalents</th></tr>")
        for value in c.enum_values:
            legacy = [a for a in c.aliases if a.canonical == value]
            cells = (
                ", ".join(f"<code>{_e(a.source)}: {_e(a.value)}</code>" for a in legacy) or "—"
            )
            parts.append(f"<tr><td><code>{_e(value)}</code></td><td>{cells}</td></tr>")
        parts.append("</tbody></table>")

    if c.aliases:
        parts.append("<h2>Legacy names and sunset dates</h2>")
        parts.append(
            "<p>These are the other names this concept already has across our systems. "
            "The legacy adapter config is generated from this table, so translation happens "
            "automatically rather than being hand-written in each service.</p>"
        )
        parts.append(
            "<table><tbody><tr><th>System</th><th>Field</th><th>Value</th>"
            "<th>Maps to</th><th>Sunset</th><th>Note</th></tr>"
        )
        for a in c.aliases:
            sunset = (
                '<ac:structured-macro ac:name="status">'
                '<ac:parameter ac:name="colour">Blue</ac:parameter>'
                '<ac:parameter ac:name="title">PERMANENT</ac:parameter>'
                "</ac:structured-macro>"
                if a.protected
                else _e(a.sunset)
            )
            parts.append(
                "<tr>"
                f"<td>{_e(a.source)}</td>"
                f"<td><code>{_e(a.field_name)}</code></td>"
                f"<td><code>{_e(a.value)}</code></td>"
                f"<td><code>{_e(a.canonical)}</code></td>"
                f"<td>{sunset}</td>"
                f"<td>{_e(a.reason or '')}</td>"
                "</tr>"
            )
        parts.append("</tbody></table>")

    if c.examples:
        parts.append("<h2>Examples</h2><ul>")
        for ex in c.examples:
            parts.append(f"<li><code>{_e(ex)}</code></li>")
        parts.append("</ul>")

    form_url = os.environ.get("VOCAB_FORM_BASE_URL", "").rstrip("/")
    if form_url and c.business_owner:
        url = f"{form_url}/concept/{quote(c.id, safe='/')}"
        parts.append(f'<p><a href="{html.escape(url, quote=True)}">Suggest a change</a></p>')
    else:
        parts.append("<p>To suggest a change, contact the business owner. "
                     "Comments are discussion, not approved definitions.</p>")
    return "".join(parts)


def render_compliance(coverage_rows: list[dict], registry: Registry) -> str:
    rows = []
    for r in coverage_rows:
        colour = "Green" if r["errors"] == 0 else "Red"
        rows.append(
            "<tr>"
            f"<td>{_e(r['service'])}</td>"
            f"<td><code>{_e(r['mode'])}</code></td>"
            f"<td><code>{_e(r['vocabulary'])}</code></td>"
            f"<td>{_e(r['canonical'])}</td>"
            f"<td>{_e(r['baselined'])}</td>"
            f'<td><ac:structured-macro ac:name="status">'
            f'<ac:parameter ac:name="colour">{colour}</ac:parameter>'
            f'<ac:parameter ac:name="title">{r["errors"]} errors</ac:parameter>'
            f"</ac:structured-macro></td>"
            "</tr>"
        )
    return "".join(
        [
            _panel("info", _e(GENERATED_BANNER)),
            f"<p>Vocabulary <code>{_e(registry.version)}</code> &#183; "
            f"{date.today().isoformat()}</p>",
            "<table><tbody>",
            "<tr><th>Service</th><th>Mode</th><th>Vocabulary</th>"
            "<th>Canonical</th><th>Baselined</th><th>Gate</th></tr>",
            *rows,
            "</tbody></table>",
            "<h2>How to read this</h2>",
            "<p><strong>Baselined</strong> fields are pre-existing drift, frozen so it cannot "
            "fail a build. They shrink as teams migrate. A service in <code>ratchet</code> mode "
            "with a large baseline is not failing — it has stopped getting worse, which is the "
            "point.</p>",
        ]
    )


# --------------------------------------------------------------------------
# page set + output
# --------------------------------------------------------------------------


def _concept_title(c: Concept) -> str:
    return f"{c.canonical_name} ({c.domain})"


def _first_sentence(text: str) -> str:
    cleaned = " ".join(text.split())
    for end in (". ", ".\n"):
        if end in cleaned:
            return cleaned.split(end)[0] + "."
    return cleaned if len(cleaned) < 160 else cleaned[:157] + "..."


def build_pages(registry: Registry, coverage_rows: list[dict] | None = None) -> list[dict]:
    """Every page the publisher would create or update, in dependency order."""
    pages = [
        {
            "title": "Canonical Vocabulary",
            "parent": None,
            "labels": ["vocabulary", "generated"],
            "body": render_index(registry),
        }
    ]
    for domain in registry.domains():
        pages.append(
            {
                "title": f"Vocabulary — {domain}",
                "parent": "Canonical Vocabulary",
                "labels": ["vocabulary", "generated", f"domain-{domain}"],
                "body": render_domain(registry, domain),
            }
        )
        for c in registry.in_domain(domain):
            pages.append(
                {
                    "title": _concept_title(c),
                    "parent": f"Vocabulary — {domain}",
                    "labels": ["vocabulary", "generated", "concept", f"domain-{domain}"],
                    "body": render_concept(registry, c),
                }
            )
    if coverage_rows:
        pages.append(
            {
                "title": "Vocabulary Compliance",
                "parent": "Canonical Vocabulary",
                "labels": ["vocabulary", "generated", "compliance"],
                "body": render_compliance(coverage_rows, registry),
            }
        )
    return pages


def write_pages(pages: list[dict], out_dir: Path, space_key: str = SPACE_KEY) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for page in pages:
        slug = _slug(page["title"])
        path = out_dir / f"{slug}.xhtml"
        header = (
            f"<!-- space: {space_key} -->\n"
            f"<!-- title: {page['title']} -->\n"
            f"<!-- parent: {page['parent'] or '(space root)'} -->\n"
            f"<!-- labels: {', '.join(page['labels'])} -->\n"
        )
        path.write_text(header + page["body"] + "\n")
        written.append(path)
    return written


def _slug(title: str) -> str:
    keep = []
    for ch in title.lower():
        if ch.isalnum():
            keep.append(ch)
        elif ch in " -_":
            keep.append("-")
    slug = "".join(keep)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-")


def write_preview(pages: list[dict], out_dir: Path, registry: Registry) -> Path:
    """A browsable local rendering of the same pages, for humans."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nav = []
    for p in pages:
        indent = 0 if p["parent"] is None else (1 if p["parent"] == "Canonical Vocabulary" else 2)
        nav.append(
            f'<li class="l{indent}"><a href="#{_slug(p["title"])}">{_e(p["title"])}</a></li>'
        )

    sections = []
    for p in pages:
        body = _confluence_to_html(p["body"])
        sections.append(
            f'<section id="{_slug(p["title"])}">'
            f'<div class="crumb">{_e(p["parent"] or space_root_label())}</div>'
            f"<h1>{_e(p['title'])}</h1>"
            f'<div class="labels">{"".join(f"<span>{_e(l)}</span>" for l in p["labels"])}</div>'
            f"{body}</section>"
        )

    doc = _PREVIEW_TEMPLATE.format(
        version=_e(registry.version),
        generated=date.today().isoformat(),
        page_count=len(pages),
        nav="".join(nav),
        sections="".join(sections),
    )
    path = out_dir / "index.html"
    path.write_text(doc)
    return path


def space_root_label() -> str:
    return f"{SPACE_KEY} space root"


def _confluence_to_html(body: str) -> str:
    """Approximate the macros so the preview looks like the real page."""
    import re

    out = body
    out = re.sub(
        r'<ac:structured-macro ac:name="info"><ac:rich-text-body>(.*?)</ac:rich-text-body></ac:structured-macro>',
        r'<div class="panel info">\1</div>',
        out,
        flags=re.S,
    )
    out = re.sub(
        r'<ac:structured-macro ac:name="warning"><ac:rich-text-body>(.*?)</ac:rich-text-body></ac:structured-macro>',
        r'<div class="panel warn">\1</div>',
        out,
        flags=re.S,
    )
    out = re.sub(
        r'<ac:structured-macro ac:name="details"><ac:rich-text-body>(.*?)</ac:rich-text-body></ac:structured-macro>',
        r'<div class="details">\1</div>',
        out,
        flags=re.S,
    )
    out = re.sub(
        r'<ac:structured-macro ac:name="status">'
        r'<ac:parameter ac:name="colour">(\w+)</ac:parameter>'
        r'<ac:parameter ac:name="title">([^<]*)</ac:parameter>'
        r"</ac:structured-macro>",
        lambda m: f'<span class="pill {m.group(1).lower()}">{m.group(2)}</span>',
        out,
    )
    out = re.sub(
        r'<ac:link><ri:page ri:content-title="([^"]+)"/></ac:link>',
        lambda m: f'<a href="#{_slug(m.group(1))}">{m.group(1)}</a>',
        out,
    )
    return out


_PREVIEW_TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Canonical Vocabulary — catalog preview</title>
<style>
  :root {{
    --bg:#f7f8fa; --surface:#fff; --ink:#172b4d; --muted:#626f86;
    --line:#dfe3e8; --accent:#0c66e4; --accent-soft:#e9f2ff;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#101418; --surface:#181d23; --ink:#dfe6ee; --muted:#93a0af;
             --line:#28313a; --accent:#579dff; --accent-soft:#12253d; }}
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
    font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
  .banner {{ background:var(--accent-soft); border-bottom:1px solid var(--line);
    padding:10px 20px; font-size:13px; color:var(--muted); }}
  .banner b {{ color:var(--ink); }}
  .layout {{ display:grid; grid-template-columns:290px 1fr; gap:0; align-items:start; }}
  nav {{ position:sticky; top:0; max-height:100vh; overflow:auto; padding:20px 14px;
    border-right:1px solid var(--line); background:var(--surface); }}
  nav ul {{ list-style:none; margin:0; padding:0; }}
  nav li {{ margin:1px 0; }}
  nav a {{ display:block; padding:4px 9px; border-radius:5px; color:var(--ink);
    text-decoration:none; font-size:13px; }}
  nav a:hover {{ background:var(--accent-soft); color:var(--accent); }}
  nav .l1 a {{ padding-left:20px; }} nav .l2 a {{ padding-left:34px; color:var(--muted); }}
  main {{ padding:26px 34px 80px; min-width:0; }}
  section {{ background:var(--surface); border:1px solid var(--line); border-radius:8px;
    padding:26px 30px; margin-bottom:22px; }}
  .crumb {{ font-size:12px; color:var(--muted); margin-bottom:5px; }}
  h1 {{ font-size:1.55rem; margin:0 0 10px; }}
  h2 {{ font-size:1.05rem; margin:26px 0 10px; }}
  .labels span {{ display:inline-block; background:var(--accent-soft); color:var(--accent);
    font-size:11px; padding:2px 8px; border-radius:11px; margin-right:5px; }}
  .panel {{ border-radius:6px; padding:12px 15px; margin:14px 0; font-size:13.5px; }}
  .panel.info {{ background:var(--accent-soft); border:1px solid var(--line); }}
  .panel.warn {{ background:#fff4e5; border:1px solid #f0b429; color:#7a4a00; }}
  .panel p {{ margin:0; }}
  .details {{ border:1px solid var(--line); border-radius:6px; margin:14px 0; overflow:auto; }}
  .details table {{ margin:0; border:none; }}
  table {{ border-collapse:collapse; width:100%; margin:12px 0; font-size:13.5px; display:block; overflow-x:auto; }}
  th,td {{ border:1px solid var(--line); padding:8px 11px; text-align:left; vertical-align:top; }}
  th {{ background:var(--bg); font-size:12px; text-transform:uppercase;
    letter-spacing:.04em; color:var(--muted); }}
  code {{ background:var(--bg); border:1px solid var(--line); border-radius:3px;
    padding:1px 5px; font-size:.87em; font-family:ui-monospace,Menlo,Consolas,monospace; }}
  .pill {{ display:inline-block; font-size:11px; font-weight:600; padding:2px 8px;
    border-radius:3px; letter-spacing:.03em; }}
  .pill.green {{ background:#dcfff1; color:#216e4e; }}
  .pill.red {{ background:#ffecea; color:#ae2a19; }}
  .pill.blue {{ background:#e9f2ff; color:#0055cc; }}
  a {{ color:var(--accent); }}
  @media (max-width:820px) {{
    .layout {{ grid-template-columns:1fr; }}
    nav {{ position:static; max-height:none; border-right:none; border-bottom:1px solid var(--line); }}
    main {{ padding:18px 16px 60px; }}
    section {{ padding:20px 17px; }}
  }}
</style></head><body>
<div class="banner">
  <b>DRY RUN — nothing was published.</b>
  These are the exact Confluence storage-format documents the publisher would POST.
  Vocabulary <b>{version}</b> &middot; {page_count} pages &middot; generated {generated}
</div>
<div class="layout">
  <nav><ul>{nav}</ul></nav>
  <main>{sections}</main>
</div>
</body></html>
"""
