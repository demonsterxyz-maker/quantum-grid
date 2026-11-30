"""Main FastAPI application for Quantum Grid."""

from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy import text as sa_text
from sqlalchemy.orm import Session

from .agents.router import router as agent_router
from .database.config import get_engine, get_session_local, init_db
from .dependencies import get_db, require_api_access_token
from .models import Inventory, Order, Supplier  # noqa: F401  # register models
from .schemas import (
    DisruptionAnalysisResponse,
    DisruptionAnalyzeRequest,
    DisruptionHistoryItem,
    InventoryCreate,
    InventoryUpdate,
    OrderCreate,
    OrderStatusUpdate,
    SupplierCreate,
    SupplierUpdate,
)
from .services.disruption_service import (
    DisruptionAnalysisService,
    SupplierNotFoundError,
)
from .services.disruption_history_service import DisruptionHistoryService
from .services.inventory_service import InventoryService
from .services.order_service import (
    InvalidOrderStatusTransitionError,
    OrderService,
)
from .services.seed_service import seed_all
from .services.supplier_service import SupplierService

# Create the FastAPI app
app = FastAPI(
    title="Quantum Grid API",
    version="0.1.0",
    description="Autonomous supply-chain intelligence system - backend foundation",
)
app.include_router(agent_router)


# Initialize database on startup
@app.on_event("startup")
def on_startup() -> None:
    """Initialize database tables and seed reference data on startup."""
    init_db()
    db = get_session_local()()
    try:
        seed_all(db)
    finally:
        db.close()


# Root endpoint
@app.get("/")
def root() -> dict:
    """Return project information."""
    return {
        "name": "Quantum Grid",
        "version": "0.1.0",
        "description": "Autonomous supply-chain intelligence system",
        "docs": "/docs",
        "redoc": "/redoc",
    }


# Health endpoint
@app.get("/health")
def health_check() -> dict:
    """Check backend and database health."""
    try:
        with get_engine().connect() as connection:
            connection.execute(sa_text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=500,
            content={
                "status": "unhealthy",
                "database": "unavailable",
            },
        )

    return {
        "status": "healthy",
        "backend": "operational",
        "database": "connected",
    }


# Suppliers endpoints
@app.get(
    "/api/v1/suppliers",
    dependencies=[Depends(require_api_access_token)],
)
def list_suppliers(db: Session = Depends(get_db)) -> dict:
    """List all suppliers."""
    service = SupplierService(db)
    suppliers = service.get_all()

    return {
        "count": len(suppliers),
        "suppliers": [
            {
                "id": s.id,
                "supplier_code": s.supplier_code,
                "name": s.name,
                "location": s.location,
                "reliability_score": s.reliability_score,
                "capacity": s.capacity,
                "unit_price": s.unit_price,
                "lead_time": s.lead_time,
                "availability_status": s.availability_status,
                "products": sorted(
                    product.product_name for product in s.products
                ),
            }
            for s in suppliers
        ],
    }


@app.post(
    "/api/v1/suppliers",
    status_code=201,
    dependencies=[Depends(require_api_access_token)],
)
def create_supplier(
    payload: SupplierCreate, db: Session = Depends(get_db)
) -> dict:
    """Create a supplier."""
    try:
        supplier = SupplierService(db).create(**payload.model_dump())
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A supplier with this code already exists."
        ) from exc
    return _supplier_data(supplier)


@app.get(
    "/api/v1/suppliers/{supplier_id}",
    dependencies=[Depends(require_api_access_token)],
)
def get_supplier(supplier_id: int, db: Session = Depends(get_db)) -> dict:
    """Return one supplier."""
    supplier = SupplierService(db).get_by_id(supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    return _supplier_data(supplier)


@app.patch(
    "/api/v1/suppliers/{supplier_id}",
    dependencies=[Depends(require_api_access_token)],
)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    db: Session = Depends(get_db),
) -> dict:
    """Update supplier fields supplied in the request."""
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is None:
        raise HTTPException(status_code=422, detail="Supplier name cannot be null.")
    try:
        supplier = SupplierService(db).update(supplier_id, **changes)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A supplier with this code already exists."
        ) from exc
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found.")
    return _supplier_data(supplier)


@app.delete(
    "/api/v1/suppliers/{supplier_id}",
    dependencies=[Depends(require_api_access_token)],
)
def delete_supplier(supplier_id: int, db: Session = Depends(get_db)) -> dict:
    """Delete a supplier without deleting its orders."""
    if not SupplierService(db).delete(supplier_id):
        raise HTTPException(status_code=404, detail="Supplier not found.")
    return {"deleted": True}


# Inventory endpoints
@app.get(
    "/api/v1/inventory",
    dependencies=[Depends(require_api_access_token)],
)
def list_inventory(db: Session = Depends(get_db)) -> dict:
    """List all inventory items."""
    service = InventoryService(db)
    items = service.get_all()

    return {
        "count": len(items),
        "inventory": [_inventory_data(item) for item in items],
    }


@app.post(
    "/api/v1/inventory",
    status_code=201,
    dependencies=[Depends(require_api_access_token)],
)
def create_inventory_item(
    payload: InventoryCreate, db: Session = Depends(get_db)
) -> dict:
    """Create an inventory item."""
    item = InventoryService(db).create(**payload.model_dump())
    return _inventory_data(item)


@app.patch(
    "/api/v1/inventory/{inventory_id}",
    dependencies=[Depends(require_api_access_token)],
)
def update_inventory_item(
    inventory_id: int,
    payload: InventoryUpdate,
    db: Session = Depends(get_db),
) -> dict:
    """Update inventory levels or reorder thresholds."""
    changes = payload.model_dump(exclude_unset=True)
    if "product_name" in changes and changes["product_name"] is None:
        raise HTTPException(
            status_code=422, detail="Product name cannot be null."
        )
    if any(
        field in changes and changes[field] is None
        for field in ("available_quantity", "reorder_threshold")
    ):
        raise HTTPException(
            status_code=422, detail="Inventory quantities cannot be null."
        )
    item = InventoryService(db).update(inventory_id, **changes)
    if item is None:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    return _inventory_data(item)


@app.get(
    "/api/v1/inventory/low-stock",
    dependencies=[Depends(require_api_access_token)],
)
def list_low_stock_inventory(db: Session = Depends(get_db)) -> dict:
    """List inventory whose available quantity is below its reorder threshold."""
    service = InventoryService(db)
    items = service.check_reorder_needed()
    return {
        "count": len(items),
        "inventory": [_inventory_data(item) for item in items],
    }


# Orders endpoints
@app.get(
    "/api/v1/orders",
    dependencies=[Depends(require_api_access_token)],
)
def list_orders(db: Session = Depends(get_db)) -> dict:
    """List all orders."""
    service = OrderService(db)
    orders = service.get_all()

    return {
        "count": len(orders),
        "orders": [_order_data(order) for order in orders],
    }


@app.post(
    "/api/v1/orders",
    status_code=201,
    dependencies=[Depends(require_api_access_token)],
)
def create_order(payload: OrderCreate, db: Session = Depends(get_db)) -> dict:
    """Create an order, optionally assigning an existing supplier."""
    if payload.supplier_id is not None and payload.supplier_code is not None:
        raise HTTPException(
            status_code=422,
            detail="Provide either supplier_id or supplier_code, not both.",
        )
    service = OrderService(db)
    supplier_id = payload.supplier_id
    if payload.supplier_code is not None:
        supplier = SupplierService(db).get_by_code(payload.supplier_code)
        if supplier is None:
            raise HTTPException(status_code=404, detail="Supplier not found.")
        supplier_id = supplier.id
    elif supplier_id is not None:
        if SupplierService(db).get_by_id(supplier_id) is None:
            raise HTTPException(status_code=404, detail="Supplier not found.")

    order_data = payload.model_dump(exclude={"supplier_code"})
    order_data["supplier_id"] = supplier_id
    order = service.create(**order_data)
    return _order_data(order)


@app.get(
    "/api/v1/orders/{order_id}",
    dependencies=[Depends(require_api_access_token)],
)
def get_order(order_id: int, db: Session = Depends(get_db)) -> dict:
    """Return one order."""
    order = OrderService(db).get_by_id(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return _order_data(order)


@app.patch(
    "/api/v1/orders/{order_id}",
    dependencies=[Depends(require_api_access_token)],
)
@app.patch(
    "/api/v1/orders/{order_id}/status",
    dependencies=[Depends(require_api_access_token)],
)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    db: Session = Depends(get_db),
) -> dict:
    """Update an order's lifecycle status."""
    try:
        order = OrderService(db).update(order_id, status=payload.status)
    except InvalidOrderStatusTransitionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return _order_data(order)


# Disruption analysis endpoint
@app.post(
    "/api/v1/disruptions/analyze",
    response_model=DisruptionAnalysisResponse,
    dependencies=[Depends(require_api_access_token)],
)
def analyze_disruption(
    payload: DisruptionAnalyzeRequest,
    db: Session = Depends(get_db),
) -> DisruptionAnalysisResponse:
    """Analyse the impact of a supplier becoming unavailable."""
    service = DisruptionAnalysisService(db)
    try:
        analysis = service.analyze(payload.supplier_id)
    except SupplierNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    DisruptionHistoryService(db).create(analysis)
    return analysis


@app.get(
    "/api/v1/disruptions/history",
    response_model=list[DisruptionHistoryItem],
    dependencies=[Depends(require_api_access_token)],
)
def list_disruption_history(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[DisruptionHistoryItem]:
    """List the latest persisted disruption analyses."""
    history = DisruptionHistoryService(db)
    return [
        _history_item(record, history)
        for record in history.get_all(limit=limit)
    ]


@app.get(
    "/api/v1/disruptions/history/{record_id}",
    response_model=DisruptionHistoryItem,
    dependencies=[Depends(require_api_access_token)],
)
def get_disruption_history(
    record_id: int, db: Session = Depends(get_db)
) -> DisruptionHistoryItem:
    """Return one persisted disruption analysis."""
    history = DisruptionHistoryService(db)
    record = history.get_by_id(record_id)
    if record is None:
        raise HTTPException(
            status_code=404, detail="Disruption analysis record not found."
        )
    return _history_item(record, history)


def _supplier_data(supplier: Supplier) -> dict:
    """Serialize a supplier and its compatible products."""
    return {
        "id": supplier.id,
        "supplier_code": supplier.supplier_code,
        "name": supplier.name,
        "location": supplier.location,
        "reliability_score": supplier.reliability_score,
        "capacity": supplier.capacity,
        "unit_price": supplier.unit_price,
        "lead_time": supplier.lead_time,
        "availability_status": supplier.availability_status,
        "products": sorted(product.product_name for product in supplier.products),
    }


def _inventory_data(item: Inventory) -> dict:
    return {
        "id": item.id,
        "product_name": item.product_name,
        "available_quantity": item.available_quantity,
        "reorder_threshold": item.reorder_threshold,
    }


def _order_data(order: Order) -> dict:
    return {
        "id": order.id,
        "product_name": order.product_name,
        "quantity": order.quantity,
        "destination": order.destination,
        "priority": order.priority,
        "due_date": order.due_date.isoformat() if order.due_date else None,
        "status": order.status,
        "supplier_id": order.supplier_id,
        "supplier_code": order.supplier.supplier_code if order.supplier else None,
    }


def _history_item(record, history: DisruptionHistoryService) -> DisruptionHistoryItem:
    return DisruptionHistoryItem(
        id=record.id,
        supplier_id=record.supplier_id,
        supplier_code=record.supplier_code,
        supplier_name=record.supplier_name,
        created_at=record.created_at,
        analysis=history.deserialize(record),
    )