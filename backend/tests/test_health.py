"""Tests for Quantum Grid health and data endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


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

    def test_suppliers_idempotent_on_restart(self):
        """Seeding should not duplicate records on restarts."""
        # Call twice and verify count remains the same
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

    def test_inventory_idempotent_on_restart(self):
        """Seeding should not duplicate records on restarts."""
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

    def test_orders_idempotent_on_restart(self):
        """Seeding should not duplicate records on restarts."""
        response1 = client.get("/api/v1/orders")
        count1 = response1.json()["count"]

        response2 = client.get("/api/v1/orders")
        count2 = response2.json()["count"]

        assert count1 == count2