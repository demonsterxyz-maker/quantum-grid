"""Read-only monitoring of supplier, inventory, and order state."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..models import Inventory, Order, Supplier
from .schemas import AgentRisk

MAX_SUPPLIERS = 250
MAX_INVENTORY_ITEMS = 1000
MAX_OPEN_ORDERS = 1000
EXCLUDED_ORDER_STATUSES = ("delivered", "cancelled")


@dataclass
class MonitorSnapshot:
    """Bounded snapshot of relevant database rows and detected risks."""

    suppliers: List[Supplier]
    inventory_items: List[Inventory]
    low_stock_items: List[Inventory]
    open_orders: List[Order]
    risks: List[AgentRisk] = field(default_factory=list)
    supplier_orders: Dict[int, List[Order]] = field(default_factory=dict)
    scope_limited: bool = False
    supplier_scope_limited: bool = False

    @property
    def unavailable_suppliers(self) -> List[Supplier]:
        return [
            supplier
            for supplier in self.suppliers
            if (supplier.availability_status or "").strip().lower() != "active"
        ]


class SupplyChainMonitor:
    """Collect bounded operational facts without seeding or mutating data."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def scan(self) -> MonitorSnapshot:
        suppliers = (
            self.db.query(Supplier)
            .order_by(Supplier.id)
            .limit(MAX_SUPPLIERS + 1)
            .all()
        )
        suppliers_limited = len(suppliers) > MAX_SUPPLIERS
        suppliers = suppliers[:MAX_SUPPLIERS]

        inventory_items = (
            self.db.query(Inventory)
            .order_by(Inventory.id)
            .limit(MAX_INVENTORY_ITEMS + 1)
            .all()
        )
        inventory_limited = len(inventory_items) > MAX_INVENTORY_ITEMS
        inventory_items = inventory_items[:MAX_INVENTORY_ITEMS]
        low_stock_items = [
            item
            for item in inventory_items
            if item.available_quantity < item.reorder_threshold
        ]

        open_orders = (
            self.db.query(Order)
            .filter(
                or_(
                    Order.status.is_(None),
                    func.lower(func.trim(Order.status)).notin_(
                        EXCLUDED_ORDER_STATUSES
                    ),
                )
            )
            .order_by(Order.id)
            .limit(MAX_OPEN_ORDERS + 1)
            .all()
        )
        orders_limited = len(open_orders) > MAX_OPEN_ORDERS
        open_orders = open_orders[:MAX_OPEN_ORDERS]

        supplier_orders: Dict[int, List[Order]] = {}
        for order in open_orders:
            if order.supplier_id is not None:
                supplier_orders.setdefault(order.supplier_id, []).append(order)

        snapshot = MonitorSnapshot(
            suppliers=suppliers,
            inventory_items=inventory_items,
            low_stock_items=low_stock_items,
            open_orders=open_orders,
            supplier_orders=supplier_orders,
            scope_limited=(
                suppliers_limited or inventory_limited or orders_limited
            ),
            supplier_scope_limited=suppliers_limited,
        )
        snapshot.risks.extend(self._supplier_risks(snapshot))
        snapshot.risks.extend(self._low_stock_risks(snapshot))
        snapshot.risks.extend(self._order_risks(snapshot))

        if snapshot.scope_limited:
            snapshot.risks.append(
                AgentRisk(
                    risk_id="monitor-scope-limited",
                    category="analysis_scope",
                    severity="high",
                    summary=(
                        "A monitoring result reached its configured row limit; "
                        "the report may not cover every record."
                    ),
                    evidence={
                        "supplier_limit": MAX_SUPPLIERS,
                        "inventory_limit": MAX_INVENTORY_ITEMS,
                        "open_order_limit": MAX_OPEN_ORDERS,
                        "suppliers_truncated": suppliers_limited,
                        "inventory_truncated": inventory_limited,
                        "orders_truncated": orders_limited,
                    },
                )
            )
        return snapshot

    @staticmethod
    def _supplier_risks(snapshot: MonitorSnapshot) -> List[AgentRisk]:
        risks: List[AgentRisk] = []
        for supplier in snapshot.unavailable_suppliers:
            orders = snapshot.supplier_orders.get(supplier.id, [])
            priority = next(
                (
                    label
                    for label in ("urgent", "high", "normal")
                    if any(
                        (order.priority or "").lower() == label
                        for order in orders
                    )
                ),
                "",
            )
            risks.append(
                AgentRisk(
                    risk_id=f"supplier-availability-{supplier.id}",
                    category="supplier_availability",
                    severity=(
                        "critical"
                        if any(
                            (order.priority or "").lower() == "urgent"
                            for order in orders
                        )
                        else "high"
                        if orders
                        else "medium"
                    ),
                    summary=(
                        f"Supplier {supplier.supplier_code or supplier.id} "
                        f"has availability status "
                        f"'{supplier.availability_status or 'unknown'}'."
                    ),
                    supplier_ids=[supplier.id],
                    product_names=sorted(
                        {order.product_name for order in orders}
                    ),
                    order_ids=[order.id for order in orders],
                    evidence={
                        "supplier_code": supplier.supplier_code,
                        "supplier_name": supplier.name,
                        "availability_status": supplier.availability_status,
                        "affected_open_order_count": len(orders),
                        "highest_priority": priority or None,
                    },
                )
            )
        return risks

    @staticmethod
    def _low_stock_risks(snapshot: MonitorSnapshot) -> List[AgentRisk]:
        orders_by_product: Dict[str, List[Order]] = {}
        for order in snapshot.open_orders:
            orders_by_product.setdefault(order.product_name, []).append(order)

        risks: List[AgentRisk] = []
        for item in snapshot.low_stock_items:
            orders = orders_by_product.get(item.product_name, [])
            supplier_ids = sorted(
                {order.supplier_id for order in orders if order.supplier_id}
            )
            risks.append(
                AgentRisk(
                    risk_id=f"low-stock-{item.id}",
                    category="low_stock",
                    severity=(
                        "critical"
                        if item.available_quantity == 0 and orders
                        else "high"
                        if item.available_quantity == 0
                        else "medium"
                    ),
                    summary=(
                        f"{item.product_name} stock is "
                        f"{item.available_quantity}, below its reorder "
                        f"threshold of {item.reorder_threshold}."
                    ),
                    supplier_ids=supplier_ids,
                    product_names=[item.product_name],
                    order_ids=[order.id for order in orders],
                    evidence={
                        "inventory_id": item.id,
                        "available_quantity": item.available_quantity,
                        "reorder_threshold": item.reorder_threshold,
                        "affected_open_order_count": len(orders),
                    },
                )
            )
        return risks

    @staticmethod
    def _order_risks(snapshot: MonitorSnapshot) -> List[AgentRisk]:
        supplier_ids = {supplier.id for supplier in snapshot.suppliers}
        now = datetime.now(timezone.utc)
        risks: List[AgentRisk] = []
        for order in snapshot.open_orders:
            due_date = order.due_date
            if due_date is not None:
                comparable_due_date = (
                    due_date.replace(tzinfo=timezone.utc)
                    if due_date.tzinfo is None
                    else due_date
                )
                if comparable_due_date < now:
                    risks.append(
                        AgentRisk(
                            risk_id=f"overdue-order-{order.id}",
                            category="overdue_order",
                            severity=(
                                "high"
                                if (order.priority or "").lower()
                                in {"high", "urgent"}
                                else "medium"
                            ),
                            summary=f"Open order {order.id} is past its due date.",
                            supplier_ids=(
                                [order.supplier_id]
                                if order.supplier_id is not None
                                else []
                            ),
                            product_names=[order.product_name],
                            order_ids=[order.id],
                            evidence={
                                "due_date": due_date.isoformat(),
                                "priority": order.priority,
                                "status": order.status,
                            },
                        )
                    )

            if (
                order.supplier_id is None
                or (
                    not snapshot.supplier_scope_limited
                    and order.supplier_id not in supplier_ids
                )
            ):
                risks.append(
                    AgentRisk(
                        risk_id=f"unassigned-order-{order.id}",
                        category="unassigned_order",
                        severity="high",
                        summary=(
                            f"Open order {order.id} has no existing supplier "
                            "assignment."
                        ),
                        supplier_ids=(
                            [order.supplier_id]
                            if order.supplier_id is not None
                            else []
                        ),
                        product_names=[order.product_name],
                        order_ids=[order.id],
                        evidence={
                            "supplier_id": order.supplier_id,
                            "product_name": order.product_name,
                            "quantity": order.quantity,
                            "status": order.status,
                        },
                    )
                )
        return risks
