"""Tests for management APIs and disruption-analysis persistence."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.models import (
    DisruptionAnalysisRecord,
    Inventory,
    Order,
    Supplier,
    SupplierProduct,
)
from backend.tests.conftest import make_authenticated_test_client

client = make_authenticated_test_client(app)


def test_database_initialization_preserves_legacy_sqlite_records():
    from backend.app.database.config import init_db

    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE suppliers (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR NOT NULL,
                    location VARCHAR,
                    reliability_score INTEGER,
                    capacity INTEGER,
                    unit_price FLOAT,
                    lead_time INTEGER,
                    availability_status VARCHAR
                )
                """
            )
            connection.exec_driver_sql(
                """
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    product_name VARCHAR NOT NULL,
                    quantity INTEGER NOT NULL,
                    destination VARCHAR,
                    priority VARCHAR,
                    due_date DATETIME,
                    status VARCHAR
                )
                """
            )
            connection.exec_driver_sql(
                "INSERT INTO suppliers (id, name) VALUES (41, 'Existing Supplier')"
            )
            connection.exec_driver_sql(
                "INSERT INTO orders (id, product_name, quantity, status) "
                "VALUES (81, 'Existing Product', 7, 'pending')"
            )

        init_db(engine)

        with engine.connect() as connection:
            supplier = connection.execute(
                select(Supplier.id, Supplier.name, Supplier.supplier_code)
            ).one()
            order = connection.execute(
                select(Order.id, Order.product_name, Order.supplier_id)
            ).one()
        assert (supplier.id, supplier.name, supplier.supplier_code) == (
            41,
            "Existing Supplier",
            None,
        )
        assert (order.id, order.product_name, order.supplier_id) == (
            81,
            "Existing Product",
            None,
        )
        inspector = inspect(engine)
        assert inspector.has_table("disruption_analysis_records")
        assert inspector.has_table("agent_analysis_reports")
        assert inspector.has_table("agent_decisions")
        assert inspector.has_table("agent_recovery_plans")
    finally:
        engine.dispose()


def test_fresh_database_seed_data_and_foreign_keys_are_reliable():
    from backend.app.database.config import init_db
    from backend.app.services.order_service import ORDER_SEEDS
    from backend.app.services.seed_service import seed_all
    from backend.app.services.supplier_product_service import (
        SUPPLIER_PRODUCT_SEEDS,
    )
    from backend.app.services.supplier_service import SUPPLIER_SEEDS

    engine = create_engine("sqlite:///:memory:")
    try:
        init_db(engine)
        with Session(engine) as session:
            seed_all(session)
            first_counts = (
                session.query(Supplier).count(),
                session.query(SupplierProduct).count(),
                session.query(Inventory).count(),
                session.query(Order).count(),
            )
            assert first_counts == (
                len(SUPPLIER_SEEDS),
                sum(len(products) for products in SUPPLIER_PRODUCT_SEEDS.values()),
                5,
                len(ORDER_SEEDS),
            )
            assert {
                (supplier.supplier_code, product.product_name)
                for supplier, product in (
                    session.query(Supplier, SupplierProduct)
                    .join(SupplierProduct)
                    .all()
                )
            } == {
                (supplier_code, product_name)
                for supplier_code, products in SUPPLIER_PRODUCT_SEEDS.items()
                for product_name in products
            }
            assert {
                (order.product_name, order.quantity, order.supplier.supplier_code)
                for order in session.query(Order).all()
            } == {
                (
                    order_seed["product_name"],
                    order_seed["quantity"],
                    order_seed["supplier_code"],
                )
                for order_seed in ORDER_SEEDS
            }
            assert session.execute(
                text("PRAGMA foreign_key_check")
            ).all() == []
            assert session.execute(
                text("PRAGMA foreign_keys")
            ).scalar_one() == 1

            with pytest.raises(IntegrityError):
                session.add(
                    Order(
                        product_name="Invalid supplier reference",
                        quantity=1,
                        supplier_id=999999,
                    )
                )
                session.flush()
            session.rollback()

            with pytest.raises(IntegrityError):
                session.add(
                    SupplierProduct(
                        supplier_id=999999,
                        product_name="Invalid supplier mapping",
                    )
                )
                session.flush()
            session.rollback()

        init_db(engine)
        with Session(engine) as session:
            seed_all(session)
            repeated_counts = (
                session.query(Supplier).count(),
                session.query(SupplierProduct).count(),
                session.query(Inventory).count(),
                session.query(Order).count(),
            )
            assert repeated_counts == first_counts
    finally:
        engine.dispose()


def test_supplier_crud_and_delete_preserves_order(db_session):
    created = client.post(
        "/api/v1/suppliers",
        json={
            "supplier_code": "SUP-API-CRUD",
            "name": "API CRUD Supplier",
            "capacity": 120,
        },
    )
    assert created.status_code == 201
    supplier_id = created.json()["id"]

    order = client.post(
        "/api/v1/orders",
        json={
            "product_name": "Supplier Delete Preservation Check",
            "quantity": 1,
            "supplier_id": supplier_id,
        },
    )
    assert order.status_code == 201
    order_id = order.json()["id"]

    details = client.get(f"/api/v1/suppliers/{supplier_id}")
    assert details.status_code == 200
    assert details.json()["name"] == "API CRUD Supplier"
    listed = client.get("/api/v1/suppliers")
    assert listed.status_code == 200
    assert any(item["id"] == supplier_id for item in listed.json()["suppliers"])

    updated = client.patch(
        f"/api/v1/suppliers/{supplier_id}",
        json={"availability_status": "inactive"},
    )
    assert updated.status_code == 200
    assert updated.json()["availability_status"] == "inactive"

    deleted = client.delete(f"/api/v1/suppliers/{supplier_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert client.get(f"/api/v1/suppliers/{supplier_id}").status_code == 404

    db_session.expire_all()
    preserved_order = db_session.query(Order).filter(Order.id == order_id).one()
    assert preserved_order.supplier_id is None
    db_session.delete(preserved_order)
    db_session.commit()


def test_supplier_creation_preserves_missing_reliability_price_and_lead_time():
    created = client.post(
        "/api/v1/suppliers",
        json={
            "supplier_code": "SUP-API-UNKNOWN-METRICS",
            "name": "Supplier With Unknown Metrics",
        },
    )
    assert created.status_code == 201
    supplier_id = created.json()["id"]
    try:
        assert created.json()["reliability_score"] is None
        assert created.json()["unit_price"] is None
        assert created.json()["lead_time"] is None
    finally:
        deleted = client.delete(f"/api/v1/suppliers/{supplier_id}")
        assert deleted.status_code == 200


def test_supplier_validation_conflicts_and_missing_records():
    assert client.post(
        "/api/v1/suppliers",
        json={"name": "", "reliability_score": 101},
    ).status_code == 422

    created = client.post(
        "/api/v1/suppliers",
        json={
            "supplier_code": "SUP-API-VALIDATION",
            "name": "Validation Supplier",
        },
    )
    assert created.status_code == 201
    supplier_id = created.json()["id"]
    try:
        duplicate = client.post(
            "/api/v1/suppliers",
            json={
                "supplier_code": "SUP-API-VALIDATION",
                "name": "Duplicate Supplier",
            },
        )
        assert duplicate.status_code == 409
        assert client.patch(
            f"/api/v1/suppliers/{supplier_id}",
            json={"supplier_code": "SUP-001"},
        ).status_code == 409
        assert client.patch(
            f"/api/v1/suppliers/{supplier_id}",
            json={"name": None},
        ).status_code == 422
        assert client.patch(
            f"/api/v1/suppliers/{supplier_id}",
            json={"reliability_score": 101},
        ).status_code == 422
        assert client.patch("/api/v1/suppliers/999999999", json={}).status_code == 404
        assert client.delete("/api/v1/suppliers/999999999").status_code == 404
    finally:
        client.delete(f"/api/v1/suppliers/{supplier_id}")


def test_inventory_create_update_listing_and_low_stock(db_session):
    assert client.post(
        "/api/v1/inventory",
        json={"product_name": "Invalid Quantity", "available_quantity": -1},
    ).status_code == 422
    assert client.post(
        "/api/v1/inventory",
        json={"available_quantity": 1},
    ).status_code == 422
    assert client.patch(
        "/api/v1/inventory/999999999",
        json={"available_quantity": 1},
    ).status_code == 404

    created = client.post(
        "/api/v1/inventory",
        json={
            "product_name": "API Low Stock Item",
            "available_quantity": 3,
            "reorder_threshold": 5,
        },
    )
    assert created.status_code == 201
    item_id = created.json()["id"]
    try:
        listed = client.get("/api/v1/inventory")
        assert listed.status_code == 200
        assert any(
            item["id"] == item_id for item in listed.json()["inventory"]
        )
        low_stock = client.get("/api/v1/inventory/low-stock")
        assert low_stock.status_code == 200
        assert any(item["id"] == item_id for item in low_stock.json()["inventory"])

        updated = client.patch(
            f"/api/v1/inventory/{item_id}",
            json={"available_quantity": 5},
        )
        assert updated.status_code == 200
        assert updated.json()["available_quantity"] == 5
        assert all(
            item["id"] != item_id
            for item in client.get(
                "/api/v1/inventory/low-stock"
            ).json()["inventory"]
        )

        assert client.patch(
            f"/api/v1/inventory/{item_id}",
            json={"available_quantity": None},
        ).status_code == 422
    finally:
        db_session.query(Inventory).filter(Inventory.id == item_id).delete()
        db_session.commit()


def test_order_create_status_update_and_validation(db_session):
    assert client.post(
        "/api/v1/orders",
        json={"product_name": "Invalid Order", "quantity": 0},
    ).status_code == 422
    assert client.post(
        "/api/v1/orders",
        json={
            "product_name": "Invalid Supplier Choice",
            "quantity": 1,
            "supplier_id": 1,
            "supplier_code": "SUP-001",
        },
    ).status_code == 422
    assert client.post(
        "/api/v1/orders",
        json={
            "product_name": "Unknown Supplier",
            "quantity": 1,
            "supplier_id": 999999999,
        },
    ).status_code == 404
    assert client.post(
        "/api/v1/orders",
        json={
            "product_name": "Unknown Supplier Code",
            "quantity": 1,
            "supplier_code": "SUP-UNKNOWN",
        },
    ).status_code == 404
    assert client.patch(
        "/api/v1/orders/999999999",
        json={"status": "processing"},
    ).status_code == 404

    created = client.post(
        "/api/v1/orders",
        json={"product_name": "API Order Item", "quantity": 12},
    )
    assert created.status_code == 201
    order_id = created.json()["id"]
    try:
        assert created.json()["status"] == "pending"
        assert created.json()["priority"] == "normal"
        retrieved = client.get(f"/api/v1/orders/{order_id}")
        assert retrieved.status_code == 200
        assert retrieved.json()["id"] == order_id
        assert retrieved.json()["product_name"] == "API Order Item"
        listed = client.get("/api/v1/orders")
        assert listed.status_code == 200
        assert any(item["id"] == order_id for item in listed.json()["orders"])
        assert client.get("/api/v1/orders/999999999").status_code == 404
        assert client.patch(
            f"/api/v1/orders/{order_id}",
            json={"status": "not-a-status"},
        ).status_code == 422

        updated = client.patch(
            f"/api/v1/orders/{order_id}/status",
            json={"status": "processing"},
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "processing"
        updated = client.patch(
            f"/api/v1/orders/{order_id}",
            json={"status": "shipped"},
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "shipped"
        updated = client.patch(
            f"/api/v1/orders/{order_id}",
            json={"status": "delivered"},
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "delivered"
        rejected = client.patch(
            f"/api/v1/orders/{order_id}",
            json={"status": "processing"},
        )
        assert rejected.status_code == 422
        assert client.get(f"/api/v1/orders/{order_id}").json()["status"] == (
            "delivered"
        )
    finally:
        db_session.query(Order).filter(Order.id == order_id).delete()
        db_session.commit()


def test_order_creation_keeps_omitted_and_null_due_dates_unknown(db_session):
    created_order_ids = []
    requests = [
        {
            "product_name": "Omitted Deadline API Order",
            "quantity": 1,
        },
        {
            "product_name": "Null Deadline API Order",
            "quantity": 1,
            "due_date": None,
        },
    ]

    try:
        for request in requests:
            response = client.post("/api/v1/orders", json=request)
            assert response.status_code == 201
            assert response.json()["due_date"] is None
            created_order_ids.append(response.json()["id"])

        db_session.expire_all()
        orders = (
            db_session.query(Order)
            .filter(Order.id.in_(created_order_ids))
            .all()
        )
        assert len(orders) == 2
        assert all(order.due_date is None for order in orders)
    finally:
        db_session.query(Order).filter(
            Order.id.in_(created_order_ids)
        ).delete(synchronize_session=False)
        db_session.commit()


def test_non_utc_due_date_round_trips_and_drives_feasibility(db_session):
    from backend.app.services.disruption_service import (
        DisruptionAnalysisService,
    )

    product = "UTC Deadline Persistence Product"
    primary = Supplier(
        supplier_code="SUP-UTC-DEADLINE-PRIMARY",
        name="UTC Deadline Primary",
        capacity=100,
        availability_status="inactive",
    )
    alternative = Supplier(
        supplier_code="SUP-UTC-DEADLINE-ALT",
        name="UTC Deadline Alternative",
        capacity=10,
        unit_price=2.0,
        lead_time=1,
        availability_status="active",
    )
    db_session.add_all([primary, alternative])
    db_session.flush()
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
    db_session.commit()
    primary_id = primary.id
    alternative_id = alternative.id
    order_id = None

    try:
        created = client.post(
            "/api/v1/orders",
            json={
                "product_name": product,
                "quantity": 2,
                "supplier_id": primary_id,
                "due_date": "2026-01-03T12:00:00+05:30",
            },
        )
        assert created.status_code == 201, created.text
        order_id = created.json()["id"]

        db_session.expire_all()
        persisted_order = (
            db_session.query(Order).filter(Order.id == order_id).one()
        )
        assert persisted_order.due_date == datetime(
            2026, 1, 3, 6, 30, tzinfo=timezone.utc
        )

        result = DisruptionAnalysisService(db_session).analyze(
            "SUP-UTC-DEADLINE-PRIMARY",
            analysis_timestamp=datetime(
                2026, 1, 1, 12, 0, tzinfo=timezone.utc
            ),
        )
        order_plan = next(
            item
            for item in result.recommended_recovery_plan.order_allocations
            if item.order_id == order_id
        )
        allocation = order_plan.alternative_allocations[0]
        assert allocation.feasibility_status == "feasible"
        assert allocation.estimated_arrival_date == datetime(
            2026, 1, 2, 12, 0, tzinfo=timezone.utc
        )
        assert order_plan.due_date == datetime(
            2026, 1, 3, 6, 30, tzinfo=timezone.utc
        )
    finally:
        if order_id is not None:
            db_session.query(Order).filter(Order.id == order_id).delete(
                synchronize_session=False
            )
        db_session.query(SupplierProduct).filter(
            SupplierProduct.supplier_id.in_([primary_id, alternative_id])
        ).delete(synchronize_session=False)
        db_session.query(Supplier).filter(
            Supplier.id.in_([primary_id, alternative_id])
        ).delete(synchronize_session=False)
        db_session.query(Inventory).filter(
            Inventory.product_name == product
        ).delete(synchronize_session=False)
        db_session.commit()


def test_naive_due_date_is_persisted_as_utc(db_session):
    created = client.post(
        "/api/v1/orders",
        json={
            "product_name": "Naive UTC Compatibility Order",
            "quantity": 1,
            "due_date": "2026-01-03T12:00:00",
        },
    )
    assert created.status_code == 201, created.text
    order_id = created.json()["id"]

    try:
        db_session.expire_all()
        persisted_order = (
            db_session.query(Order).filter(Order.id == order_id).one()
        )
        assert persisted_order.due_date == datetime(
            2026, 1, 3, 12, 0, tzinfo=timezone.utc
        )
    finally:
        db_session.query(Order).filter(Order.id == order_id).delete(
            synchronize_session=False
        )
        db_session.commit()


def test_empty_and_partial_requests_do_not_seed_or_backfill_records():
    from sqlalchemy.pool import StaticPool
    from sqlalchemy.orm import sessionmaker

    from backend.app.database.config import init_db
    from backend.app.dependencies import get_db

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    isolated_session = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    def override_get_db():
        db = isolated_session()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db

    def counts():
        with isolated_session() as db:
            return (
                db.query(Supplier).count(),
                db.query(SupplierProduct).count(),
                db.query(Inventory).count(),
                db.query(Order).count(),
                db.query(DisruptionAnalysisRecord).count(),
            )

    try:
        for path in (
            "/api/v1/suppliers",
            "/api/v1/inventory",
            "/api/v1/inventory/low-stock",
            "/api/v1/orders",
            "/api/v1/disruptions/history",
        ):
            response = client.get(path)
            assert response.status_code == 200
            if path.endswith("/history"):
                assert response.json() == []
            else:
                assert response.json()["count"] == 0

        missing_analysis = client.post(
            "/api/v1/disruptions/analyze",
            json={"supplier_id": "MISSING-SUPPLIER"},
        )
        assert missing_analysis.status_code == 404
        assert counts() == (0, 0, 0, 0, 0)

        with isolated_session() as db:
            supplier = Supplier(
                supplier_code="SUP-PARTIAL-DB",
                name="Partial Database Supplier",
                capacity=20,
            )
            order = Order(
                product_name="Unassigned Partial Database Order",
                quantity=3,
                status="pending",
                supplier_id=None,
            )
            db.add_all([supplier, order])
            db.commit()
            supplier_id = supplier.id
            order_id = order.id

        partial_analysis = client.post(
            "/api/v1/disruptions/analyze",
            json={"supplier_id": "SUP-PARTIAL-DB"},
        )
        assert partial_analysis.status_code == 200
        assert partial_analysis.json()["affected_orders"] == []
        assert counts() == (1, 0, 0, 1, 1)

        with isolated_session() as db:
            partial_order = db.query(Order).filter(Order.id == order_id).one()
            partial_supplier = (
                db.query(Supplier)
                .filter(Supplier.id == supplier_id)
                .one()
            )
            assert partial_order.supplier_id is None
            assert partial_supplier.id == supplier_id
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()


@pytest.mark.parametrize("priority", ["urgent", "high", "normal", "low"])
def test_order_create_accepts_supported_priorities(db_session, priority):
    created = client.post(
        "/api/v1/orders",
        json={
            "product_name": f"Priority API Item {priority}",
            "quantity": 1,
            "priority": priority,
        },
    )
    assert created.status_code == 201
    order_id = created.json()["id"]
    try:
        assert created.json()["priority"] == priority
    finally:
        db_session.query(Order).filter(Order.id == order_id).delete()
        db_session.commit()


def test_order_create_rejects_unsupported_priority():
    response = client.post(
        "/api/v1/orders",
        json={
            "product_name": "Invalid Priority API Item",
            "quantity": 1,
            "priority": "critical",
        },
    )
    assert response.status_code == 422


def test_order_status_allows_cancellation_and_rejects_skipped_states(db_session):
    created = client.post(
        "/api/v1/orders",
        json={"product_name": "API Order Cancellation", "quantity": 1},
    )
    assert created.status_code == 201
    order_id = created.json()["id"]
    try:
        repeated = client.patch(
            f"/api/v1/orders/{order_id}/status",
            json={"status": "pending"},
        )
        assert repeated.status_code == 200
        assert repeated.json()["status"] == "pending"

        skipped = client.patch(
            f"/api/v1/orders/{order_id}/status",
            json={"status": "shipped"},
        )
        assert skipped.status_code == 422
        assert client.get(f"/api/v1/orders/{order_id}").json()["status"] == (
            "pending"
        )

        processing = client.patch(
            f"/api/v1/orders/{order_id}/status",
            json={"status": "processing"},
        )
        assert processing.status_code == 200
        cancelled = client.patch(
            f"/api/v1/orders/{order_id}/status",
            json={"status": "cancelled"},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"

        rejected = client.patch(
            f"/api/v1/orders/{order_id}/status",
            json={"status": "processing"},
        )
        assert rejected.status_code == 422
        assert client.get(f"/api/v1/orders/{order_id}").json()["status"] == (
            "cancelled"
        )
    finally:
        db_session.query(Order).filter(Order.id == order_id).delete()
        db_session.commit()
def test_disruption_analysis_is_non_destructive_and_saved(db_session):
    suppliers_before = [
        (row.id, row.availability_status, row.capacity)
        for row in db_session.query(Supplier).order_by(Supplier.id)
    ]
    inventory_before = [
        (row.id, row.available_quantity, row.reorder_threshold)
        for row in db_session.query(Inventory).order_by(Inventory.id)
    ]
    orders_before = [
        (row.id, row.quantity, row.status, row.supplier_id)
        for row in db_session.query(Order).order_by(Order.id)
    ]
    history_before = db_session.query(DisruptionAnalysisRecord).count()

    response = client.post(
        "/api/v1/disruptions/analyze",
        json={"supplier_id": "SUP-002"},
    )
    assert response.status_code == 200

    db_session.expire_all()
    assert suppliers_before == [
        (row.id, row.availability_status, row.capacity)
        for row in db_session.query(Supplier).order_by(Supplier.id)
    ]
    assert inventory_before == [
        (row.id, row.available_quantity, row.reorder_threshold)
        for row in db_session.query(Inventory).order_by(Inventory.id)
    ]
    assert orders_before == [
        (row.id, row.quantity, row.status, row.supplier_id)
        for row in db_session.query(Order).order_by(Order.id)
    ]
    assert (
        db_session.query(DisruptionAnalysisRecord).count()
        == history_before + 1
    )

    history = client.get("/api/v1/disruptions/history")
    assert history.status_code == 200
    saved = next(
        entry
        for entry in history.json()
        if entry["analysis"]["analysis_timestamp"]
        == response.json()["analysis_timestamp"]
    )
    assert saved["supplier_code"] == "SUP-002"
    detail = client.get(f"/api/v1/disruptions/history/{saved['id']}")
    assert detail.status_code == 200
    assert detail.json()["analysis"]["disrupted_supplier"]["supplier_code"] == (
        "SUP-002"
    )
    saved_plan = detail.json()["analysis"]["recommended_recovery_plan"]
    assert saved_plan["analysis_timestamp"] == (
        detail.json()["analysis"]["analysis_timestamp"]
    )
    assert isinstance(saved_plan["on_time_allocated_quantity"], int)
    assert isinstance(saved_plan["late_allocated_quantity"], int)
    assert isinstance(saved_plan["unknown_feasibility_quantity"], int)
    for order_detail in saved_plan["order_allocations"]:
        for allocation in order_detail["alternative_allocations"]:
            assert allocation["feasibility_status"] in {
                "feasible",
                "infeasible",
                "unknown",
            }

    limited = client.get("/api/v1/disruptions/history?limit=1")
    assert limited.status_code == 200
    assert len(limited.json()) == 1
    assert client.get("/api/v1/disruptions/history?limit=0").status_code == 422
    assert client.get("/api/v1/disruptions/history?limit=501").status_code == 422
    assert client.get(
        "/api/v1/disruptions/history/999999999"
    ).status_code == 404


def test_legacy_disruption_history_without_order_allocations(db_session):
    response = client.post(
        "/api/v1/disruptions/analyze",
        json={"supplier_id": "SUP-002"},
    )
    assert response.status_code == 200
    saved = next(
        entry
        for entry in client.get("/api/v1/disruptions/history").json()
        if entry["analysis"]["analysis_timestamp"]
        == response.json()["analysis_timestamp"]
    )
    record_id = saved["id"]
    record = (
        db_session.query(DisruptionAnalysisRecord)
        .filter(DisruptionAnalysisRecord.id == record_id)
        .one()
    )
    legacy_snapshot = json.loads(record.analysis_json)
    legacy_snapshot["recommended_recovery_plan"].pop("order_allocations")
    recommended_plan = legacy_snapshot["recommended_recovery_plan"]
    recommended_plan.pop("analysis_timestamp", None)
    recommended_plan.pop("on_time_allocated_quantity", None)
    recommended_plan.pop("late_allocated_quantity", None)
    recommended_plan.pop("unknown_feasibility_quantity", None)
    record.analysis_json = json.dumps(legacy_snapshot)
    db_session.commit()

    try:
        detail = client.get(f"/api/v1/disruptions/history/{record_id}")
        assert detail.status_code == 200
        plan = detail.json()["analysis"]["recommended_recovery_plan"]
        assert plan["order_allocations"] == []
        assert plan["analysis_timestamp"] is None
        assert plan["on_time_allocated_quantity"] == 0
        assert plan["late_allocated_quantity"] == 0
        assert plan["unknown_feasibility_quantity"] == 0
    finally:
        db_session.query(DisruptionAnalysisRecord).filter(
            DisruptionAnalysisRecord.id == record_id
        ).delete(synchronize_session=False)
        db_session.commit()


def test_legacy_disruption_history_without_feasibility_fields(db_session):
    response = client.post(
        "/api/v1/disruptions/analyze",
        json={"supplier_id": "SUP-002"},
    )
    assert response.status_code == 200
    saved = next(
        entry
        for entry in client.get("/api/v1/disruptions/history").json()
        if entry["analysis"]["analysis_timestamp"]
        == response.json()["analysis_timestamp"]
    )
    record_id = saved["id"]
    record = (
        db_session.query(DisruptionAnalysisRecord)
        .filter(DisruptionAnalysisRecord.id == record_id)
        .one()
    )
    legacy_snapshot = json.loads(record.analysis_json)
    plan = legacy_snapshot["recommended_recovery_plan"]
    plan.pop("analysis_timestamp", None)
    plan.pop("on_time_allocated_quantity", None)
    plan.pop("late_allocated_quantity", None)
    plan.pop("unknown_feasibility_quantity", None)
    plan.pop("on_time_coverage_status", None)
    for allocation in plan.get("allocations", []):
        allocation.pop("on_time_allocated_quantity", None)
        allocation.pop("late_allocated_quantity", None)
        allocation.pop("unknown_feasibility_quantity", None)
    for detail in plan.get("order_allocations", []):
        detail.pop("on_time_allocated_quantity", None)
        detail.pop("late_allocated_quantity", None)
        detail.pop("unknown_feasibility_quantity", None)
        for allocation in detail.get("alternative_allocations", []):
            allocation.pop("feasibility_status", None)
            allocation.pop("estimated_arrival_date", None)
            allocation.pop("feasibility_reason", None)
    record.analysis_json = json.dumps(legacy_snapshot)
    db_session.commit()

    try:
        detail = client.get(f"/api/v1/disruptions/history/{record_id}")
        assert detail.status_code == 200
        plan = detail.json()["analysis"]["recommended_recovery_plan"]
        assert plan["analysis_timestamp"] is None
        assert plan["on_time_allocated_quantity"] == 0
        assert plan["late_allocated_quantity"] == 0
        assert plan["unknown_feasibility_quantity"] == 0
        assert plan["on_time_coverage_status"] == "unknown"
        for allocation in plan["allocations"]:
            assert allocation["on_time_allocated_quantity"] == 0
            assert allocation["late_allocated_quantity"] == 0
            assert allocation["unknown_feasibility_quantity"] == 0
        for order_detail in plan["order_allocations"]:
            assert order_detail["on_time_allocated_quantity"] == 0
            assert order_detail["late_allocated_quantity"] == 0
            assert order_detail["unknown_feasibility_quantity"] == 0
            for allocation in order_detail["alternative_allocations"]:
                assert allocation["feasibility_status"] == "unknown"
                assert allocation["estimated_arrival_date"] is None
                assert allocation["feasibility_reason"]
    finally:
        db_session.query(DisruptionAnalysisRecord).filter(
            DisruptionAnalysisRecord.id == record_id
        ).delete(synchronize_session=False)
        db_session.commit()


def test_unknown_disruption_does_not_create_history(db_session):
    history_before = db_session.query(DisruptionAnalysisRecord).count()
    response = client.post(
        "/api/v1/disruptions/analyze",
        json={"supplier_id": "SUP-UNKNOWN"},
    )
    assert response.status_code == 404
    db_session.expire_all()
    assert db_session.query(DisruptionAnalysisRecord).count() == history_before
