"""Tests for the supplier disruption analysis engine."""

from __future__ import annotations

from typing import Iterable, Optional

import pytest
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
    unit_price: Optional[float] = 10.0,
    lead_time: Optional[int] = 5,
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
    if unit_price is None or lead_time is None:
        if unit_price is None:
            supplier.unit_price = None
        if lead_time is None:
            supplier.lead_time = None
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


def test_price_and_lead_time_scores_distinguish_zero_from_missing(db_session):
    product = "Scoring Semantics Test Part"
    primary = create_supplier(db_session, "SUP-T04", "Scoring Primary")
    free_instant = create_supplier(
        db_session,
        "SUP-T05",
        "Free Instant Supplier",
        reliability_score=80,
        unit_price=0,
        lead_time=0,
    )
    positive = create_supplier(
        db_session,
        "SUP-T06",
        "Positive Price and Lead Supplier",
        reliability_score=80,
        unit_price=10,
        lead_time=5,
    )
    unknown = create_supplier(
        db_session,
        "SUP-T07",
        "Unknown Price and Lead Supplier",
        reliability_score=80,
        unit_price=None,
        lead_time=None,
    )
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=supplier.id,
                product_name=product,
            )
            for supplier in (primary, free_instant, positive, unknown)
        ]
        + [
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            Order(
                product_name=product,
                quantity=10,
                status="pending",
                supplier_id=primary.id,
            ),
        ]
    )
    db_session.commit()

    try:
        response = analyze("SUP-T04")
        assert response.status_code == 200
        data = response.json()
        ranking = data["alternative_rankings"][0]
        candidates = {
            candidate["supplier_code"]: candidate
            for candidate in ranking["candidates"]
        }

        free_scores = candidates["SUP-T05"]["score_breakdown"]
        assert free_scores["unit_price"] == 1.0
        assert free_scores["lead_time"] == 1.0
        positive_scores = candidates["SUP-T06"]["score_breakdown"]
        assert positive_scores["unit_price"] == 0.0
        assert positive_scores["lead_time"] == 0.0
        unknown_scores = candidates["SUP-T07"]["score_breakdown"]
        assert unknown_scores["unit_price"] is None
        assert unknown_scores["lead_time"] is None
        assert unknown_scores["missing_components"] == [
            "unit_price",
            "lead_time",
        ]
        assert unknown_scores["scored_weight"] == 0.65
    finally:
        cleanup(
            db_session,
            supplier_ids=[
                primary.id,
                free_instant.id,
                positive.id,
                unknown.id,
            ],
            product_names=[product],
        )


def test_missing_price_does_not_produce_zero_cost_recovery(db_session):
    product = "Unknown Price Test Part"
    primary = create_supplier(db_session, "SUP-T08", "Unknown Price Primary")
    alternative = create_supplier(
        db_session,
        "SUP-T09",
        "Supplier With Unknown Price",
        unit_price=None,
        lead_time=None,
    )
    db_session.add_all(
        [
            SupplierProduct(supplier_id=primary.id, product_name=product),
            SupplierProduct(supplier_id=alternative.id, product_name=product),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            Order(
                product_name=product,
                quantity=8,
                status="pending",
                supplier_id=primary.id,
            ),
        ]
    )
    db_session.commit()

    try:
        response = analyze("SUP-T08")
        assert response.status_code == 200
        data = response.json()
        plan = data["recommended_recovery_plan"]
        assert plan["status"] == "fully_covered"
        assert plan["cost_estimate_complete"] is False
        assert plan["total_estimated_cost"] is None
        assert len(plan["allocations"]) == 1
        allocation = plan["allocations"][0]
        assert allocation["unit_price"] is None
        assert allocation["estimated_cost"] is None
        assert allocation["lead_time"] is None
        assert "unknown unit price" in plan["actions"][0]
        assert "unknown lead time" in plan["actions"][0]
        assert "unavailable" in plan["actions"][0]
        assert any(
            "no unit-price data" in warning
            for warning in data["risks_and_warnings"]
        )
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id],
            product_names=[product],
        )


def test_global_supplier_prices_are_normalized_per_product(db_session):
    low_demand_product = "Per Product Ranking Low Demand"
    high_demand_product = "Per Product Ranking High Demand"
    primary = create_supplier(
        db_session, "SUP-T20-PRIMARY", "Per Product Ranking Primary"
    )
    shared = create_supplier(
        db_session,
        "SUP-T20-SHARED",
        "Shared Product Alternative",
        capacity=110,
        reliability_score=90,
        unit_price=20,
        lead_time=10,
    )
    low_demand_alternative = create_supplier(
        db_session,
        "SUP-T20-LOW",
        "Low Demand Alternative",
        capacity=10,
        reliability_score=90,
        unit_price=10,
        lead_time=5,
    )
    high_demand_alternative = create_supplier(
        db_session,
        "SUP-T20-HIGH",
        "High Demand Alternative",
        capacity=100,
        reliability_score=90,
        unit_price=100,
        lead_time=50,
    )
    db_session.add_all(
        [
            SupplierProduct(supplier_id=primary.id, product_name=product)
            for product in (low_demand_product, high_demand_product)
        ]
        + [
            SupplierProduct(supplier_id=shared.id, product_name=product)
            for product in (low_demand_product, high_demand_product)
        ]
        + [
            SupplierProduct(
                supplier_id=low_demand_alternative.id,
                product_name=low_demand_product,
            ),
            SupplierProduct(
                supplier_id=high_demand_alternative.id,
                product_name=high_demand_product,
            ),
            Inventory(
                product_name=low_demand_product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            Inventory(
                product_name=high_demand_product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            Order(
                product_name=low_demand_product,
                quantity=10,
                status="pending",
                supplier_id=primary.id,
            ),
            Order(
                product_name=high_demand_product,
                quantity=100,
                status="pending",
                supplier_id=primary.id,
            ),
        ]
    )
    db_session.commit()

    try:
        response = analyze("SUP-T20-PRIMARY")
        assert response.status_code == 200
        alternatives = {
            item["supplier_code"]: item
            for item in response.json()["alternative_suppliers"]
        }
        assert (
            alternatives["SUP-T20-SHARED"]["score_breakdown"]["capacity"]
            == 1.0
        )
        assert (
            alternatives["SUP-T20-LOW"]["score_breakdown"]["capacity"] == 1.0
        )
        assert (
            alternatives["SUP-T20-HIGH"]["score_breakdown"]["capacity"] == 1.0
        )
        shared_score = alternatives["SUP-T20-SHARED"]["score_breakdown"]
        expected_weighted_component = (0.5 * 10 + 1.0 * 100) / 110
        assert shared_score["unit_price"] == pytest.approx(
            round(expected_weighted_component, 4)
        )
        assert shared_score["lead_time"] == pytest.approx(
            round(expected_weighted_component, 4)
        )
        assert (
            alternatives["SUP-T20-SHARED"]["compatible_shortage_quantity"]
            == 110
        )
        assert (
            alternatives["SUP-T20-LOW"]["score_breakdown"]["unit_price"]
            == 1.0
        )
        assert (
            alternatives["SUP-T20-HIGH"]["score_breakdown"]["unit_price"]
            == 0.2
        )
    finally:
        cleanup(
            db_session,
            supplier_ids=[
                primary.id,
                shared.id,
                low_demand_alternative.id,
                high_demand_alternative.id,
            ],
            product_names=[low_demand_product, high_demand_product],
        )


@pytest.mark.parametrize(
    ("supplier_capacities", "expected_status", "expected_allocated"),
    [
        ((90, 30), "fully_covered", 120),
        ((40, 40), "partially_covered", 80),
    ],
)
def test_alternative_capacity_is_shared_across_products(
    db_session,
    supplier_capacities,
    expected_status,
    expected_allocated,
):
    products = ["Shared Capacity Product A", "Shared Capacity Product B"]
    primary = create_supplier(db_session, "SUP-T13", "Shared Capacity Primary")
    alternatives = [
        create_supplier(
            db_session,
            f"SUP-T{14 + index}",
            f"Shared Capacity Alternative {index}",
            capacity=capacity,
            unit_price=5,
            lead_time=2,
        )
        for index, capacity in enumerate(supplier_capacities)
    ]
    mappings = [
        SupplierProduct(supplier_id=primary.id, product_name=product)
        for product in products
    ]
    mappings.extend(
        SupplierProduct(supplier_id=supplier.id, product_name=product)
        for supplier in alternatives
        for product in products
    )
    inventory = [
        Inventory(
            product_name=product,
            available_quantity=0,
            reorder_threshold=0,
        )
        for product in products
    ]
    orders = [
        Order(
            product_name=product,
            quantity=60,
            status="pending",
            supplier_id=primary.id,
        )
        for product in products
    ]
    db_session.add_all(mappings + inventory + orders)
    db_session.commit()

    try:
        response = analyze("SUP-T13")
        assert response.status_code == 200
        plan = response.json()["recommended_recovery_plan"]
        assert plan["status"] == expected_status
        assert sum(item["quantity"] for item in plan["allocations"]) == (
            expected_allocated
        )
        allocations_by_supplier = {}
        for allocation in plan["allocations"]:
            allocations_by_supplier[allocation["supplier_id"]] = (
                allocations_by_supplier.get(allocation["supplier_id"], 0)
                + allocation["quantity"]
            )
        for supplier, capacity in zip(alternatives, supplier_capacities):
            assert allocations_by_supplier.get(supplier.id, 0) <= capacity

        uncovered = sum(
            item["quantity"] for item in plan["uncovered_shortages"]
        )
        assert uncovered == 120 - expected_allocated
        assert plan["cost_estimate_complete"] is (
            expected_status == "fully_covered"
        )
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, *(supplier.id for supplier in alternatives)],
            product_names=products,
        )
