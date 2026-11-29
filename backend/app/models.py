"""SQLAlchemy models for Quantum Grid supply-chain intelligence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator

from .database.config import Base


class UTCDateTime(TypeDecorator):
    """Persist deadlines in UTC; naive values are interpreted as UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self, value: Optional[datetime], dialect: Dialect
    ) -> Optional[datetime]:
        if value is None:
            return None
        normalized = (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
        if dialect.name == "sqlite":
            return normalized.replace(tzinfo=None)
        return normalized

    def process_result_value(
        self, value: Optional[datetime], dialect: Dialect
    ) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Supplier(Base):
    """Supplier model representing a vendor in the supply chain."""

    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True, index=True)
    supplier_code = Column(String, unique=True, index=True, nullable=True)
    name = Column(String, nullable=False, index=True)
    location = Column(String, nullable=True)
    reliability_score = Column(Integer, nullable=True)
    capacity = Column(Integer, nullable=True, default=0)
    unit_price = Column(Float, nullable=True, default=0.0)
    lead_time = Column(Integer, nullable=True, default=0)
    availability_status = Column(String, nullable=True, default="active")

    # Relationships
    products = relationship(
        "SupplierProduct",
        back_populates="supplier",
        cascade="all, delete-orphan",
    )
    orders = relationship("Order", back_populates="supplier")

    # Indexes for common query patterns
    __table_args__ = (
        Index("ix_suppliers_status", "availability_status"),
    )

    def __repr__(self) -> str:
        return f"<Supplier(id={self.id}, code='{self.supplier_code}', name='{self.name}', status='{self.availability_status}')>"


class SupplierProduct(Base):
    """Association between a supplier and a product it can supply."""

    __tablename__ = "supplier_products"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(
        Integer,
        ForeignKey("suppliers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_name = Column(String, nullable=False, index=True)

    supplier = relationship("Supplier", back_populates="products")

    __table_args__ = (
        UniqueConstraint("supplier_id", "product_name", name="uq_supplier_product"),
    )

    def __repr__(self) -> str:
        return f"<SupplierProduct(supplier_id={self.supplier_id}, product='{self.product_name}')>"


class Inventory(Base):
    """Inventory model representing available products and stock levels."""

    __tablename__ = "inventory"

    id = Column(Integer, primary_key=True, index=True)
    product_name = Column(String, nullable=False, index=True)
    available_quantity = Column(Integer, nullable=False, default=0)
    reorder_threshold = Column(Integer, nullable=False, default=10)

    # Indexes
    __table_args__ = (
        Index("ix_inventory_product", "product_name"),
        Index("ix_inventory_threshold", "reorder_threshold"),
    )

    def __repr__(self) -> str:
        return f"<Inventory(id={self.id}, product='{self.product_name}', qty={self.available_quantity})>"


class Order(Base):
    """Order model representing customer orders."""

    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    product_name = Column(String, nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    destination = Column(String, nullable=True)
    priority = Column(String, nullable=True, default="normal")
    due_date = Column(UTCDateTime(), nullable=True)
    status = Column(String, nullable=True, default="pending")
    supplier_id = Column(
        Integer,
        ForeignKey("suppliers.id"),
        nullable=True,
        index=True,
    )

    supplier = relationship("Supplier", back_populates="orders")

    # Indexes
    __table_args__ = (
        Index("ix_orders_status", "status"),
        Index("ix_orders_priority", "priority"),
        Index("ix_orders_due_date", "due_date"),
    )

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, product='{self.product_name}', qty={self.quantity}, supplier_id={self.supplier_id}, status='{self.status}')>"


class DisruptionAnalysisRecord(Base):
    """Persisted snapshot of a non-destructive disruption analysis."""

    __tablename__ = "disruption_analysis_records"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, nullable=False, index=True)
    supplier_code = Column(String, nullable=True, index=True)
    supplier_name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    analysis_json = Column(Text, nullable=False)