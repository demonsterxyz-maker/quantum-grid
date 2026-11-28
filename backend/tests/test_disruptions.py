"""Tests for the supplier disruption analysis engine."""

from __future__ import annotations

from typing import Iterable

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.models import Inventory, Order, Supplier, SupplierProduct

client = TestClient(app)
ANALYZE_URL = "/api/v1/disruptions/analyze"


def analyze(supplier_id: str):
    """POST an analysis request for a supplier code."""
    return client.post(ANALYZE_URL, json={"supplier_id": supplier_id})


def create_supplier(
    db,
    supplier_code: str,
    name: str,
    *,
    capacity: int = 1000,
    reliability_score: int = 90,
    unit_price: float = 10.0,
    lead_time: int = 5,
    availability_status: str = "active",
) -> Supplier:
    supplier = Supplier(
        supplier_code=supplier_code,
        name=name,
        location="Test Location",
        reliability_score=reliability_score,
        capacity=capacity,
        unit_price=unit_price,
        lead_time=lead_time,
        availability_status=availability_status,
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


def cleanup(
    db,
    supplier_ids: Iterable[int] = (),
    product_names: Iterable[str] = (),
) -> None:
    """Remove temporary test rows so scenarios stay isolated."""
    supplier_ids = list(supplier_ids)
    product_names = list(product_names)

    if supplier_ids:
        db.query(Order).filter(Order.supplier_id.in_(supplier_ids)).delete(
            synchronize_session=False
        )
        db.query(SupplierProduct).filter(
            SupplierProduct.supplier_id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db.query(Supplier).filter(Supplier.id.in_(supplier_ids)).delete(
            synchronize_session=False
        )
    if product_names:
        db.query(Inventory).filter(
            Inventory.product_name.in_(product_names)
        ).delete(synchronize_session=False)
    db.commit()


class TestDisruptionValidation:
    def test_unknown_supplier_returns_404(self):
        response = analyze("SUP-999")
        assert response.status_code == 404
        assert "SUP-999" in response.json()["detail"]


class TestSeededDisruptions:
    def test_valid_supplier_disruption(self):
        response = analyze("SUP-002")
        assert response.status_code == 200

        data = response.json()
        assert data["disrupted_supplier"]["supplier_code"] == "SUP-002"
        assert data["disrupted_supplier"]["name"] == "Beta Distribution Ltd"

        assert len(data["affected_orders"]) == 2
        demand = {
            product["product_name"]: product["demand_quantity"]
            for product in data["affected_products"]
        }
        assert demand == {"Battery Cells": 100, "Cryogenic Coolers": 30}

        assert data["shortage_quantities"]["Battery Cells"] == 55
        assert data["shortage_quantities"]["Cryogenic Coolers"] == 0
        assert data["recommended_recovery_plan"]["status"] == "fully_covered"

    def test_inventory_fully_covers_affected_demand(self):
        response = analyze("SUP-001")
        assert response.status_code == 200

        data = response.json()
        assert data["affected_orders"]
        assert all(
            item["shortage_quantity"] == 0
            for item in data["inventory_coverage"]
        )
        assert data["alternative_rankings"] == []
        assert (
            data["recommended_recovery_plan"]["status"]
            == "fully_covered_by_inventory"
        )
        assert data["recommended_recovery_plan"]["total_estimated_cost"] == 0.0

    def test_partial_inventory_shortage(self):
        response = analyze("SUP-002")
        assert response.status_code == 200

        coverage = {
            item["product_name"]: item
            for item in response.json()["inventory_coverage"]
        }
        battery_cells = coverage["Battery Cells"]
        assert battery_cells["demand_quantity"] == 100
        assert battery_cells["available_quantity"] == 45
        assert battery_cells["covered_quantity"] == 45
        assert battery_cells["shortage_quantity"] == 55

        assert coverage["Cryogenic Coolers"]["shortage_quantity"] == 0

    def test_suitable_alternative_supplier_found(self):
        response = analyze("SUP-002")
        assert response.status_code == 200

        data = response.json()
        alternative_codes = {
            alternative["supplier_code"]
            for alternative in data["alternative_suppliers"]
        }
        assert "SUP-004" in alternative_codes

        battery_ranking = next(
            ranking
            for ranking in data["alternative_rankings"]
            if ranking["product_name"] == "Battery Cells"
        )
        top_candidate = battery_ranking["candidates"][0]
        assert top_candidate["supplier_code"] == "SUP-004"
        assert top_candidate["rank"] == 1
        assert top_candidate["can_cover_shortage"] is True
        assert top_candidate["capacity_shortfall"] == 0
        assert 0.0 <= top_candidate["score"] <= 100.0

        plan = data["recommended_recovery_plan"]
        assert plan["status"] == "fully_covered"
        assert plan["uncovered_shortages"] == []
        assert len(plan["allocations"]) == 1
        allocation = plan["allocations"][0]
        assert allocation["product_name"] == "Battery Cells"
        assert allocation["supplier_code"] == "SUP-004"
        assert allocation["quantity"] == 55
        assert plan["total_estimated_cost"] == 830.5


class TestSyntheticScenarios:
    def test_no_affected_orders(self, db_session):
        supplier = create_supplier(
            db_session,
            "SUP-T00",
            "Test Supplier Without Orders",
        )
        try:
            response = analyze("SUP-T00")
            assert response.status_code == 200

            data = response.json()
            assert data["affected_orders"] == []
            assert data["affected_products"] == []
            assert data["inventory_coverage"] == []
            assert data["shortage_quantities"] == {}
            assert data["alternative_suppliers"] == []
            assert (
                data["recommended_recovery_plan"]["status"]
                == "no_action_required"
            )
            assert any(
                "No open customer orders" in warning
                for warning in data["risks_and_warnings"]
            )
        finally:
            cleanup(db_session, supplier_ids=[supplier.id])

    def test_no_suitable_alternative_supplier(self, db_session):
        product = "Unobtainium Test Alloy"
        supplier = create_supplier(
            db_session,
            "SUP-T01",
            "Test Supplier Without Alternatives",
        )
        db_session.add(
            SupplierProduct(
                supplier_id=supplier.id,
                product_name=product,
            )
        )
        db_session.add(
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=1,
            )
        )
        db_session.add(
            Order(
                product_name=product,
                quantity=100,
                destination="Test Destination",
                priority="high",
                status="pending",
                supplier_id=supplier.id,
            )
        )
        db_session.commit()

        try:
            response = analyze("SUP-T01")
            assert response.status_code == 200

            data = response.json()
            assert data["shortage_quantities"][product] == 100
            assert data["alternative_suppliers"] == []
            assert len(data["alternative_rankings"]) == 1
            assert data["alternative_rankings"][0]["candidates"] == []

            plan = data["recommended_recovery_plan"]
            assert plan["status"] == "no_solution"
            assert plan["allocations"] == []
            assert plan["uncovered_shortages"] == [
                {
                    "product_name": product,
                    "quantity": 100,
                    "reason": "No compatible alternative supplier available.",
                }
            ]
            assert any(
                "No active alternative supplier" in warning
                for warning in data["risks_and_warnings"]
            )
        finally:
            cleanup(db_session, supplier_ids=[supplier.id], product_names=[product])

    def test_insufficient_alternative_supplier_capacity(self, db_session):
        product = "Rare Widget Test Part"
        primary = create_supplier(
            db_session,
            "SUP-T02",
            "Test Primary Supplier",
            capacity=100,
        )
        alternative = create_supplier(
            db_session,
            "SUP-T03",
            "Test Small Alternative Supplier",
            capacity=100,
            reliability_score=80,
            unit_price=12.0,
            lead_time=6,
        )
        db_session.add_all(
            [
                SupplierProduct(
                    supplier_id=primary.id,
                    product_name=product,
                ),
                SupplierProduct(
                    supplier_id=alternative.id,
                    product_name=product,
                ),
                Inventory(
                    product_name=product,
                    available_quantity=0,
                    reorder_threshold=1,
                ),
                Order(
                    product_name=product,
                    quantity=1000,
                    destination="Test Destination",
                    priority="urgent",
                    status="pending",
                    supplier_id=primary.id,
                ),
            ]
        )
        db_session.commit()

        try:
            response = analyze("SUP-T02")
            assert response.status_code == 200

            data = response.json()
            assert data["shortage_quantities"][product] == 1000

            ranking = data["alternative_rankings"][0]
            candidate = ranking["candidates"][0]
            assert candidate["supplier_code"] == "SUP-T03"
            assert candidate["can_cover_shortage"] is False
            assert candidate["capacity_shortfall"] == 900
            assert candidate["capacity"] == 100

            plan = data["recommended_recovery_plan"]
            assert plan["status"] == "partially_covered"
            assert len(plan["allocations"]) == 1
            assert plan["allocations"][0]["quantity"] == 100
            assert plan["uncovered_shortages"] == [
                {
                    "product_name": product,
                    "quantity": 900,
                    "reason": (
                        "Available alternative supplier capacity is "
                        "insufficient."
                    ),
                }
            ]
            assert any(
                "insufficient" in warning.lower()
                for warning in plan["actions"]
            )
        finally:
            cleanup(
                db_session,
                supplier_ids=[primary.id, alternative.id],
                product_names=[product],
            )
