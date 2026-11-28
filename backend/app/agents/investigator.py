"""Read-only investigation using the existing disruption analysis service."""

from __future__ import annotations

from typing import List, Tuple

from sqlalchemy.orm import Session

from ..services.disruption_service import DisruptionAnalysisService
from .monitor import MonitorSnapshot
from .schemas import AgentInvestigation, AgentRisk

MAX_DISRUPTION_INVESTIGATIONS = 25


class DisruptionInvestigator:
    """Investigate unavailable suppliers that have open assigned orders."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.analysis_service = DisruptionAnalysisService(db)

    def investigate(
        self, snapshot: MonitorSnapshot
    ) -> Tuple[List[AgentInvestigation], List[AgentRisk]]:
        candidates = [
            supplier
            for supplier in snapshot.unavailable_suppliers
            if snapshot.supplier_orders.get(supplier.id)
        ]
        investigations: List[AgentInvestigation] = []
        scope_risks: List[AgentRisk] = []

        if snapshot.scope_limited:
            monitor_risk = next(
                (
                    risk
                    for risk in snapshot.risks
                    if risk.risk_id == "monitor-scope-limited"
                ),
                None,
            )
            return investigations, [
                AgentRisk(
                    risk_id="investigation-skipped-monitor-scope",
                    category="analysis_scope",
                    severity="high",
                    summary=(
                        "Disruption investigations were skipped because a "
                        "monitoring row limit was reached; the existing "
                        "analysis service can query beyond the bounded snapshot."
                    ),
                    supplier_ids=[supplier.id for supplier in candidates],
                    order_ids=[
                        order.id
                        for supplier in candidates
                        for order in snapshot.supplier_orders.get(
                            supplier.id, []
                        )
                    ],
                    evidence={
                        "candidate_supplier_count": len(candidates),
                        "monitor_limits": (
                            monitor_risk.evidence if monitor_risk else {}
                        ),
                    },
                )
            ]

        for supplier in candidates[:MAX_DISRUPTION_INVESTIGATIONS]:
            analysis = self.analysis_service.analyze(str(supplier.id))
            investigations.append(
                AgentInvestigation(
                    supplier=analysis.disrupted_supplier,
                    analysis=analysis,
                    reasoning=[
                        "The supplier was flagged by the monitor as not active.",
                        (
                            "Affected orders, stock coverage, and shortages "
                            "were calculated with the existing disruption "
                            "analysis service."
                        ),
                        (
                            "Alternative suppliers and allocations reuse the "
                            "existing deterministic ranking and recovery logic."
                        ),
                    ],
                )
            )

        if len(candidates) > MAX_DISRUPTION_INVESTIGATIONS:
            skipped = candidates[MAX_DISRUPTION_INVESTIGATIONS:]
            scope_risks.append(
                AgentRisk(
                    risk_id="investigation-scope-limited",
                    category="analysis_scope",
                    severity="high",
                    summary=(
                        "The cycle reached its disruption-investigation limit; "
                        "some unavailable suppliers require a later cycle."
                    ),
                    supplier_ids=[supplier.id for supplier in skipped],
                    order_ids=[
                        order.id
                        for supplier in skipped
                        for order in snapshot.supplier_orders.get(
                            supplier.id, []
                        )
                    ],
                    evidence={
                        "investigation_limit": MAX_DISRUPTION_INVESTIGATIONS,
                        "skipped_supplier_count": len(skipped),
                    },
                )
            )

        return investigations, scope_risks
