"""API smoke tests for /health, /version, POST /claims, and GET /claims/{id}."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from backend.routes import get_repo
from database.queries import InMemoryRepo


def _client_with_fresh_repo() -> TestClient:
    repo = InMemoryRepo()
    app.dependency_overrides[get_repo] = lambda: repo
    return TestClient(app)


def test_health():
    c = _client_with_fresh_repo()
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/").json()["docs"] == "/docs"


def test_version():
    c = _client_with_fresh_repo()
    assert {"commit_sha", "model_version"} <= set(c.get("/version").json())


def test_submit_and_get_claim_approve_and_duplicate():
    c = _client_with_fresh_repo()
    payload = {
        "form": {
            "employee_id": "E501",
            "grade": "G3",
            "trip_purpose": "Client visit",
            "trip_start": "2025-11-01",
            "trip_end": "2025-11-05",
            "submitted_on": "2025-11-06",
        },
        "bill_text": (
            "Vendor: Spice Garden\n"
            "Category: meal\n"
            "Bill No: INV-API-001\n"
            "Date: 2025-11-02\n"
            "GSTIN: 29ABCDE1234F1Z5\n"
            "Total: Rs 420.00\n"
        ),
    }
    resp = c.post("/claims", json=payload)
    assert resp.status_code == 201
    body = resp.json()
    assert body["decision"] == "approve"
    assert body["rule_id"] == "NONE"

    cid = body["claim_id"]
    fetched = c.get(f"/claims/{cid}")
    assert fetched.status_code == 200
    assert fetched.json()["decision"]["rule_id"] == "NONE"

    dup = c.post("/claims", json=payload)
    assert dup.status_code == 201
    assert dup.json()["decision"] == "reject"
    assert dup.json()["rule_id"] == "R06"


def test_get_missing_claim_404_and_invalid_dates_422():
    c = _client_with_fresh_repo()
    assert c.get("/claims/99999").status_code == 404
    bad = c.post(
        "/claims",
        json={
            "form": {
                "employee_id": "E501",
                "grade": "G3",
                "trip_start": "2025-11-05",
                "trip_end": "2025-11-01",
                "submitted_on": "2025-11-06",
            },
            "bill_text": "Vendor: X",
        },
    )
    assert bad.status_code == 422


def test_file_upload_list_and_ready():
    c = _client_with_fresh_repo()
    form = {
        "employee_id": "E777",
        "grade": "G2",
        "trip_purpose": "Site visit",
        "trip_start": "2025-11-01",
        "trip_end": "2025-11-03",
        "submitted_on": "2025-11-04",
    }
    bill = b"Vendor: Metro Cabs\nCategory: cab\nBill No: CB-UP-1\nDate: 2025-11-02\nTime: 14:00\n" \
           b"GSTIN: 29ABCDE1234F1Z5\nTotal: Rs 450.00\n"
    import json

    resp = c.post("/claims/file", data={"form_json": json.dumps(form)}, files={"bill": ("bill.txt", bill)})
    assert resp.status_code == 201
    body = resp.json()
    assert (body["decision"], body["rule_id"]) == ("reject", "R02")
    assert body["policy_context"][0]["rule_id"] == "R02"
    assert body["explanation"] is None  # Ollama unreachable in tests -> no explanation, no failure

    rows = c.get("/claims", params={"employee_id": "E777"}).json()
    assert [r["rule_id"] for r in rows] == ["R02"]

    assert c.post("/claims/file", data={"form_json": "{"}, files={"bill": ("b.txt", bill)}).status_code == 422
    assert c.get("/ready").json()["status"] == "degraded"


def test_policy_list_and_search_without_embeddings():
    c = _client_with_fresh_repo()
    rules = c.get("/policy").json()
    assert {r["rule_id"] for r in rules} >= {"R01", "R10", "PRECEDENCE"}
    hits = c.get("/policy/search", params={"q": "taxi ride after 9 pm", "category": "cab"}).json()
    assert hits and all(h["rule_id"] != "R03" for h in hits)  # hotel rule filtered out by category scope
    assert c.get("/policy/search", params={"q": "x"}).status_code == 422
