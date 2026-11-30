"""Tests for the supplier disruption analysis engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

import pytest

from backend.app.main import app
from backend.app.models import Inventory, Order, Supplier, SupplierProduct
from backend.app.agents.monitor import SupplyChainMonitor
from backend.app.services.disruption_service import DisruptionAnalysisService
from backend.tests.conftest import make_authenticated_test_client

client = make_authenticated_test_client(app)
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
    reliability_score: Optional[int] = 90,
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
        assert data["recommended_recovery_plan"][
            "on_time_coverage_status"
        ] in {
            "fully_on_time",
            "partially_on_time",
            "no_on_time",
            "unknown",
        }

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
        assert (
            data["recommended_recovery_plan"]["on_time_coverage_status"]
            == "not_applicable"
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
        assert plan["on_time_coverage_status"] == "no_on_time"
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


def test_missing_reliability_is_unknown_in_supplier_scores(db_session):
    product = "Unknown Reliability Score Product"
    primary = create_supplier(
        db_session, "SUP-T28-PRIMARY", "Unknown Reliability Primary"
    )
    alternative = create_supplier(
        db_session,
        "SUP-T28-ALT",
        "Unknown Reliability Alternative",
        reliability_score=None,
        unit_price=5.0,
        lead_time=2,
    )
    known_zero = create_supplier(
        db_session,
        "SUP-T28-KNOWN-ZERO",
        "Known Zero Reliability Alternative",
        reliability_score=0,
        unit_price=5.0,
        lead_time=2,
    )
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=alternative.id,
                product_name=product,
            ),
            SupplierProduct(
                supplier_id=known_zero.id,
                product_name=product,
            ),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            Order(
                product_name=product,
                quantity=4,
                status="pending",
                supplier_id=primary.id,
            ),
        ]
    )
    db_session.commit()

    try:
        response = analyze("SUP-T28-PRIMARY")
        assert response.status_code == 200
        data = response.json()
        candidates = {
            item["supplier_code"]: item
            for item in data["alternative_rankings"][0]["candidates"]
        }
        assert list(candidates) == [
            "SUP-T28-KNOWN-ZERO",
            "SUP-T28-ALT",
        ]
        candidate = candidates["SUP-T28-ALT"]
        assert candidate["reliability_score"] is None
        assert candidate["score"] == 70.0
        assert candidate["score_breakdown"]["reliability"] is None
        assert candidate["score_breakdown"]["scored_weight"] == 0.7
        assert candidate["score_breakdown"]["missing_components"] == [
            "reliability"
        ]
        assert candidates["SUP-T28-KNOWN-ZERO"]["score"] == 70.0
        assert candidates["SUP-T28-KNOWN-ZERO"]["score_breakdown"][
            "reliability"
        ] == 0.0
        assert candidates["SUP-T28-KNOWN-ZERO"]["score_breakdown"][
            "scored_weight"
        ] == 1.0

        aggregate = next(
            item
            for item in data["alternative_suppliers"]
            if item["supplier_code"] == "SUP-T28-ALT"
        )
        assert [
            item["supplier_code"] for item in data["alternative_suppliers"]
        ] == ["SUP-T28-KNOWN-ZERO", "SUP-T28-ALT"]
        assert aggregate["score_breakdown"]["reliability"] is None
        assert aggregate["score_breakdown"]["scored_weight"] == 0.7
        assert aggregate["score_breakdown"]["missing_components"] == [
            "reliability"
        ]
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id, known_zero.id],
            product_names=[product],
        )


def test_order_allocations_follow_priority_and_due_date(db_session):
    product = "Order-Level Allocation Priority Product"
    primary = create_supplier(
        db_session, "SUP-T21-PRIMARY", "Order Priority Primary"
    )
    alternative = create_supplier(
        db_session,
        "SUP-T21-ALT",
        "Order Priority Alternative",
        capacity=9,
        unit_price=5,
        lead_time=2,
    )
    db_session.add(
        SupplierProduct(supplier_id=alternative.id, product_name=product)
    )
    db_session.add(
        Inventory(
            product_name=product,
            available_quantity=6,
            reorder_threshold=0,
        )
    )
    now = datetime.now(timezone.utc)
    normal_earlier = Order(
        product_name=product,
        quantity=4,
        priority="normal",
        due_date=now + timedelta(days=1),
        status="pending",
        supplier_id=primary.id,
    )
    high_later = Order(
        product_name=product,
        quantity=4,
        priority="high",
        due_date=now + timedelta(days=5),
        status="pending",
        supplier_id=primary.id,
    )
    high_earlier = Order(
        product_name=product,
        quantity=4,
        priority="high",
        due_date=now + timedelta(days=2),
        status="pending",
        supplier_id=primary.id,
    )
    normal_missing_first = Order(
        product_name=product,
        quantity=2,
        priority="normal",
        due_date=None,
        status="pending",
        supplier_id=primary.id,
    )
    low_missing = Order(
        product_name=product,
        quantity=1,
        priority="low",
        due_date=None,
        status="pending",
        supplier_id=primary.id,
    )
    normal_missing_second = Order(
        product_name=product,
        quantity=3,
        priority="normal",
        due_date=None,
        status="pending",
        supplier_id=primary.id,
    )
    db_session.add_all(
        [
            normal_earlier,
            high_later,
            high_earlier,
            normal_missing_first,
            low_missing,
            normal_missing_second,
        ]
    )
    db_session.commit()
    try:
        response = analyze("SUP-T21-PRIMARY")
        assert response.status_code == 200
        plan = response.json()["recommended_recovery_plan"]
        details = plan["order_allocations"]
        assert [item["order_id"] for item in details] == [
            high_earlier.id,
            high_later.id,
            normal_earlier.id,
            normal_missing_first.id,
            normal_missing_second.id,
            low_missing.id,
        ]
        product_coverage = next(
            item
            for item in response.json()["inventory_coverage"]
            if item["product_name"] == product
        )
        assert sum(
            item["inventory_covered_quantity"] for item in details
        ) == product_coverage["covered_quantity"] == 6
        by_order = {item["order_id"]: item for item in details}
        assert by_order[high_earlier.id]["inventory_covered_quantity"] == 4
        assert by_order[high_later.id]["inventory_covered_quantity"] == 2
        assert by_order[normal_earlier.id]["inventory_covered_quantity"] == 0
        assert by_order[normal_missing_first.id]["due_date"] is None
        assert by_order[normal_missing_second.id]["due_date"] is None
        assert (
            by_order[high_later.id]["alternative_allocations"][0]["quantity"]
            == 2
        )
        assert (
            by_order[normal_earlier.id]["alternative_allocations"][0][
                "quantity"
            ]
            == 4
        )
        assert (
            by_order[normal_missing_first.id]["alternative_allocations"][0][
                "quantity"
            ]
            == 2
        )
        assert (
            by_order[normal_missing_second.id]["alternative_allocations"][0][
                "quantity"
            ]
            == 1
        )
        assert by_order[normal_missing_second.id]["unresolved_quantity"] == 2
        assert by_order[low_missing.id]["unresolved_quantity"] == 1

        for item in details:
            allocated = sum(
                allocation["quantity"]
                for allocation in item["alternative_allocations"]
            )
            assert (
                item["inventory_covered_quantity"]
                + allocated
                + item["unresolved_quantity"]
                == item["quantity"]
            )
            assert (
                item["inventory_covered_quantity"] + allocated
                <= item["quantity"]
            )

        assert plan["status"] == "partially_covered"
        assert plan["uncovered_shortages"] == [
            {
                "product_name": product,
                "quantity": 3,
                "reason": "Available alternative supplier capacity is insufficient.",
            }
        ]
        assert sum(
            item["quantity"] for item in plan["allocations"]
        ) == sum(
            allocation["quantity"]
            for item in details
            for allocation in item["alternative_allocations"]
        ) == 9
        assert plan["allocations"][0]["estimated_cost"] == 45.0
        assert plan["total_estimated_cost"] is None
        assert plan["cost_estimate_complete"] is False
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id],
            product_names=[product],
        )


def test_urgent_orders_are_allocated_before_other_priorities(db_session):
    product = "Urgent Allocation Priority Product"
    primary = create_supplier(
        db_session, "SUP-T22-PRIMARY", "Urgent Priority Primary"
    )
    alternative = create_supplier(
        db_session,
        "SUP-T22-ALT",
        "Urgent Priority Alternative",
        capacity=1,
    )
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=alternative.id,
                product_name=product,
            ),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
        ]
    )
    priority_values = (
        "low",
        "normal",
        "high",
        "urgent",
        "legacy-priority-a",
        "legacy-priority-b",
    )
    orders_by_priority = {
        priority: Order(
            product_name=product,
            quantity=1,
            priority=priority,
            status="pending",
            supplier_id=primary.id,
        )
        for priority in priority_values
    }
    db_session.add_all(orders_by_priority.values())
    db_session.commit()
    try:
        response = analyze("SUP-T22-PRIMARY")
        assert response.status_code == 200
        plan = response.json()["recommended_recovery_plan"]
        details = plan["order_allocations"]
        assert [item["priority"] for item in details] == [
            "urgent",
            "high",
            "normal",
            "low",
            "legacy-priority-a",
            "legacy-priority-b",
        ]
        assert [item["order_id"] for item in details] == [
            orders_by_priority[priority].id
            for priority in (
                "urgent",
                "high",
                "normal",
                "low",
                "legacy-priority-a",
                "legacy-priority-b",
            )
        ]
        assert details[0]["alternative_allocations"][0]["quantity"] == 1
        assert all(
            not item["alternative_allocations"] for item in details[1:]
        )
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id],
            product_names=[product],
        )


def test_equal_known_due_dates_use_order_id_tiebreaker(db_session):
    product = "Equal Due Date Order Tie Product"
    primary = create_supplier(
        db_session, "SUP-T23-PRIMARY", "Equal Due Date Primary"
    )
    alternative = create_supplier(
        db_session,
        "SUP-T23-ALT",
        "Equal Due Date Alternative",
        capacity=1,
    )
    due_date = datetime.now(timezone.utc) + timedelta(days=3)
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=alternative.id,
                product_name=product,
            ),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
        ]
    )
    first_order = Order(
        product_name=product,
        quantity=1,
        priority="high",
        due_date=due_date,
        status="pending",
        supplier_id=primary.id,
    )
    second_order = Order(
        product_name=product,
        quantity=1,
        priority="high",
        due_date=due_date,
        status="pending",
        supplier_id=primary.id,
    )
    db_session.add_all([first_order, second_order])
    db_session.commit()
    try:
        response = analyze("SUP-T23-PRIMARY")
        assert response.status_code == 200
        details = response.json()["recommended_recovery_plan"][
            "order_allocations"
        ]
        assert [item["order_id"] for item in details] == [
            first_order.id,
            second_order.id,
        ]
        assert details[0]["alternative_allocations"][0]["quantity"] == 1
        assert details[1]["alternative_allocations"] == []
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id],
            product_names=[product],
        )


def test_shipped_orders_remain_affected_and_receive_warning(db_session):
    product = "Shipped Order Recovery Product"
    primary = create_supplier(
        db_session, "SUP-T24-PRIMARY", "Shipped Order Primary"
    )
    alternative = create_supplier(
        db_session,
        "SUP-T24-ALT",
        "Shipped Order Alternative",
        capacity=1,
    )
    order = Order(
        product_name=product,
        quantity=2,
        priority="normal",
        status="shipped",
        supplier_id=primary.id,
    )
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=alternative.id,
                product_name=product,
            ),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            order,
        ]
    )
    db_session.commit()
    try:
        response = analyze("SUP-T24-PRIMARY")
        assert response.status_code == 200
        result = response.json()
        assert any(
            affected["id"] == order.id and affected["status"] == "shipped"
            for affected in result["affected_orders"]
        )
        plan_order = next(
            item
            for item in result["recommended_recovery_plan"]["order_allocations"]
            if item["order_id"] == order.id
        )
        assert plan_order["alternative_allocations"][0]["quantity"] == 1
        assert any(
            "already shipped" in warning
            for warning in result["risks_and_warnings"]
        )
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id],
            product_names=[product],
        )


def test_nonpositive_legacy_order_quantities_are_zeroed_for_recovery(
    db_session,
):
    product = "Invalid Legacy Order Quantity Product"
    primary = create_supplier(
        db_session, "SUP-T25-PRIMARY", "Invalid Quantity Primary"
    )
    alternative = create_supplier(
        db_session,
        "SUP-T25-ALT",
        "Invalid Quantity Alternative",
        capacity=1,
    )
    orders = [
        Order(
            product_name=product,
            quantity=-4,
            priority="high",
            status="pending",
            supplier_id=primary.id,
        ),
        Order(
            product_name=product,
            quantity=0,
            priority="normal",
            status="pending",
            supplier_id=primary.id,
        ),
        Order(
            product_name=product,
            quantity=3,
            priority="low",
            status="pending",
            supplier_id=primary.id,
        ),
    ]
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=alternative.id,
                product_name=product,
            ),
            Inventory(
                product_name=product,
                available_quantity=1,
                reorder_threshold=0,
            ),
            *orders,
        ]
    )
    db_session.commit()
    try:
        response = analyze("SUP-T25-PRIMARY")
        assert response.status_code == 200
        result = response.json()
        assert result["affected_products"][0]["order_count"] == 1
        coverage = result["inventory_coverage"][0]
        assert coverage["demand_quantity"] == 3
        assert coverage["covered_quantity"] == 1
        assert coverage["shortage_quantity"] == 2
        assert all(
            value >= 0
            for value in (
                coverage["available_quantity"],
                coverage["covered_quantity"],
                coverage["shortage_quantity"],
            )
        )
        plan = result["recommended_recovery_plan"]
        assert all(
            allocation["quantity"] >= 0
            for allocation in plan["allocations"]
        )
        assert sum(
            item["inventory_covered_quantity"]
            for item in plan["order_allocations"]
        ) == coverage["covered_quantity"]
        assert all(
            item["quantity"] >= 0
            and item["inventory_covered_quantity"] >= 0
            and item["unresolved_quantity"] >= 0
            and all(
                allocation["quantity"] >= 0
                for allocation in item["alternative_allocations"]
            )
            for item in plan["order_allocations"]
        )
        assert any(
            "Nonpositive order quantities were treated as zero" in warning
            for warning in result["risks_and_warnings"]
        )
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, alternative.id],
            product_names=[product],
        )


def test_only_nonpositive_legacy_orders_do_not_crash_analysis(db_session):
    product = "Only Invalid Legacy Quantities Product"
    primary = create_supplier(
        db_session, "SUP-T26-PRIMARY", "Only Invalid Quantity Primary"
    )
    orders = [
        Order(
            product_name=product,
            quantity=0,
            priority="high",
            status="pending",
            supplier_id=primary.id,
        ),
        Order(
            product_name=product,
            quantity=-5,
            priority="normal",
            status="pending",
            supplier_id=primary.id,
        ),
    ]
    db_session.add_all(orders)
    db_session.commit()

    try:
        response = analyze("SUP-T26-PRIMARY")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["affected_products"] == [
            {
                "product_name": product,
                "demand_quantity": 0,
                "order_count": 0,
            }
        ]
        assert data["inventory_coverage"] == [
            {
                "product_name": product,
                "demand_quantity": 0,
                "available_quantity": 0,
                "covered_quantity": 0,
                "shortage_quantity": 0,
            }
        ]
        plan = data["recommended_recovery_plan"]
        assert plan["status"] == "no_action_required"
        assert len(plan["order_allocations"]) == 2
        assert all(
            order["quantity"] == 0
            and order["unresolved_quantity"] == 0
            and order["alternative_allocations"] == []
            for order in plan["order_allocations"]
        )
    finally:
        cleanup(db_session, supplier_ids=[primary.id], product_names=[product])


def test_status_exclusion_is_case_insensitive_and_consistent_with_monitor(
    db_session,
):
    product = "Legacy Status Normalization Product"
    primary = create_supplier(
        db_session, "SUP-T27-PRIMARY", "Legacy Status Primary"
    )
    orders = [
        Order(
            product_name=product,
            quantity=1,
            status=status,
            supplier_id=primary.id,
        )
        for status in ("DELIVERED", "cAnCeLlEd", "  SHIPPED  ", "Processing")
    ]
    db_session.add_all(orders)
    db_session.commit()
    try:
        disruption_orders = DisruptionAnalysisService(
            db_session
        )._get_affected_orders(primary.id)
        monitor_orders = [
            order
            for order in SupplyChainMonitor(db_session).scan().open_orders
            if order.product_name == product
        ]
        expected = {
            order.id
            for order in orders
            if order.status.strip().lower() not in {"delivered", "cancelled"}
        }
        assert {order.id for order in disruption_orders} == expected
        assert {order.id for order in monitor_orders} == expected
        response = analyze("SUP-T27-PRIMARY")
        assert response.status_code == 200
        result = response.json()
        assert {item["id"] for item in result["affected_orders"]} == expected
        assert any(
            "already shipped" in warning
            for warning in result["risks_and_warnings"]
        )
    finally:
        cleanup(db_session, supplier_ids=[primary.id], product_names=[product])


@pytest.mark.parametrize(
    ("due_date", "lead_time", "expected_status"),
    [
        (datetime(2026, 1, 13, tzinfo=timezone.utc), 2, "feasible"),
        (datetime(2026, 1, 12, 12, tzinfo=timezone.utc), 2, "feasible"),
        (datetime(2026, 1, 11, tzinfo=timezone.utc), 2, "infeasible"),
        (datetime(2026, 1, 1, tzinfo=timezone.utc), 0, "infeasible"),
        (None, 2, "unknown"),
        (datetime(2026, 1, 20, tzinfo=timezone.utc), None, "unknown"),
        (datetime(2026, 1, 10, 12, tzinfo=timezone.utc), 0, "feasible"),
    ],
)
def test_delivery_feasibility_boundaries(
    due_date,
    lead_time,
    expected_status,
):
    timestamp = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    order = Order(
        product_name="Feasibility Product",
        quantity=1,
        due_date=due_date,
        status="pending",
    )
    status, arrival, reason = DisruptionAnalysisService._delivery_feasibility(
        order,
        lead_time,
        timestamp,
    )
    assert status == expected_status
    assert reason
    if lead_time is not None and lead_time >= 0 and due_date is not None:
        assert arrival is not None
    if status == "unknown":
        assert arrival is None


def test_overdue_order_with_missing_lead_time_is_infeasible():
    timestamp = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    order = Order(
        product_name="Overdue Missing Lead Time",
        quantity=1,
        due_date=datetime(2026, 1, 9, 12, 0, tzinfo=timezone.utc),
        status="pending",
    )

    status, arrival, reason = DisruptionAnalysisService._delivery_feasibility(
        order,
        lead_time=None,
        analysis_timestamp=timestamp,
    )

    assert status == "infeasible"
    assert arrival is None
    assert reason == "The order is already overdue at analysis time."


def test_delivery_feasibility_normalizes_naive_and_aware_datetimes():
    timestamp = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)

    naive_order = Order(
        product_name="Timezone Naive",
        quantity=1,
        due_date=datetime(2026, 1, 12, 12, 0),
        status="pending",
    )
    aware_order = Order(
        product_name="Timezone Aware",
        quantity=1,
        due_date=datetime(
            2026,
            1,
            12,
            17,
            0,
            tzinfo=timezone(timedelta(hours=5)),
        ),
        status="pending",
    )

    for order in (naive_order, aware_order):
        status, arrival, _ = DisruptionAnalysisService._delivery_feasibility(
            order,
            lead_time=2,
            analysis_timestamp=timestamp,
        )
        assert status == "feasible"
        assert arrival == datetime(2026, 1, 12, 12, 0, tzinfo=timezone.utc)


def test_mixed_delivery_feasibility_reconciles_quantities(db_session):
    product = "Mixed Delivery Feasibility Product"
    primary = create_supplier(
        db_session,
        "SUP-T26-PRIMARY",
        "Mixed Feasibility Primary",
    )
    fast = create_supplier(
        db_session,
        "SUP-T26-FAST",
        "Fast Supplier",
        capacity=2,
        unit_price=5,
        lead_time=0,
    )
    slow = create_supplier(
        db_session,
        "SUP-T26-SLOW",
        "Slow Supplier",
        capacity=4,
        unit_price=6,
        lead_time=5,
    )
    timestamp = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
    feasible_order = Order(
        product_name=product,
        quantity=2,
        priority="urgent",
        due_date=timestamp + timedelta(days=1),
        status="pending",
        supplier_id=primary.id,
    )
    late_order = Order(
        product_name=product,
        quantity=2,
        priority="high",
        due_date=timestamp + timedelta(days=1),
        status="pending",
        supplier_id=primary.id,
    )
    unknown_order = Order(
        product_name=product,
        quantity=2,
        priority="normal",
        due_date=None,
        status="pending",
        supplier_id=primary.id,
    )
    db_session.add_all(
        [
            SupplierProduct(supplier_id=fast.id, product_name=product),
            SupplierProduct(supplier_id=slow.id, product_name=product),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
            feasible_order,
            late_order,
            unknown_order,
        ]
    )
    db_session.commit()
    try:
        service = DisruptionAnalysisService(db_session)
        analysis = service.analyze(
            "SUP-T26-PRIMARY",
            analysis_timestamp=timestamp,
        )
        plan = analysis.recommended_recovery_plan
        details = plan.order_allocations
        assert plan.analysis_timestamp == timestamp
        assert plan.on_time_coverage_status == "partially_on_time"

        feasible_detail = next(
            detail
            for detail in details
            if detail.order_id == feasible_order.id
        )
        assert sum(
            allocation.quantity
            for allocation in feasible_detail.alternative_allocations
        ) >= 1
        assert feasible_detail.on_time_allocated_quantity >= 1
        assert all(
            allocation.feasibility_status in {"feasible", "infeasible"}
            for allocation in feasible_detail.alternative_allocations
        )

        late_detail = next(
            detail
            for detail in details
            if detail.order_id == late_order.id
        )
        assert late_detail.late_allocated_quantity >= 1
        assert all(
            allocation.feasibility_status == "infeasible"
            for allocation in late_detail.alternative_allocations
        )

        unknown_detail = next(
            detail
            for detail in details
            if detail.order_id == unknown_order.id
        )
        assert unknown_detail.unknown_feasibility_quantity >= 1
        assert all(
            allocation.feasibility_status == "unknown"
            for allocation in unknown_detail.alternative_allocations
        )

        allocated_total = sum(
            allocation.quantity
            for detail in details
            for allocation in detail.alternative_allocations
        )
        aggregate_feasibility = (
            plan.on_time_allocated_quantity
            + plan.late_allocated_quantity
            + plan.unknown_feasibility_quantity
        )
        assert aggregate_feasibility == allocated_total
        assert plan.on_time_allocated_quantity == 2
        assert (
            plan.on_time_allocated_quantity
            + plan.late_allocated_quantity
            + plan.unknown_feasibility_quantity
            == sum(allocation.quantity for allocation in plan.allocations)
        )

        assert sum(
            detail.inventory_covered_quantity
            + sum(
                allocation.quantity
                for allocation in detail.alternative_allocations
            )
            + detail.unresolved_quantity
            for detail in details
        ) == (
            feasible_order.quantity
            + late_order.quantity
            + unknown_order.quantity
        )

        for allocation in plan.allocations:
            assert (
                allocation.on_time_allocated_quantity
                + allocation.late_allocated_quantity
                + allocation.unknown_feasibility_quantity
                == allocation.quantity
            )
    finally:
        cleanup(
            db_session,
            supplier_ids=[primary.id, fast.id, slow.id],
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
            quantity=30,
            status="pending",
            supplier_id=primary.id,
        )
        for product in products
        for _ in range(2)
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

        order_allocations_by_key = {}
        order_unresolved_by_product = {}
        for detail in plan["order_allocations"]:
            sourced = sum(
                allocation["quantity"]
                for allocation in detail["alternative_allocations"]
            )
            assert (
                detail["inventory_covered_quantity"]
                + sourced
                + detail["unresolved_quantity"]
                == detail["quantity"]
            )
            order_unresolved_by_product[detail["product_name"]] = (
                order_unresolved_by_product.get(detail["product_name"], 0)
                + detail["unresolved_quantity"]
            )
            for allocation in detail["alternative_allocations"]:
                key = (detail["product_name"], allocation["supplier_id"])
                order_allocations_by_key[key] = (
                    order_allocations_by_key.get(key, 0)
                    + allocation["quantity"]
                )

        product_allocations_by_key = {
            (allocation["product_name"], allocation["supplier_id"]):
            allocation["quantity"]
            for allocation in plan["allocations"]
        }
        assert order_allocations_by_key == product_allocations_by_key
        assert sum(order_unresolved_by_product.values()) == 120 - expected_allocated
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
