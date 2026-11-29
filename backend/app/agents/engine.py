"""Orchestrate the read-only monitor, investigation, reasoning, and planning."""

from __future__ import annotations

from typing import Dict, List, Set, Tuple

from sqlalchemy.orm import Session

from ..models import Inventory
from .investigator import DisruptionInvestigator
from .monitor import MonitorSnapshot, SupplyChainMonitor
from .persistence import AgentPersistence
from .planner import AgentRecoveryPlanner
from .reasoner import AgentReasoner
from .schemas import (
    AffectedOrder,
    AgentAnalysisReportResponse,
    AgentInvestigation,
    AgentProductImpact,
    AgentProposedAction,
    AgentReportDraft,
    AgentRisk,
    AgentSupplierImpact,
)


class SupplyChainAgentEngine:
    """Run one bounded analysis cycle without mutating operational records."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.monitor = SupplyChainMonitor(db)
        self.investigator = DisruptionInvestigator(db)
        self.reasoner = AgentReasoner()
        self.planner = AgentRecoveryPlanner()
        self.persistence = AgentPersistence(db)

    def analyze(self) -> AgentAnalysisReportResponse:
        snapshot = self.monitor.scan()
        investigations, investigation_risks = self.investigator.investigate(
            snapshot
        )
        risks = self._unique_risks(snapshot.risks + investigation_risks)
        plan, risks = self.planner.plan(investigations, snapshot, risks)
        risks = self._unique_risks(risks)
        decisions = self.reasoner.decisions_for(plan.proposed_actions)
        affected_orders = self._affected_orders(snapshot, investigations, risks)

        report_status = (
            "scope_limited"
            if any(risk.category == "analysis_scope" for risk in risks)
            else "pending_review"
            if risks or decisions
            else "completed"
        )
        draft = AgentReportDraft(
            status=report_status,
            mode="deterministic_rule_based",
            permitted_actions="none",
            authorization_gate="disabled",
            execution_enabled=False,
            risks=risks,
            affected_suppliers=self._affected_suppliers(
                snapshot, investigations, plan.proposed_actions, risks
            ),
            affected_products=self._affected_products(
                snapshot, risks, investigations
            ),
            affected_orders=affected_orders,
            investigations=investigations,
            reasoning=[
                (
                    "Monitoring read the bounded supplier, inventory, and "
                    "open-order snapshot without changing business records."
                ),
                (
                    f"Investigated {len(investigations)} unavailable "
                    "supplier(s) with assigned open orders using the existing "
                    "disruption analysis service."
                ),
                (
                    "Recommendations reuse the existing deterministic "
                    "supplier ranking and gross declared capacity; known "
                    "open-order commitments are shown separately and are not "
                    "deducted."
                ),
                (
                    "All recommendations await human review. Execution and "
                    "authorization are disabled; the engine does not mutate "
                    "orders, inventory, or supplier availability."
                ),
            ],
            decisions=decisions,
            plans=[plan],
        )
        return self.persistence.create_report(draft)

    @staticmethod
    def _unique_risks(risks: List[AgentRisk]) -> List[AgentRisk]:
        unique: Dict[str, AgentRisk] = {}
        for risk in risks:
            unique.setdefault(risk.risk_id, risk)
        return list(unique.values())

    @staticmethod
    def _affected_orders(
        snapshot: MonitorSnapshot,
        investigations: List[AgentInvestigation],
        risks: List[AgentRisk],
    ) -> List[AffectedOrder]:
        order_ids = {
            order_id for risk in risks for order_id in risk.order_ids
        }
        order_ids.update(
            order.id
            for investigation in investigations
            for order in investigation.analysis.affected_orders
        )
        return [
            AffectedOrder(
                id=order.id,
                product_name=order.product_name,
                quantity=order.quantity,
                destination=order.destination,
                priority=order.priority,
                status=order.status,
                due_date=order.due_date,
            )
            for order in snapshot.open_orders
            if order.id in order_ids
        ]

    @staticmethod
    def _affected_suppliers(
        snapshot: MonitorSnapshot,
        investigations: List[AgentInvestigation],
        actions: List[AgentProposedAction],
        risks: List[AgentRisk],
    ) -> List[AgentSupplierImpact]:
        suppliers_by_id = {supplier.id: supplier for supplier in snapshot.suppliers}
        affected_ids = {
            supplier_id for risk in risks for supplier_id in risk.supplier_ids
        }
        affected_ids.update(
            investigation.supplier.id for investigation in investigations
        )
        order_ids_by_supplier: Dict[int, List[int]] = {}
        for order in snapshot.open_orders:
            if order.supplier_id is not None:
                order_ids_by_supplier.setdefault(order.supplier_id, []).append(
                    order.id
                )

        impacts = []
        for supplier_id in sorted(affected_ids):
            supplier = suppliers_by_id.get(supplier_id)
            if supplier is None:
                continue
            impacts.append(
                AgentSupplierImpact(
                    supplier_id=supplier.id,
                    supplier_code=supplier.supplier_code,
                    name=supplier.name,
                    availability_status=supplier.availability_status,
                    role="affected",
                    affected_order_ids=order_ids_by_supplier.get(
                        supplier_id, []
                    ),
                )
            )

        candidate_ids = {
            action.supplier_id
            for action in actions
            if action.action_type == "source_shortage"
            and action.supplier_id is not None
        }
        existing_ids = {impact.supplier_id for impact in impacts}
        for supplier_id in sorted(candidate_ids - existing_ids):
            supplier = suppliers_by_id.get(supplier_id)
            if supplier is None:
                continue
            impacts.append(
                AgentSupplierImpact(
                    supplier_id=supplier.id,
                    supplier_code=supplier.supplier_code,
                    name=supplier.name,
                    availability_status=supplier.availability_status,
                    role="candidate",
                    affected_order_ids=[],
                )
            )
        return impacts

    @staticmethod
    def _affected_products(
        snapshot: MonitorSnapshot,
        risks: List[AgentRisk],
        investigations: List[AgentInvestigation],
    ) -> List[AgentProductImpact]:
        product_names = {name for risk in risks for name in risk.product_names}
        inventory_by_product: Dict[str, List[Inventory]] = {}
        orders_by_id: Dict[int, Tuple[str, int]] = {}
        order_ids_by_product: Dict[str, Set[int]] = {}
        for item in snapshot.inventory_items:
            inventory_by_product.setdefault(item.product_name, []).append(item)
        for order in snapshot.open_orders:
            orders_by_id[order.id] = (order.product_name, order.quantity)

        for investigation in investigations:
            product_names.update(
                item.product_name
                for item in investigation.analysis.affected_products
            )
            for order in investigation.analysis.affected_orders:
                orders_by_id.setdefault(
                    order.id,
                    (order.product_name, order.quantity),
                )
                order_ids_by_product.setdefault(
                    order.product_name, set()
                ).add(order.id)

        for risk in risks:
            for product_name in risk.product_names:
                order_ids_by_product.setdefault(product_name, set()).update(
                    order_id
                    for order_id in risk.order_ids
                    if order_id in orders_by_id
                    and orders_by_id[order_id][0] == product_name
                )
            for order_id in risk.order_ids:
                order = orders_by_id.get(order_id)
                if order is not None:
                    product_names.add(order[0])
                    order_ids_by_product.setdefault(order[0], set()).add(
                        order_id
                    )

        impacts = []
        for product_name in sorted(product_names):
            inventory = inventory_by_product.get(product_name, [])
            available = sum(
                max(0, item.available_quantity) for item in inventory
            )
            threshold = sum(item.reorder_threshold for item in inventory)
            demand = sum(
                orders_by_id[order_id][1]
                for order_id in order_ids_by_product.get(product_name, set())
                if order_id in orders_by_id
                and orders_by_id[order_id][0] == product_name
            )
            impacts.append(
                AgentProductImpact(
                    product_name=product_name,
                    available_quantity=available if inventory else None,
                    reorder_threshold=threshold if inventory else None,
                    demand_quantity=demand,
                    shortage_quantity=max(0, demand - available),
                )
            )
        return impacts
