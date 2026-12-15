"""API smoke tests for /health, /version, POST /claims, and GET /claims/{id}."""
from __future__ import annotations

from fastapi.testclient import TestClient

from claimchecker.api.main import app, get_repo
from claimchecker.db.repo import InMemoryRepo


def _client_with_fresh_repo() -> TestClient:
    repo = InMemoryRepo()
    app.dependency_overrides[get_repo] = lambda: repo
    return TestClient(app)


def test_health():
    c = _client_with_fresh_repo()
    assert c.get("/health").json() == {"status": "ok"}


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
