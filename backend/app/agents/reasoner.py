"""Explain deterministic recovery choices and produce reviewable decisions."""

from __future__ import annotations

from typing import Any, Dict, List

from .schemas import AgentDecisionDraft, AgentProposedAction


class AgentReasoner:
    """Provide explicit rule-based explanations; no model inference is used."""

    @staticmethod
    def explain_supplier_choice(
        candidate_name: str,
        rank: int,
        score: float,
        score_breakdown: Dict[str, Any],
        available_capacity: int,
        required_quantity: int,
    ) -> str:
        """Explain the existing disruption rank and the capacity check."""
        breakdown = score_breakdown
        return (
            f"{candidate_name} ranked #{rank} in the existing disruption "
            f"analysis with a deterministic score of {score:.2f}/100 "
            f"(fixed-weight components: compatibility "
            f"{breakdown['product_compatibility']}, capacity "
            f"{breakdown['capacity']}, reliability {breakdown['reliability']}, "
            f"price {breakdown['unit_price']}, lead time "
            f"{breakdown['lead_time']}). The planner estimates "
            f"{available_capacity} units of gross declared capacity remain "
            "before this recommendation after earlier recommendations in "
            "this plan. Known open-order commitments are shown separately in "
            f"the evidence and are not deducted; {required_quantity} "
            "unit(s) are recommended. "
            "This is a pending human-review recommendation, not an order or "
            "purchase."
        )

    @staticmethod
    def decisions_for(
        actions: List[AgentProposedAction],
    ) -> List[AgentDecisionDraft]:
        """Create one auditable, pending-review decision per distinct action."""
        decisions: List[AgentDecisionDraft] = []
        seen = set()
        for action in actions:
            identity = (
                action.action_type,
                action.product_name,
                action.supplier_id,
                action.quantity,
                tuple(action.affected_order_ids),
                tuple(action.risk_ids),
            )
            if identity in seen:
                continue
            seen.add(identity)
            decisions.append(
                AgentDecisionDraft(
                    status="pending_review",
                    summary=action.description,
                    recommendation=action,
                    evidence={
                        "reasoning": action.reasoning,
                        **action.evidence,
                    },
                )
            )
        return decisions
