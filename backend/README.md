# Quantum Grid - Autonomous Supply-Chain Intelligence

Backend foundation for the QUANTUM GRID system, providing supply-chain intelligence APIs.

## Overview

This project provides a RESTful API backend for supply-chain management, including:
- Supplier management
- Inventory tracking
- Order processing
- Supplier disruption analysis and recovery recommendations

## Installation

1. Clone the repository and navigate to the project directory
2. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   . .venv/Scripts/activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Copy the environment file and configure:
   ```bash
   copy .env.example .env
   # Edit .env as needed
   ```
The SQLite database file and its tables are created automatically on first
startup (or by the test fixture), so no manual initialization step is needed.

## Startup

Run from the project root (the directory containing `backend/`):
```bash
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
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
| `PATCH` | `/api/v1/orders/{order_id}` | Update an order's status |
| `PATCH` | `/api/v1/orders/{order_id}/status` | Update an order's status (alias) |
| `POST` | `/api/v1/disruptions/analyze` | Analyse a supplier disruption and recommend recovery |
| `GET` | `/api/v1/disruptions/history` | List saved analyses (`limit` 1-500; default 100) |
| `GET` | `/api/v1/disruptions/history/{record_id}` | Get one saved analysis |

Supplier codes are unique when provided. Supplier creation and updates accept
`name`, `supplier_code`, `location`, `reliability_score` (0-100), `capacity`,
`unit_price`, `lead_time`, and `availability_status`. Duplicate codes return
HTTP `409`; missing resource IDs return `404`.

Inventory changes accept `available_quantity` and `reorder_threshold` as
non-negative integers. The low-stock endpoint returns items where
`available_quantity < reorder_threshold` (an exact match is not considered
low stock).

Orders require a non-empty `product_name` and positive `quantity`. They may
optionally specify an existing `supplier_id` or `supplier_code` (not both).
The lifecycle status can be `pending`, `processing`, `shipped`, `delivered`,
or `cancelled`; status updates accept `{"status": "..."}`.

The disruption analysis endpoint performs a non-destructive simulation: it
calculates affected open orders, inventory coverage, shortages, alternatives,
recovery allocations, and risk warnings without changing supplier status,
inventory quantities, or orders. Each successful analysis is saved as an
immutable response snapshot and can be retrieved from the history endpoints.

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
      "due_date": "2026-12-05T03:37:32.959977"
    },
    {
      "id": 4,
      "product_name": "Battery Cells",
      "quantity": 100,
      "destination": "Chicago, IL",
      "priority": "high",
      "status": "pending",
      "due_date": "2026-12-05T03:37:32.969968"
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
        }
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
            }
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
    "uncovered_shortages": [],
    "actions": [
      "Source 55 unit(s) of Battery Cells from SUP-004 (Delta Freight Systems) at $15.10/unit, lead time 7 day(s); estimated cost $830.50."
    ]
  },
  "risks_and_warnings": [
    "1 affected order(s) have high or urgent priority.",
    "Inventory shortfall for Battery Cells: demand 100, covered 45, shortage 55.",
    "Supplier capacity is treated as available capacity; existing supplier commitments are not tracked in this version."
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
- `unit_price = lowest_candidate_price / candidate_price`
- `lead_time = lowest_candidate_lead_time / candidate_lead_time`

Each component is clamped to `0..1`. Shortages are allocated greedily to the
highest-ranked compatible suppliers, respecting each supplier's capacity.
Plan status is one of `no_action_required`, `fully_covered_by_inventory`,
`fully_covered`, `partially_covered`, or `no_solution`.

### Data model additions

- `suppliers.supplier_code` — stable code such as `SUP-001`.
- `supplier_products` — which products each supplier can supply.
- `orders.supplier_id` — the supplier responsible for an order.
- `disruption_analysis_records` — immutable analysis snapshots, including
  supplier identifiers, timestamp, and the complete response payload.

Seeding is idempotent and backfills codes, product mappings, and order-supplier
assignments for databases created before Phase 2.

### Current limitations

- Supplier capacity is treated as available capacity; committed capacity is not
  tracked.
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
│   └── test_management_api.py # CRUD, inventory, order, and history API tests
└── data/              # SQLite database directory (created automatically)
```

## License

Proprietary - QUANTUM GRID