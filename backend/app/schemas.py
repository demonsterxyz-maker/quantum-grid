"""Pydantic schemas for the Quantum Grid API."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class DisruptionAnalyzeRequest(BaseModel):
    """Request body for a supplier disruption analysis."""

    supplier_id: str = Field(
        ...,
        min_length=1,
        description="Supplier code (for example SUP-001) or numeric supplier id.",
        examples=["SUP-001"],
    )


class SupplierCreate(BaseModel):
    """Fields required to create a supplier."""

    name: str = Field(..., min_length=1)
    supplier_code: Optional[str] = None
    location: Optional[str] = None
    reliability_score: Optional[int] = Field(default=None, ge=0, le=100)
    capacity: Optional[int] = Field(default=None, ge=0)
    unit_price: Optional[float] = Field(default=None, ge=0)
    lead_time: Optional[int] = Field(default=None, ge=0)
    availability_status: str = "active"


class SupplierUpdate(BaseModel):
    """Fields that may be changed on a supplier."""

    name: Optional[str] = Field(default=None, min_length=1)
    supplier_code: Optional[str] = None
    location: Optional[str] = None
    reliability_score: Optional[int] = Field(default=None, ge=0, le=100)
    capacity: Optional[int] = Field(default=None, ge=0)
    unit_price: Optional[float] = Field(default=None, ge=0)
    lead_time: Optional[int] = Field(default=None, ge=0)
    availability_status: Optional[str] = None


class InventoryCreate(BaseModel):
    """Fields required to create an inventory item."""

    product_name: str = Field(..., min_length=1)
    available_quantity: int = Field(default=0, ge=0)
    reorder_threshold: int = Field(default=10, ge=0)


class InventoryUpdate(BaseModel):
    """Fields that may be changed on an inventory item."""

    product_name: Optional[str] = Field(default=None, min_length=1)
    available_quantity: Optional[int] = Field(default=None, ge=0)
    reorder_threshold: Optional[int] = Field(default=None, ge=0)


class OrderCreate(BaseModel):
    """Fields required to create an order."""

    product_name: str = Field(..., min_length=1)
    quantity: int = Field(..., gt=0)
    destination: Optional[str] = None
    priority: Literal["urgent", "high", "normal", "low"] = "normal"
    due_date: Optional[datetime] = None
    status: Literal[
        "pending", "processing", "shipped", "delivered", "cancelled"
    ] = "pending"
    supplier_id: Optional[int] = Field(default=None, gt=0)
    supplier_code: Optional[str] = None


class OrderStatusUpdate(BaseModel):
    """Order status transition request."""

    status: Literal[
        "pending", "processing", "shipped", "delivered", "cancelled"
    ]


class SupplierSummary(BaseModel):
    """Supplier details included in an analysis response."""

    id: int
    supplier_code: Optional[str] = None
    name: str
    location: Optional[str] = None
    reliability_score: Optional[int] = None
    capacity: Optional[int] = None
    unit_price: Optional[float] = None
    lead_time: Optional[int] = None
    availability_status: Optional[str] = None


class AffectedOrder(BaseModel):
    """A customer order that depends on the disrupted supplier."""

    id: int
    product_name: str
    quantity: int
    destination: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    due_date: Optional[datetime] = None


class AffectedProduct(BaseModel):
    """Aggregated demand for one affected product."""

    product_name: str
    demand_quantity: int
    order_count: int


class InventoryCoverage(BaseModel):
    """Inventory coverage for one affected product."""

    product_name: str
    demand_quantity: int
    available_quantity: int
    covered_quantity: int
    shortage_quantity: int


class ScoreBreakdown(BaseModel):
    """Transparent components of an alternative supplier score."""

    product_compatibility: float
    capacity: float
    reliability: Optional[float]
    unit_price: Optional[float]
    lead_time: Optional[float]
    weights: Dict[str, float]
    scored_weight: float = 1.0
    missing_components: List[str] = Field(default_factory=list)


class RankedAlternative(BaseModel):
    """One alternative supplier in a per-product ranking."""

    rank: int
    supplier_id: int
    supplier_code: Optional[str] = None
    name: str
    reliability_score: Optional[int] = None
    capacity: int
    unit_price: Optional[float] = None
    lead_time: Optional[int] = None
    can_cover_shortage: bool
    capacity_shortfall: int
    score: float
    score_breakdown: ScoreBreakdown


class ProductRanking(BaseModel):
    """Ranked alternatives for a single affected product."""

    product_name: str
    shortage_quantity: int
    candidates: List[RankedAlternative]


class AlternativeSupplier(BaseModel):
    """Unique alternative supplier across all affected products."""

    supplier_id: int
    supplier_code: Optional[str] = None
    name: str
    reliability_score: Optional[int] = None
    capacity: int
    unit_price: Optional[float] = None
    lead_time: Optional[int] = None
    compatible_products: List[str]
    compatible_shortage_quantity: int
    can_cover_shortage: bool
    score: float
    score_breakdown: ScoreBreakdown
    warnings: List[str] = Field(default_factory=list)


class RecoveryAllocation(BaseModel):
    """A recommended sourcing allocation."""

    product_name: str
    supplier_id: int
    supplier_code: Optional[str] = None
    supplier_name: str
    quantity: int
    unit_price: Optional[float] = None
    lead_time: Optional[int] = None
    estimated_cost: Optional[float] = None
    on_time_allocated_quantity: int = 0
    late_allocated_quantity: int = 0
    unknown_feasibility_quantity: int = 0


class OrderSupplierAllocation(BaseModel):
    """Alternative-supplier quantity assigned to one affected order."""

    supplier_id: int
    supplier_code: Optional[str] = None
    supplier_name: str
    quantity: int
    unit_price: Optional[float] = None
    lead_time: Optional[int] = None
    feasibility_status: Literal["feasible", "infeasible", "unknown"] = "unknown"
    estimated_arrival_date: Optional[datetime] = None
    feasibility_reason: str = "Delivery feasibility is unknown."


class OrderRecoveryBreakdown(BaseModel):
    """Inventory, supplier, and unresolved quantities for one order."""

    order_id: int
    product_name: str
    priority: Optional[str] = None
    due_date: Optional[datetime] = None
    quantity: int
    inventory_covered_quantity: int
    alternative_allocations: List[OrderSupplierAllocation] = Field(
        default_factory=list
    )
    unresolved_quantity: int
    on_time_allocated_quantity: int = 0
    late_allocated_quantity: int = 0
    unknown_feasibility_quantity: int = 0


class UncoveredShortage(BaseModel):
    """A shortage that no alternative supplier can cover."""

    product_name: str
    quantity: int
    reason: str


class RecoveryPlan(BaseModel):
    """Structured recovery recommendation."""

    status: Literal[
        "no_action_required",
        "fully_covered_by_inventory",
        "fully_covered",
        "partially_covered",
        "no_solution",
    ]
    on_time_coverage_status: Literal[
        "fully_on_time",
        "partially_on_time",
        "no_on_time",
        "not_applicable",
        "unknown",
    ] = "unknown"
    summary: str
    allocations: List[RecoveryAllocation]
    order_allocations: List[OrderRecoveryBreakdown] = Field(
        default_factory=list
    )
    analysis_timestamp: Optional[datetime] = None
    on_time_allocated_quantity: int = 0
    late_allocated_quantity: int = 0
    unknown_feasibility_quantity: int = 0
    total_estimated_cost: Optional[float]
    cost_estimate_complete: Optional[bool] = None
    uncovered_shortages: List[UncoveredShortage]
    actions: List[str]


class DisruptionAnalysisResponse(BaseModel):
    """Full supplier disruption analysis response."""

    disrupted_supplier: SupplierSummary
    affected_orders: List[AffectedOrder]
    affected_products: List[AffectedProduct]
    inventory_coverage: List[InventoryCoverage]
    shortage_quantities: Dict[str, int]
    alternative_suppliers: List[AlternativeSupplier]
    alternative_rankings: List[ProductRanking]
    recommended_recovery_plan: RecoveryPlan
    risks_and_warnings: List[str]
    analysis_timestamp: datetime


class DisruptionHistoryItem(BaseModel):
    """Stored disruption-analysis response and its identifying metadata."""

    id: int
    supplier_id: int
    supplier_code: Optional[str] = None
    supplier_name: str
    created_at: datetime
    analysis: DisruptionAnalysisResponse
