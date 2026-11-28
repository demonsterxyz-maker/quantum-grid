"""Supplier service for Quantum Grid."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy import null
from sqlalchemy.orm import Session

from ..models import Supplier

SUPPLIER_SEEDS = [
    {
        "supplier_code": "SUP-001",
        "name": "Alpha Logistics Corp",
        "location": "Chicago, IL",
        "reliability_score": 92,
        "capacity": 5000,
        "unit_price": 12.50,
        "lead_time": 3,
        "availability_status": "active",
    },
    {
        "supplier_code": "SUP-002",
        "name": "Beta Distribution Ltd",
        "location": "New York, NY",
        "reliability_score": 88,
        "capacity": 3500,
        "unit_price": 14.20,
        "lead_time": 5,
        "availability_status": "active",
    },
    {
        "supplier_code": "SUP-003",
        "name": "Gamma Supply Chain",
        "location": "Los Angeles, CA",
        "reliability_score": 95,
        "capacity": 7000,
        "unit_price": 11.80,
        "lead_time": 2,
        "availability_status": "active",
    },
    {
        "supplier_code": "SUP-004",
        "name": "Delta Freight Systems",
        "location": "Houston, TX",
        "reliability_score": 85,
        "capacity": 4200,
        "unit_price": 15.10,
        "lead_time": 7,
        "availability_status": "active",
    },
    {
        "supplier_code": "SUP-005",
        "name": "Epsilon Resources Inc",
        "location": "Miami, FL",
        "reliability_score": 90,
        "capacity": 2800,
        "unit_price": 16.30,
        "lead_time": 4,
        "availability_status": "active",
    },
]


class SupplierService:
    """Service class for supplier operations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, name: str, location: Optional[str] = None,
               reliability_score: Optional[int] = None,
               capacity: Optional[int] = None,
               unit_price: Optional[float] = None,
               lead_time: Optional[int] = None,
               availability_status: str = "active",
               supplier_code: Optional[str] = None) -> Supplier:
        """Create a new supplier."""
        db_supplier = Supplier(
            supplier_code=supplier_code,
            name=name,
            location=location,
            reliability_score=reliability_score,
            capacity=capacity,
            unit_price=null() if unit_price is None else unit_price,
            lead_time=null() if lead_time is None else lead_time,
            availability_status=availability_status,
        )
        self.db.add(db_supplier)
        self.db.commit()
        self.db.refresh(db_supplier)
        return db_supplier

    def get_all(self) -> List[Supplier]:
        """Get all suppliers."""
        return self.db.query(Supplier).all()

    def get_by_id(self, supplier_id: int) -> Optional[Supplier]:
        """Get supplier by ID."""
        return self.db.query(Supplier).filter(Supplier.id == supplier_id).first()

    def get_by_name(self, name: str) -> Optional[Supplier]:
        """Get supplier by name."""
        return self.db.query(Supplier).filter(Supplier.name == name).first()

    def get_by_code(self, supplier_code: str) -> Optional[Supplier]:
        """Get supplier by its stable code (e.g. ``SUP-001``)."""
        return (
            self.db.query(Supplier)
            .filter(Supplier.supplier_code == supplier_code)
            .first()
        )

    def update(self, supplier_id: int, **kwargs) -> Optional[Supplier]:
        """Update a supplier."""
        supplier = self.get_by_id(supplier_id)
        if not supplier:
            return None
        for key, value in kwargs.items():
            setattr(supplier, key, value)
        self.db.commit()
        self.db.refresh(supplier)
        return supplier

    def delete(self, supplier_id: int) -> bool:
        """Delete a supplier."""
        supplier = self.get_by_id(supplier_id)
        if not supplier:
            return False
        self.db.delete(supplier)
        self.db.commit()
        return True

    def seed_if_empty(self) -> int:
        """Seed suppliers and backfill codes (idempotent).

        Returns the total number of suppliers.
        """
        count = self.db.query(Supplier).count()
        if count == 0:
            for supplier_data in SUPPLIER_SEEDS:
                self.create(**supplier_data)
        else:
            self._backfill_codes()
        return self.db.query(Supplier).count()

    def _backfill_codes(self) -> None:
        """Assign stable codes to pre-existing suppliers that lack one."""
        changed = False
        for supplier_data in SUPPLIER_SEEDS:
            supplier = (
                self.db.query(Supplier)
                .filter(Supplier.name == supplier_data["name"])
                .first()
            )
            if supplier is not None and not supplier.supplier_code:
                supplier.supplier_code = supplier_data["supplier_code"]
                changed = True
        if changed:
            self.db.commit()