"""Tests for API bearer-token protection."""

from __future__ import annotations

import secrets

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.models import Supplier
from backend.tests.conftest import (
    make_authenticated_test_client,
)


PROTECTED_REQUESTS = [
    ("GET", "/api/v1/suppliers", None),
    ("POST", "/api/v1/suppliers", {"name": "Unauthorized Supplier"}),
    ("GET", "/api/v1/suppliers/1", None),
    ("PATCH", "/api/v1/suppliers/1", {"name": "Unauthorized Supplier"}),
    ("DELETE", "/api/v1/suppliers/1", None),
    ("GET", "/api/v1/inventory", None),
    (
        "POST",
        "/api/v1/inventory",
        {
            "product_name": "Unauthorized Product",
            "available_quantity": 1,
            "reorder_threshold": 1,
        },
    ),
    (
        "PATCH",
        "/api/v1/inventory/1",
        {"available_quantity": 2},
    ),
    ("GET", "/api/v1/inventory/low-stock", None),
    ("GET", "/api/v1/orders", None),
    (
        "POST",
        "/api/v1/orders",
        {"product_name": "Unauthorized Product", "quantity": 1},
    ),
    ("GET", "/api/v1/orders/1", None),
    ("PATCH", "/api/v1/orders/1", {"status": "processing"}),
    (
        "PATCH",
        "/api/v1/orders/1/status",
        {"status": "processing"},
    ),
    (
        "POST",
        "/api/v1/disruptions/analyze",
        {"supplier_id": "SUP-001"},
    ),
    ("GET", "/api/v1/disruptions/history", None),
    ("GET", "/api/v1/disruptions/history/1", None),
    ("GET", "/api/v1/agent/status", None),
    ("POST", "/api/v1/agent/analyze", None),
    ("GET", "/api/v1/agent/reports", None),
    ("GET", "/api/v1/agent/reports/1", None),
    ("GET", "/api/v1/agent/decisions", None),
    ("GET", "/api/v1/agent/decisions/1", None),
    ("GET", "/api/v1/agent/plans", None),
    ("GET", "/api/v1/agent/plans/1", None),
]


@pytest.mark.parametrize(("method", "path", "payload"), PROTECTED_REQUESTS)
def test_protected_routes_reject_missing_bearer_token(method, path, payload):
    client = TestClient(app)

    response = client.request(method, path, json=payload)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert "API_ACCESS_TOKEN" not in response.text


def test_wrong_bearer_token_is_rejected_without_echoing_credential():
    wrong_token = secrets.token_urlsafe(32)
    client = TestClient(app)

    response = client.post(
        "/api/v1/suppliers",
        json={"name": "Unauthorized Supplier"},
        headers={"Authorization": f"Bearer {wrong_token}"},
    )

    assert response.status_code == 401
    assert wrong_token not in response.text


def test_authorized_supplier_write_and_agent_analysis_succeed():
    client = make_authenticated_test_client(app)

    supplier_response = client.post(
        "/api/v1/suppliers",
        json={
            "supplier_code": f"SUP-AUTH-{secrets.token_hex(4)}",
            "name": "Authorized Supplier",
        },
    )
    assert supplier_response.status_code == 201

    analysis_response = client.post("/api/v1/agent/analyze")
    assert analysis_response.status_code == 201


def test_unauthorized_supplier_write_does_not_change_records(db_session):
    before = db_session.query(Supplier).count()
    response = TestClient(app).post(
        "/api/v1/suppliers",
        json={"name": "Unauthorized Supplier"},
    )

    assert response.status_code == 401
    assert db_session.query(Supplier).count() == before


def test_authenticated_read_only_management_endpoint_succeeds():
    response = make_authenticated_test_client(app).get("/api/v1/suppliers")

    assert response.status_code == 200


def test_health_endpoint_remains_public():
    response = TestClient(app).get("/health")

    assert response.status_code == 200


def test_missing_server_token_fails_closed(monkeypatch):
    monkeypatch.delenv("API_ACCESS_TOKEN")
    response = TestClient(app).post(
        "/api/v1/suppliers",
        json={"name": "Unauthorized Supplier"},
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "API access is not configured."}
