import re

from domain_catalog_service.web import create_app

from test_workflow import setup_workflow


def sample_contracts(tmp_path):
    path = tmp_path / "brokerage-orders-api" / "specs" / "orders.openapi.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("openapi: 3.1.0\npaths:\n  /orders:\n    post:\n      operationId: placeOrder\n")
    return tmp_path


def test_local_browser_propose_approve_apply(tmp_path):
    workflow = setup_workflow(tmp_path)
    app = create_app(workflow.root, workflow.database, "po@example.com")
    client = app.test_client()
    concept = "/concept/orders/v1/order_status"
    response = client.get(concept)
    assert response.status_code == 200
    token = re.search(rb'name="csrf" value="([^"]+)"', response.data).group(1).decode()
    response = client.post(concept + "/propose", data={
        "csrf": token, "description": "New meaning", "value:open": "New value",
    }, follow_redirects=True)
    assert b"Proposal #1" in response.data
    assert workflow.current("orders/v1/order_status")["description"] == "Old meaning"
    client.post("/proposal/1/approve", data={"csrf": token})
    client.post("/proposal/1/apply", data={"csrf": token})
    assert workflow.current("orders/v1/order_status")["description"] == "New meaning"


def test_browser_rejects_missing_csrf(tmp_path):
    workflow = setup_workflow(tmp_path)
    client = create_app(workflow.root, workflow.database, "po@example.com").test_client()
    assert client.post("/concept/orders/v1/order_status/propose", data={
        "description": "New meaning", "value:open": "New value",
    }).status_code == 403


def test_browser_can_propose_new_concept_and_update_domain_owner(tmp_path):
    workflow = setup_workflow(tmp_path)
    client = create_app(workflow.root, workflow.database, "po@example.com").test_client()
    response = client.get("/domain/orders")
    assert b"Propose new concept" in response.data
    assert b"Propose profile update" in response.data
    assert b'<details class="proposals">' in response.data
    assert b'<details class="proposals" open>' not in response.data
    token = re.search(rb'name="csrf" value="([^"]+)"', response.data).group(1).decode()

    response = client.post("/domain/orders/propose-concept", data={
        "csrf": token, "name": "cancel_reason", "description": "Why the order was canceled.",
        "tech_owner": "orders-engineering@example.com", "value_type": "string",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"orders/v1/cancel_reason" in response.data
    assert b"Why the order was canceled." in response.data
    assert b"orders-engineering@example.com" in response.data
    client.post("/proposal/1/approve", data={"csrf": token})
    response = client.post("/proposal/1/apply", data={"csrf": token}, follow_redirects=True)
    assert response.status_code == 200
    assert b"cancel_reason" in client.get("/domain/orders").data

    response = client.post("/domain/orders/propose-profile", data={
        "csrf": token, "business_owner": "new-orders-owners",
        "purpose": "Track all brokerage orders.",
        "owns": "Order lifecycle\nOrder placement intent",
        "does_not_own": "Account identity\nInstrument reference data",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"new-orders-owners" in response.data
    assert b"Track all brokerage orders." in response.data
    client.post("/proposal/2/approve", data={"csrf": token})
    response = client.post("/proposal/2/apply", data={"csrf": token}, follow_redirects=True)
    assert response.status_code == 200
    assert b"new-orders-owners" in client.get("/").data
    updated_domain = client.get("/domain/orders")
    assert b"Track all brokerage orders." in updated_domain.data
    assert b"Order placement intent" in updated_domain.data


def test_browser_can_create_subdomain_and_refresh_domain_tree(tmp_path):
    workflow = setup_workflow(tmp_path)
    client = create_app(workflow.root, workflow.database, "po@example.com").test_client()
    home = client.get("/")
    assert b"Brokerage</a> domain" in home.data
    assert b">Orders</a>" in home.data
    assert b"/domain/brokerage" in home.data

    response = client.get("/domain/brokerage")
    assert response.status_code == 200
    assert b"Propose a subdomain" in response.data
    token = re.search(rb'name="csrf" value="([^"]+)"', response.data).group(1).decode()
    response = client.post("/domain/brokerage/propose-subdomain", data={
        "csrf": token, "subdomain": "positions", "name": "Positions",
        "purpose": "Track customer positions.", "business_owner": "positions-product-owners",
        "owns": "Current holdings\nPosition valuation", "does_not_own": "Order execution",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Proposed subdomain" in response.data
    assert b"brokerage-product-owners" not in response.data
    assert b"positions-product-owners" in response.data

    client.post("/proposal/1/approve", data={"csrf": token})
    response = client.post("/proposal/1/apply", data={"csrf": token}, follow_redirects=True)
    assert response.status_code == 200
    home = client.get("/")
    assert b"Positions" in home.data
    assert b"/domain/positions" in home.data
    assert b"Subdomain of" in client.get("/domain/positions").data


def test_domain_discovery_from_homepage(tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parent / "fixtures" / "vocabulary"
    contracts = sample_contracts(tmp_path / "contracts")
    client = create_app(root, tmp_path / "drafts.sqlite3", "po@example.com",
                        contract_root=contracts).test_client()
    home = client.get("/")
    assert b"/domain/orders" in home.data
    assert b"orders-product-owners" in home.data
    assert b"Brokerage</a> domain" in home.data
    assert b">Accounts</a>" in home.data
    assert b">Orders</a>" in home.data
    accounts = client.get("/domain/accounts")
    assert accounts.status_code == 200
    assert b"Subdomain of" in accounts.data
    assert b"/domain/brokerage" in accounts.data
    response = client.get("/domain/orders")
    assert response.status_code == 200
    assert b"POST /orders" in response.data
    assert b"Account identity and eligibility" in response.data
    assert b"/concept/orders/v1/order_status" in response.data
    assert b"contract operation verified locally" in response.data
    contract_url = "/domain/orders/interaction/0/contract"
    assert contract_url.encode() in response.data
    contract = client.get(contract_url)
    assert contract.status_code == 200
    assert b"operationId: placeOrder" in contract.data
    assert client.get("/domain/orders/interaction/1/contract").status_code == 404
    (contracts / "brokerage-orders-api" / "specs" / "orders.openapi.yaml").unlink()
    assert b"contract operation unverified" in client.get("/domain/orders").data
    assert client.get(contract_url).status_code == 404


def test_unverified_operation_has_no_contract_link(tmp_path):
    from pathlib import Path

    from vocab.registry import compile_registry

    root = Path(__file__).resolve().parent / "fixtures" / "vocabulary"
    contracts = sample_contracts(tmp_path / "contracts")
    registry = compile_registry(root)
    registry.domain_profiles["orders"]["interactions"][0]["operation"] = "GET /orders"
    artifact = registry.write(tmp_path / "registry.json")
    client = create_app(root, tmp_path / "drafts.sqlite3", "po@example.com",
                        registry_artifact=artifact,
                        contract_root=contracts).test_client()
    response = client.get("/domain/orders")
    assert b"contract operation unverified" in response.data
    assert b"/domain/orders/interaction/0/contract" not in response.data
    assert client.get("/domain/orders/interaction/0/contract").status_code == 404


def test_catalog_reads_a_versioned_registry_artifact(tmp_path):
    from pathlib import Path

    from vocab.registry import compile_registry

    root = Path(__file__).resolve().parent / "fixtures" / "vocabulary"
    artifact = compile_registry(root).write(tmp_path / "registry.json")
    client = create_app(root, tmp_path / "drafts.sqlite3", "po@example.com",
                        registry_artifact=artifact).test_client()
    response = client.get("/domain/orders")
    assert response.status_code == 200
    assert b"POST /orders" in response.data
    response = client.get("/concept/orders/v1/order_status")
    assert response.status_code == 200
    assert b"Approve in demo" not in response.data
    assert b"Create proposal" not in response.data
    assert client.post("/concept/orders/v1/order_status/propose").status_code == 404


def test_artifact_browsing_does_not_read_mutable_source(tmp_path):
    from pathlib import Path

    from vocab.registry import compile_registry

    root = Path(__file__).resolve().parent / "fixtures" / "vocabulary"
    artifact = compile_registry(root).write(tmp_path / "registry.json")
    client = create_app(tmp_path / "missing-source", tmp_path / "drafts.sqlite3",
                        "po@example.com", registry_artifact=artifact).test_client()
    assert b"order_status" in client.get("/concept/orders/v1/order_status").data
    assert b"/domain/orders" in client.get("/").data
    assert b"<h2>Proposals</h2>" not in client.get("/").data


def test_demo_defaults_to_sibling_vocabulary(monkeypatch):
    from pathlib import Path

    from domain_catalog_service import web

    selected = []

    class App:
        def run(self, **kwargs):
            pass

    def capture(root, *args, **kwargs):
        selected.append(root)
        return App()

    monkeypatch.setenv("VOCAB_LOCAL_DEMO", "1")
    monkeypatch.delenv("VOCABULARY_SOURCE_PATH", raising=False)
    monkeypatch.delenv("VOCABULARY_ARTIFACT", raising=False)
    monkeypatch.setattr(web, "create_app", capture)
    web.main()
    assert selected == [Path(__file__).resolve().parents[2] / "domain-vocabulary" / "vocabulary"]