"""Supplier disruption analysis service for Quantum Grid.

The service is deliberately deterministic: all figures come from the database
and alternatives are ranked with an explicit, auditable weighted score.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..models import Inventory, Order, Supplier, SupplierProduct
from ..schemas import (
    AffectedOrder,
    AffectedProduct,
    AlternativeSupplier,
    DisruptionAnalysisResponse,
    InventoryCoverage,
    ProductRanking,
    RankedAlternative,
    RecoveryAllocation,
    RecoveryPlan,
    ScoreBreakdown,
    SupplierSummary,
    UncoveredShortage,
)

# Orders in these states no longer need recovery sourcing.
EXCLUDED_ORDER_STATUSES = ("delivered", "cancelled")

# Weights sum to 1.0. Each component is normalised to the range 0..1.
SCORING_WEIGHTS = {
    "product_compatibility": 0.10,
    "capacity": 0.25,
    "reliability": 0.30,
    "unit_price": 0.20,
    "lead_time": 0.15,
}


class SupplierNotFoundError(LookupError):
    """Raised when the requested supplier cannot be resolved."""


def _clamp(value: float) -> float:
    """Clamp a normalised score to the 0..1 range."""
    return max(0.0, min(1.0, value))


class DisruptionAnalysisService:
    """Analyse the impact of a supplier becoming unavailable."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def analyze(self, supplier_id: str) -> DisruptionAnalysisResponse:
        """Run a full disruption analysis for one supplier."""
        supplier = self._resolve_supplier(supplier_id)
        orders = self._get_affected_orders(supplier.id)
        affected_products = self._aggregate_demand(orders)
        coverage = self._build_inventory_coverage(affected_products)
        rankings = self._build_rankings(supplier.id, coverage)
        alternatives = self._build_alternative_suppliers(supplier.id, coverage)
        plan = self._build_recovery_plan(coverage, rankings)
        warnings = self._build_warnings(supplier, orders, coverage, rankings)

        return DisruptionAnalysisResponse(
            disrupted_supplier=SupplierSummary(
                id=supplier.id,
                supplier_code=supplier.supplier_code,
                name=supplier.name,
                location=supplier.location,
                reliability_score=supplier.reliability_score,
                capacity=supplier.capacity,
                unit_price=supplier.unit_price,
                lead_time=supplier.lead_time,
                availability_status=supplier.availability_status,
            ),
            affected_orders=[
                AffectedOrder(
                    id=order.id,
                    product_name=order.product_name,
                    quantity=order.quantity,
                    destination=order.destination,
                    priority=order.priority,
                    status=order.status,
                    due_date=order.due_date,
                )
                for order in orders
            ],
            affected_products=affected_products,
            inventory_coverage=coverage,
            shortage_quantities={
                item.product_name: item.shortage_quantity for item in coverage
            },
            alternative_suppliers=alternatives,
            alternative_rankings=rankings,
            recommended_recovery_plan=plan,
            risks_and_warnings=warnings,
            analysis_timestamp=datetime.now(timezone.utc),
        )

    # ------------------------------------------------------------------
    # Data collection
    # ------------------------------------------------------------------
    def _resolve_supplier(self, supplier_id: str) -> Supplier:
        """Resolve a supplier by code, falling back to numeric id."""
        supplier = (
            self.db.query(Supplier)
            .filter(Supplier.supplier_code == supplier_id)
            .first()
        )
        if supplier is None:
            try:
                numeric_id = int(supplier_id)
            except (TypeError, ValueError):
                numeric_id = None
            if numeric_id is not None:
                supplier = (
                    self.db.query(Supplier)
                    .filter(Supplier.id == numeric_id)
                    .first()
                )
        if supplier is None:
            raise SupplierNotFoundError(
                f"Supplier '{supplier_id}' was not found."
            )
        return supplier

    def _get_affected_orders(self, supplier_id: int) -> List[Order]:
        """Return open orders assigned to the supplier."""
        return (
            self.db.query(Order)
            .filter(Order.supplier_id == supplier_id)
            .filter(
                or_(
                    Order.status.is_(None),
                    Order.status.notin_(EXCLUDED_ORDER_STATUSES),
                )
            )
            .order_by(Order.id)
            .all()
        )

    def _aggregate_demand(self, orders: List[Order]) -> List[AffectedProduct]:
        """Aggregate order quantities per product."""
        demand: Dict[str, int] = {}
        counts: Dict[str, int] = {}
        for order in orders:
            demand[order.product_name] = (
                demand.get(order.product_name, 0) + order.quantity
            )
            counts[order.product_name] = counts.get(order.product_name, 0) + 1

        return [
            AffectedProduct(
                product_name=product_name,
                demand_quantity=demand[product_name],
                order_count=counts[product_name],
            )
            for product_name in sorted(demand)
        ]

    def _build_inventory_coverage(
        self, affected_products: List[AffectedProduct]
    ) -> List[InventoryCoverage]:
        """Compare affected demand with available inventory."""
        coverage: List[InventoryCoverage] = []
        for product in affected_products:
            rows = (
                self.db.query(Inventory)
                .filter(Inventory.product_name == product.product_name)
                .all()
            )
            available = sum(max(0, row.available_quantity or 0) for row in rows)
            covered = min(product.demand_quantity, available)
            coverage.append(
                InventoryCoverage(
                    product_name=product.product_name,
                    demand_quantity=product.demand_quantity,
                    available_quantity=available,
                    covered_quantity=covered,
                    shortage_quantity=product.demand_quantity - covered,
                )
            )
        return coverage

    def _candidate_suppliers(
        self, disrupted_supplier_id: int, product_name: str
    ) -> List[Supplier]:
        """Return active suppliers other than the disrupted one for a product."""
        return (
            self.db.query(Supplier)
            .join(SupplierProduct, SupplierProduct.supplier_id == Supplier.id)
            .filter(
                SupplierProduct.product_name == product_name,
                Supplier.id != disrupted_supplier_id,
                func.lower(Supplier.availability_status) == "active",
                Supplier.capacity > 0,
            )
            .order_by(Supplier.id)
            .all()
        )

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------
    @staticmethod
    def _min_price_and_lead(
        suppliers: List[Supplier],
    ) -> Tuple[Optional[float], Optional[int]]:
        prices = [
            supplier.unit_price
            for supplier in suppliers
            if supplier.unit_price is not None and supplier.unit_price > 0
        ]
        leads = [
            supplier.lead_time
            for supplier in suppliers
            if supplier.lead_time is not None and supplier.lead_time > 0
        ]
        return (
            min(prices) if prices else None,
            min(leads) if leads else None,
        )

    @staticmethod
    def _score(
        supplier: Supplier,
        shortage_quantity: int,
        min_price: Optional[float],
        min_lead_time: Optional[int],
    ) -> Tuple[ScoreBreakdown, float]:
        """Compute a 0..100 score with a transparent component breakdown."""
        compatibility = 1.0
        reliability = _clamp((supplier.reliability_score or 0) / 100.0)
        capacity = (
            _clamp((supplier.capacity or 0) / shortage_quantity)
            if shortage_quantity > 0
            else 1.0
        )

        if (
            min_price is not None
            and supplier.unit_price is not None
            and supplier.unit_price > 0
        ):
            price = _clamp(min_price / supplier.unit_price)
        else:
            price = 0.0

        if (
            min_lead_time is not None
            and supplier.lead_time is not None
            and supplier.lead_time > 0
        ):
            lead_time = _clamp(min_lead_time / supplier.lead_time)
        else:
            lead_time = 0.0

        breakdown = ScoreBreakdown(
            product_compatibility=round(compatibility, 4),
            capacity=round(capacity, 4),
            reliability=round(reliability, 4),
            unit_price=round(price, 4),
            lead_time=round(lead_time, 4),
            weights=dict(SCORING_WEIGHTS),
        )
        total = 100.0 * (
            compatibility * SCORING_WEIGHTS["product_compatibility"]
            + capacity * SCORING_WEIGHTS["capacity"]
            + reliability * SCORING_WEIGHTS["reliability"]
            + price * SCORING_WEIGHTS["unit_price"]
            + lead_time * SCORING_WEIGHTS["lead_time"]
        )
        return breakdown, round(total, 2)

    # ------------------------------------------------------------------
    # Alternative ranking
    # ------------------------------------------------------------------
    def _build_rankings(
        self, disrupted_supplier_id: int, coverage: List[InventoryCoverage]
    ) -> List[ProductRanking]:
        """Build a ranked alternative list for every product with a shortage."""
        rankings: List[ProductRanking] = []
        for item in coverage:
            if item.shortage_quantity <= 0:
                continue

            candidates = self._candidate_suppliers(
                disrupted_supplier_id, item.product_name
            )
            if not candidates:
                rankings.append(
                    ProductRanking(
                        product_name=item.product_name,
                        shortage_quantity=item.shortage_quantity,
                        candidates=[],
                    )
                )
                continue

            min_price, min_lead_time = self._min_price_and_lead(candidates)
            scored = [
                (
                    supplier,
                    *self._score(
                        supplier,
                        item.shortage_quantity,
                        min_price,
                        min_lead_time,
                    ),
                )
                for supplier in candidates
            ]
            scored.sort(
                key=lambda entry: (
                    -entry[2],
                    -(entry[0].reliability_score or 0),
                    -(entry[0].capacity or 0),
                    entry[0].unit_price
                    if entry[0].unit_price is not None
                    else float("inf"),
                    entry[0].id,
                )
            )

            ranked: List[RankedAlternative] = []
            for rank, (supplier, breakdown, total) in enumerate(scored, start=1):
                capacity = supplier.capacity or 0
                ranked.append(
                    RankedAlternative(
                        rank=rank,
                        supplier_id=supplier.id,
                        supplier_code=supplier.supplier_code,
                        name=supplier.name,
                        reliability_score=supplier.reliability_score,
                        capacity=capacity,
                        unit_price=supplier.unit_price,
                        lead_time=supplier.lead_time,
                        can_cover_shortage=capacity >= item.shortage_quantity,
                        capacity_shortfall=max(
                            0, item.shortage_quantity - capacity
                        ),
                        score=total,
                        score_breakdown=breakdown,
                    )
                )

            rankings.append(
                ProductRanking(
                    product_name=item.product_name,
                    shortage_quantity=item.shortage_quantity,
                    candidates=ranked,
                )
            )
        return rankings

    def _build_alternative_suppliers(
        self, disrupted_supplier_id: int, coverage: List[InventoryCoverage]
    ) -> List[AlternativeSupplier]:
        """Build a unique, globally ranked list of alternative suppliers."""
        shortages = {
            item.product_name: item.shortage_quantity
            for item in coverage
            if item.shortage_quantity > 0
        }
        if not shortages:
            return []

        total_shortage = sum(shortages.values())
        unique: Dict[int, Dict[str, object]] = {}
        for product_name in sorted(shortages):
            for supplier in self._candidate_suppliers(
                disrupted_supplier_id, product_name
            ):
                entry = unique.setdefault(
                    supplier.id,
                    {
                        "supplier": supplier,
                        "products": set(),
                        "shortage": 0,
                    },
                )
                products = entry["products"]
                if product_name not in products:  # type: ignore[operator]
                    products.add(product_name)  # type: ignore[union-attr]
                    entry["shortage"] = (
                        int(entry["shortage"]) + shortages[product_name]
                    )

        suppliers = [entry["supplier"] for entry in unique.values()]  # type: ignore[misc]
        min_price, min_lead_time = self._min_price_and_lead(suppliers)

        alternatives: List[AlternativeSupplier] = []
        for entry in unique.values():
            supplier = entry["supplier"]
            compatible_products = sorted(entry["products"])  # type: ignore[arg-type]
            compatible_shortage = int(entry["shortage"])
            breakdown, total = self._score(
                supplier, total_shortage, min_price, min_lead_time
            )
            capacity = supplier.capacity or 0
            warnings: List[str] = []
            if capacity < compatible_shortage:
                warnings.append(
                    "Capacity "
                    f"{capacity} is below the compatible shortage "
                    f"{compatible_shortage}."
                )
            alternatives.append(
                AlternativeSupplier(
                    supplier_id=supplier.id,
                    supplier_code=supplier.supplier_code,
                    name=supplier.name,
                    reliability_score=supplier.reliability_score,
                    capacity=capacity,
                    unit_price=supplier.unit_price,
                    lead_time=supplier.lead_time,
                    compatible_products=compatible_products,
                    compatible_shortage_quantity=compatible_shortage,
                    can_cover_shortage=capacity >= compatible_shortage,
                    score=total,
                    score_breakdown=breakdown,
                    warnings=warnings,
                )
            )

        alternatives.sort(
            key=lambda alternative: (
                -alternative.score,
                -(alternative.reliability_score or 0),
                -alternative.capacity,
                alternative.supplier_code or "",
            )
        )
        return alternatives

    # ------------------------------------------------------------------
    # Recovery plan
    # ------------------------------------------------------------------
    def _build_recovery_plan(
        self,
        coverage: List[InventoryCoverage],
        rankings: List[ProductRanking],
    ) -> RecoveryPlan:
        """Greedily allocate shortages to ranked alternatives."""
        if not coverage:
            return RecoveryPlan(
                status="no_action_required",
                summary="No open customer orders depend on this supplier.",
                allocations=[],
                total_estimated_cost=0.0,
                uncovered_shortages=[],
                actions=["No recovery action is required."],
            )

        active_shortages = [
            item for item in coverage if item.shortage_quantity > 0
        ]
        if not active_shortages:
            return RecoveryPlan(
                status="fully_covered_by_inventory",
                summary="Available inventory covers all affected demand.",
                allocations=[],
                total_estimated_cost=0.0,
                uncovered_shortages=[],
                actions=[
                    "Reserve the required inventory for the affected orders."
                ],
            )

        rankings_by_product = {
            ranking.product_name: ranking for ranking in rankings
        }
        remaining_capacity: Dict[int, int] = {}
        for ranking in rankings:
            for candidate in ranking.candidates:
                remaining_capacity.setdefault(
                    candidate.supplier_id, candidate.capacity
                )

        allocations: List[RecoveryAllocation] = []
        uncovered: List[UncoveredShortage] = []

        for item in sorted(active_shortages, key=lambda entry: entry.product_name):
            remaining = item.shortage_quantity
            ranking = rankings_by_product.get(item.product_name)
            candidates = ranking.candidates if ranking is not None else []

            for candidate in candidates:
                available = remaining_capacity.get(candidate.supplier_id, 0)
                if remaining <= 0:
                    break
                if available <= 0:
                    continue

                quantity = min(remaining, available)
                unit_price = candidate.unit_price or 0.0
                estimated_cost = round(quantity * unit_price, 2)
                allocations.append(
                    RecoveryAllocation(
                        product_name=item.product_name,
                        supplier_id=candidate.supplier_id,
                        supplier_code=candidate.supplier_code,
                        supplier_name=candidate.name,
                        quantity=quantity,
                        unit_price=candidate.unit_price,
                        lead_time=candidate.lead_time,
                        estimated_cost=estimated_cost,
                    )
                )
                remaining_capacity[candidate.supplier_id] = available - quantity
                remaining -= quantity

            if remaining > 0:
                reason = (
                    "No compatible alternative supplier available."
                    if not candidates
                    else "Available alternative supplier capacity is insufficient."
                )
                uncovered.append(
                    UncoveredShortage(
                        product_name=item.product_name,
                        quantity=remaining,
                        reason=reason,
                    )
                )

        total_shortage = sum(
            item.shortage_quantity for item in active_shortages
        )
        allocated_quantity = sum(allocation.quantity for allocation in allocations)
        total_cost = round(
            sum(allocation.estimated_cost for allocation in allocations), 2
        )

        if not uncovered:
            status = "fully_covered"
            summary = (
                f"All {total_shortage} unit(s) of shortage can be covered by "
                "ranked alternative suppliers."
            )
        elif allocated_quantity > 0:
            status = "partially_covered"
            summary = (
                f"{allocated_quantity} of {total_shortage} shortage unit(s) can "
                f"be covered; {total_shortage - allocated_quantity} remain "
                "uncovered."
            )
        else:
            status = "no_solution"
            summary = (
                f"No alternative supplier can cover the {total_shortage} "
                "unit(s) of shortage."
            )

        actions: List[str] = []
        for allocation in allocations:
            actions.append(
                f"Source {allocation.quantity} unit(s) of "
                f"{allocation.product_name} from "
                f"{allocation.supplier_code or allocation.supplier_id} "
                f"({allocation.supplier_name}) at "
                f"${(allocation.unit_price or 0.0):.2f}/unit, lead time "
                f"{allocation.lead_time} day(s); estimated cost "
                f"${allocation.estimated_cost:.2f}."
            )
        for shortage in uncovered:
            actions.append(
                f"Escalate {shortage.quantity} unit(s) of "
                f"{shortage.product_name}: {shortage.reason}"
            )

        return RecoveryPlan(
            status=status,
            summary=summary,
            allocations=allocations,
            total_estimated_cost=total_cost,
            uncovered_shortages=uncovered,
            actions=actions,
        )

    # ------------------------------------------------------------------
    # Risks and warnings
    # ------------------------------------------------------------------
    def _build_warnings(
        self,
        supplier: Supplier,
        orders: List[Order],
        coverage: List[InventoryCoverage],
        rankings: List[ProductRanking],
    ) -> List[str]:
        warnings: List[str] = []

        status = (supplier.availability_status or "").lower()
        if status and status != "active":
            warnings.append(
                f"Supplier {supplier.supplier_code or supplier.id} is already "
                f"marked '{supplier.availability_status}'."
            )

        if not orders:
            warnings.append(
                "No open customer orders depend on this supplier; the analysis "
                "is informational only."
            )

        high_priority = [
            order
            for order in orders
            if (order.priority or "").lower() in {"high", "urgent"}
        ]
        if high_priority:
            warnings.append(
                f"{len(high_priority)} affected order(s) have high or urgent "
                "priority."
            )

        for item in coverage:
            if item.shortage_quantity > 0:
                warnings.append(
                    f"Inventory shortfall for {item.product_name}: demand "
                    f"{item.demand_quantity}, covered {item.covered_quantity}, "
                    f"shortage {item.shortage_quantity}."
                )

        for ranking in rankings:
            if not ranking.candidates:
                warnings.append(
                    "No active alternative supplier is mapped to "
                    f"{ranking.product_name}."
                )
            elif not any(
                candidate.can_cover_shortage
                for candidate in ranking.candidates
            ):
                warnings.append(
                    "No single alternative supplier has enough capacity to "
                    f"cover the {ranking.product_name} shortage of "
                    f"{ranking.shortage_quantity} unit(s)."
                )

        shipped = [
            order
            for order in orders
            if (order.status or "").lower() == "shipped"
        ]
        if shipped:
            warnings.append(
                f"{len(shipped)} affected order(s) are already shipped; confirm "
                "whether recovery is still required."
            )

        if any(item.shortage_quantity > 0 for item in coverage):
            warnings.append(
                "Supplier capacity is treated as available capacity; existing "
                "supplier commitments are not tracked in this version."
            )

        return warnings
