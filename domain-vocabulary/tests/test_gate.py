"""Tests for the parts where being wrong is expensive.

A gate that passes bad specs is worse than no gate -- it produces false
confidence, which is the exact failure mode the whole initiative exists to
eliminate. So the cases below are mostly about the gate NOT letting something
through, plus the ratchet behaving as promised.
"""

from __future__ import annotations

import sys
import subprocess
import shutil
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from vocab import adapter as adapter_mod  # noqa: E402
from vocab.baseline import Baseline  # noqa: E402
from vocab.diff import compare  # noqa: E402
from vocab.lint import lint  # noqa: E402
from vocab.registry import CompileError, compile_registry  # noqa: E402
from vocab.specs import Spec, SpecField, read  # noqa: E402

VOCAB_ROOT = REPO_ROOT / "vocabulary"
SERVICES = REPO_ROOT / "tests/fixtures/services"


@pytest.fixture(scope="module")
def registry():
    return compile_registry(VOCAB_ROOT)


def make_spec(fields: list[SpecField]) -> Spec:
    return Spec(path=Path("t.openapi.yaml"), kind="openapi", title="t",
                version="1.0.0", domain="orders", owner="t@x.com", fields=fields)


def field(name, concept=None, enum=None, dtype=None, schema="Order") -> SpecField:
    return SpecField(
        spec=Path("t.openapi.yaml"), kind="openapi", schema=schema, name=name,
        line=1, declared_type=dtype, enum_values=enum or [], concept_ref=concept,
    )


# --------------------------------------------------------------------------
# registry compilation
def test_gap_report_matches_ratchet_and_provisional_behavior(registry):
    from vocab.report import gap_report

    spec = make_spec([
        field("day_pl"),
        field("settlement_currency", concept="local/pnl/settlement_currency"),
    ])
    for spec_field in spec.fields:
        spec_field.spec = Path("specs/pnl.openapi.yaml")
    result = lint([spec], registry, Baseline.empty(), mode="ratchet")

    report = gap_report(result, registry, "datalake-consumer")

    assert "| Provisional concept warnings | 1 |" in report
    assert "specs/pnl.openapi.yaml:1" in report
    assert "verify CI uses ratchet mode" in report
    assert "does not open a proposal or enforce an expiry" in report
    assert "Fix the conflicts above" not in report


# --------------------------------------------------------------------------


def test_registry_compiles_with_expected_domains(registry):
    assert registry.version
    assert {"brokerage", "orders", "accounts", "pnl", "shared"} <= set(registry.domains())
    assert registry.domain_profiles["orders"]["parent_domain"] == "brokerage"
    assert registry.domain_profiles["accounts"]["parent_domain"] == "brokerage"


def test_registry_rejects_undocumented_parent_domain(tmp_path):
    root = tmp_path / "vocabulary"
    domain = root / "domains/orders/v1"
    domain.mkdir(parents=True)
    (root / "VERSION").write_text("test\n")
    (domain / "domain.yaml").write_text(
        "domain: orders\nname: Orders\nparent_domain: missing\n"
        "business_owner: orders-po\npurpose: Orders.\n"
        "owns: [Orders]\ndoes_not_own: [Accounts]\ninteractions: []\n"
    )
    with pytest.raises(CompileError, match="parent_domain"):
        compile_registry(root)


def test_enum_concept_carries_canonical_values(registry):
    c = registry.get("orders/v1/order_status")
    assert c.enum_values == ["open", "filled", "canceled", "pending"]


def test_alias_records_which_canonical_value_it_maps_to(registry):
    """The adapter generator depends on this link; without it the mapping is wrong."""
    c = registry.get("orders/v1/order_status")
    legacy_zero = [a for a in c.aliases if a.source == "LegacyOMS" and a.value == 0]
    assert len(legacy_zero) == 1
    assert legacy_zero[0].canonical == "open"


def test_protected_aliases_never_sunset(registry):
    c = registry.get("orders/v1/order_status")
    partner_api = [a for a in c.aliases if a.source == "PartnerAPI"]
    assert partner_api, "PartnerAPI aliases should exist"
    assert all(a.protected for a in partner_api), "external API values must be permanent"


def test_deprecations_layer_over_concepts(registry):
    c = registry.get("orders/v1/order_state")
    assert c is not None and c.deprecated
    assert c.replacement == "orders/v1/order_status"


def test_registry_roundtrips_through_json(registry, tmp_path):
    from vocab.registry import Registry

    path = registry.write(tmp_path / "r.json")
    loaded = Registry.load(path)
    assert loaded.version == registry.version
    assert set(loaded.concepts) == set(registry.concepts)
    a = loaded.get("orders/v1/order_status").aliases[0]
    assert a.canonical, "canonical link must survive serialization"
    assert loaded.get("orders/v1/order_status").business_owner == "orders-product-owners"
    assert loaded.get("orders/v1/order_id").tech_owner == "brokerage-platform-team@example.com"
    assert loaded.domain_profiles["orders"]["interactions"][0]["operation"] == "POST /orders"


def test_registry_loads_legacy_owner_key_but_emits_tech_owner(registry, tmp_path):
    import json

    from vocab.registry import Registry

    path = registry.write(tmp_path / "registry.json")
    data = json.loads(path.read_text())
    concept = data["concepts"]["orders/v1/order_id"]
    concept["owner"] = concept.pop("tech_owner")
    path.write_text(json.dumps(data))

    loaded = Registry.load(path)
    assert loaded.get("orders/v1/order_id").tech_owner == "brokerage-platform-team@example.com"
    assert "tech_owner" in loaded.to_dict()["concepts"]["orders/v1/order_id"]


def test_registry_accepts_legacy_yaml_owner_key(tmp_path):
    root = tmp_path / "vocabulary"
    shutil.copytree(VOCAB_ROOT, root)
    concept_file = root / "domains/orders/v1/concepts.yaml"
    concept_file.write_text(concept_file.read_text().replace(
        "  tech_owner: brokerage-platform-team@example.com",
        "  owner: brokerage-platform-team@example.com", 1,
    ))

    loaded = compile_registry(root)
    assert loaded.get("orders/v1/order_id").tech_owner == "brokerage-platform-team@example.com"


# --------------------------------------------------------------------------
# the rules
# --------------------------------------------------------------------------


def test_missing_concept_reference_is_an_error(registry):
    result = lint([make_spec([field("customerTier")])], registry, mode="strict")
    assert [f.rule for f in result.errors] == ["vocab-field-must-reference-concept"]


def test_missing_reference_suggests_a_concept_via_alias(registry):
    result = lint([make_spec([field("ord_status")])], registry, mode="strict")
    detail = " ".join(result.errors[0].detail)
    assert "orders/v1/order_status" in detail


def test_legacy_field_name_is_rejected(registry):
    result = lint(
        [make_spec([field("ord_status", concept="orders/v1/order_status")])],
        registry, mode="strict",
    )
    rules = [f.rule for f in result.errors]
    assert "vocab-concept-name-matches-vocabulary" in rules


def test_non_canonical_enum_value_is_rejected_with_its_mapping(registry):
    result = lint(
        [make_spec([field("order_status", concept="orders/v1/order_status",
                          enum=["Active"])])],
        registry, mode="strict",
    )
    enum_errors = [f for f in result.errors if f.rule == "vocab-enums-must-be-canonical"]
    assert len(enum_errors) == 1
    assert "migrate to 'open'" in " ".join(enum_errors[0].detail)


def test_canonical_enum_values_pass(registry):
    result = lint(
        [make_spec([field("order_status", concept="orders/v1/order_status",
                          enum=["open", "filled", "canceled", "pending"])])],
        registry, mode="strict",
    )
    assert result.errors == []


def test_deprecated_concept_is_rejected(registry):
    result = lint(
        [make_spec([field("order_state", concept="orders/v1/order_state")])],
        registry, mode="strict",
    )
    assert "vocab-no-deprecated-concepts" in [f.rule for f in result.errors]


def test_unknown_concept_is_rejected(registry):
    result = lint(
        [make_spec([field("whatever", concept="orders/v1/not_a_thing")])],
        registry, mode="strict",
    )
    assert [f.rule for f in result.errors] == ["vocab-concept-must-exist"]


def test_type_disagreement_is_rejected(registry):
    result = lint(
        [make_spec([field("trade_quantity", concept="orders/v1/trade_quantity",
                          dtype="string")])],
        registry, mode="strict",
    )
    assert "vocab-type-must-match-concept" in [f.rule for f in result.errors]


# --------------------------------------------------------------------------
# provisional concepts -- the escape hatch
# --------------------------------------------------------------------------


def test_provisional_concept_warns_but_does_not_block(registry):
    result = lint(
        [make_spec([field("venue", concept="local/orders/venue")])],
        registry, mode="strict",
    )
    assert result.errors == []
    assert len(result.warnings) == 1
    assert not result.blocked


def test_provisional_warning_does_not_promise_automatic_expiry(registry):
    result = lint(
        [make_spec([field("venue", concept="local/orders/venue")])],
        registry, mode="strict", today=date(2026, 9, 1),
    )
    detail = " ".join(result.warnings[0].detail)
    assert "automatic expiry is not enforced" in detail
    assert "no PR is opened automatically" in detail


# --------------------------------------------------------------------------
# the ratchet
# --------------------------------------------------------------------------


def test_report_mode_never_blocks(registry):
    result = lint([make_spec([field("customerTier")])], registry, mode="report")
    assert result.errors
    assert not result.blocked
    assert result.exit_code == 0


def test_strict_mode_blocks_on_any_error(registry):
    result = lint([make_spec([field("customerTier")])], registry, mode="strict")
    assert result.blocked and result.exit_code == 1


def test_ratchet_grandfathers_baselined_fields(registry):
    f = field("customerTier")
    baseline = Baseline(entries={f.key: "pre-existing"})
    result = lint([make_spec([f])], registry, baseline, mode="ratchet")
    assert not result.blocked
    assert result.baselined == 1


def test_ratchet_still_blocks_a_new_field(registry):
    """The whole point: old debt frozen, new debt impossible."""
    old = field("customerTier")
    new = field("brandNewField")
    baseline = Baseline(entries={old.key: "pre-existing"})
    result = lint([make_spec([old, new])], registry, baseline, mode="ratchet")
    assert result.blocked
    assert len(result.errors) == 1
    assert result.errors[0].field.name == "brandNewField"


def test_strict_ignores_the_baseline(registry):
    f = field("customerTier")
    baseline = Baseline(entries={f.key: "pre-existing"})
    result = lint([make_spec([f])], registry, baseline, mode="strict")
    assert result.blocked, "strict must not honour the baseline"


def test_baseline_prune_drops_only_now_passing_entries():
    baseline = Baseline(entries={"a": "x", "b": "y", "c": "z"})
    removed = baseline.prune(still_failing={"b"})
    assert removed == ["a", "c"]
    assert set(baseline.entries) == {"b"}


def test_baseline_roundtrip(tmp_path):
    b = Baseline(created="2026-09-18", vocabulary_version="2026.Q3.1",
                 entries={"k": "reason"})
    loaded = Baseline.load(b.write(tmp_path / ".vocab-baseline.yaml"))
    assert loaded.entries == {"k": "reason"}
    assert loaded.vocabulary_version == "2026.Q3.1"


def test_unknown_mode_is_rejected(registry):
    with pytest.raises(ValueError):
        lint([], registry, mode="banana")


def test_cli_rejects_missing_specs(tmp_path):
    from vocab.__main__ import main

    assert main(["lint", str(tmp_path)]) == 2
    with pytest.raises(SystemExit) as error:
        main(["coverage", str(tmp_path)])
    assert error.value.code == 2


def test_coverage_fails_on_service_drift_and_missing_artifact(tmp_path, monkeypatch):
    from vocab import __main__ as cli

    monkeypatch.setattr(cli, "DEFAULT_PKG_REGISTRY", tmp_path)
    with pytest.raises(SystemExit) as error:
        cli.main(["coverage", str(SERVICES / "crm-customer-sync")])
    assert error.value.code == 2

    registry = compile_registry(VOCAB_ROOT)
    registry.write(tmp_path / f"registry-{registry.version}.json")
    assert cli.main(["coverage", str(SERVICES / "crm-customer-sync")]) == 1


def test_diff_uses_service_repository_history(tmp_path):
    from vocab.__main__ import main

    specs = tmp_path / "specs"
    specs.mkdir()
    contract = specs / "sample.openapi.yaml"
    contract.write_text("openapi: 3.0.0\ninfo: {version: 1.0.0}\ncomponents:\n"
                        "  schemas:\n    Order:\n      properties:\n"
                        "        order_id: {type: string}\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "add", "specs/sample.openapi.yaml"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                    "commit", "-qm", "base"], cwd=tmp_path, check=True)
    contract.write_text("openapi: 3.0.0\ninfo: {version: 1.0.0}\ncomponents:\n"
                        "  schemas:\n    Order:\n      properties: {}\n")

    assert main(["diff", "--base", "HEAD", "--specs", str(specs)]) == 1


# --------------------------------------------------------------------------
# adapter generation
# --------------------------------------------------------------------------


def test_adapter_maps_legacy_values_to_canonical(registry):
    config = adapter_mod.generate(registry, domain="orders")
    pairs = {
        (m["source_system"], m["source_field"], m["source_value"]): m["canonical_value"]
        for m in config["mappings"]
    }
    assert pairs[("LegacyOMS", "ord_status", 0)] == "open"
    assert pairs[("CRM", "OrderStatus", "Active")] == "open"
    assert pairs[("PartnerAPI", "status", "WORKING")] == "open"
    assert pairs[("LegacyOMS", "ord_status", 1)] == "filled"


def test_adapter_records_sunset_dates(registry):
    config = adapter_mod.generate(registry, domain="orders")
    partner_api = [m for m in config["mappings"] if m["source_system"] == "PartnerAPI"]
    assert partner_api and all(m["sunset"] == "never" for m in partner_api)


def test_adapter_is_scoped_by_domain(registry):
    orders = adapter_mod.generate(registry, domain="orders")
    assert all(m["concept"].startswith("orders/") for m in orders["mappings"])


# --------------------------------------------------------------------------
# spec readers
# --------------------------------------------------------------------------


def test_reads_concept_refs_from_openapi():
    spec = read(SERVICES / "brokerage-orders-api/specs/orders.openapi.yaml")
    refs = {f.name: f.concept_ref for f in spec.fields}
    assert refs["order_status"] == "orders/v1/order_status"
    assert refs["account_id"] == "accounts/v1/account_id"


def test_reads_concept_options_from_proto():
    spec = read(SERVICES / "brokerage-orders-api/specs/orders.proto")
    refs = {f.name: f.concept_ref for f in spec.fields}
    assert refs["order_id"] == "orders/v1/order_id"
    assert refs["trade_quantity"] == "orders/v1/trade_quantity"
    assert spec.fields[0].schema == "Order"


def test_proto_scalar_types_normalise_to_json_types():
    spec = read(SERVICES / "brokerage-orders-api/specs/orders.proto")
    types = {f.name: f.declared_type for f in spec.fields}
    assert types["trade_quantity"] == "number"
    assert types["order_id"] == "string"


def test_reads_asyncapi():
    spec = read(SERVICES / "crm-customer-sync/specs/customer.asyncapi.yaml")
    assert spec.kind == "asyncapi"
    assert "ord_status" in {f.name for f in spec.fields}


# --------------------------------------------------------------------------
# end-to-end over the real service repos
# --------------------------------------------------------------------------


def test_reference_service_is_fully_canonical(registry):
    from vocab.specs import read_all

    specs = read_all(SERVICES / "brokerage-orders-api/specs")
    result = lint(specs, registry, mode="strict")
    assert result.errors == [], [f.message for f in result.errors]


def test_drifted_service_is_blocked(registry):
    from vocab.specs import read_all

    specs = read_all(SERVICES / "crm-customer-sync/specs")
    result = lint(specs, registry, mode="strict")
    assert result.blocked
    rules = {f.rule for f in result.errors}
    assert "vocab-concept-name-matches-vocabulary" in rules
    assert "vocab-enums-must-be-canonical" in rules
    assert "vocab-no-deprecated-concepts" in rules
    assert "vocab-field-must-reference-concept" in rules


# --------------------------------------------------------------------------
# breaking changes
# --------------------------------------------------------------------------


def test_removing_a_field_is_breaking():
    old = make_spec([field("a", concept="orders/v1/order_id"), field("b")])
    new = make_spec([field("a", concept="orders/v1/order_id")])
    changes = compare(old, new)
    removed = [c for c in changes if c.kind == "field-removed"]
    assert len(removed) == 1 and removed[0].breaking


def test_adding_a_field_is_not_breaking():
    old = make_spec([field("a")])
    new = make_spec([field("a"), field("b")])
    changes = compare(old, new)
    assert all(not c.breaking for c in changes)


def test_narrowing_a_type_is_breaking():
    old = make_spec([field("a", dtype="number")])
    new = make_spec([field("a", dtype="string")])
    assert any(c.kind == "type-changed" and c.breaking for c in compare(old, new))


def test_removing_an_enum_value_is_breaking():
    old = make_spec([field("s", enum=["open", "filled"])])
    new = make_spec([field("s", enum=["open"])])
    assert any(c.kind == "enum-value-removed" and c.breaking for c in compare(old, new))


# --------------------------------------------------------------------------
# catalog
# --------------------------------------------------------------------------


def test_catalog_builds_a_page_per_concept_plus_domains(registry):
    from vocab.catalog import build_pages

    pages = build_pages(registry)
    titles = {p["title"] for p in pages}
    assert "Canonical Vocabulary" in titles
    assert "Vocabulary — orders" in titles
    assert "order_status (orders)" in titles
    assert len(pages) == 1 + len(registry.domains()) + len(registry.concepts)


def test_orders_domain_explains_boundary_and_interaction(registry):
    from vocab.catalog import render_domain

    page = render_domain(registry, "orders")
    assert "Order identity and lifecycle status" in page
    assert "Account identity and eligibility" in page
    assert "POST /orders" in page
    assert "services/brokerage-orders-api/specs/orders.openapi.yaml" in page
    assert "Ubiquitous language" in page


def test_domain_profile_requires_interaction_details(tmp_path):
    from vocab.registry import CompileError, compile_registry

    profile = tmp_path / "domains" / "orders" / "v1" / "domain.yaml"
    profile.parent.mkdir(parents=True)
    profile.write_text("domain: orders\nname: Orders\npurpose: Test\nbusiness_owner: po\n"
                       "owns: []\ndoes_not_own: []\ninteractions:\n  - name: Place order\n")
    (tmp_path / "VERSION").write_text("test")
    with pytest.raises(CompileError, match="interactions must have complete entries"):
        compile_registry(tmp_path)


def test_catalog_pages_carry_the_do_not_edit_banner(registry):
    from vocab.catalog import build_pages

    for page in build_pages(registry):
        assert "Do not edit it here" in page["body"]


def test_catalog_marks_deprecated_concepts(registry):
    from vocab.catalog import build_pages, render_concept

    body = render_concept(registry, registry.get("orders/v1/order_state"))
    assert "Deprecated since" in body


def test_catalog_identifies_business_owner_and_optional_form_link(registry, monkeypatch):
    from vocab.catalog import render_concept

    concept = registry.get("orders/v1/order_status")
    monkeypatch.setenv("VOCAB_FORM_BASE_URL", "http://127.0.0.1:8765")
    page = render_concept(registry, concept)
    assert "orders-product-owners" in page
    assert "http://127.0.0.1:8765/concept/orders/v1/order_status" in page


def test_catalog_shows_protected_aliases_as_permanent(registry):
    from vocab.catalog import render_concept

    body = render_concept(registry, registry.get("orders/v1/order_status"))
    assert "PERMANENT" in body


# --------------------------------------------------------------------------
# search
# --------------------------------------------------------------------------


def test_search_finds_a_concept_by_business_phrase(registry):
    hits = registry.search("order quantity")
    assert hits and hits[0][1].canonical_name == "trade_quantity"


def test_search_finds_a_concept_by_its_legacy_name(registry):
    hits = registry.search("ord_status")
    assert hits and hits[0][1].canonical_name == "order_status"


def test_suggest_resolves_a_legacy_field_name(registry):
    assert registry.suggest("ord_status").id == "orders/v1/order_status"
    assert registry.suggest("OrderStatus").id == "orders/v1/order_status"


def test_pnl_drift_resolves_to_one_concept(registry):
    """Illustrative drift: two legacy names, one concept."""
    assert registry.suggest("day_pl").id == "pnl/v1/profit_loss"
    assert registry.suggest("day_gain_loss").id == "pnl/v1/profit_loss"
