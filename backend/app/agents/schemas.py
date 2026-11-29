"""API schemas for the deterministic recommendation-only agent engine."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from ..schemas import (
    AffectedOrder,
    DisruptionAnalysisResponse,
    SupplierSummary,
)


class AgentStatusResponse(BaseModel):
    """Current availability and safety policy of the agent engine."""

    available: bool
    status: Literal["ready"]
    mode: Literal["deterministic_rule_based"]
    execution_enabled: Literal[False]
    permitted_actions: Literal["none"]
    authorization_gate: Literal["disabled"]
    capabilities: List[str]


class AgentRisk(BaseModel):
    """A monitored operational risk and its supporting facts."""

    risk_id: str
    category: Literal[
        "supplier_availability",
        "low_stock",
        "overdue_order",
        "unassigned_order",
        "inventory_shortage",
        "analysis_scope",
    ]
    severity: Literal["critical", "high", "medium", "low"]
    summary: str
    supplier_ids: List[int] = Field(default_factory=list)
    product_names: List[str] = Field(default_factory=list)
    order_ids: List[int] = Field(default_factory=list)
    evidence: Dict[str, Any] = Field(default_factory=dict)


class AgentSupplierImpact(BaseModel):
    """Supplier relevant to detected risks or investigations."""

    supplier_id: int
    supplier_code: Optional[str] = None
    name: str
    availability_status: Optional[str] = None
    role: Literal["affected", "candidate"]
    affected_order_ids: List[int] = Field(default_factory=list)


class AgentProductImpact(BaseModel):
    """Product-level stock and demand measurements for a report."""

    product_name: str
    available_quantity: Optional[int] = None
    reorder_threshold: Optional[int] = None
    demand_quantity: int = 0
    shortage_quantity: int = 0


class AgentProposedAction(BaseModel):
    """A recommendation that is not executable by this version."""

    action_id: str
    action_type: Literal[
        "source_shortage",
        "review_replenishment",
        "escalate_shortage",
        "review_supplier_status",
        "review_overdue_order",
        "review_unassigned_order",
    ]
    status: Literal["pending_review"] = "pending_review"
    description: str
    product_name: Optional[str] = None
    quantity: Optional[int] = None
    affected_order_ids: List[int] = Field(default_factory=list)
    supplier_id: Optional[int] = None
    supplier_code: Optional[str] = None
    supplier_name: Optional[str] = None
    unit_price: Optional[float] = None
    estimated_cost: Optional[float] = None
    risk_ids: List[str] = Field(default_factory=list)
    reasoning: str
    evidence: Dict[str, Any] = Field(default_factory=dict)


class AgentDecisionDraft(BaseModel):
    """Unpersisted decision produced by the reasoner."""

    status: Literal["pending_review"]
    summary: str
    recommendation: AgentProposedAction
    evidence: Dict[str, Any]


class AgentDecisionResponse(AgentDecisionDraft):
    """Auditable recommendation with evidence and explanation."""

    id: int
    report_id: int
    created_at: datetime


class AgentPlanDraft(BaseModel):
    """Unpersisted, recommendation-only recovery plan."""

    status: Literal["pending_review", "no_action_required"]
    proposed_actions: List[AgentProposedAction]
    risk_ids: List[str]
    estimated_total_cost: float
    cost_estimate_complete: bool
    expected_outcomes: List[str]
    notes: List[str]
    permitted_actions: Literal["none"]
    authorization_gate: Literal["disabled"]


class AgentPlanResponse(AgentPlanDraft):
    """Stored recovery plan with costs, risks, and expected outcomes."""

    id: int
    report_id: int
    created_at: datetime


class AgentInvestigation(BaseModel):
    """Existing disruption analysis reused as investigation evidence."""

    supplier: SupplierSummary
    analysis: DisruptionAnalysisResponse
    reasoning: List[str]


class AgentReportDraft(BaseModel):
    """Unpersisted report body assembled by one agent cycle."""

    status: Literal["completed", "pending_review", "scope_limited"]
    mode: Literal["deterministic_rule_based"]
    permitted_actions: Literal["none"]
    authorization_gate: Literal["disabled"]
    execution_enabled: Literal[False]
    risks: List[AgentRisk]
    affected_suppliers: List[AgentSupplierImpact]
    affected_products: List[AgentProductImpact]
    affected_orders: List[AffectedOrder]
    investigations: List[AgentInvestigation]
    reasoning: List[str]
    decisions: List[AgentDecisionDraft]
    plans: List[AgentPlanDraft]


class AgentAnalysisReportResponse(BaseModel):
    """Complete stored report from one agent analysis cycle."""

    id: int
    trigger_time: datetime
    status: Literal["completed", "pending_review", "scope_limited"]
    mode: Literal["deterministic_rule_based"]
    permitted_actions: Literal["none"]
    authorization_gate: Literal["disabled"]
    execution_enabled: Literal[False]
    risks: List[AgentRisk]
    affected_suppliers: List[AgentSupplierImpact]
    affected_products: List[AgentProductImpact]
    affected_orders: List[AffectedOrder]
    investigations: List[AgentInvestigation]
    reasoning: List[str]
    decisions: List[AgentDecisionResponse]
    plans: List[AgentPlanResponse]


class AgentReportSummary(BaseModel):
    """Compact report row used by the paginated report endpoint."""

    id: int
    trigger_time: datetime
    status: Literal["completed", "pending_review", "scope_limited"]
    risk_count: int
    affected_order_count: int
    decision_count: int
    plan_count: int
    permitted_actions: Literal["none"]


class AgentReportPage(BaseModel):
    """Paginated report response."""

    count: int
    limit: int
    offset: int
    reports: List[AgentReportSummary]


class AgentDecisionPage(BaseModel):
    """Paginated decision response."""

    count: int
    limit: int
    offset: int
    decisions: List[AgentDecisionResponse]


class AgentPlanPage(BaseModel):
    """Paginated recovery-plan response."""

    count: int
    limit: int
    offset: int
    plans: List[AgentPlanResponse]
