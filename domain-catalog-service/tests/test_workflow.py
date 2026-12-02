import shutil
import sqlite3
from pathlib import Path

import pytest

from vocab.adapter import generate
from vocab.registry import compile_registry
from domain_catalog_service.workflow import Conflict, Workflow, WorkflowError


def setup_workflow(tmp_path):
    root = tmp_path / "vocabulary"
    domain = root / "domains/orders/v1"
    domain.mkdir(parents=True)
    parent = root / "domains/brokerage/v1"
    parent.mkdir(parents=True)
    (root / "VERSION").write_text("2026.Q3.1\n")
    (parent / "domain.yaml").write_text(
        "domain: brokerage\nname: Brokerage\nbusiness_owner: brokerage-product-owners\n"
        "purpose: Brokerage products and services.\nowns: [Brokerage capabilities]\n"
        "does_not_own: [Customer identity]\ninteractions: []\n"
    )
    (domain / "domain.yaml").write_text(
        "domain: orders\nname: Orders\nparent_domain: brokerage\n"
        "business_owner: orders-product-owners\n"
        "purpose: Track orders.\nowns: [Order lifecycle]\n"
        "does_not_own: [Account identity]\ninteractions: []\n"
    )
    (domain / "concepts.yaml").write_text(
        "# kept\n- concept: order_status\n  domain: orders\n"
        "  business_owner: orders-product-owners\n  description: Old meaning\n"
        "  enum_ref: orders/v1/enums.yaml#values\n"
    )
    (domain / "enums.yaml").write_text(
        "values:\n  values:\n    - canonical: open\n"
        "      description: Old value\n      deprecated_aliases: [{source: CRM, value: Active}]\n"
    )
    return Workflow(root, tmp_path / "drafts.sqlite3", {
        "orders-product-owners": "po@example.com",
        "brokerage-product-owners": "brokerage-po@example.com",
    })


def test_business_approval_and_apply_preserve_legacy_alias(tmp_path):
    workflow = setup_workflow(tmp_path)
    proposal = workflow.propose("orders/v1/order_status", "author@example.com",
                                "New meaning", {"open": "New value"})
    with pytest.raises(WorkflowError, match="approval"):
        workflow.apply(proposal)
    with pytest.raises(WorkflowError, match="business approver"):
        workflow.approve(proposal, "engineer@example.com")
    workflow.approve(proposal, "po@example.com")
    workflow.apply(proposal)
    assert workflow.current("orders/v1/order_status")["description"] == "New meaning"
    assert workflow.current("orders/v1/order_status")["value_descriptions"] == {"open": "New value"}
    assert "deprecated_aliases" in (workflow.root / "domains/orders/v1/enums.yaml").read_text()
    assert "# kept" in (workflow.root / "domains/orders/v1/concepts.yaml").read_text()


def test_concurrent_edit_blocks_approval_and_apply(tmp_path):
    workflow = setup_workflow(tmp_path)
    proposal = workflow.propose("orders/v1/order_status", "author@example.com",
                                "New meaning", {"open": "New value"})
    path = workflow.root / "domains/orders/v1/concepts.yaml"
    path.write_text(path.read_text().replace("Old meaning", "Changed elsewhere"))
    with pytest.raises(Conflict):
        workflow.approve(proposal, "po@example.com")
    assert "Changed elsewhere" in path.read_text()


def test_real_orders_mapping_survives_definition_edit(tmp_path):
    root = tmp_path / "vocabulary"
    shutil.copytree(Path(__file__).resolve().parent / "fixtures" / "vocabulary", root)
    before = generate(compile_registry(root), domain="orders")
    workflow = Workflow(root, tmp_path / "drafts.sqlite3",
                        {"orders-product-owners": "po@example.com"})
    current = workflow.current("orders/v1/order_status")
    proposal = workflow.propose("orders/v1/order_status", "editor@example.com",
                                current["description"] + " Verified by business.",
                                current["value_descriptions"])
    workflow.approve(proposal, "po@example.com")
    workflow.apply(proposal)
    after = generate(compile_registry(root), domain="orders")
    assert before["mappings"] == after["mappings"]
    assert workflow.current("orders/v1/order_status")["description"].endswith(
        "Verified by business."
    )


def test_new_concept_requires_approval_and_is_added_to_vocabulary(tmp_path):
    workflow = setup_workflow(tmp_path)
    proposal = workflow.propose_new_concept(
        "orders", "cancel_reason", "editor@example.com", "Why an order was canceled.",
        "orders-engineering@example.com", "string",
    )
    with pytest.raises(WorkflowError, match="approval"):
        workflow.apply(proposal)
    workflow.approve(proposal, "po@example.com")
    workflow.apply(proposal)

    registry = compile_registry(workflow.root)
    concept = registry.get("orders/v1/cancel_reason")
    assert concept is not None
    assert concept.business_owner == "orders-product-owners"
    assert concept.tech_owner == "orders-engineering@example.com"
    assert concept.description == "Why an order was canceled."


def test_new_concept_rejects_duplicate_and_stale_source(tmp_path):
    workflow = setup_workflow(tmp_path)
    arguments = ("orders", "cancel_reason", "editor@example.com", "Cancellation reason.",
                 "orders-engineering@example.com", "string")
    proposal = workflow.propose_new_concept(*arguments)
    concepts_path = workflow.root / "domains/orders/v1/concepts.yaml"
    concepts_path.write_text(concepts_path.read_text() + "\n- concept: cancel_reason\n  domain: orders\n")
    with pytest.raises(Conflict):
        workflow.approve(proposal, "po@example.com")
    with pytest.raises(WorkflowError, match="already exists"):
        workflow.propose_new_concept(*arguments)


def test_domain_owner_change_requires_current_owner_and_applies(tmp_path):
    workflow = setup_workflow(tmp_path)
    proposal = workflow.propose_domain_owner("orders", "editor@example.com", "new-orders-owners")
    with pytest.raises(WorkflowError, match="business approver"):
        workflow.approve(proposal, "wrong-person@example.com")
    workflow.approve(proposal, "po@example.com")
    workflow.apply(proposal)
    assert workflow.current_domain_owner("orders") == "new-orders-owners"


def test_domain_owner_change_conflicts_if_profile_changes(tmp_path):
    workflow = setup_workflow(tmp_path)
    proposal = workflow.propose_domain_owner("orders", "editor@example.com", "new-orders-owners")
    profile_path = workflow.root / "domains/orders/v1/domain.yaml"
    profile_path.write_text(profile_path.read_text().replace("Track orders.", "Track all orders."))
    with pytest.raises(Conflict):
        workflow.approve(proposal, "po@example.com")


def test_domain_profile_update_preserves_service_owned_interactions(tmp_path):
    workflow = setup_workflow(tmp_path)
    profile_path = workflow.root / "domains/orders/v1/domain.yaml"
    profile_path.write_text(profile_path.read_text().replace(
        "interactions: []",
        "interactions:\n  - name: Place an order\n    intent: Submit an order.\n"
        "    protocol: OpenAPI\n    operation: POST /orders\n"
        "    contract: services/orders/openapi.yaml\n    status: sample\n",
    ))
    proposal = workflow.propose_domain_profile(
        "orders", "editor@example.com", "orders-product-owners",
        "Track all brokerage orders.", ["Order lifecycle"], ["Account identity"],
    )
    workflow.approve(proposal, "po@example.com")
    workflow.apply(proposal)

    profile = workflow.yaml.load(profile_path.read_text())
    assert profile["purpose"] == "Track all brokerage orders."
    assert profile["interactions"][0]["operation"] == "POST /orders"


def test_subdomain_creation_requires_parent_owner_and_creates_profile(tmp_path):
    workflow = setup_workflow(tmp_path)
    proposal = workflow.propose_subdomain(
        "brokerage", "positions", "Positions", "Track customer positions.",
        "positions-product-owners", ["Current holdings"], ["Order execution"],
        "editor@example.com",
    )
    with pytest.raises(WorkflowError, match="business approver"):
        workflow.approve(proposal, "po@example.com")
    workflow.approve(proposal, "brokerage-po@example.com")
    workflow.apply(proposal)

    registry = compile_registry(workflow.root)
    profile = registry.domain_profiles["positions"]
    assert profile["parent_domain"] == "brokerage"
    assert profile["business_owner"] == "positions-product-owners"
    assert registry.in_domain("positions") == []
    assert (workflow.root / "domains/positions/v1/concepts.yaml").read_text() == "[]\n"


def test_subdomain_creation_rejects_existing_id_and_stale_parent(tmp_path):
    workflow = setup_workflow(tmp_path)
    args = ("brokerage", "positions", "Positions", "Track customer positions.",
            "positions-product-owners", ["Current holdings"], ["Order execution"],
            "editor@example.com")
    proposal = workflow.propose_subdomain(*args)
    new_domain = workflow.root / "domains/positions/v1"
    new_domain.mkdir(parents=True)
    (new_domain / "domain.yaml").write_text("domain: positions\n")
    with pytest.raises(Conflict):
        workflow.approve(proposal, "brokerage-po@example.com")
    with pytest.raises(WorkflowError, match="already exists"):
        workflow.propose_subdomain(*args)


def test_existing_proposals_migrate_as_concept_edits(tmp_path):
    workflow = setup_workflow(tmp_path)
    content = '{"description":"New meaning","value_descriptions":{"open":"New value"}}'
    with sqlite3.connect(workflow.database) as db:
        db.execute("DROP TABLE proposals")
        db.execute("""CREATE TABLE proposals (
            id INTEGER PRIMARY KEY, concept_id TEXT NOT NULL, author TEXT NOT NULL,
            base_hash TEXT NOT NULL, content TEXT NOT NULL, content_hash TEXT NOT NULL,
            state TEXT NOT NULL, approver TEXT, approved_at TEXT
        )""")
        db.execute("""INSERT INTO proposals
            (id, concept_id, author, base_hash, content, content_hash, state)
            VALUES (1, ?, ?, ?, ?, ?, 'draft')""",
                   ("orders/v1/order_status", "editor@example.com",
                    workflow._base_hash("orders/v1/order_status"), content, "legacy-hash"))

    migrated = Workflow(workflow.root, workflow.database,
                         {"orders-product-owners": "po@example.com"})
    assert migrated.get(1)["kind"] == "edit_concept"
    migrated.approve(1, "po@example.com")
    assert migrated.get(1)["state"] == "approved"