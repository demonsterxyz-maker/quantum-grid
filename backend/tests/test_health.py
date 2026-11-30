"""Tests for Quantum Grid health and data endpoints."""

from __future__ import annotations

from sqlalchemy.exc import SQLAlchemyError

import backend.app.main as main_module
from backend.app.main import app
from backend.tests.conftest import make_authenticated_test_client

client = make_authenticated_test_client(app)


class TestRoot:
    """Tests for the root/project information endpoint."""

    def test_root_returns_project_info(self):
        """GET / should return project information."""
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Quantum Grid"
        assert data["version"] == "0.1.0"


class TestHealth:
    """Tests for the health endpoint."""

    def test_health_endpoint(self):
        """GET /health should return healthy status."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "backend" in data
        assert "database" in data
        assert "database_url" not in data

    def test_health_does_not_disclose_configured_database_url(self, monkeypatch):
        monkeypatch.setenv(
            "DATABASE_URL",
            "postgresql://private-user:private-secret@example.invalid/private-db",
        )
        response = client.get("/health")

        assert response.status_code == 200
        assert "database_url" not in response.json()
        assert "private-secret" not in response.text

    def test_health_sanitizes_database_errors(self, monkeypatch):
        secret = "postgresql://private-user:private-secret@db.invalid/private-db"

        class FailingEngine:
            def connect(self):
                raise SQLAlchemyError(secret)

        monkeypatch.setattr(main_module, "get_engine", lambda: FailingEngine())
        response = client.get("/health")

        assert response.status_code == 500
        assert response.json() == {
            "status": "unhealthy",
            "database": "unavailable",
        }
        assert secret not in response.text
        assert "private-secret" not in response.text


class TestSuppliers:
    """Tests for the suppliers endpoint."""

    def test_list_suppliers(self):
        """GET /api/v1/suppliers should return suppliers list."""
        response = client.get("/api/v1/suppliers")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] >= 5  # At least 5 seeded suppliers
        assert len(data["suppliers"]) >= 5
        # Check structure of first supplier
        supplier = data["suppliers"][0]
        assert "id" in supplier
        assert "name" in supplier
        assert "availability_status" in supplier

    def test_repeated_supplier_reads_are_stable(self):
        """Repeated reads should return a stable supplier count."""
        response1 = client.get("/api/v1/suppliers")
        count1 = response1.json()["count"]

        response2 = client.get("/api/v1/suppliers")
        count2 = response2.json()["count"]

        assert count1 == count2


class TestInventory:
    """Tests for the inventory endpoint."""

    def test_list_inventory(self):
        """GET /api/v1/inventory should return inventory list."""
        response = client.get("/api/v1/inventory")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] >= 5  # At least 5 seeded inventory records
        assert len(data["inventory"]) >= 5
        # Check structure of first item
        item = data["inventory"][0]
        assert "id" in item
        assert "product_name" in item
        assert "available_quantity" in item

    def test_repeated_inventory_reads_are_stable(self):
        """Repeated reads should return a stable inventory count."""
        response1 = client.get("/api/v1/inventory")
        count1 = response1.json()["count"]

        response2 = client.get("/api/v1/inventory")
        count2 = response2.json()["count"]

        assert count1 == count2


class TestOrders:
    """Tests for the orders endpoint."""

    def test_list_orders(self):
        """GET /api/v1/orders should return orders list."""
        response = client.get("/api/v1/orders")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] >= 10  # At least 10 seeded orders
        assert len(data["orders"]) >= 10
        # Check structure of first order
        order = data["orders"][0]
        assert "id" in order
        assert "product_name" in order
        assert "quantity" in order
        assert "status" in order

    def test_repeated_order_reads_are_stable(self):
        """Repeated reads should return a stable order count."""
        response1 = client.get("/api/v1/orders")
        count1 = response1.json()["count"]

        response2 = client.get("/api/v1/orders")
        count2 = response2.json()["count"]

        assert count1 == count2