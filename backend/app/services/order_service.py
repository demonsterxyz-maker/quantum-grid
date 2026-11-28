"""Order service for Quantum Grid."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from ..models import Order, Supplier, SupplierProduct

ORDER_STATUS_TRANSITIONS = {
    "pending": frozenset({"processing", "cancelled"}),
    "processing": frozenset({"shipped", "cancelled"}),
    "shipped": frozenset({"delivered"}),
    "delivered": frozenset(),
    "cancelled": frozenset(),
}


class InvalidOrderStatusTransitionError(ValueError):
    """Raised when an order is moved along a disallowed status transition."""


class OrderService:
    """Service class for order operations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, product_name: str, quantity: int,
               destination: Optional[str] = None,
               priority: str = "normal",
               due_date: Optional[datetime] = None,
               status: str = "pending",
               supplier_id: Optional[int] = None,
               supplier_code: Optional[str] = None) -> Order:
        """Create a new order, optionally assigning a supplying supplier."""
        if due_date is None:
            due_date = datetime.now(timezone.utc) + timedelta(days=7)

        if supplier_id is None and supplier_code:
            supplier = (
                self.db.query(Supplier)
                .filter(Supplier.supplier_code == supplier_code)
                .first()
            )
            if supplier is not None:
                supplier_id = supplier.id

        db_order = Order(
            product_name=product_name,
            quantity=quantity,
            destination=destination,
            priority=priority,
            due_date=due_date,
            status=status,
            supplier_id=supplier_id,
        )
        self.db.add(db_order)
        self.db.commit()
        self.db.refresh(db_order)
        return db_order

    def get_all(self) -> List[Order]:
        """Get all orders."""
        return self.db.query(Order).all()

    def get_by_id(self, order_id: int) -> Optional[Order]:
        """Get order by ID."""
        return self.db.query(Order).filter(Order.id == order_id).first()

    def get_by_product(self, product_name: str) -> List[Order]:
        """Get orders by product name."""
        return self.db.query(Order).filter(Order.product_name == product_name).all()

    def get_by_status(self, status: str) -> List[Order]:
        """Get orders by status."""
        return self.db.query(Order).filter(Order.status == status).all()

    def update(self, order_id: int, **kwargs) -> Optional[Order]:
        """Update an order."""
        order = self.get_by_id(order_id)
        if not order:
            return None
        if "status" in kwargs:
            current_status = order.status or "pending"
            requested_status = kwargs["status"]
            if (
                requested_status != current_status
                and requested_status
                not in ORDER_STATUS_TRANSITIONS.get(
                    current_status, frozenset()
                )
            ):
                raise InvalidOrderStatusTransitionError(
                    "Cannot transition order status from "
                    f"'{current_status}' to '{requested_status}'."
                )
        for key, value in kwargs.items():
            setattr(order, key, value)
        self.db.commit()
        self.db.refresh(order)
        return order

    def delete(self, order_id: int) -> bool:
        """Delete an order."""
        order = self.get_by_id(order_id)
        if not order:
            return False
        self.db.delete(order)
        self.db.commit()
        return True

    def seed_if_empty(self) -> int:
        """Seed orders and backfill supplier assignments (idempotent).

        Returns the total number of orders.
        """
        count = self.db.query(Order).count()
        if count == 0:
            for order_data in ORDER_SEEDS:
                self.create(**order_data)
        else:
            self._backfill_supplier_assignments()
        return self.db.query(Order).count()

    def _backfill_supplier_assignments(self) -> None:
        """Assign a compatible supplier to orders created before Phase 2."""
        orders = (
            self.db.query(Order)
            .filter(Order.supplier_id.is_(None))
            .order_by(Order.id)
            .all()
        )
        if not orders:
            return

        # Deterministic: first supplier (lowest id) mapped to each product.
        mappings = (
            self.db.query(SupplierProduct)
            .order_by(SupplierProduct.supplier_id, SupplierProduct.product_name)
            .all()
        )
        product_to_supplier = {}
        for mapping in mappings:
            product_to_supplier.setdefault(mapping.product_name, mapping.supplier_id)

        changed = False
        for order in orders:
            supplier_id = product_to_supplier.get(order.product_name)
            if supplier_id is not None:
                order.supplier_id = supplier_id
                changed = True
        if changed:
            self.db.commit()


ORDER_SEEDS = [
    {
        "product_name": "Quantum Processors",
        "quantity": 50,
        "destination": "San Francisco, CA",
        "priority": "high",
        "status": "pending",
        "supplier_code": "SUP-001",
    },
    {
        "product_name": "Cryogenic Coolers",
        "quantity": 30,
        "destination": "New York, NY",
        "priority": "normal",
        "status": "pending",
        "supplier_code": "SUP-002",
    },
    {
        "product_name": "Silicon Wafers",
        "quantity": 200,
        "destination": "Boston, MA",
        "priority": "normal",
        "status": "pending",
        "supplier_code": "SUP-003",
    },
    {
        "product_name": "Battery Cells",
        "quantity": 100,
        "destination": "Chicago, IL",
        "priority": "high",
        "status": "pending",
        "supplier_code": "SUP-002",
    },
    {
        "product_name": "Sensor Arrays",
        "quantity": 80,
        "destination": "Seattle, WA",
        "priority": "normal",
        "status": "pending",
        "supplier_code": "SUP-001",
    },
    {
        "product_name": "Quantum Processors",
        "quantity": 75,
        "destination": "Austin, TX",
        "priority": "urgent",
        "status": "pending",
        "supplier_code": "SUP-003",
    },
    {
        "product_name": "Cryogenic Coolers",
        "quantity": 45,
        "destination": "Denver, CO",
        "priority": "normal",
        "status": "shipped",
        "supplier_code": "SUP-005",
    },
    {
        "product_name": "Silicon Wafers",
        "quantity": 150,
        "destination": "Portland, OR",
        "priority": "normal",
        "status": "pending",
        "supplier_code": "SUP-005",
    },
    {
        "product_name": "Battery Cells",
        "quantity": 60,
        "destination": "Miami, FL",
        "priority": "high",
        "status": "processing",
        "supplier_code": "SUP-004",
    },
    {
        "product_name": "Sensor Arrays",
        "quantity": 95,
        "destination": "Boston, MA",
        "priority": "urgent",
        "status": "pending",
        "supplier_code": "SUP-004",
    },
]