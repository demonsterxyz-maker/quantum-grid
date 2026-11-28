"""Supplier-product compatibility service for Quantum Grid."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy.orm import Session

from ..models import Supplier, SupplierProduct

# Coherent supplier -> product mappings used by the seed data.
# Every product has at least two suppliers so alternative sourcing can be
# evaluated when one supplier is disrupted.
SUPPLIER_PRODUCT_SEEDS = {
    "SUP-001": ["Quantum Processors", "Sensor Arrays"],
    "SUP-002": ["Cryogenic Coolers", "Battery Cells"],
    "SUP-003": ["Silicon Wafers", "Quantum Processors"],
    "SUP-004": ["Battery Cells", "Sensor Arrays"],
    "SUP-005": ["Cryogenic Coolers", "Silicon Wafers"],
}


class SupplierProductService:
    """Service for supplier-product compatibility records."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, supplier_id: int, product_name: str) -> SupplierProduct:
        """Create a supplier-product compatibility record."""
        record = SupplierProduct(supplier_id=supplier_id, product_name=product_name)
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_products_for_supplier(self, supplier_id: int) -> List[str]:
        """Return the product names a supplier is compatible with."""
        rows = (
            self.db.query(SupplierProduct)
            .filter(SupplierProduct.supplier_id == supplier_id)
            .order_by(SupplierProduct.product_name)
            .all()
        )
        return [row.product_name for row in rows]

    def get_suppliers_for_product(self, product_name: str) -> List[Supplier]:
        """Return suppliers mapped to a product."""
        return (
            self.db.query(Supplier)
            .join(SupplierProduct, SupplierProduct.supplier_id == Supplier.id)
            .filter(SupplierProduct.product_name == product_name)
            .order_by(Supplier.id)
            .all()
        )

    def seed_if_empty(self) -> int:
        """Reconcile the seed mappings (idempotent).

        Existing mappings are preserved; only missing ones are inserted.
        Returns the number of records added.
        """
        added = 0
        for supplier_code, products in SUPPLIER_PRODUCT_SEEDS.items():
            supplier = (
                self.db.query(Supplier)
                .filter(Supplier.supplier_code == supplier_code)
                .first()
            )
            if supplier is None:
                continue

            existing = {
                row.product_name
                for row in self.db.query(SupplierProduct)
                .filter(SupplierProduct.supplier_id == supplier.id)
                .all()
            }
            for product_name in products:
                if product_name not in existing:
                    self.db.add(
                        SupplierProduct(
                            supplier_id=supplier.id,
                            product_name=product_name,
                        )
                    )
                    added += 1

        if added:
            self.db.commit()
        return added
