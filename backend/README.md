# Quantum Grid - Autonomous Supply-Chain Intelligence

Backend foundation for the QUANTUM GRID system, providing supply-chain intelligence APIs.

## Overview

This project provides a RESTful API backend for supply-chain management, including:
- Supplier management
- Inventory tracking
- Order processing
- Supplier disruption analysis and recovery recommendations

## Installation

1. Clone the repository and open PowerShell in the project root (the directory
   containing `backend/` and `frontend/`).
2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
3. Install backend dependencies:
   ```powershell
   python -m pip install -r backend\requirements.txt
   ```
4. Create the backend environment file:
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```
Set `API_ACCESS_TOKEN` to a cryptographically random value. Use the same
value in `backend/.env` and `frontend/.env.local`; the frontend uses it only
on the server to establish a short-lived, HTTP-only access session and
forward authenticated API requests. Do not commit either local environment
file. To create a token locally, run:
```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

For frontend development, create the environment file:
```powershell
Copy-Item frontend\.env.example frontend\.env.local
```
Set `API_ACCESS_TOKEN` to the same value as the backend, and set
`BACKEND_API_URL` to the backend origin. The local default is
`http://127.0.0.1:8000`.

Install and start the frontend from its directory:
```powershell
Set-Location frontend
pnpm install --frozen-lockfile
pnpm dev
```
The frontend is served at `http://localhost:3000`.

The SQLite database file and its tables are created automatically on first
startup (or by the test fixture), so no manual initialization step is needed.
With the example configuration, the database is stored at
`backend/data/quantum_grid.db` when running from the project root. If
`DATABASE_URL` is unset, the application uses the same path resolved from the
backend source directory. Startup creates missing tables and seeds reference
data in empty tables. It does not erase existing records, but it may add
missing supplier-product mappings or backfill legacy supplier codes and
unassigned order supplier IDs. API reads and disruption-analysis requests do
not perform this startup seeding or backfill.

All `/api/v1` business and agent routes require a bearer token. The frontend
sign-in keeps the shared token in an HTTP-only, same-site cookie and the
server-side API proxy forwards it to FastAPI. Only the root and health
endpoints remain public.

## Startup

Run from the project root (the directory containing `backend/`):
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

The API will be available at `http://127.0.0.1:8000` (interactive docs at `/docs`).

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Project information |
| `GET` | `/health` | Backend and database health check |
| `GET` | `/api/v1/suppliers` | List all suppliers |
| `POST` | `/api/v1/suppliers` | Create a supplier |
| `GET` | `/api/v1/suppliers/{supplier_id}` | Get one supplier |
| `PATCH` | `/api/v1/suppliers/{supplier_id}` | Update a supplier |
| `DELETE` | `/api/v1/suppliers/{supplier_id}` | Delete a supplier without deleting its orders |
| `GET` | `/api/v1/inventory` | List all inventory items |
| `POST` | `/api/v1/inventory` | Create an inventory item |
| `PATCH` | `/api/v1/inventory/{inventory_id}` | Update stock or reorder threshold |
| `GET` | `/api/v1/inventory/low-stock` | List items below reorder threshold |
| `GET` | `/api/v1/orders` | List all orders |
| `POST` | `/api/v1/orders` | Create an order |
| `GET` | `/api/v1/orders/{order_id}` | Get one order |
| `PATCH` | `/api/v1/orders/{order_id}` | Update an order's status |
| `PATCH` | `/api/v1/orders/{order_id}/status` | Update an order's status (alias) |
| `POST` | `/api/v1/disruptions/analyze` | Analyse a supplier disruption and recommend recovery |
| `GET` | `/api/v1/disruptions/history` | List saved analyses (`limit` 1-500; default 100) |
| `GET` | `/api/v1/disruptions/history/{record_id}` | Get one saved analysis |
| `GET` | `/api/v1/agent/status` | Report agent readiness and safety policy |
| `POST` | `/api/v1/agent/analyze` | Run and persist one read-only agent analysis cycle |
| `GET` | `/api/v1/agent/reports` | List agent reports (`limit` 1-500; default 50; supports `offset`) |
| `GET` | `/api/v1/agent/reports/{report_id}` | Get one complete agent report |
| `GET` | `/api/v1/agent/decisions` | List pending-review recommendations (`limit` 1-500; default 50; supports `offset`) |
| `GET` | `/api/v1/agent/decisions/{decision_id}` | Get one recommendation decision |
| `GET` | `/api/v1/agent/plans` | List stored recovery plans (`limit` 1-500; default 50; supports `offset`) |
| `GET` | `/api/v1/agent/plans/{plan_id}` | Get one pending-review recovery plan |

Supplier codes are unique when provided. Supplier creation and updates accept
`name`, `supplier_code`, `location`, `reliability_score` (0-100), `capacity`,
`unit_price`, `lead_time`, and `availability_status`. Duplicate codes return
HTTP `409`; missing resource IDs return `404`. An omitted `unit_price` or
`lead_time` remains unknown (`null`); enter `0` explicitly for a known free
price or immediate lead time.

Inventory changes accept `available_quantity` and `reorder_threshold` as
non-negative integers. The low-stock endpoint returns items where
`available_quantity < reorder_threshold` (an exact match is not considered
low stock).

Orders require a non-empty `product_name` and positive `quantity`. They may
optionally specify an existing `supplier_id` or `supplier_code` (not both).
Order creation accepts `urgent`, `high`, `normal`, or `low` priority and
defaults to `normal`.
`due_date` is optional; an omitted or explicit `null` value remains unknown and
does not receive an inferred customer deadline. For this field, timezone-aware
values are normalized to UTC before persistence, and naive values are
interpreted as UTC for compatibility. Older SQLite rows whose offsets were
already discarded cannot have their original instants reconstructed; those
naive values are read as UTC. This normalization applies only to order due
dates.
The lifecycle status can be `pending`, `processing`, `shipped`, `delivered`,
or `cancelled`; status updates accept `{"status": "..."}`.
Allowed transitions are `pending` to `processing` or `cancelled`,
`processing` to `shipped` or `cancelled`, and `shipped` to `delivered`.
`delivered` and `cancelled` are terminal. Repeating the current status is
allowed; disallowed transitions return HTTP `422`.

The disruption analysis endpoint performs a non-destructive simulation: it
calculates affected open orders, inventory coverage, shortages, alternatives,
recovery allocations, and risk warnings without changing supplier status,
inventory quantities, or orders. Each successful analysis is saved as an
immutable response snapshot and can be retrieved from the history endpoints.

## Autonomous Agent Engine

The recommendation-only agent runs a bounded monitor/investigate/reason/plan
cycle using the existing disruption analysis service and supplier rankings.
It detects unavailable suppliers, low stock, overdue or unassigned open orders,
and supplier disruptions; it persists the evidence, review decisions, and a
recovery plan. The output is deterministic and rule-based, not machine
learning.
If any monitor collection reaches its configured row limit, the cycle marks
the report `scope_limited` and skips disruption investigations rather than
calling the existing analyzer on data outside that bounded snapshot.
Recovery plans are also capped at 250 proposed actions; omitted work is
reported as a scope risk rather than silently treated as a complete plan.

Call `POST /api/v1/agent/analyze` with no request body to run a cycle. The
response includes affected suppliers, products and orders, investigation
evidence, risks, pending-review recommendations, estimated costs, and the
recovery plan. Known open-order commitments are shown as context but are not
deducted from gross declared supplier capacity. This is not guaranteed
uncommitted availability. `GET /api/v1/agent/status`
reports `execution_enabled: false`, `permitted_actions: "none"`, and
`authorization_gate: "disabled"`.

The agent never changes supplier availability, inventory, or orders.
Recommendations remain `pending_review`; this version intentionally provides
no approval, execution, or executed-action observation endpoint. Reports,
decisions, and plans are retained in separate audit tables and can be retrieved
through the agent history endpoints above. List endpoints support `limit`
(1-500) and `offset` (0 or greater).

## Disruption Analysis Engine

`POST /api/v1/disruptions/analyze` accepts a supplier code (or numeric id) and
returns the affected orders, inventory coverage, shortages, ranked alternative
suppliers, a recovery plan, and risks/warnings.

### Request

```bash
curl -X POST http://127.0.0.1:8000/api/v1/disruptions/analyze \
  -H "Content-Type: application/json" \
  -d '{"supplier_id": "SUP-002"}'
```

```json
{
  "supplier_id": "SUP-002"
}
```

Unknown suppliers return HTTP `404`.

### Example response

The example below is the real response for `SUP-002` (Beta Distribution Ltd)
with the seeded data: 100 Battery Cells are ordered, inventory covers 45, and
Delta Freight Systems (SUP-004) can cover the remaining 55.

```json
{
  "disrupted_supplier": {
    "id": 2,
    "supplier_code": "SUP-002",
    "name": "Beta Distribution Ltd",
    "location": "New York, NY",
    "reliability_score": 88,
    "capacity": 3500,
    "unit_price": 14.2,
    "lead_time": 5,
    "availability_status": "active"
  },
  "affected_orders": [
    {
      "id": 2,
      "product_name": "Cryogenic Coolers",
      "quantity": 30,
      "destination": "New York, NY",
      "priority": "normal",
      "status": "pending",
      "due_date": null
    },
    {
      "id": 4,
      "product_name": "Battery Cells",
      "quantity": 100,
      "destination": "Chicago, IL",
      "priority": "high",
      "status": "pending",
      "due_date": null
    }
  ],
  "affected_products": [
    {"product_name": "Battery Cells", "demand_quantity": 100, "order_count": 1},
    {"product_name": "Cryogenic Coolers", "demand_quantity": 30, "order_count": 1}
  ],
  "inventory_coverage": [
    {
      "product_name": "Battery Cells",
      "demand_quantity": 100,
      "available_quantity": 45,
      "covered_quantity": 45,
      "shortage_quantity": 55
    },
    {
      "product_name": "Cryogenic Coolers",
      "demand_quantity": 30,
      "available_quantity": 30,
      "covered_quantity": 30,
      "shortage_quantity": 0
    }
  ],
  "shortage_quantities": {"Battery Cells": 55, "Cryogenic Coolers": 0},
  "alternative_suppliers": [
    {
      "supplier_id": 4,
      "supplier_code": "SUP-004",
      "name": "Delta Freight Systems",
      "reliability_score": 85,
      "capacity": 4200,
      "unit_price": 15.1,
      "lead_time": 7,
      "compatible_products": ["Battery Cells"],
      "compatible_shortage_quantity": 55,
      "can_cover_shortage": true,
      "score": 95.5,
      "score_breakdown": {
        "product_compatibility": 1.0,
        "capacity": 1.0,
        "reliability": 0.85,
        "unit_price": 1.0,
        "lead_time": 1.0,
        "weights": {
          "product_compatibility": 0.1,
          "capacity": 0.25,
          "reliability": 0.3,
          "unit_price": 0.2,
          "lead_time": 0.15
        },
        "scored_weight": 1.0,
        "missing_components": []
      },
      "warnings": []
    }
  ],
  "alternative_rankings": [
    {
      "product_name": "Battery Cells",
      "shortage_quantity": 55,
      "candidates": [
        {
          "rank": 1,
          "supplier_id": 4,
          "supplier_code": "SUP-004",
          "name": "Delta Freight Systems",
          "reliability_score": 85,
          "capacity": 4200,
          "unit_price": 15.1,
          "lead_time": 7,
          "can_cover_shortage": true,
          "capacity_shortfall": 0,
          "score": 95.5,
          "score_breakdown": {
            "product_compatibility": 1.0,
            "capacity": 1.0,
            "reliability": 0.85,
            "unit_price": 1.0,
            "lead_time": 1.0,
            "weights": {
              "product_compatibility": 0.1,
              "capacity": 0.25,
              "reliability": 0.3,
              "unit_price": 0.2,
              "lead_time": 0.15
            },
            "scored_weight": 1.0,
            "missing_components": []
          }
        }
      ]
    }
  ],
  "recommended_recovery_plan": {
    "status": "fully_covered",
    "summary": "All 55 unit(s) of shortage can be covered by ranked alternative suppliers.",
    "allocations": [
      {
        "product_name": "Battery Cells",
        "supplier_id": 4,
        "supplier_code": "SUP-004",
        "supplier_name": "Delta Freight Systems",
        "quantity": 55,
        "unit_price": 15.1,
        "lead_time": 7,
        "estimated_cost": 830.5
      }
    ],
    "total_estimated_cost": 830.5,
    "cost_estimate_complete": true,
    "uncovered_shortages": [],
    "actions": [
      "Source 55 unit(s) of Battery Cells from SUP-004 (Delta Freight Systems) at $15.10/unit, lead time 7 day(s); estimated cost $830.50."
    ]
  },
  "risks_and_warnings": [
    "1 affected order(s) have high or urgent priority.",
    "Inventory shortfall for Battery Cells: demand 100, covered 45, shortage 55.",
    "Disruption allocations use gross declared supplier capacity without deducting existing open-order commitments; gross capacity is not guaranteed uncommitted availability."
  ],
  "analysis_timestamp": "2026-11-28T03:37:41.194566Z"
}
```

### Ranking and recovery logic

Alternatives are filtered by product compatibility and `active` status, then
scored 0-100 with fixed weights:

```
score = 100 * (
    0.10 * product_compatibility +
    0.25 * capacity +
    0.30 * reliability +
    0.20 * unit_price +
    0.15 * lead_time
)
```

- `capacity = min(supplier.capacity / shortage, 1)`
- `reliability = reliability_score / 100`
- For price and lead time, a candidate's score is the best non-negative
  candidate value divided by its value, clamped to `0..1`. If the best value
  is zero, zero-valued candidates score `1` and positive values score `0`.
- A missing reliability score, price, or lead time remains unknown: its score
  component is `null` and contributes no points. Scores are not renormalized;
  `scored_weight` and `missing_components` in `score_breakdown` show how much
  of the fixed-weight score was actually evaluated. A score with incomplete
  evidence is not directly equivalent or comparable to a fully evidenced score
  because missing components contribute zero rather than redistributing their
  weights.

New supplier records with an omitted reliability score keep it `null`. Existing
records stored as zero are preserved and treated as an explicit zero because
the database cannot distinguish a prior defaulted value from a genuinely
recorded zero.

Per-product rankings normalize price and lead time only against candidates for
that product. The overall supplier ranking aggregates those normalized
components weighted by each compatible product's shortage, and compares
capacity against the supplier's combined compatible shortage; it does not
compare raw prices across different products. Shortages are allocated
greedily to the highest-ranked compatible suppliers, sharing each supplier's
capacity across all products in the analysis.

An allocation with an unknown unit price has `estimated_cost: null`; the plan's
`total_estimated_cost` is also `null` unless all shortages are covered and
every allocation has a known price. `cost_estimate_complete` reports whether
that total is complete. Plan status is one of `no_action_required`,
`fully_covered_by_inventory`, `fully_covered`, `partially_covered`, or
`no_solution`.

Supplier `capacity` is treated as gross declared planning capacity by both
disruption recovery and agent recommendations. A shared ledger prevents the
recommended allocations in one analysis or plan from exceeding that gross
amount. Known open-order commitments are visible in agent recommendation
evidence but are not deducted; external commitments and time-phased capacity
are not modeled. Gross declared capacity is not guaranteed uncommitted
availability.

Each recovery plan also includes `order_allocations`, a per-order breakdown of
requested quantity, inventory coverage, alternative-supplier quantities, and
unresolved quantity. Inventory is assigned before alternative capacity.
Allocations are ordered by urgent, high, normal, then low priority; known due
dates sort earliest first within a priority, missing dates follow known dates,
and order ID breaks remaining ties. The existing product-level `allocations`
and `uncovered_shortages` remain available and aggregate these order details.
Nonpositive quantities found in legacy order records are treated as zero for
recovery allocation and reported in `risks_and_warnings`; `affected_orders`
continues to show the stored quantity.
Each alternative-supplier allocation includes
`feasibility_status`, `estimated_arrival_date`, and `feasibility_reason`.
`feasible` means that calendar-day lead time estimates arrival at or before
the due date; `infeasible` means the arrival is late or the order is already
overdue; `unknown` means the due date or lead time is missing or invalid.
Naive datetimes are treated as UTC and aware datetimes are converted to UTC.
One analysis timestamp is reused for all calculations. Lead time is interpreted
as calendar days, and estimated arrivals are feasibility estimates, not
guaranteed delivery dates.

Recovery plans distinguish total alternative allocation from
`on_time_allocated_quantity`, `late_allocated_quantity`, and
`unknown_feasibility_quantity`. These quantities are additive views of the
allocated recovery; inventory coverage remains separate and unresolved
quantities are not counted as on-time recovery. The existing `status` describes
physical quantity coverage: `fully_covered` means inventory and supplier
allocations cover the shortage, regardless of arrival timing. The additive
`on_time_coverage_status` reports `fully_on_time`, `partially_on_time`,
`no_on_time`, or `not_applicable` based only on supplier allocations versus the
remaining supplier shortage; legacy snapshots without this field default to
`unknown`. Inventory is not treated as a supplier delivery.

### Data model additions

- `suppliers.supplier_code` — stable code such as `SUP-001`.
- `supplier_products` — which products each supplier can supply.
- `orders.supplier_id` — the supplier responsible for an order.
- `disruption_analysis_records` — immutable analysis snapshots, including
  supplier identifiers, timestamp, and the complete response payload.

Seeding is idempotent and backfills codes, product mappings, and order-supplier
assignments for databases created before Phase 2.

### Current limitations

- Gross declared capacity does not account for external commitments or
  time-phased availability; known open-order commitments are informational and
  are not deducted from recovery recommendations.
- Product compatibility is matched by product name, not a separate products
  table.
- Analysis is single-period; it does not model time-phased inventory or
  production schedules.
- Scoring is deterministic and rule-based (no LLM or external service).

## Testing

Run the test suite from the project root:
```bash
python -m pytest -v backend/tests
```

## Project Structure

```
backend/
├── .env.example       # Environment variables
├── .gitignore         # Git ignore rules
├── requirements.txt   # Python dependencies
├── README.md          # This file
├── __init__.py        # Backend package marker
├── app/
│   ├── __init__.py    # Application package marker
│   ├── main.py        # FastAPI app and endpoints
│   ├── models.py      # Supplier, SupplierProduct, Inventory, Order, analysis history
│   ├── schemas.py     # Pydantic request/response schemas
│   ├── dependencies.py # Shared database-session dependency
│   ├── agents/        # Read-only agent engine, API, and audit models
│   ├── database/
│   │   ├── __init__.py
│   │   └── config.py  # Engine, session factory, Base, init_db, migrations
│   └── services/      # Business services
│       ├── __init__.py
│       ├── supplier_service.py
│       ├── supplier_product_service.py
│       ├── inventory_service.py
│       ├── order_service.py
│       ├── seed_service.py
│       ├── disruption_service.py
│       └── disruption_history_service.py
├── tests/             # Test suite
│   ├── __init__.py
│   ├── conftest.py    # Database and seeding fixtures
│   ├── test_health.py # Existing endpoint and seeding tests
│   ├── test_disruptions.py # Disruption analysis tests
│   ├── test_management_api.py # CRUD, inventory, order, and history API tests
│   └── test_agent_api.py # Agent safety, persistence, and non-mutation tests
└── data/              # SQLite database directory (created automatically)
```

## License

Proprietary - QUANTUM GRID