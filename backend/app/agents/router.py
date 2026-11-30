"""REST API for recommendation-only agent analysis and audit history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..dependencies import get_db, require_api_access_token
from .engine import SupplyChainAgentEngine
from .persistence import AgentPersistence
from .schemas import (
    AgentAnalysisReportResponse,
    AgentDecisionPage,
    AgentDecisionResponse,
    AgentPlanPage,
    AgentPlanResponse,
    AgentReportPage,
    AgentStatusResponse,
)

router = APIRouter(
    prefix="/api/v1/agent",
    tags=["agent"],
    dependencies=[Depends(require_api_access_token)],
)


@router.get("/status", response_model=AgentStatusResponse)
def agent_status() -> AgentStatusResponse:
    """Describe engine availability and explicitly report disabled execution."""
    return AgentStatusResponse(
        available=True,
        status="ready",
        mode="deterministic_rule_based",
        execution_enabled=False,
        permitted_actions="none",
        authorization_gate="disabled",
        capabilities=[
            "supplier_availability_monitoring",
            "low_stock_detection",
            "open_order_risk_detection",
            "disruption_investigation",
            "deterministic_supplier_ranking",
            "recovery_plan_recommendations",
            "auditable_report_history",
        ],
    )


@router.post(
    "/analyze",
    response_model=AgentAnalysisReportResponse,
    status_code=201,
)
async def analyze_supply_chain(
    request: Request,
    db: Session = Depends(get_db),
) -> AgentAnalysisReportResponse:
    """Run and persist a read-only analysis cycle."""
    if request.headers.get("content-length") not in (None, "0") or (
        request.headers.get("transfer-encoding") is not None
    ):
        raise HTTPException(
            status_code=422,
            detail="The analysis endpoint does not accept a request body.",
        )
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(
                status_code=422,
                detail="The analysis endpoint does not accept a request body.",
            )
    return await run_in_threadpool(SupplyChainAgentEngine(db).analyze)


@router.get("/reports", response_model=AgentReportPage)
def list_agent_reports(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AgentReportPage:
    """List stored analysis reports with pagination."""
    return AgentPersistence(db).list_reports(limit=limit, offset=offset)


@router.get(
    "/reports/{report_id}",
    response_model=AgentAnalysisReportResponse,
)
def get_agent_report(
    report_id: int,
    db: Session = Depends(get_db),
) -> AgentAnalysisReportResponse:
    """Return one full stored agent report."""
    report = AgentPersistence(db).get_report(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Agent report not found.")
    return report


@router.get("/decisions", response_model=AgentDecisionPage)
def list_agent_decisions(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AgentDecisionPage:
    """List pending-review decisions with pagination."""
    return AgentPersistence(db).list_decisions(limit=limit, offset=offset)


@router.get(
    "/decisions/{decision_id}",
    response_model=AgentDecisionResponse,
)
def get_agent_decision(
    decision_id: int,
    db: Session = Depends(get_db),
) -> AgentDecisionResponse:
    """Return one stored recommendation decision."""
    decision = AgentPersistence(db).get_decision(decision_id)
    if decision is None:
        raise HTTPException(status_code=404, detail="Agent decision not found.")
    return decision


@router.get(
    "/plans",
    response_model=AgentPlanPage,
)
def list_agent_plans(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AgentPlanPage:
    """List stored recovery plans with pagination."""
    return AgentPersistence(db).list_plans(limit=limit, offset=offset)


@router.get(
    "/plans/{plan_id}",
    response_model=AgentPlanResponse,
)
def get_agent_plan(
    plan_id: int,
    db: Session = Depends(get_db),
) -> AgentPlanResponse:
    """Return one stored non-executable recovery plan."""
    plan = AgentPersistence(db).get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Agent plan not found.")
    return plan
