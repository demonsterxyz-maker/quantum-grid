"""Recommendation-only recovery planning with shared capacity checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from ..models import Order
from ..schemas import RankedAlternative
from .monitor import MonitorSnapshot
from .reasoner import AgentReasoner
from .schemas import (
    AgentInvestigation,
    AgentPlanDraft,
    AgentProposedAction,
    AgentRisk,
)

PRIORITY_ORDER = {"urgent": 0, "high": 1, "normal": 2}
MAX_PLAN_ACTIONS = 250


@dataclass
class _RecoveryNeed:
    investigation: AgentInvestigation
    product_name: str
    demand_quantity: int
    order_ids: List[int]
    priority: int
    candidates: List[RankedAlternative]
    ranking_available: bool


class AgentRecoveryPlanner:
    """Build one non-executable plan from all investigated disruptions."""

    def plan(
        self,
        investigations: List[AgentInvestigation],
        snapshot: MonitorSnapshot,
        risks: List[AgentRisk],
    ) -> Tuple[AgentPlanDraft, List[AgentRisk]]:
        plan_risks = list(risks)
        risks_by_supplier = self._risk_ids_by_supplier(plan_risks)
        risks_by_product = self._risk_ids_by_product(plan_risks)
        orders_by_supplier_product = self._orders_by_supplier_product(snapshot)
        remaining_stock = self._available_stock(snapshot)
        committed_capacity = self._committed_capacity(snapshot)

        needs = self._recovery_needs(
            investigations,
            orders_by_supplier_product,
        )
        needs.sort(
            key=lambda need: (
                need.priority,
                need.investigation.supplier.id,
                need.product_name,
            )
        )

        actions: List[AgentProposedAction] = []
        unplanned_needs: List[Tuple[_RecoveryNeed, int]] = []
        remaining_capacity: Dict[int, int] = {}
        action_number = 1

        for need in needs:
            stock = remaining_stock.get(need.product_name, 0)
            covered_from_stock = min(stock, need.demand_quantity)
            remaining_stock[need.product_name] = stock - covered_from_stock
            remaining_shortage = need.demand_quantity - covered_from_stock
            if remaining_shortage <= 0:
                continue

            risk_id = (
                f"inventory-shortage-{need.investigation.supplier.id}-"
                f"{need.product_name}"
            )
            plan_risks.append(
                AgentRisk(
                    risk_id=risk_id,
                    category="inventory_shortage",
                    severity="high",
                    summary=(
                        f"Open demand for {need.product_name} exceeds the "
                        "inventory available across this cycle."
                    ),
                    supplier_ids=[need.investigation.supplier.id],
                    product_names=[need.product_name],
                    order_ids=need.order_ids,
                    evidence={
                        "demand_quantity": need.demand_quantity,
                        "stock_allocated_to_demand": covered_from_stock,
                        "shortage_quantity": remaining_shortage,
                        "supplier_id": need.investigation.supplier.id,
                    },
                )
            )
            related_risks = list(
                dict.fromkeys(
                    risks_by_supplier.get(
                        need.investigation.supplier.id, []
                    )
                    + risks_by_product.get(need.product_name, [])
                    + [risk_id]
                )
            )

            for candidate in need.candidates:
                if remaining_shortage <= 0:
                    break
                if len(actions) >= MAX_PLAN_ACTIONS:
                    break
                available_capacity = remaining_capacity.get(candidate.supplier_id)
                if available_capacity is None:
                    available_capacity = max(0, candidate.capacity)
                    remaining_capacity[candidate.supplier_id] = (
                        available_capacity
                    )
                quantity = min(remaining_shortage, available_capacity)
                if quantity <= 0:
                    continue

                remaining_capacity[candidate.supplier_id] -= quantity
                estimated_cost = (
                    round(quantity * candidate.unit_price, 2)
                    if candidate.unit_price is not None
                    else None
                )
                reasoning = AgentReasoner.explain_supplier_choice(
                    candidate_name=candidate.name,
                    rank=candidate.rank,
                    score=candidate.score,
                    score_breakdown=candidate.score_breakdown.model_dump(),
                    available_capacity=available_capacity,
                    required_quantity=quantity,
                )
                actions.append(
                    AgentProposedAction(
                        action_id=f"agent-action-{action_number}",
                        action_type="source_shortage",
                        description=(
                            f"Review sourcing {quantity} unit(s) of "
                            f"{need.product_name} from {candidate.name}."
                        ),
                        product_name=need.product_name,
                        quantity=quantity,
                        affected_order_ids=need.order_ids,
                        supplier_id=candidate.supplier_id,
                        supplier_code=candidate.supplier_code,
                        supplier_name=candidate.name,
                        unit_price=candidate.unit_price,
                        estimated_cost=estimated_cost,
                        risk_ids=related_risks,
                        reasoning=reasoning,
                        evidence={
                            "candidate_rank": candidate.rank,
                            "candidate_score": candidate.score,
                            "score_breakdown": (
                                candidate.score_breakdown.model_dump()
                            ),
                            "capacity_basis": "gross_declared_capacity",
                            "gross_declared_capacity": candidate.capacity,
                            "estimated_capacity_before_plan": candidate.capacity,
                            "known_open_order_commitments": (
                                committed_capacity.get(candidate.supplier_id, 0)
                            ),
                            "commitment_basis": (
                                "known open orders in the agent monitor snapshot"
                            ),
                            "capacity_interpretation": (
                                "Gross declared planning capacity; known "
                                "commitments are informational and not deducted."
                            ),
                            "recommended_allocation": quantity,
                            "residual_gross_capacity": (
                                remaining_capacity[candidate.supplier_id]
                            ),
                            "remaining_after_recommendation": (
                                remaining_capacity[candidate.supplier_id]
                            ),
                            "analysis_supplier_id": (
                                need.investigation.supplier.id
                            ),
                            **self._delivery_feasibility_evidence(
                                need,
                                candidate.supplier_id,
                                quantity,
                            ),
                        },
                    )
                )
                action_number += 1
                remaining_shortage -= quantity

            if remaining_shortage > 0:
                if len(actions) >= MAX_PLAN_ACTIONS:
                    unplanned_needs.append((need, remaining_shortage))
                    continue
                if not need.ranking_available:
                    reason = (
                        "The existing disruption analysis did not generate "
                        "an alternative ranking for this product under "
                        "individual-supplier demand; the combined shortage "
                        "requires human review."
                    )
                elif not need.candidates:
                    reason = (
                        "The existing analysis found no compatible active "
                        "alternative supplier."
                    )
                else:
                    reason = "Estimated alternative capacity is insufficient."
                actions.append(
                    AgentProposedAction(
                        action_id=f"agent-action-{action_number}",
                        action_type="escalate_shortage",
                        description=(
                            f"Escalate {remaining_shortage} uncovered unit(s) "
                            f"of {need.product_name} for human review."
                        ),
                        product_name=need.product_name,
                        quantity=remaining_shortage,
                        affected_order_ids=need.order_ids,
                        risk_ids=related_risks,
                        reasoning=reason,
                        evidence={
                            "uncovered_quantity": remaining_shortage,
                            "candidate_count": len(need.candidates),
                            "ranking_available": need.ranking_available,
                            "analysis_supplier_id": (
                                need.investigation.supplier.id
                            ),
                        },
                    )
                )
                action_number += 1

        recovery_products = {
            action.product_name
            for action in actions
            if action.action_type in {"source_shortage", "escalate_shortage"}
        }
        monitor_actions = [
            action
            for action in self._monitor_review_actions(
                snapshot, plan_risks, start_number=action_number
            )
            if not (
                action.action_type == "review_replenishment"
                and action.product_name in recovery_products
            )
        ]
        remaining_slots = max(0, MAX_PLAN_ACTIONS - len(actions))
        omitted_monitor_actions = monitor_actions[remaining_slots:]
        actions.extend(monitor_actions[:remaining_slots])

        planning_limited = bool(unplanned_needs or omitted_monitor_actions)
        if planning_limited:
            omitted_supplier_ids = {
                need.investigation.supplier.id
                for need, _ in unplanned_needs
            }
            omitted_product_names = {
                need.product_name for need, _ in unplanned_needs
            }
            omitted_order_ids = {
                order_id
                for need, _ in unplanned_needs
                for order_id in need.order_ids
            }
            omitted_supplier_ids.update(
                action.supplier_id
                for action in omitted_monitor_actions
                if action.supplier_id is not None
            )
            omitted_product_names.update(
                action.product_name
                for action in omitted_monitor_actions
                if action.product_name is not None
            )
            omitted_order_ids.update(
                order_id
                for action in omitted_monitor_actions
                for order_id in action.affected_order_ids
            )
            omitted_supplier_ids_list = sorted(omitted_supplier_ids)
            omitted_product_names_list = sorted(omitted_product_names)
            omitted_order_ids_list = sorted(omitted_order_ids)
            reference_limit = 100
            plan_risks.append(
                AgentRisk(
                    risk_id="planning-scope-limited",
                    category="analysis_scope",
                    severity="high",
                    summary=(
                        "The recovery action limit was reached; remaining "
                        "recommendations are omitted for human review."
                    ),
                    supplier_ids=omitted_supplier_ids_list[:reference_limit],
                    product_names=omitted_product_names_list[:reference_limit],
                    order_ids=omitted_order_ids_list[:reference_limit],
                    evidence={
                        "action_limit": MAX_PLAN_ACTIONS,
                        "omitted_recovery_need_count": len(unplanned_needs),
                        "omitted_uncovered_units": sum(
                            quantity for _, quantity in unplanned_needs
                        ),
                        "omitted_monitor_action_count": len(
                            omitted_monitor_actions
                        ),
                        "reference_limit": reference_limit,
                        "references_truncated": any(
                            len(values) > reference_limit
                            for values in (
                                omitted_supplier_ids_list,
                                omitted_product_names_list,
                                omitted_order_ids_list,
                            )
                        ),
                    },
                )
            )

        for action_index, action in enumerate(actions, start=1):
            action.action_id = f"agent-action-{action_index}"
        actions = self._deduplicate(actions)

        known_costs = [
            action.estimated_cost
            for action in actions
            if action.action_type == "source_shortage"
            and action.estimated_cost is not None
        ]
        source_actions = [
            action
            for action in actions
            if action.action_type == "source_shortage"
        ]
        cost_complete = (
            all(action.estimated_cost is not None for action in source_actions)
            and not any(
                action.action_type
                in {"review_replenishment", "escalate_shortage"}
                for action in actions
            )
            and not planning_limited
        )
        plan_status = "pending_review" if actions else "no_action_required"
        expected_outcomes = self._expected_outcomes(actions, investigations)
        if planning_limited:
            expected_outcomes.append(
                "Some recovery recommendations were omitted by the action "
                "limit and are identified in the scope risk."
            )
        notes = [
            "The engine is deterministic and rule-based; it does not use ML.",
            (
                "No supplier, inventory, or order records are changed. This "
                "version has no approval or execution endpoint."
            ),
            (
                "Recommendations use gross declared supplier capacity. Known "
                "open-order commitments are provided as context and are not "
                "deducted; gross capacity is not guaranteed uncommitted "
                "availability."
            ),
        ]
        if any(action.estimated_cost is None for action in source_actions):
            notes.append(
                "Some sourcing costs are unknown because supplier prices are "
                "not recorded."
            )
        if planning_limited:
            notes.append(
                f"The plan contains at most {MAX_PLAN_ACTIONS} actions; "
                "remaining findings are marked scope-limited for review."
            )

        return (
            AgentPlanDraft(
                status=plan_status,
                proposed_actions=actions,
                risk_ids=list(dict.fromkeys(risk.risk_id for risk in plan_risks)),
                estimated_total_cost=round(sum(known_costs), 2),
                cost_estimate_complete=cost_complete,
                expected_outcomes=expected_outcomes,
                notes=notes,
                permitted_actions="none",
                authorization_gate="disabled",
            ),
            plan_risks,
        )

    @staticmethod
    def _recovery_needs(
        investigations: List[AgentInvestigation],
        orders_by_supplier_product: Dict[Tuple[int, str], List[Order]],
    ) -> List[_RecoveryNeed]:
        needs: List[_RecoveryNeed] = []
        for investigation in investigations:
            order_map = {
                product_name: orders
                for (supplier_id, product_name), orders
                in orders_by_supplier_product.items()
                if supplier_id == investigation.supplier.id
            }
            rankings = {
                ranking.product_name: ranking
                for ranking in investigation.analysis.alternative_rankings
            }
            for product in investigation.analysis.affected_products:
                orders = order_map.get(product.product_name, [])
                ranking = rankings.get(product.product_name)
                priorities = [
                    PRIORITY_ORDER.get(
                        (order.priority or "").lower(),
                        len(PRIORITY_ORDER),
                    )
                    for order in orders
                ]
                needs.append(
                    _RecoveryNeed(
                        investigation=investigation,
                        product_name=product.product_name,
                        demand_quantity=product.demand_quantity,
                        order_ids=[order.id for order in orders],
                        priority=min(priorities, default=len(PRIORITY_ORDER)),
                        candidates=ranking.candidates if ranking else [],
                        ranking_available=ranking is not None,
                    )
                )
        return needs

    @staticmethod
    def _delivery_feasibility_evidence(
        need: _RecoveryNeed,
        candidate_supplier_id: int,
        action_quantity: int,
    ) -> Dict[str, Any]:
        """Reuse matching per-order feasibility from the disruption analysis."""
        affected_order_ids = set(need.order_ids)
        allocations: List[Dict[str, Any]] = []
        remaining_quantity = action_quantity
        plan = need.investigation.analysis.recommended_recovery_plan
        for order in plan.order_allocations:
            if remaining_quantity <= 0:
                break
            if (
                order.product_name != need.product_name
                or order.order_id not in affected_order_ids
            ):
                continue
            for allocation in order.alternative_allocations:
                if remaining_quantity <= 0:
                    break
                if allocation.supplier_id != candidate_supplier_id:
                    continue
                scoped_quantity = min(
                    allocation.quantity,
                    remaining_quantity,
                )
                if scoped_quantity <= 0:
                    continue
                allocations.append(
                    {
                        "order_id": order.order_id,
                        "product_name": order.product_name,
                        "supplier_id": allocation.supplier_id,
                        "quantity": scoped_quantity,
                        "source_allocation_reference": (
                            f"analysis_supplier={need.investigation.supplier.id};"
                            f"order={order.order_id};"
                            f"candidate_supplier={candidate_supplier_id}"
                        ),
                        "feasibility_status": allocation.feasibility_status,
                        "estimated_arrival_date": (
                            allocation.estimated_arrival_date
                        ),
                        "feasibility_reason": allocation.feasibility_reason,
                    }
                )
                remaining_quantity -= scoped_quantity

        quantities = {
            "feasible": 0,
            "infeasible": 0,
            "unknown": 0,
        }
        for allocation in allocations:
            quantities[allocation["feasibility_status"]] += allocation[
                "quantity"
            ]
        assessed_quantity = sum(quantities.values())
        uncovered_quantity = action_quantity - assessed_quantity
        return {
            "feasibility_evidence_source": "disruption_analysis_allocations",
            "feasibility_evidence_scope": (
                "matching investigation supplier, product, candidate "
                "supplier, and affected orders; allocation quantities are "
                "capped at the proposed action quantity"
            ),
            "feasibility_analysis_supplier_id": (
                need.investigation.supplier.id
            ),
            "feasibility_product_name": need.product_name,
            "feasibility_candidate_supplier_id": candidate_supplier_id,
            "feasibility_affected_order_ids": list(
                dict.fromkeys(
                    allocation["order_id"] for allocation in allocations
                )
            ),
            "feasibility_assessed_quantity": assessed_quantity,
            "feasibility_uncovered_quantity": uncovered_quantity,
            "feasibility_uncovered_reason": (
                "The matching disruption analysis contains no allocation "
                "evidence for this portion of the recommendation."
                if uncovered_quantity > 0
                else None
            ),
            "on_time_allocated_quantity": quantities["feasible"],
            "late_allocated_quantity": quantities["infeasible"],
            "unknown_feasibility_quantity": quantities["unknown"],
            "feasibility_allocations": allocations,
        }

    @staticmethod
    def _orders_by_supplier_product(
        snapshot: MonitorSnapshot,
    ) -> Dict[Tuple[int, str], List[Order]]:
        order_map: Dict[Tuple[int, str], List[Order]] = {}
        for order in snapshot.open_orders:
            if order.supplier_id is not None:
                order_map.setdefault(
                    (order.supplier_id, order.product_name), []
                ).append(order)
        return order_map

    @staticmethod
    def _available_stock(snapshot: MonitorSnapshot) -> Dict[str, int]:
        stock: Dict[str, int] = {}
        for item in snapshot.inventory_items:
            stock[item.product_name] = stock.get(item.product_name, 0) + max(
                0, item.available_quantity
            )
        return stock

    @staticmethod
    def _committed_capacity(snapshot: MonitorSnapshot) -> Dict[int, int]:
        committed: Dict[int, int] = {}
        for order in snapshot.open_orders:
            if order.supplier_id is not None:
                committed[order.supplier_id] = (
                    committed.get(order.supplier_id, 0)
                    + max(0, order.quantity)
                )
        return committed

    @staticmethod
    def _risk_ids_by_supplier(risks: List[AgentRisk]) -> Dict[int, List[str]]:
        mapping: Dict[int, List[str]] = {}
        for risk in risks:
            for supplier_id in risk.supplier_ids:
                mapping.setdefault(supplier_id, []).append(risk.risk_id)
        return mapping

    @staticmethod
    def _risk_ids_by_product(risks: List[AgentRisk]) -> Dict[str, List[str]]:
        mapping: Dict[str, List[str]] = {}
        for risk in risks:
            for product_name in risk.product_names:
                mapping.setdefault(product_name, []).append(risk.risk_id)
        return mapping

    @staticmethod
    def _monitor_review_actions(
        snapshot: MonitorSnapshot,
        risks: List[AgentRisk],
        start_number: int,
    ) -> List[AgentProposedAction]:
        actions: List[AgentProposedAction] = []
        risk_by_id = {risk.risk_id: risk for risk in risks}
        low_stock_risks: Dict[str, List[AgentRisk]] = {}
        inventory_by_id = {
            item.id: item for item in snapshot.low_stock_items
        }
        for risk in risks:
            if risk.category != "low_stock":
                continue
            item = inventory_by_id.get(risk.evidence.get("inventory_id"))
            if item is not None:
                low_stock_risks.setdefault(item.product_name, []).append(risk)
        order_risks: Dict[int, List[AgentRisk]] = {}
        for risk in risks:
            if risk.category in {"overdue_order", "unassigned_order"}:
                for order_id in risk.order_ids:
                    order_risks.setdefault(order_id, []).append(risk)
        order_by_id = {order.id: order for order in snapshot.open_orders}

        for product_name, matching_risks in low_stock_risks.items():
            product_inventory = [
                item
                for item in snapshot.inventory_items
                if item.product_name == product_name
            ]
            available_quantity = sum(
                max(0, item.available_quantity) for item in product_inventory
            )
            reorder_threshold = sum(
                item.reorder_threshold for item in product_inventory
            )
            gap = max(0, reorder_threshold - available_quantity)
            if gap == 0:
                continue
            actions.append(
                AgentProposedAction(
                    action_id=f"agent-action-{start_number + len(actions)}",
                    action_type="review_replenishment",
                    description=(
                        f"Review replenishment options for {product_name}; "
                        f"stock is {available_quantity} and the combined "
                        f"reorder threshold is {reorder_threshold}."
                    ),
                    product_name=product_name,
                    quantity=gap,
                    affected_order_ids=sorted(
                        {
                            order_id
                            for risk in matching_risks
                            for order_id in risk.order_ids
                        }
                    ),
                    risk_ids=[risk.risk_id for risk in matching_risks],
                    reasoning=(
                        "Inventory is below its configured threshold. No "
                        "purchase or inventory change is made; a human must "
                        "review replenishment."
                    ),
                    evidence={
                        "inventory_ids": [
                            item.id for item in product_inventory
                        ],
                        "available_quantity": available_quantity,
                        "reorder_threshold": reorder_threshold,
                        "low_stock_risk_ids": [
                            risk.risk_id for risk in matching_risks
                        ],
                    },
                )
            )

        for supplier in snapshot.unavailable_suppliers:
            risk_id = f"supplier-availability-{supplier.id}"
            risk = risk_by_id.get(risk_id)
            if risk is None or risk.order_ids:
                continue
            actions.append(
                AgentProposedAction(
                    action_id=f"agent-action-{start_number + len(actions)}",
                    action_type="review_supplier_status",
                    description=(
                        f"Review the availability status of "
                        f"{supplier.supplier_code or supplier.name}."
                    ),
                    supplier_id=supplier.id,
                    supplier_code=supplier.supplier_code,
                    supplier_name=supplier.name,
                    risk_ids=[risk_id],
                    reasoning=(
                        "The supplier is not marked active, but no open "
                        "assigned order was found for automated impact "
                        "analysis. Confirm the status manually."
                    ),
                    evidence=risk.evidence,
                )
            )

        for order_id, matching_risks in order_risks.items():
            order = order_by_id.get(order_id)
            if order is None:
                continue
            action_type = (
                "review_overdue_order"
                if any(
                    risk.category == "overdue_order"
                    for risk in matching_risks
                )
                else "review_unassigned_order"
            )
            related_risk_ids = [risk.risk_id for risk in matching_risks]
            actions.append(
                AgentProposedAction(
                    action_id=f"agent-action-{start_number + len(actions)}",
                    action_type=action_type,
                    description=" ".join(
                        dict.fromkeys(risk.summary for risk in matching_risks)
                    ),
                    product_name=order.product_name,
                    quantity=order.quantity,
                    affected_order_ids=[order.id],
                    risk_ids=related_risk_ids,
                    reasoning=(
                        "The order requires human review. The agent will not "
                        "change its status or supplier assignment."
                    ),
                    evidence={
                        "review_findings": [
                            {
                                "risk_id": risk.risk_id,
                                "category": risk.category,
                                **risk.evidence,
                            }
                            for risk in matching_risks
                        ]
                    },
                )
            )
        return actions

    @staticmethod
    def _deduplicate(
        actions: List[AgentProposedAction],
    ) -> List[AgentProposedAction]:
        unique: Dict[Tuple[object, ...], AgentProposedAction] = {}
        for action in actions:
            key = (
                action.action_type,
                action.product_name,
                action.quantity,
                action.supplier_id,
                tuple(action.affected_order_ids),
            )
            unique.setdefault(key, action)
        return list(unique.values())

    @staticmethod
    def _expected_outcomes(
        actions: List[AgentProposedAction],
        investigations: List[AgentInvestigation],
    ) -> List[str]:
        if not actions:
            if investigations and all(
                quantity == 0
                for investigation in investigations
                for quantity in (
                    investigation.analysis.shortage_quantities.values()
                )
            ):
                return [
                    "Available inventory covers the investigated demand; no "
                    "recovery sourcing action was generated."
                ]
            if investigations:
                return [
                    "No recovery action was generated; review the investigation "
                    "evidence and scope notes."
                ]
            return [
                "No recovery action was generated; review any monitoring "
                "findings and scope notes."
            ]

        sourced = sum(
            action.quantity or 0
            for action in actions
            if action.action_type == "source_shortage"
        )
        unresolved = sum(
            action.quantity or 0
            for action in actions
            if action.action_type == "escalate_shortage"
        )
        outcomes = []
        if sourced:
            outcomes.append(
                f"{sourced} shortage unit(s) have a ranked sourcing recommendation."
            )
        if unresolved:
            outcomes.append(
                f"{unresolved} shortage unit(s) remain unresolved for human review."
            )
        review_count = sum(
            action.action_type
            not in {"source_shortage", "escalate_shortage"}
            for action in actions
        )
        if review_count:
            outcomes.append(
                f"{review_count} operational finding(s) require human review."
            )
        outcomes.append(
            "No supplier, inventory, or order changes occur in recommendation-only mode."
        )
        return outcomes
