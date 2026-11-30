"""Tests for the recommendation-only autonomous agent API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.app.main import app
from backend.app.models import Inventory, Order, Supplier, SupplierProduct
from backend.tests.conftest import make_authenticated_test_client

client = make_authenticated_test_client(app)
AGENT_URL = "/api/v1/agent"


@pytest.fixture
def isolated_plan_api():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from backend.app.database.config import init_db
    from backend.app.dependencies import get_db

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        yield make_authenticated_test_client(app), session_factory
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()


def _persist_test_plan(db_session, outcome: str, cost: float):
    from backend.app.agents.persistence import AgentPersistence
    from backend.app.agents.schemas import AgentPlanDraft, AgentReportDraft

    plan = AgentPlanDraft(
        status="pending_review",
        proposed_actions=[],
        risk_ids=[],
        estimated_total_cost=cost,
        cost_estimate_complete=True,
        expected_outcomes=[outcome],
        notes=["Read-only test plan."],
        permitted_actions="none",
        authorization_gate="disabled",
    )
    report = AgentReportDraft(
        status="pending_review",
        mode="deterministic_rule_based",
        permitted_actions="none",
        authorization_gate="disabled",
        execution_enabled=False,
        risks=[],
        affected_suppliers=[],
        affected_products=[],
        affected_orders=[],
        investigations=[],
        reasoning=["Test report."],
        decisions=[],
        plans=[plan],
    )
    return AgentPersistence(db_session).create_report(report).plans[0]


def test_agent_status_disables_execution():
    response = client.get(f"{AGENT_URL}/status")

    assert response.status_code == 200
    data = response.json()
    assert data["available"] is True
    assert data["mode"] == "deterministic_rule_based"
    assert data["execution_enabled"] is False
    assert data["permitted_actions"] == "none"
    assert data["authorization_gate"] == "disabled"


def test_list_agent_plans_returns_empty_and_validates_pagination(
    isolated_plan_api,
):
    isolated_client, _ = isolated_plan_api

    response = isolated_client.get(f"{AGENT_URL}/plans")
    assert response.status_code == 200
    assert response.json() == {
        "count": 0,
        "limit": 50,
        "offset": 0,
        "plans": [],
    }

    assert isolated_client.get(
        f"{AGENT_URL}/plans?limit=0"
    ).status_code == 422
    assert isolated_client.get(
        f"{AGENT_URL}/plans?limit=501"
    ).status_code == 422
    assert isolated_client.get(
        f"{AGENT_URL}/plans?offset=-1"
    ).status_code == 422


def test_list_agent_plans_paginates_newest_first_without_mutation(
    isolated_plan_api,
):
    from backend.app.agents.models import (
        AgentAnalysisReport,
        AgentDecisionRecord,
        AgentRecoveryPlanRecord,
    )

    isolated_client, session_factory = isolated_plan_api
    with session_factory() as db_session:
        stored_plans = [
            _persist_test_plan(db_session, f"outcome-{index}", float(index))
            for index in range(1, 4)
        ]

    def database_snapshot():
        with session_factory() as db_session:
            plan_rows = (
                db_session.query(AgentRecoveryPlanRecord)
                .order_by(AgentRecoveryPlanRecord.id)
                .all()
            )
            return (
                db_session.query(AgentAnalysisReport).count(),
                db_session.query(AgentDecisionRecord).count(),
                [
                    (
                        row.id,
                        row.report_id,
                        row.created_at,
                        row.status,
                        row.plan_json,
                    )
                    for row in plan_rows
                ],
            )

    before = database_snapshot()
    newest_first = sorted(
        stored_plans,
        key=lambda plan: (plan.created_at, plan.id),
        reverse=True,
    )
    first_page = isolated_client.get(
        f"{AGENT_URL}/plans?limit=2&offset=0"
    )
    assert first_page.status_code == 200
    first_page_data = first_page.json()
    assert first_page_data["count"] == 3
    assert first_page_data["limit"] == 2
    assert first_page_data["offset"] == 0
    assert [
        plan["id"] for plan in first_page_data["plans"]
    ] == [plan.id for plan in newest_first[:2]]

    second_page = isolated_client.get(
        f"{AGENT_URL}/plans?limit=2&offset=2"
    )
    assert second_page.status_code == 200
    second_page_data = second_page.json()
    assert second_page_data["count"] == 3
    assert second_page_data["limit"] == 2
    assert second_page_data["offset"] == 2
    assert [
        plan["id"] for plan in second_page_data["plans"]
    ] == [newest_first[2].id]

    for saved_plan, returned_plan in zip(
        newest_first,
        first_page_data["plans"] + second_page_data["plans"],
    ):
        assert returned_plan == saved_plan.model_dump(mode="json")
        assert returned_plan["permitted_actions"] == "none"
        assert returned_plan["authorization_gate"] == "disabled"

    individual = isolated_client.get(
        f"{AGENT_URL}/plans/{newest_first[0].id}"
    )
    assert individual.status_code == 200
    assert individual.json() == first_page_data["plans"][0]
    assert database_snapshot() == before


def test_agent_analyze_rejects_malformed_request_body():
    before = client.get(f"{AGENT_URL}/reports").json()["count"]
    response = client.post(
        f"{AGENT_URL}/analyze",
        content=b'{"invalid"',
        headers={"Content-Type": "application/json"},
    )
    after = client.get(f"{AGENT_URL}/reports").json()["count"]

    assert response.status_code == 422
    assert "does not accept a request body" in response.json()["detail"]
    assert after == before


def test_agent_skips_disruption_service_when_monitor_scope_is_limited(
    monkeypatch,
):
    from backend.app.agents import monitor
    from backend.app.services.disruption_service import DisruptionAnalysisService

    def unexpected_analysis(*args, **kwargs):
        raise AssertionError(
            "unbounded disruption analysis must be skipped: "
            f"args={args}, kwargs={kwargs}"
        )

    monkeypatch.setattr(monitor, "MAX_SUPPLIERS", 1)
    monkeypatch.setattr(
        DisruptionAnalysisService,
        "analyze",
        unexpected_analysis,
    )

    response = client.post(f"{AGENT_URL}/analyze")
    assert response.status_code == 201, response.text
    report = response.json()

    assert report["status"] == "scope_limited"
    assert report["investigations"] == []
    assert any(
        risk["risk_id"] == "investigation-skipped-monitor-scope"
        for risk in report["risks"]
    )


def test_analysis_is_read_only_and_persists_report_decision_and_plan(db_session):
    product = "Agent Engine Test Widget"
    unavailable = Supplier(
        supplier_code="SUP-AGENT-TEST-OFF",
        name="Agent Test Unavailable Supplier",
        reliability_score=80,
        capacity=100,
        unit_price=5.0,
        lead_time=4,
        availability_status="inactive",
    )
    alternative = Supplier(
        supplier_code="SUP-AGENT-TEST-ALT",
        name="Agent Test Alternative Supplier",
        reliability_score=95,
        capacity=12,
        unit_price=3.25,
        lead_time=2,
        availability_status="active",
    )
    db_session.add_all([unavailable, alternative])
    db_session.flush()
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=unavailable.id,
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
        ]
    )
    order = Order(
        product_name=product,
        quantity=12,
        destination="Agent Test Destination",
        priority="urgent",
        status="pending",
        supplier_id=unavailable.id,
    )
    committed_order = Order(
        product_name=product,
        quantity=10,
        destination="Existing Alternative Commitment",
        priority="normal",
        status="processing",
        supplier_id=alternative.id,
    )
    db_session.add_all([order, committed_order])
    db_session.commit()
    unavailable_id = unavailable.id
    alternative_id = alternative.id
    order_id = order.id
    committed_order_id = committed_order.id

    suppliers_before = (
        db_session.query(Supplier)
        .filter(Supplier.id.in_([unavailable_id, alternative_id]))
        .order_by(Supplier.id)
        .all()
    )
    supplier_state = [
        (row.id, row.availability_status, row.capacity, row.unit_price)
        for row in suppliers_before
    ]
    order_before = db_session.query(Order).filter(Order.id == order_id).one()
    order_state = (
        order_before.product_name,
        order_before.quantity,
        order_before.status,
        order_before.supplier_id,
    )
    committed_order_before = (
        db_session.query(Order)
        .filter(Order.id == committed_order_id)
        .one()
    )
    committed_order_state = (
        committed_order_before.product_name,
        committed_order_before.quantity,
        committed_order_before.status,
        committed_order_before.supplier_id,
    )
    inventory_before = (
        db_session.query(Inventory)
        .filter(Inventory.product_name == product)
        .one()
    )
    inventory_state = (
        inventory_before.available_quantity,
        inventory_before.reorder_threshold,
    )

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()
        assert report["status"] == "pending_review"
        assert report["execution_enabled"] is False
        assert report["permitted_actions"] == "none"
        assert report["authorization_gate"] == "disabled"
        assert any(
            item["supplier_id"] == unavailable_id
            and item["role"] == "affected"
            for item in report["affected_suppliers"]
        )
        assert any(item["id"] == order_id for item in report["affected_orders"])
        battery_impact = next(
            item
            for item in report["affected_products"]
            if item["product_name"] == product
        )
        assert battery_impact["demand_quantity"] == 22
        assert battery_impact["shortage_quantity"] == 22
        investigation = next(
            item
            for item in report["investigations"]
            if item["supplier"]["id"] == unavailable_id
        )
        order_breakdown = next(
            item
            for item in investigation["analysis"]["recommended_recovery_plan"][
                "order_allocations"
            ]
            if item["order_id"] == order_id
        )
        assert order_breakdown["inventory_covered_quantity"] == 0
        assert order_breakdown["unresolved_quantity"] == 0
        assert (
            sum(
                allocation["quantity"]
                for allocation in order_breakdown["alternative_allocations"]
            )
            == 12
        )
        assert all(
            allocation["feasibility_status"] == "unknown"
            for allocation in order_breakdown["alternative_allocations"]
        )
        assert order_breakdown["unknown_feasibility_quantity"] == 12

        assert report["decisions"]
        decision = report["decisions"][0]
        assert decision["status"] == "pending_review"
        assert decision["recommendation"]["action_type"] == "source_shortage"
        recommendation = decision["recommendation"]
        assert recommendation["supplier_id"] == alternative_id
        assert recommendation["quantity"] == 12
        assert recommendation["estimated_cost"] == 39.0
        assert recommendation["affected_order_ids"] == [order_id]
        evidence = recommendation["evidence"]
        assert evidence["capacity_basis"] == "gross_declared_capacity"
        assert evidence["gross_declared_capacity"] == 12
        assert evidence["known_open_order_commitments"] == 10
        assert "not deducted" in evidence["capacity_interpretation"]
        assert evidence["recommended_allocation"] == 12
        assert evidence["residual_gross_capacity"] == 0
        assert evidence["analysis_supplier_id"] == unavailable_id
        assert evidence["feasibility_analysis_supplier_id"] == unavailable_id
        assert evidence["feasibility_product_name"] == product
        assert evidence["feasibility_candidate_supplier_id"] == alternative_id
        assert evidence["feasibility_affected_order_ids"] == [order_id]
        assert evidence["feasibility_assessed_quantity"] == 12
        assert evidence["feasibility_uncovered_quantity"] == 0
        assert evidence["feasibility_uncovered_reason"] is None
        assert evidence["unknown_feasibility_quantity"] == 12
        assert evidence["on_time_allocated_quantity"] == 0
        assert evidence["late_allocated_quantity"] == 0
        assert evidence["feasibility_allocations"] == [
            {
                "order_id": order_id,
                "product_name": product,
                "supplier_id": alternative_id,
                "quantity": 12,
                "source_allocation_reference": (
                    f"analysis_supplier={unavailable_id};"
                    f"order={order_id};"
                    f"candidate_supplier={alternative_id}"
                ),
                "feasibility_status": "unknown",
                "estimated_arrival_date": None,
                "feasibility_reason": "The order due date is missing.",
            }
        ]
        assert "ranked" in recommendation["reasoning"]
        assert not any(
            item["action_type"] == "escalate_shortage"
            and item["product_name"] == product
            for item in [
                decision["recommendation"]
                for decision in report["decisions"]
            ]
        )
        assert not any(
            item["action_type"] == "review_replenishment"
            and item["product_name"] == product
            for item in [
                decision["recommendation"]
                for decision in report["decisions"]
            ]
        )

        plan = report["plans"][0]
        assert plan["status"] == "pending_review"
        assert plan["permitted_actions"] == "none"
        assert plan["authorization_gate"] == "disabled"
        assert plan["estimated_total_cost"] == 39.0
        assert plan["cost_estimate_complete"] is True

        report_id = report["id"]
        decision_id = decision["id"]
        plan_id = plan["id"]
        report_list = client.get(f"{AGENT_URL}/reports?limit=1&offset=0")
        assert report_list.status_code == 200
        assert report_list.json()["reports"][0]["id"] == report_id
        persisted_report = client.get(
            f"{AGENT_URL}/reports/{report_id}"
        ).json()
        assert persisted_report["id"] == report_id
        persisted_investigation = next(
            item
            for item in persisted_report["investigations"]
            if item["supplier"]["id"] == unavailable_id
        )
        assert persisted_investigation["analysis"][
            "recommended_recovery_plan"
        ]["order_allocations"] == investigation["analysis"][
            "recommended_recovery_plan"
        ]["order_allocations"]

        decision_list = client.get(
            f"{AGENT_URL}/decisions?limit=500&offset=0"
        )
        assert decision_list.status_code == 200
        assert any(
            item["id"] == decision_id
            for item in decision_list.json()["decisions"]
        )
        assert client.get(
            f"{AGENT_URL}/decisions/{decision_id}"
        ).json()["recommendation"]["evidence"] == evidence
        assert client.get(
            f"{AGENT_URL}/plans/{plan_id}"
        ).json()["report_id"] == report_id

        assert client.get(f"{AGENT_URL}/reports?limit=0").status_code == 422
        assert client.get(f"{AGENT_URL}/decisions?offset=-1").status_code == 422
        assert client.get(f"{AGENT_URL}/reports/999999999").status_code == 404
        assert client.get(f"{AGENT_URL}/decisions/999999999").status_code == 404
        assert client.get(f"{AGENT_URL}/plans/999999999").status_code == 404

        db_session.expire_all()
        suppliers_after = (
            db_session.query(Supplier)
            .filter(Supplier.id.in_([unavailable_id, alternative_id]))
            .order_by(Supplier.id)
            .all()
        )
        assert [
            (row.id, row.availability_status, row.capacity, row.unit_price)
            for row in suppliers_after
        ] == supplier_state
        order_after = db_session.query(Order).filter(Order.id == order_id).one()
        assert (
            order_after.product_name,
            order_after.quantity,
            order_after.status,
            order_after.supplier_id,
        ) == order_state
        committed_order_after = (
            db_session.query(Order)
            .filter(Order.id == committed_order_id)
            .one()
        )
        assert (
            committed_order_after.product_name,
            committed_order_after.quantity,
            committed_order_after.status,
            committed_order_after.supplier_id,
        ) == committed_order_state
        inventory_after = (
            db_session.query(Inventory)
            .filter(Inventory.product_name == product)
            .one()
        )
        assert (
            inventory_after.available_quantity,
            inventory_after.reorder_threshold,
        ) == inventory_state
    finally:
        db_session.query(Order).filter(
            Order.id.in_([order_id, committed_order_id])
        ).delete(
            synchronize_session=False
        )
        db_session.query(SupplierProduct).filter(
            SupplierProduct.supplier_id.in_([unavailable_id, alternative_id])
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id.in_([unavailable_id, alternative_id])
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name == product
        ).delete(synchronize_session=False)
        db_session.commit()


def test_agent_escalates_when_no_alternative_is_available(db_session):
    product = "Agent Unavailable Alternative Product"
    unavailable = Supplier(
        supplier_code="SUP-AGENT-NO-ALT",
        name="Agent Supplier Without Alternatives",
        capacity=100,
        availability_status="inactive",
    )
    db_session.add(unavailable)
    db_session.flush()
    db_session.add_all(
        [
            SupplierProduct(
                supplier_id=unavailable.id,
                product_name=product,
            ),
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            ),
        ]
    )
    order = Order(
        product_name=product,
        quantity=9,
        priority="urgent",
        status="pending",
        supplier_id=unavailable.id,
    )
    db_session.add(order)
    db_session.commit()
    supplier_id = unavailable.id
    order_id = order.id

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()
        actions = [
            decision["recommendation"]
            for decision in report["decisions"]
        ]
        escalation = next(
            action
            for action in actions
            if action["action_type"] == "escalate_shortage"
            and action["product_name"] == product
        )
        assert escalation["quantity"] == 9
        assert escalation["affected_order_ids"] == [order_id]
        assert escalation["evidence"]["candidate_count"] == 0
        assert report["plans"][0]["cost_estimate_complete"] is False
        assert not any(
            action["action_type"] == "source_shortage"
            and action["product_name"] == product
            for action in actions
        )
    finally:
        db_session.query(Order).filter(Order.id == order_id).delete(
            synchronize_session=False
        )
        db_session.query(SupplierProduct).filter(
            SupplierProduct.supplier_id == supplier_id
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id == supplier_id
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name == product
        ).delete(synchronize_session=False)
        db_session.commit()


def test_agent_aggregates_inventory_across_multiple_disruptions(db_session):
    product = "Agent Combined Disruption Product"
    first = Supplier(
        supplier_code="SUP-AGENT-COMBINED-1",
        name="Combined Disruption Supplier One",
        capacity=100,
        availability_status="inactive",
    )
    second = Supplier(
        supplier_code="SUP-AGENT-COMBINED-2",
        name="Combined Disruption Supplier Two",
        capacity=100,
        availability_status="inactive",
    )
    alternative = Supplier(
        supplier_code="SUP-AGENT-COMBINED-ALT",
        name="Combined Disruption Alternative",
        capacity=1000,
        unit_price=4.0,
        availability_status="active",
    )
    db_session.add_all([first, second, alternative])
    db_session.flush()
    db_session.add_all(
        [
            SupplierProduct(supplier_id=first.id, product_name=product),
            SupplierProduct(supplier_id=second.id, product_name=product),
            SupplierProduct(supplier_id=alternative.id, product_name=product),
            Inventory(
                product_name=product,
                available_quantity=100,
                reorder_threshold=0,
            ),
        ]
    )
    first_order = Order(
        product_name=product,
        quantity=80,
        priority="urgent",
        status="pending",
        supplier_id=first.id,
    )
    second_order = Order(
        product_name=product,
        quantity=80,
        priority="high",
        status="pending",
        supplier_id=second.id,
    )
    db_session.add_all([first_order, second_order])
    db_session.commit()
    supplier_ids = [first.id, second.id, alternative.id]
    order_ids = [first_order.id, second_order.id]

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()
        impact = next(
            item
            for item in report["affected_products"]
            if item["product_name"] == product
        )
        assert impact["demand_quantity"] == 160
        assert impact["available_quantity"] == 100
        assert impact["shortage_quantity"] == 60

        product_actions = [
            decision["recommendation"]
            for decision in report["decisions"]
            if decision["recommendation"]["product_name"] == product
        ]
        assert len(product_actions) == 1
        escalation = product_actions[0]
        assert escalation["action_type"] == "escalate_shortage"
        assert escalation["quantity"] == 60
        assert escalation["evidence"]["ranking_available"] is False
        assert "combined shortage" in escalation["reasoning"]
        assert not any(
            action["action_type"] == "source_shortage"
            for action in product_actions
        )
    finally:
        db_session.query(Order).filter(
            Order.id.in_(order_ids)
        ).delete(synchronize_session=False)
        db_session.query(SupplierProduct).filter(
            SupplierProduct.supplier_id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name == product
        ).delete(synchronize_session=False)
        db_session.commit()


def test_agent_shares_gross_capacity_across_products_and_orders(db_session):
    products = ["Agent Shared Capacity Product A", "Agent Shared Capacity Product B"]
    unavailable = Supplier(
        supplier_code="SUP-AGENT-SHARED-OFF",
        name="Shared Capacity Unavailable Supplier",
        capacity=100,
        availability_status="inactive",
    )
    alternative = Supplier(
        supplier_code="SUP-AGENT-SHARED-ALT",
        name="Shared Capacity Alternative Supplier",
        capacity=7,
        unit_price=4.0,
        lead_time=1,
        availability_status="active",
    )
    db_session.add_all([unavailable, alternative])
    db_session.flush()
    db_session.add_all(
        [
            SupplierProduct(supplier_id=supplier.id, product_name=product)
            for supplier in (unavailable, alternative)
            for product in products
        ]
    )
    orders = [
        Order(
            product_name=product,
            quantity=quantity,
            priority=priority,
            status="pending",
            supplier_id=unavailable.id,
        )
        for product, quantity, priority in (
            (products[0], 4, "urgent"),
            (products[0], 2, "high"),
            (products[1], 4, "normal"),
            (products[1], 2, "low"),
        )
    ]
    commitment = Order(
        product_name=products[0],
        quantity=3,
        priority="normal",
        status="processing",
        supplier_id=alternative.id,
    )
    db_session.add_all([*orders, commitment])
    db_session.commit()
    supplier_ids = [unavailable.id, alternative.id]
    product_names = products
    order_ids = [order.id for order in orders] + [commitment.id]

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()
        source_actions = [
            decision["recommendation"]
            for decision in report["decisions"]
            if decision["recommendation"]["action_type"] == "source_shortage"
            and decision["recommendation"]["product_name"] in products
        ]
        assert {action["product_name"] for action in source_actions} == set(
            products
        )
        assert sum(action["quantity"] for action in source_actions) == 7
        for action in source_actions:
            evidence = action["evidence"]
            assert evidence["gross_declared_capacity"] == 7
            assert evidence["known_open_order_commitments"] == 3
            assert "not deducted" in evidence["capacity_interpretation"]
            assert evidence["capacity_basis"] == "gross_declared_capacity"
            assert evidence["feasibility_assessed_quantity"] == action[
                "quantity"
            ]
            assert (
                evidence["feasibility_assessed_quantity"]
                == evidence["unknown_feasibility_quantity"]
            )
        assert sum(action["quantity"] for action in source_actions) <= 7
        assert report["execution_enabled"] is False
        assert report["permitted_actions"] == "none"
    finally:
        db_session.query(Order).filter(
            Order.id.in_(order_ids)
        ).delete(synchronize_session=False)
        db_session.query(SupplierProduct).filter(
            SupplierProduct.supplier_id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name.in_(product_names)
        ).delete(synchronize_session=False)
        db_session.commit()


@pytest.mark.parametrize(
    (
        "inventory_quantity",
        "alternative_capacity",
        "expected_action_quantities",
        "expected_evidence_quantities",
        "expected_uncovered_quantities",
    ),
    [
        (0, 7, (5, 2), (5, 2), (0, 0)),
        (4, 10, (1, 5), (1, 1), (0, 4)),
    ],
)
def test_agent_scopes_feasibility_to_shared_capacity_actions(
    db_session,
    inventory_quantity,
    alternative_capacity,
    expected_action_quantities,
    expected_evidence_quantities,
    expected_uncovered_quantities,
):
    product = (
        f"Agent Scoped Feasibility Product "
        f"{inventory_quantity}-{alternative_capacity}"
    )
    first = Supplier(
        supplier_code="SUP-AGENT-SCOPED-1",
        name="Scoped Feasibility Supplier One",
        capacity=100,
        availability_status="inactive",
    )
    second = Supplier(
        supplier_code="SUP-AGENT-SCOPED-2",
        name="Scoped Feasibility Supplier Two",
        capacity=100,
        availability_status="inactive",
    )
    alternative = Supplier(
        supplier_code="SUP-AGENT-SCOPED-ALT",
        name="Scoped Feasibility Alternative",
        capacity=alternative_capacity,
        unit_price=4.0,
        lead_time=1,
        availability_status="active",
    )
    db_session.add_all([first, second, alternative])
    db_session.flush()
    db_session.add_all(
        [
            SupplierProduct(supplier_id=supplier.id, product_name=product)
            for supplier in (first, second, alternative)
        ]
    )
    db_session.add(
        Inventory(
            product_name=product,
            available_quantity=inventory_quantity,
            reorder_threshold=0,
        )
    )
    first_order = Order(
        product_name=product,
        quantity=5,
        priority="urgent",
        status="pending",
        supplier_id=first.id,
    )
    second_order = Order(
        product_name=product,
        quantity=5,
        priority="high",
        status="pending",
        supplier_id=second.id,
    )
    db_session.add_all([first_order, second_order])
    db_session.commit()
    supplier_ids = [first.id, second.id, alternative.id]
    order_ids = [first_order.id, second_order.id]
    analysis_supplier_by_order = {
        first_order.id: first.id,
        second_order.id: second.id,
    }

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()
        assert report["execution_enabled"] is False
        assert report["permitted_actions"] == "none"
        assert report["authorization_gate"] == "disabled"

        actions_by_order = {}
        decision_ids_by_order = {}
        for decision in report["decisions"]:
            action = decision["recommendation"]
            if (
                action["action_type"] == "source_shortage"
                and action["product_name"] == product
            ):
                order_id = action["affected_order_ids"][0]
                actions_by_order[order_id] = action
                decision_ids_by_order[order_id] = decision["id"]
        assert set(actions_by_order) == set(order_ids)

        expected_by_order = zip(
            order_ids,
            expected_action_quantities,
            expected_evidence_quantities,
            expected_uncovered_quantities,
        )
        for (
            order_id,
            expected_action,
            expected_evidence,
            expected_uncovered,
        ) in expected_by_order:
            action = actions_by_order[order_id]
            evidence = action["evidence"]
            assert action["quantity"] == expected_action
            assert (
                evidence["feasibility_analysis_supplier_id"]
                == analysis_supplier_by_order[order_id]
            )
            assert evidence["feasibility_product_name"] == product
            assert (
                evidence["feasibility_candidate_supplier_id"]
                == alternative.id
            )
            assert evidence["feasibility_affected_order_ids"] == [order_id]
            assert evidence["feasibility_assessed_quantity"] == expected_evidence
            assert (
                evidence["feasibility_uncovered_quantity"]
                == expected_uncovered
            )
            if expected_uncovered:
                assert evidence["feasibility_uncovered_reason"]
            else:
                assert evidence["feasibility_uncovered_reason"] is None
            assert evidence["feasibility_assessed_quantity"] <= action[
                "quantity"
            ]
            assert (
                evidence["on_time_allocated_quantity"]
                + evidence["late_allocated_quantity"]
                + evidence["unknown_feasibility_quantity"]
                == evidence["feasibility_assessed_quantity"]
            )
            assert sum(
                allocation["quantity"]
                for allocation in evidence["feasibility_allocations"]
            ) == expected_evidence
            assert all(
                allocation["order_id"] == order_id
                and allocation["product_name"] == product
                and allocation["supplier_id"] == alternative.id
                for allocation in evidence["feasibility_allocations"]
            )
            persisted_decision = client.get(
                f"{AGENT_URL}/decisions/{decision_ids_by_order[order_id]}"
            )
            assert persisted_decision.status_code == 200
            assert persisted_decision.json()["recommendation"][
                "evidence"
            ] == evidence

        assert sum(
            action["quantity"] for action in actions_by_order.values()
        ) <= alternative_capacity
    finally:
        db_session.query(Order).filter(
            Order.id.in_(order_ids)
        ).delete(synchronize_session=False)
        db_session.query(SupplierProduct).filter(
            SupplierProduct.supplier_id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name == product
        ).delete(synchronize_session=False)
        db_session.commit()


def test_agent_caps_recommendation_count_and_flags_omitted_work(
    db_session, monkeypatch
):
    from backend.app.agents import planner

    monkeypatch.setattr(planner, "MAX_PLAN_ACTIONS", 1)
    suppliers = [
        Supplier(
            supplier_code=f"SUP-AGENT-CAP-{index}",
            name=f"Action Cap Supplier {index}",
            availability_status="inactive",
        )
        for index in range(2)
    ]
    db_session.add_all(suppliers)
    db_session.flush()
    orders = []
    inventory = []
    for index, supplier in enumerate(suppliers):
        product = f"Agent Action Cap Product {index}"
        orders.append(
            Order(
                product_name=product,
                quantity=1,
                priority="urgent",
                status="pending",
                supplier_id=supplier.id,
            )
        )
        inventory.append(
            Inventory(
                product_name=product,
                available_quantity=0,
                reorder_threshold=0,
            )
        )
    db_session.add_all(orders + inventory)
    db_session.commit()
    supplier_ids = [supplier.id for supplier in suppliers]
    order_ids = [order.id for order in orders]
    product_names = [item.product_name for item in inventory]

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()
        plan = report["plans"][0]

        assert len(plan["proposed_actions"]) == 1
        assert len(report["decisions"]) == 1
        scope_risk = next(
            risk
            for risk in report["risks"]
            if risk["risk_id"] == "planning-scope-limited"
        )
        assert scope_risk["evidence"]["action_limit"] == 1
        assert scope_risk["evidence"]["omitted_recovery_need_count"] == 1
        assert scope_risk["evidence"]["omitted_uncovered_units"] == 1
        assert report["status"] == "scope_limited"
        assert not plan["cost_estimate_complete"]
        assert any("omitted" in outcome for outcome in plan["expected_outcomes"])
    finally:
        db_session.query(Order).filter(
            Order.id.in_(order_ids)
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id.in_(supplier_ids)
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name.in_(product_names)
        ).delete(synchronize_session=False)
        db_session.commit()


def test_agent_monitors_low_stock_and_groups_order_findings(db_session):
    product = "Agent Review Test Product"
    inventory = Inventory(
        product_name=product,
        available_quantity=1,
        reorder_threshold=5,
    )
    second_inventory = Inventory(
        product_name=product,
        available_quantity=1,
        reorder_threshold=5,
    )
    order = Order(
        product_name=product,
        quantity=4,
        destination="Agent Review Destination",
        priority="high",
        due_date=datetime.now(timezone.utc) - timedelta(days=1),
        status="pending",
        supplier_id=None,
    )
    db_session.add_all([inventory, second_inventory, order])
    db_session.commit()
    inventory_id = inventory.id
    second_inventory_id = second_inventory.id
    order_id = order.id

    try:
        response = client.post(f"{AGENT_URL}/analyze")
        assert response.status_code == 201, response.text
        report = response.json()

        assert any(
            risk["risk_id"] == f"low-stock-{inventory_id}"
            for risk in report["risks"]
        )
        assert any(
            risk["risk_id"] == f"low-stock-{second_inventory_id}"
            for risk in report["risks"]
        )
        assert any(
            risk["risk_id"] == f"overdue-order-{order_id}"
            for risk in report["risks"]
        )
        assert any(
            risk["risk_id"] == f"unassigned-order-{order_id}"
            for risk in report["risks"]
        )
        actions = [
            decision["recommendation"]
            for decision in report["decisions"]
        ]
        replenishment_actions = [
            action
            for action in actions
            if action["action_type"] == "review_replenishment"
            and action["product_name"] == product
        ]
        assert len(replenishment_actions) == 1
        assert replenishment_actions[0]["quantity"] == 8
        assert any(
            action["action_type"] == "review_replenishment"
            and action["product_name"] == product
            and action["quantity"] == 8
            for action in actions
        )
        order_review = next(
            action
            for action in actions
            if order_id in action["affected_order_ids"]
            and action["action_type"] == "review_overdue_order"
        )
        assert set(order_review["risk_ids"]) == {
            f"overdue-order-{order_id}",
            f"unassigned-order-{order_id}",
        }
    finally:
        db_session.query(Order).filter(Order.id == order_id).delete(
            synchronize_session=False
        )
        db_session.query(Inventory).filter(
            Inventory.id.in_([inventory_id, second_inventory_id])
        ).delete(synchronize_session=False)
        db_session.commit()
