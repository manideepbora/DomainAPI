"""Local-only, unauthenticated demonstration of the business proposal workflow."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

import yaml
from flask import Flask, abort, redirect, render_template_string, request, send_file, session, url_for

from vocab.registry import Registry, compile_registry
from .workflow import Conflict, Workflow, WorkflowError

ROOT = Path(__file__).resolve().parents[1]

STYLE = """
<style>
  :root { color-scheme: light; --ink:#18332d; --muted:#52635c; --edge:#cdd7d0;
    --paper:#f4f6f2; --accent:#087b69; --alert:#a34325; }
  * { box-sizing:border-box; } body { margin:0; color:var(--ink); background:var(--paper);
    font:16px/1.5 'Avenir Next', 'Trebuchet MS', sans-serif; }
  header { background:var(--ink); color:white; padding:15px max(20px, calc((100% - 980px)/2));
    display:flex; justify-content:space-between; align-items:center; gap:16px; }
  header a { color:white; font-weight:700; text-decoration:none; }
  main { width:min(980px, calc(100% - 32px)); margin:35px auto 70px; }
  h1 { font:600 30px/1.2 Georgia, serif; margin:0 0 12px; }
  h2 { font-size:18px; margin:30px 0 10px; } p { margin:6px 0 16px; }
  .notice { border-left:4px solid var(--alert); padding:10px 14px; background:#fff2e9;
    color:#663a27; margin:0 0 26px; }
  .muted { color:var(--muted); } .error { color:#9b2b20; font-weight:600; }
  table { border-collapse:collapse; width:100%; background:white; }
    th, td { text-align:left; padding:12px; border-bottom:1px solid var(--edge); vertical-align:top;
        overflow-wrap:anywhere; }
  th { color:var(--muted); font-size:13px; text-transform:uppercase; }
  a { color:var(--accent); } label { display:block; font-weight:700; margin:18px 0 7px; }
  textarea { width:100%; padding:12px; border:1px solid #889b90; font:inherit; min-height:120px;
    background:white; resize:vertical; border-radius:3px; }
  .value { min-height:72px; } .actions { display:flex; flex-wrap:wrap; gap:10px; margin:22px 0; }
  button { border:1px solid var(--accent); background:var(--accent); color:white; cursor:pointer;
    font:600 15px 'Avenir Next', sans-serif; padding:9px 16px; border-radius:3px; }
  button.secondary { background:white; color:var(--accent); }
  .comparison { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:20px; }
  .comparison section { min-width:0; border-top:2px solid var(--edge); }
    .proposals { margin:30px 0; border-top:2px solid var(--edge); padding-top:14px; }
    .proposals summary { cursor:pointer; font-weight:700; font-size:18px; }
    .proposals[open] summary { margin-bottom:20px; }
    input, select { width:100%; padding:10px; border:1px solid #889b90; background:white;
        color:var(--ink); font:inherit; border-radius:3px; }
  pre { white-space:pre-wrap; overflow-wrap:anywhere; font:14px/1.5 'Avenir Next', sans-serif; }
  @media(max-width:650px) { .comparison { grid-template-columns:1fr; } header { flex-wrap:wrap; } }
</style>
"""

LAYOUT = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | Domain vocabulary</title>""" + STYLE + """</head><body>
<header><a href="{{ url_for('index') }}">Domain vocabulary</a>
<span>LOCAL PILOT &middot; No SSO or merge protection</span></header>
<main><div class="notice">Demo only. Approval here is not authenticated or enforceable in CI.
Changes are not published to Confluence or a package registry.</div>
<h1>{{ title }}</h1>{{ content | safe }}</main></body></html>"""


def create_app(root: Path, database: Path, approver: str,
               registry_artifact: Path | None = None,
               contract_root: Path | None = None) -> Flask:
    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    registry = Registry.load(registry_artifact) if registry_artifact else compile_registry(root)
    workflow = None if registry_artifact else Workflow(root, database, {
        "orders-product-owners": approver,
        "brokerage-product-owners": approver,
    })

    def verified_contract(interaction):
        if contract_root is None or interaction.get("protocol") != "OpenAPI":
            return None
        source = Path(interaction["contract"])
        if not source.parts or source.parts[0] != "services" or source.suffix not in (".yaml", ".yml"):
            return None
        base = contract_root.resolve()
        path = base.joinpath(*source.parts[1:]).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            return None
        try:
            method, route = interaction["operation"].split(" ", 1)
            contract = yaml.safe_load(path.read_text())
            if method.lower() in contract.get("paths", {}).get(route, {}):
                return path
        except (OSError, ValueError, yaml.YAMLError, AttributeError):
            pass
        return None

    def page(title, template, **context):
        content = render_template_string(template, **context)
        return render_template_string(LAYOUT, title=title, content=content)

    def csrf():
        token = session.get("csrf")
        if not token:
            token = secrets.token_urlsafe(32)
            session["csrf"] = token
        return token

    def check_csrf():
        if not secrets.compare_digest(request.form.get("csrf", ""), csrf()):
            abort(403)

    @app.get("/")
    def index():
                profiles = registry.domain_profiles
                roots = []
                for domain, profile in sorted(profiles.items()):
                    if profile.get("parent_domain"):
                        continue
                    children = sorted(
                        ((child, child_profile) for child, child_profile in profiles.items()
                         if child_profile.get("parent_domain") == domain),
                        key=lambda item: item[0],
                    )
                    roots.append((domain, profile, children))
                profile_domains = set(profiles)
                vocabulary_only = [(domain, None) for domain in registry.domains()
                                   if domain not in profile_domains]
                return page("Domains", """
                    <p class="muted">Domains, subdomains, owners, and vocabulary from this checkout.</p>
                    {% for domain, profile, children in roots %}<section>
                    <h2><a href="{{ url_for('domain_page', domain=domain) }}">{{ profile.name }}</a> domain</h2>
                    <p class="muted">{{ profile.business_owner }} &middot; {{ profile.purpose }}</p>
                    {% if children %}<table><thead><tr><th>Subdomain</th><th>Business owner</th><th>Purpose</th></tr></thead>
                    <tbody>{% for child, child_profile in children %}<tr>
                    <td><a href="{{ url_for('domain_page', domain=child) }}">{{ child_profile.name }}</a></td>
                    <td>{{ child_profile.business_owner }}</td><td>{{ child_profile.purpose }}</td>
                    </tr>{% endfor %}</tbody></table>{% else %}<p class="muted">No subdomains documented.</p>{% endif %}
                    </section>{% endfor %}
                    {% if vocabulary_only %}<h2>Vocabulary without domain profiles</h2>
                    <table><thead><tr><th>Domain</th><th>Business owner</th><th>Purpose</th></tr></thead>
                    <tbody>{% for domain, profile in vocabulary_only %}<tr>
                    <td><a href="{{ url_for('domain_page', domain=domain) }}">{{ domain }}</a></td>
                    <td>Not documented</td><td>Vocabulary only; boundary not yet documented</td>
                    </tr>{% endfor %}</tbody></table>{% endif %}
          {% if show_proposals %}<h2>Proposals</h2><table><thead><tr><th>ID</th><th>Concept</th><th>State</th></tr></thead>
          <tbody>{% for proposal in proposals %}<tr>
          <td><a href="{{ url_for('review', proposal_id=proposal.id) }}">#{{ proposal.id }}</a></td>
          <td>{{ proposal.content.domain if proposal.kind == 'create_subdomain' else proposal.concept_id }}</td>
          <td>{{ proposal.state }}</td>
          </tr>{% endfor %}</tbody></table>{% endif %}""", roots=roots,
          vocabulary_only=vocabulary_only, proposals=workflow.list() if workflow else [],
          show_proposals=workflow is not None)

    @app.get("/domain/<domain>")
    def domain_page(domain):
        if domain not in registry.domains():
            abort(404)
        profile = registry.domain_profiles.get(domain)
        subdomains = sorted(
            ((child, child_profile) for child, child_profile in registry.domain_profiles.items()
             if child_profile.get("parent_domain") == domain),
            key=lambda item: item[0],
        )
        interactions = [
            (interaction, verified_contract(interaction))
            for interaction in (profile or {}).get("interactions", [])
        ]
        return page(domain.title(), """
          {% if profile %}<p>{{ profile.purpose }}</p>
          <p class="muted">Business owner: {{ profile.business_owner }}</p>
                    {% if profile.parent_domain %}<p class="muted">Subdomain of <a href="{{ url_for('domain_page', domain=profile.parent_domain) }}">{{ registry.domain_profiles[profile.parent_domain].name }}</a></p>{% endif %}
          <h2>Boundary</h2><p><strong>Owns:</strong> {{ profile.owns | join('; ') }}</p>
          <p><strong>Does not own:</strong> {{ profile.does_not_own | join('; ') }}</p>
          <h2>How to interact</h2>
          <table><thead><tr><th>Interaction</th><th>Intent</th><th>Protocol</th><th>Operation</th><th>Sample contract</th></tr></thead>
          <tbody>{% for interaction, contract_path in interactions %}<tr>
          <td>{{ interaction.name }}</td><td>{{ interaction.intent }}</td>
          <td>{{ interaction.protocol }}</td><td>{{ interaction.operation }}</td>
          <td>{% if contract_path %}<a href="{{ url_for('contract_file', domain=domain, index=loop.index0) }}">{{ interaction.contract }}</a>
          {% else %}{{ interaction.contract }}{% endif %}
          ({{ interaction.status }}; {{ 'contract operation verified locally' if contract_path else 'contract operation unverified' }})</td>
          </tr>{% endfor %}</tbody></table>
          {% if subdomains %}<h2>Subdomains</h2><table><thead><tr><th>Subdomain</th><th>Business owner</th><th>Purpose</th></tr></thead>
          <tbody>{% for child, child_profile in subdomains %}<tr>
          <td><a href="{{ url_for('domain_page', domain=child) }}">{{ child_profile.name }}</a></td>
          <td>{{ child_profile.business_owner }}</td><td>{{ child_profile.purpose }}</td>
          </tr>{% endfor %}</tbody></table>{% endif %}
          {% else %}<p>Boundary and interactions are not yet documented for this domain.</p>{% endif %}
          <h2>Ubiquitous language</h2>
          <table><thead><tr><th>Concept</th><th>Definition</th></tr></thead>
          <tbody>{% for concept in concepts %}<tr>
          <td>{% if concept.business_owner %}<a href="{{ url_for('concept', concept_id=concept.id) }}">{{ concept.canonical_name }}</a>
          {% else %}{{ concept.canonical_name }}{% endif %}</td><td>{{ concept.description }}</td>
          </tr>{% endfor %}</tbody></table>
          {% if workflow and profile %}<details class="proposals"><summary>Propose changes</summary>
          <h2>Edit domain profile</h2>
          <form method="post" action="{{ url_for('propose_domain_profile', domain=domain) }}">
          <input type="hidden" name="csrf" value="{{ csrf }}">
          <label for="business-owner">Business owner</label>
          <input id="business-owner" name="business_owner" value="{{ profile.business_owner }}" maxlength="128" required>
          <label for="domain-purpose">Purpose</label>
          <textarea id="domain-purpose" name="purpose" maxlength="1000" required>{{ profile.purpose }}</textarea>
          <label for="domain-owns">Responsibilities owned (one per line)</label>
          <textarea id="domain-owns" name="owns" required>{{ profile.owns | join('\n') }}</textarea>
          <label for="domain-excludes">Responsibilities excluded (one per line)</label>
          <textarea id="domain-excludes" name="does_not_own" required>{{ profile.does_not_own | join('\n') }}</textarea>
          <div class="actions"><button type="submit">Propose profile update</button></div></form>
          <h2>Vocabulary</h2>
          <form method="post" action="{{ url_for('propose_new_concept', domain=domain) }}">
          <input type="hidden" name="csrf" value="{{ csrf }}">
          <label for="concept-name">New concept name</label>
          <input id="concept-name" name="name" pattern="[a-z][a-z0-9_]{0,63}" maxlength="64" required>
          <label for="concept-description">Business definition</label>
          <textarea id="concept-description" name="description" maxlength="4000" required></textarea>
          <label for="concept-type">Data type</label>
          <select id="concept-type" name="value_type">
          <option value="string">String</option><option value="integer">Integer</option>
          <option value="number">Number</option><option value="boolean">Boolean</option></select>
          <label for="concept-owner">Technical owner</label>
          <input id="concept-owner" name="tech_owner" maxlength="254" required>
          <div class="actions"><button type="submit">Propose new concept</button></div></form>
          {% if not profile.parent_domain %}<h2>Propose a subdomain</h2>
          <form method="post" action="{{ url_for('propose_subdomain', parent_domain=domain) }}">
          <input type="hidden" name="csrf" value="{{ csrf }}">
          <label for="subdomain-id">Subdomain ID</label>
          <input id="subdomain-id" name="subdomain" pattern="[a-z][a-z0-9_]{0,63}" maxlength="64" required>
          <label for="subdomain-name">Display name</label>
          <input id="subdomain-name" name="name" maxlength="100" required>
          <label for="subdomain-purpose">Purpose</label>
          <textarea id="subdomain-purpose" name="purpose" maxlength="1000" required></textarea>
          <label for="subdomain-owner">Business owner</label>
          <input id="subdomain-owner" name="business_owner" maxlength="128" required>
          <label for="subdomain-owns">Responsibilities owned (one per line)</label>
          <textarea id="subdomain-owns" name="owns" required></textarea>
          <label for="subdomain-excludes">Responsibilities excluded (one per line)</label>
          <textarea id="subdomain-excludes" name="does_not_own" required></textarea>
          <div class="actions"><button type="submit">Propose subdomain</button></div></form>{% endif %}
          </details>{% endif %}""",
          profile=profile, interactions=interactions, domain=domain,
          concepts=registry.in_domain(domain), workflow=workflow, csrf=csrf(),
          subdomains=subdomains, registry=registry)

    @app.post("/domain/<domain>/propose-profile")
    def propose_domain_profile(domain):
        if workflow is None:
            abort(404)
        check_csrf()
        try:
            proposal_id = workflow.propose_domain_profile(
                domain, "local-demo", request.form.get("business_owner", ""),
                request.form.get("purpose", ""), request.form.get("owns", "").splitlines(),
                request.form.get("does_not_own", "").splitlines(),
            )
        except WorkflowError as error:
            return page("Proposal rejected", '<p class="error">{{ error }}</p>', error=str(error)), 400
        return redirect(url_for("review", proposal_id=proposal_id))

    @app.post("/domain/<parent_domain>/propose-subdomain")
    def propose_subdomain(parent_domain):
        if workflow is None:
            abort(404)
        check_csrf()
        try:
            proposal_id = workflow.propose_subdomain(
                parent_domain, request.form.get("subdomain", ""),
                request.form.get("name", ""), request.form.get("purpose", ""),
                request.form.get("business_owner", ""),
                request.form.get("owns", "").splitlines(),
                request.form.get("does_not_own", "").splitlines(), "local-demo",
            )
        except WorkflowError as error:
            return page("Proposal rejected", '<p class="error">{{ error }}</p>', error=str(error)), 400
        return redirect(url_for("review", proposal_id=proposal_id))

    @app.post("/domain/<domain>/propose-owner")
    def propose_domain_owner(domain):
        if workflow is None:
            abort(404)
        check_csrf()
        try:
            proposal_id = workflow.propose_domain_owner(
                domain, "local-demo", request.form.get("business_owner", "")
            )
        except WorkflowError as error:
            return page("Proposal rejected", '<p class="error">{{ error }}</p>', error=str(error)), 400
        return redirect(url_for("review", proposal_id=proposal_id))

    @app.post("/domain/<domain>/propose-concept")
    def propose_new_concept(domain):
        if workflow is None:
            abort(404)
        check_csrf()
        try:
            proposal_id = workflow.propose_new_concept(
                domain, request.form.get("name", ""), "local-demo",
                request.form.get("description", ""), request.form.get("tech_owner", ""),
                request.form.get("value_type", ""),
            )
        except WorkflowError as error:
            return page("Proposal rejected", '<p class="error">{{ error }}</p>', error=str(error)), 400
        return redirect(url_for("review", proposal_id=proposal_id))

    @app.get("/domain/<domain>/interaction/<int:index>/contract")
    def contract_file(domain, index):
        profile = registry.domain_profiles.get(domain)
        interactions = profile.get("interactions", []) if profile else []
        if index >= len(interactions):
            abort(404)
        path = verified_contract(interactions[index])
        if path is None:
            abort(404)
        return send_file(path, mimetype="application/yaml")

    @app.get("/concept/<path:concept_id>")
    def concept(concept_id):
        if workflow is None:
            published = registry.get(concept_id)
            if published is None:
                abort(404)
            return page(published.id, """
              <p class="muted">Business owner: {{ published.business_owner }}</p>
              <h2>Published meaning</h2><pre>{{ published.description }}</pre>
              {% if published.enum_values %}<p>Values: {{ published.enum_values | join(', ') }}</p>{% endif %}
              """, published=published)
        try:
            current = workflow.current(concept_id)
        except WorkflowError:
            abort(404)
        return page(current["concept_id"], """
          <p class="muted">Business owner: {{ current.business_owner }}</p>
          <form method="post" action="{{ url_for('propose', concept_id=current.concept_id) }}">
          <input type="hidden" name="csrf" value="{{ csrf }}">
          <label for="description">Business definition</label>
          <textarea id="description" name="description" maxlength="4000" required>{{ current.description }}</textarea>
          {% for value, meaning in current.value_descriptions.items() %}
          <label for="value-{{ loop.index }}">{{ value }}: business meaning</label>
          <textarea class="value" id="value-{{ loop.index }}" name="value:{{ value }}"
            maxlength="1000" required>{{ meaning }}</textarea>{% endfor %}
          <div class="actions"><button type="submit">Create proposal</button></div></form>""",
          current=current, csrf=csrf())

    @app.post("/concept/<path:concept_id>/propose")
    def propose(concept_id):
        if workflow is None:
            abort(404)
        check_csrf()
        try:
            current = workflow.current(concept_id)
            values = {value: request.form.get("value:" + value, "")
                      for value in current["value_descriptions"]}
            proposal_id = workflow.propose(concept_id, "local-demo",
                                           request.form.get("description", ""), values)
        except WorkflowError as error:
            return page("Proposal rejected", '<p class="error">{{ error }}</p>', error=str(error)), 400
        return redirect(url_for("review", proposal_id=proposal_id))

    @app.get("/proposal/<int:proposal_id>")
    def review(proposal_id):
        if workflow is None:
            abort(404)
        try:
            proposal = workflow.get(proposal_id)
            if proposal["kind"] == "edit_concept":
                current = workflow.current(proposal["concept_id"])
            elif proposal["kind"] in {"update_domain_owner", "update_domain_profile"}:
                current = workflow.current_domain_profile(proposal["concept_id"])
            elif proposal["kind"] == "create_subdomain":
                current = {}
            else:
                current = {}
        except WorkflowError:
            abort(404)
        return page("Proposal #" + str(proposal_id), """
          <p class="muted">{{ proposal.content.parent_domain ~ '/' ~ proposal.content.domain if proposal.kind == 'create_subdomain' else proposal.concept_id }} &middot; {{ proposal.state }}
          {% if proposal.approver %}&middot; Approved by {{ proposal.approver }}{% endif %}</p>
          {% if proposal.kind in ['update_domain_owner', 'update_domain_profile'] %}<div class="comparison">
          <section><h2>Current domain profile</h2><p><strong>Owner:</strong> {{ current.business_owner }}</p>
          <p><strong>Purpose:</strong> {{ current.purpose }}</p>
          <p><strong>Owns:</strong> {{ current.owns | join('; ') }}</p>
          <p><strong>Does not own:</strong> {{ current.does_not_own | join('; ') }}</p></section>
          <section><h2>Proposed domain profile</h2><p><strong>Owner:</strong> {{ proposal.content.business_owner }}</p>
          <p><strong>Purpose:</strong> {{ proposal.content.purpose }}</p>
          <p><strong>Owns:</strong> {{ proposal.content.owns | join('; ') }}</p>
          <p><strong>Does not own:</strong> {{ proposal.content.does_not_own | join('; ') }}</p></section></div>
          {% elif proposal.kind == 'create_subdomain' %}<div class="comparison">
          <section><h2>Parent domain</h2><p>{{ proposal.content.parent_domain }}</p>
          <p>This subdomain does not exist yet.</p></section><section><h2>Proposed subdomain</h2>
          <p><strong>ID:</strong> {{ proposal.content.domain }}</p>
          <p><strong>Name:</strong> {{ proposal.content.name }}</p>
          <p><strong>Business owner:</strong> {{ proposal.content.business_owner }}</p>
          <p><strong>Purpose:</strong> {{ proposal.content.purpose }}</p>
          <p><strong>Owns:</strong> {{ proposal.content.owns | join('; ') }}</p>
          <p><strong>Does not own:</strong> {{ proposal.content.does_not_own | join('; ') }}</p>
          </section></div>
          {% elif proposal.kind == 'new_concept' %}<div class="comparison"><section><h2>Current vocabulary</h2>
          <p>This concept does not exist yet.</p></section><section><h2>Proposed concept</h2>
          <p><strong>ID:</strong> {{ proposal.concept_id }}</p>
          <p><strong>Business owner:</strong> {{ proposal.content.business_owner }}</p>
          <p><strong>Technical owner:</strong> {{ proposal.content.tech_owner }}</p>
          <p><strong>Type:</strong> {{ proposal.content.type }}</p>
          <pre>{{ proposal.content.description }}</pre></section></div>
          {% else %}<div class="comparison"><section><h2>Published meaning</h2>
          <pre>{{ current.description }}</pre>{% for value, meaning in current.value_descriptions.items() %}
          <strong>{{ value }}</strong><pre>{{ meaning }}</pre>{% endfor %}</section>
          <section><h2>Proposed meaning</h2><pre>{{ proposal.content.description }}</pre>
          {% for value, meaning in proposal.content.value_descriptions.items() %}
          <strong>{{ value }}</strong><pre>{{ meaning }}</pre>{% endfor %}</section></div>{% endif %}
          {% if proposal.state == 'draft' %}<form method="post" action="{{ url_for('act', proposal_id=proposal.id, action='approve') }}">
          <input type="hidden" name="csrf" value="{{ csrf }}"><button type="submit">Approve in demo</button></form>{% endif %}
          {% if proposal.state == 'approved' %}<form method="post" action="{{ url_for('act', proposal_id=proposal.id, action='apply') }}">
          <input type="hidden" name="csrf" value="{{ csrf }}"><button type="submit" class="secondary">Apply to local YAML</button></form>{% endif %}
          """, proposal=proposal, current=current, csrf=csrf())

    @app.post("/proposal/<int:proposal_id>/<action>")
    def act(proposal_id, action):
        nonlocal registry
        if workflow is None:
            abort(404)
        check_csrf()
        try:
            if action == "approve":
                workflow.approve(proposal_id, approver)
            elif action == "apply":
                workflow.apply(proposal_id)
                registry = compile_registry(root)
            else:
                abort(404)
        except (Conflict, WorkflowError) as error:
            return page("Cannot update proposal", '<p class="error">{{ error }}</p>', error=str(error)), 409
        return redirect(url_for("review", proposal_id=proposal_id))

    return app


def main():
    if os.environ.get("VOCAB_LOCAL_DEMO") != "1":
        raise SystemExit("Set VOCAB_LOCAL_DEMO=1 to run the unauthenticated local pilot")
    vocabulary_root = Path(os.environ.get(
        "VOCABULARY_SOURCE_PATH", ROOT.parent / "domain-vocabulary" / "vocabulary"
    ))
    registry_artifact = os.environ.get("VOCABULARY_ARTIFACT")
    app = create_app(
        vocabulary_root,
        ROOT / "var" / "business-drafts.sqlite3",
        "demo-orders-po",
        Path(registry_artifact) if registry_artifact else None,
        contract_root=ROOT.parent,
    )
    app.run(host="127.0.0.1", port=int(os.environ.get("VOCAB_DEMO_PORT", "8765")), debug=False)


if __name__ == "__main__":
    main()