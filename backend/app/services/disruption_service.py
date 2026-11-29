"""Supplier disruption analysis service for Quantum Grid.

The service is deliberately deterministic: all figures come from the database
and alternatives are ranked with an explicit, auditable weighted score.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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
    OrderRecoveryBreakdown,
    OrderSupplierAllocation,
    ScoreBreakdown,
    SupplierSummary,
    UncoveredShortage,
)

# Orders in these states no longer need recovery sourcing.
EXCLUDED_ORDER_STATUSES = ("delivered", "cancelled")
ORDER_PRIORITY_ORDER = {"urgent": 0, "high": 1, "normal": 2, "low": 3}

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
    def analyze(
        self,
        supplier_id: str,
        analysis_timestamp: Optional[datetime] = None,
    ) -> DisruptionAnalysisResponse:
        """Run a full disruption analysis for one supplier."""
        analysis_timestamp = self._normalize_datetime(
            analysis_timestamp or datetime.now(timezone.utc)
        )
        supplier = self._resolve_supplier(supplier_id)
        orders = self._get_affected_orders(supplier.id)
        affected_products = self._aggregate_demand(orders)
        coverage = self._build_inventory_coverage(affected_products)
        rankings = self._build_rankings(supplier.id, coverage)
        alternatives = self._build_alternative_suppliers(coverage, rankings)
        plan = self._build_recovery_plan(
            coverage,
            rankings,
            orders,
            analysis_timestamp,
        )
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
            analysis_timestamp=analysis_timestamp,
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
                    func.lower(func.trim(Order.status)).notin_(
                        EXCLUDED_ORDER_STATUSES
                    ),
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
            quantity = self._recovery_quantity(order)
            demand[order.product_name] = (
                demand.get(order.product_name, 0) + quantity
            )
            if quantity > 0:
                counts[order.product_name] = (
                    counts.get(order.product_name, 0) + 1
                )

        return [
            AffectedProduct(
                product_name=product_name,
                demand_quantity=demand[product_name],
                order_count=counts.get(product_name, 0),
            )
            for product_name in sorted(demand)
        ]

    @staticmethod
    def _recovery_quantity(order: Order) -> int:
        """Treat invalid nonpositive legacy quantities as zero demand."""
        return max(0, order.quantity or 0)

    @staticmethod
    def _normalize_datetime(value: datetime) -> datetime:
        """Normalize aware and naive datetimes to UTC."""
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @classmethod
    def _delivery_feasibility(
        cls,
        order: Order,
        lead_time: Optional[int],
        analysis_timestamp: datetime,
    ) -> Tuple[str, Optional[datetime], str]:
        """Classify estimated on-time delivery without making a guarantee."""
        if order.due_date is None:
            return (
                "unknown",
                None,
                "The order due date is missing.",
            )
        due_date = cls._normalize_datetime(order.due_date)
        timestamp = cls._normalize_datetime(analysis_timestamp)
        if due_date < timestamp:
            estimated_arrival = (
                timestamp + timedelta(days=lead_time)
                if lead_time is not None and lead_time >= 0
                else None
            )
            return (
                "infeasible",
                estimated_arrival,
                "The order is already overdue at analysis time.",
            )
        if lead_time is None or lead_time < 0:
            return (
                "unknown",
                None,
                "The supplier lead time is missing or invalid.",
            )
        estimated_arrival = timestamp + timedelta(days=lead_time)
        if estimated_arrival <= due_date:
            return (
                "feasible",
                estimated_arrival,
                "Estimated arrival is on or before the order due date.",
            )
        return (
            "infeasible",
            estimated_arrival,
            "Estimated arrival is after the order due date.",
        )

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
            demand_quantity = max(0, product.demand_quantity)
            covered = min(demand_quantity, available)
            coverage.append(
                InventoryCoverage(
                    product_name=product.product_name,
                    demand_quantity=demand_quantity,
                    available_quantity=available,
                    covered_quantity=covered,
                    shortage_quantity=demand_quantity - covered,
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
            if supplier.unit_price is not None and supplier.unit_price >= 0
        ]
        leads = [
            supplier.lead_time
            for supplier in suppliers
            if supplier.lead_time is not None and supplier.lead_time >= 0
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
        reliability = (
            _clamp(supplier.reliability_score / 100.0)
            if supplier.reliability_score is not None
            else None
        )
        capacity = (
            _clamp((supplier.capacity or 0) / shortage_quantity)
            if shortage_quantity > 0
            else 1.0
        )
        price = DisruptionAnalysisService._relative_score(
            supplier.unit_price, min_price
        )
        lead_time = DisruptionAnalysisService._relative_score(
            supplier.lead_time, min_lead_time
        )
        return DisruptionAnalysisService._compose_score(
            compatibility,
            capacity,
            reliability,
            price,
            lead_time,
        )

    @staticmethod
    def _relative_score(
        value: Optional[float], best_value: Optional[float]
    ) -> Optional[float]:
        """Score a lower-is-better metric without treating zero as missing."""
        if value is None or value < 0 or best_value is None:
            return None
        if best_value == 0:
            return 1.0 if value == 0 else 0.0
        return _clamp(best_value / value)

    @staticmethod
    def _compose_score(
        compatibility: float,
        capacity: float,
        reliability: Optional[float],
        unit_price: Optional[float],
        lead_time: Optional[float],
    ) -> Tuple[ScoreBreakdown, float]:
        components = {
            "product_compatibility": compatibility,
            "capacity": capacity,
            "reliability": reliability,
            "unit_price": unit_price,
            "lead_time": lead_time,
        }
        missing_components = [
            name for name, value in components.items() if value is None
        ]
        scored_weight = sum(
            SCORING_WEIGHTS[name]
            for name, value in components.items()
            if value is not None
        )
        total = 100.0 * sum(
            value * SCORING_WEIGHTS[name]
            for name, value in components.items()
            if value is not None
        )
        breakdown = ScoreBreakdown(
            product_compatibility=round(compatibility, 4),
            capacity=round(capacity, 4),
            reliability=(
                round(reliability, 4)
                if reliability is not None
                else None
            ),
            unit_price=(
                round(unit_price, 4) if unit_price is not None else None
            ),
            lead_time=(
                round(lead_time, 4) if lead_time is not None else None
            ),
            weights=dict(SCORING_WEIGHTS),
            scored_weight=round(scored_weight, 4),
            missing_components=missing_components,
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
                    entry[0].reliability_score is None,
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
        self,
        coverage: List[InventoryCoverage],
        rankings: List[ProductRanking],
    ) -> List[AlternativeSupplier]:
        """Aggregate per-product scores without comparing raw product prices."""
        shortage_by_product = {
            item.product_name: item.shortage_quantity
            for item in coverage
            if item.shortage_quantity > 0
        }
        if not shortage_by_product:
            return []

        candidates_by_supplier: Dict[
            int, Dict[str, RankedAlternative]
        ] = {}
        for ranking in rankings:
            for candidate in ranking.candidates:
                candidates_by_supplier.setdefault(
                    candidate.supplier_id, {}
                )[ranking.product_name] = candidate

        alternatives: List[AlternativeSupplier] = []
        for product_candidates in candidates_by_supplier.values():
            compatible_products = sorted(product_candidates)
            compatible_shortage = sum(
                shortage_by_product[product_name]
                for product_name in compatible_products
            )
            representative = product_candidates[compatible_products[0]]
            capacity = representative.capacity
            capacity_score = _clamp(capacity / compatible_shortage)
            reliability = (
                _clamp(representative.reliability_score / 100.0)
                if representative.reliability_score is not None
                else None
            )
            unit_price_score = self._weighted_product_component(
                [
                    (
                        product_candidates[product_name]
                        .score_breakdown.unit_price,
                        shortage_by_product[product_name],
                    )
                    for product_name in compatible_products
                ]
            )
            lead_time_score = self._weighted_product_component(
                [
                    (
                        product_candidates[product_name]
                        .score_breakdown.lead_time,
                        shortage_by_product[product_name],
                    )
                    for product_name in compatible_products
                ]
            )
            breakdown, total = self._compose_score(
                1.0,
                capacity_score,
                reliability,
                unit_price_score,
                lead_time_score,
            )
            warnings: List[str] = []
            if capacity < compatible_shortage:
                warnings.append(
                    "Capacity "
                    f"{capacity} is below the compatible shortage "
                    f"{compatible_shortage}."
                )
            if unit_price_score is None:
                warnings.append(
                    "Unit-price ranking data is missing for at least one "
                    "compatible product."
                )
            if lead_time_score is None:
                warnings.append(
                    "Lead-time ranking data is missing for at least one "
                    "compatible product."
                )
            alternatives.append(
                AlternativeSupplier(
                    supplier_id=representative.supplier_id,
                    supplier_code=representative.supplier_code,
                    name=representative.name,
                    reliability_score=representative.reliability_score,
                    capacity=capacity,
                    unit_price=representative.unit_price,
                    lead_time=representative.lead_time,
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
                alternative.reliability_score is None,
                -(alternative.reliability_score or 0),
                -alternative.capacity,
                alternative.supplier_code or "",
            )
        )
        return alternatives

    @staticmethod
    def _weighted_product_component(
        values: List[Tuple[Optional[float], int]],
    ) -> Optional[float]:
        """Aggregate normalized component scores by each product's shortage."""
        if not values or any(value is None for value, _ in values):
            return None
        total_shortage = sum(shortage for _, shortage in values)
        if total_shortage <= 0:
            return None
        return sum(
            value * shortage
            for value, shortage in values
            if value is not None
        ) / total_shortage

    # ------------------------------------------------------------------
    # Recovery plan
    # ------------------------------------------------------------------
    def _build_recovery_plan(
        self,
        coverage: List[InventoryCoverage],
        rankings: List[ProductRanking],
        orders: List[Order],
        analysis_timestamp: datetime,
    ) -> RecoveryPlan:
        """Allocate shared stock and supplier capacity to individual orders."""
        if not coverage:
            return RecoveryPlan(
                status="no_action_required",
                on_time_coverage_status="not_applicable",
                summary="No open customer orders depend on this supplier.",
                allocations=[],
                order_allocations=[],
                analysis_timestamp=analysis_timestamp,
                on_time_allocated_quantity=0,
                late_allocated_quantity=0,
                unknown_feasibility_quantity=0,
                total_estimated_cost=0.0,
                cost_estimate_complete=True,
                uncovered_shortages=[],
                actions=["No recovery action is required."],
            )

        active_shortages = [
            item for item in coverage if item.shortage_quantity > 0
        ]
        rankings_by_product = {
            ranking.product_name: ranking for ranking in rankings
        }
        remaining_inventory = {
            item.product_name: item.covered_quantity for item in coverage
        }
        remaining_shortage = {
            item.product_name: item.shortage_quantity for item in coverage
        }
        remaining_capacity: Dict[int, int] = {}
        for ranking in rankings:
            for candidate in ranking.candidates:
                remaining_capacity.setdefault(
                    candidate.supplier_id, candidate.capacity
                )

        order_allocations: List[OrderRecoveryBreakdown] = []
        allocated_by_supplier_product: Dict[Tuple[str, int], int] = {}
        allocated_status_by_supplier_product: Dict[
            Tuple[str, int, str], int
        ] = {}
        unresolved_by_product: Dict[str, int] = {}

        for order in sorted(orders, key=self._order_allocation_sort_key):
            stock = remaining_inventory.get(order.product_name, 0)
            order_quantity = self._recovery_quantity(order)
            inventory_quantity = min(order_quantity, stock)
            remaining_inventory[order.product_name] = stock - inventory_quantity
            order_remaining = order_quantity - inventory_quantity
            alternative_allocations: List[OrderSupplierAllocation] = []
            on_time_allocated_quantity = 0
            late_allocated_quantity = 0
            unknown_feasibility_quantity = 0
            ranking = rankings_by_product.get(order.product_name)
            candidates = ranking.candidates if ranking is not None else []

            for candidate in candidates:
                supplier_capacity = remaining_capacity.get(
                    candidate.supplier_id, 0
                )
                product_shortage = remaining_shortage.get(
                    order.product_name, 0
                )
                if order_remaining <= 0:
                    break
                if supplier_capacity <= 0 or product_shortage <= 0:
                    continue

                quantity = min(
                    order_remaining,
                    supplier_capacity,
                    product_shortage,
                )
                if quantity <= 0:
                    continue
                feasibility_status, estimated_arrival, feasibility_reason = (
                    self._delivery_feasibility(
                        order,
                        candidate.lead_time,
                        analysis_timestamp,
                    )
                )
                alternative_allocations.append(
                    OrderSupplierAllocation(
                        supplier_id=candidate.supplier_id,
                        supplier_code=candidate.supplier_code,
                        supplier_name=candidate.name,
                        quantity=quantity,
                        unit_price=candidate.unit_price,
                        lead_time=candidate.lead_time,
                        feasibility_status=feasibility_status,
                        estimated_arrival_date=estimated_arrival,
                        feasibility_reason=feasibility_reason,
                    )
                )
                status_key = (
                    order.product_name,
                    candidate.supplier_id,
                    feasibility_status,
                )
                allocated_status_by_supplier_product[status_key] = (
                    allocated_status_by_supplier_product.get(status_key, 0)
                    + quantity
                )
                if feasibility_status == "feasible":
                    on_time_allocated_quantity += quantity
                elif feasibility_status == "infeasible":
                    late_allocated_quantity += quantity
                else:
                    unknown_feasibility_quantity += quantity
                remaining_capacity[candidate.supplier_id] = (
                    supplier_capacity - quantity
                )
                remaining_shortage[order.product_name] = (
                    product_shortage - quantity
                )
                allocated_key = (order.product_name, candidate.supplier_id)
                allocated_by_supplier_product[allocated_key] = (
                    allocated_by_supplier_product.get(allocated_key, 0)
                    + quantity
                )
                order_remaining -= quantity

            unresolved_by_product[order.product_name] = (
                unresolved_by_product.get(order.product_name, 0)
                + order_remaining
            )
            order_allocations.append(
                OrderRecoveryBreakdown(
                    order_id=order.id,
                    product_name=order.product_name,
                    priority=order.priority,
                    due_date=order.due_date,
                    quantity=order_quantity,
                    inventory_covered_quantity=inventory_quantity,
                    alternative_allocations=alternative_allocations,
                    unresolved_quantity=order_remaining,
                    on_time_allocated_quantity=on_time_allocated_quantity,
                    late_allocated_quantity=late_allocated_quantity,
                    unknown_feasibility_quantity=unknown_feasibility_quantity,
                )
            )

        allocations: List[RecoveryAllocation] = []
        for ranking in rankings:
            for candidate in ranking.candidates:
                quantity = allocated_by_supplier_product.get(
                    (ranking.product_name, candidate.supplier_id), 0
                )
                if quantity <= 0:
                    continue
                estimated_cost = (
                    round(quantity * candidate.unit_price, 2)
                    if candidate.unit_price is not None
                    else None
                )
                allocations.append(
                    RecoveryAllocation(
                        product_name=ranking.product_name,
                        supplier_id=candidate.supplier_id,
                        supplier_code=candidate.supplier_code,
                        supplier_name=candidate.name,
                        quantity=quantity,
                        unit_price=candidate.unit_price,
                        lead_time=candidate.lead_time,
                        estimated_cost=estimated_cost,
                        on_time_allocated_quantity=allocated_status_by_supplier_product.get(
                            (ranking.product_name, candidate.supplier_id, "feasible"),
                            0,
                        ),
                        late_allocated_quantity=allocated_status_by_supplier_product.get(
                            (ranking.product_name, candidate.supplier_id, "infeasible"),
                            0,
                        ),
                        unknown_feasibility_quantity=allocated_status_by_supplier_product.get(
                            (ranking.product_name, candidate.supplier_id, "unknown"),
                            0,
                        ),
                    )
                )

        uncovered: List[UncoveredShortage] = []
        for item in active_shortages:
            quantity = unresolved_by_product.get(item.product_name, 0)
            if quantity > 0:
                ranking = rankings_by_product.get(item.product_name)
                candidates = ranking.candidates if ranking is not None else []
                reason = (
                    "No compatible alternative supplier available."
                    if not candidates
                    else "Available alternative supplier capacity is insufficient."
                )
                uncovered.append(
                    UncoveredShortage(
                        product_name=item.product_name,
                        quantity=quantity,
                        reason=reason,
                    )
                )

        total_shortage = sum(
            item.shortage_quantity for item in active_shortages
        )
        allocated_quantity = sum(allocation.quantity for allocation in allocations)
        cost_estimate_complete = not uncovered and all(
            allocation.estimated_cost is not None
            for allocation in allocations
        )
        total_cost = (
            round(
                sum(
                    allocation.estimated_cost
                    for allocation in allocations
                    if allocation.estimated_cost is not None
                ),
                2,
            )
            if cost_estimate_complete
            else None
        )
        on_time_allocated_quantity = sum(
            detail.on_time_allocated_quantity
            for detail in order_allocations
        )
        late_allocated_quantity = sum(
            detail.late_allocated_quantity
            for detail in order_allocations
        )
        unknown_feasibility_quantity = sum(
            detail.unknown_feasibility_quantity
            for detail in order_allocations
        )
        if total_shortage <= 0:
            on_time_coverage_status = "not_applicable"
        elif on_time_allocated_quantity >= total_shortage:
            on_time_coverage_status = "fully_on_time"
        elif on_time_allocated_quantity > 0:
            on_time_coverage_status = "partially_on_time"
        else:
            on_time_coverage_status = "no_on_time"

        if not active_shortages and not any(
            self._recovery_quantity(order) > 0 for order in orders
        ):
            return RecoveryPlan(
                status="no_action_required",
                on_time_coverage_status=on_time_coverage_status,
                summary="No positive-quantity affected orders require recovery.",
                allocations=[],
                order_allocations=order_allocations,
                analysis_timestamp=analysis_timestamp,
                on_time_allocated_quantity=0,
                late_allocated_quantity=0,
                unknown_feasibility_quantity=0,
                total_estimated_cost=0.0,
                cost_estimate_complete=True,
                uncovered_shortages=[],
                actions=["No recovery action is required."],
            )

        if not active_shortages:
            return RecoveryPlan(
                status="fully_covered_by_inventory",
                on_time_coverage_status=on_time_coverage_status,
                summary="Available inventory covers all affected demand.",
                allocations=[],
                order_allocations=order_allocations,
                analysis_timestamp=analysis_timestamp,
                on_time_allocated_quantity=0,
                late_allocated_quantity=0,
                unknown_feasibility_quantity=0,
                total_estimated_cost=0.0,
                cost_estimate_complete=True,
                uncovered_shortages=[],
                actions=[
                    "Reserve the required inventory for the affected orders."
                ],
            )

        if not uncovered:
            status = "fully_covered"
            summary = (
                f"All {total_shortage} shortage unit(s) are physically "
                "allocated to ranked alternative suppliers."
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
            price_description = (
                f"${allocation.unit_price:.2f}/unit"
                if allocation.unit_price is not None
                else "an unknown unit price"
            )
            lead_time_description = (
                f"{allocation.lead_time} day(s)"
                if allocation.lead_time is not None
                else "an unknown lead time"
            )
            cost_description = (
                f"${allocation.estimated_cost:.2f}"
                if allocation.estimated_cost is not None
                else "unavailable because the unit price is unknown"
            )
            actions.append(
                f"Source {allocation.quantity} unit(s) of "
                f"{allocation.product_name} from "
                f"{allocation.supplier_code or allocation.supplier_id} "
                f"({allocation.supplier_name}) at {price_description}, "
                f"lead time {lead_time_description}; estimated cost "
                f"{cost_description}."
            )
        for shortage in uncovered:
            actions.append(
                f"Escalate {shortage.quantity} unit(s) of "
                f"{shortage.product_name}: {shortage.reason}"
            )

        return RecoveryPlan(
            status=status,
            on_time_coverage_status=on_time_coverage_status,
            summary=summary,
            allocations=allocations,
            order_allocations=order_allocations,
            analysis_timestamp=analysis_timestamp,
            on_time_allocated_quantity=on_time_allocated_quantity,
            late_allocated_quantity=late_allocated_quantity,
            unknown_feasibility_quantity=unknown_feasibility_quantity,
            total_estimated_cost=total_cost,
            cost_estimate_complete=cost_estimate_complete,
            uncovered_shortages=uncovered,
            actions=actions,
        )

    @staticmethod
    def _order_allocation_sort_key(
        order: Order,
    ) -> Tuple[int, int, datetime, int]:
        """Prioritize urgent/high orders, then known due dates and order IDs."""
        priority = (order.priority or "normal").strip().lower()
        priority_rank = ORDER_PRIORITY_ORDER.get(
            priority, len(ORDER_PRIORITY_ORDER)
        )
        due_date = order.due_date
        if due_date is None:
            return (
                priority_rank,
                1,
                datetime.max.replace(tzinfo=timezone.utc),
                order.id,
            )
        normalized_due_date = (
            due_date.replace(tzinfo=timezone.utc)
            if due_date.tzinfo is None
            else due_date.astimezone(timezone.utc)
        )
        return (priority_rank, 0, normalized_due_date, order.id)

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

        invalid_quantity_orders = [
            order for order in orders if self._recovery_quantity(order) == 0
        ]
        if invalid_quantity_orders:
            invalid_order_details = ", ".join(
                f"{order.id} ({order.quantity})"
                for order in sorted(
                    invalid_quantity_orders, key=lambda item: item.id
                )
            )
            warnings.append(
                "Nonpositive order quantities were treated as zero for recovery "
                f"analysis: {invalid_order_details}."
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

        if any(
            candidate.unit_price is None
            for ranking in rankings
            for candidate in ranking.candidates
        ):
            warnings.append(
                "Some alternative suppliers have no unit-price data; their "
                "cost estimates and price scores are incomplete."
            )
        if any(
            candidate.lead_time is None
            for ranking in rankings
            for candidate in ranking.candidates
        ):
            warnings.append(
                "Some alternative suppliers have no lead-time data; their "
                "lead-time scores are incomplete."
            )

        shipped = [
            order
            for order in orders
            if (order.status or "").strip().lower() == "shipped"
        ]
        if shipped:
            warnings.append(
                f"{len(shipped)} affected order(s) are already shipped; confirm "
                "whether recovery is still required."
            )

        if any(item.shortage_quantity > 0 for item in coverage):
            warnings.append(
                "Disruption allocations use gross declared supplier capacity "
                "without deducting existing open-order commitments; gross "
                "capacity is not guaranteed uncommitted availability."
            )

        return warnings
