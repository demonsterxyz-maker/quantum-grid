"""Inventory service for Quantum Grid."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy.orm import Session

from ..models import Inventory


class InventoryService:
    """Service class for inventory operations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, product_name: str, available_quantity: int = 0,
               reorder_threshold: int = 10) -> Inventory:
        """Create a new inventory item."""
        db_inventory = Inventory(
            product_name=product_name,
            available_quantity=available_quantity,
            reorder_threshold=reorder_threshold,
        )
        self.db.add(db_inventory)
        self.db.commit()
        self.db.refresh(db_inventory)
        return db_inventory

    def get_all(self) -> List[Inventory]:
        """Get all inventory items."""
        return self.db.query(Inventory).all()

    def get_by_id(self, inventory_id: int) -> Optional[Inventory]:
        """Get inventory item by ID."""
        return self.db.query(Inventory).filter(Inventory.id == inventory_id).first()

    def get_by_product(self, product_name: str) -> Optional[Inventory]:
        """Get inventory item by product name."""
        return self.db.query(Inventory).filter(Inventory.product_name == product_name).first()

    def update(self, inventory_id: int, **kwargs) -> Optional[Inventory]:
        """Update an inventory item."""
        inventory = self.get_by_id(inventory_id)
        if not inventory:
            return None
        for key, value in kwargs.items():
            setattr(inventory, key, value)
        self.db.commit()
        self.db.refresh(inventory)
        return inventory

    def delete(self, inventory_id: int) -> bool:
        """Delete an inventory item."""
        inventory = self.get_by_id(inventory_id)
        if not inventory:
            return False
        self.db.delete(inventory)
        self.db.commit()
        return True

    def check_reorder_needed(self) -> List[Inventory]:
        """Get all inventory items below reorder threshold."""
        return self.db.query(Inventory).filter(
            Inventory.available_quantity < Inventory.reorder_threshold
        ).all()

    def seed_if_empty(self) -> int:
        """Seed inventory if none exist (idempotent). Returns count of inventory items."""
        count = self.db.query(Inventory).count()
        if count > 0:
            return count

        fictional_inventory = [
            {
                "product_name": "Quantum Processors",
                "available_quantity": 150,
                "reorder_threshold": 50,
            },
            {
                "product_name": "Cryogenic Coolers",
                "available_quantity": 30,
                "reorder_threshold": 20,
            },
            {
                "product_name": "Silicon Wafers",
                "available_quantity": 800,
                "reorder_threshold": 100,
            },
            {
                "product_name": "Battery Cells",
                "available_quantity": 45,
                "reorder_threshold": 30,
            },
            {
                "product_name": "Sensor Arrays",
                "available_quantity": 120,
                "reorder_threshold": 60,
            },
        ]

        for inv_data in fictional_inventory:
            self.create(**inv_data)

        return len(fictional_inventory)