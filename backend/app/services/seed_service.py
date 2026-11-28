"""Idempotent seed orchestration for Quantum Grid."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .inventory_service import InventoryService
from .order_service import OrderService
from .supplier_product_service import SupplierProductService
from .supplier_service import SupplierService


def seed_all(db: Session) -> None:
    """Seed all reference data in dependency order.

    Suppliers must exist before product mappings, and product mappings must
    exist before orders can be assigned to a supplier.
    """
    SupplierService(db).seed_if_empty()
    SupplierProductService(db).seed_if_empty()
    InventoryService(db).seed_if_empty()
    OrderService(db).seed_if_empty()
