"""Database configuration module for Quantum Grid."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import declarative_base, sessionmaker

# backend/ directory: this file lives at backend/app/database/config.py
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_DATA_DIR = _BACKEND_DIR / "data"
_DEFAULT_DATABASE_URL = f"sqlite:///{(_DATA_DIR / 'quantum_grid.db').as_posix()}"

# Load backend/.env when python-dotenv is available (optional dependency).
try:  # pragma: no cover - optional convenience
    from dotenv import load_dotenv

    load_dotenv(_BACKEND_DIR / ".env")
except ImportError:  # pragma: no cover
    pass


# Single declarative base shared by every model.
Base = declarative_base()
metadata = Base.metadata

_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None


def get_database_url() -> str:
    """Return the configured database URL."""
    return os.getenv("DATABASE_URL", _DEFAULT_DATABASE_URL)


def _ensure_sqlite_directory(url: str) -> None:
    """Create the parent directory for file-based SQLite databases."""
    try:
        database = make_url(url).database
    except Exception:
        return
    if not database or database == ":memory:":
        return
    Path(database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def _set_sqlite_foreign_keys(
    dbapi_connection: sqlite3.Connection,
    _connection_record: object,
) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def get_engine() -> Engine:
    """Return the process-wide SQLAlchemy engine (created lazily)."""
    global _engine
    if _engine is None:
        url = get_database_url()
        _ensure_sqlite_directory(url)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=connect_args)
    return _engine


def get_session_local() -> sessionmaker:
    """Return the process-wide session factory (created lazily)."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=get_engine(),
        )
    return _SessionLocal


def _apply_sqlite_migrations(engine: Engine) -> None:
    """Add Phase 2 columns to a pre-existing SQLite database.

    ``create_all`` does not alter existing tables, so databases created before
    the supplier/product relationships existed need additive migrations. SQLite
    cannot add foreign-key constraints with ``ALTER TABLE``, but the integer
    columns are sufficient for the ORM relationships.
    """
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    with engine.begin() as connection:
        if "suppliers" in table_names:
            columns = {column["name"] for column in inspector.get_columns("suppliers")}
            if "supplier_code" not in columns:
                connection.execute(
                    text("ALTER TABLE suppliers ADD COLUMN supplier_code VARCHAR")
                )
                connection.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS "
                        "ix_suppliers_supplier_code ON suppliers (supplier_code)"
                    )
                )

        if "orders" in table_names:
            columns = {column["name"] for column in inspector.get_columns("orders")}
            if "supplier_id" not in columns:
                connection.execute(
                    text("ALTER TABLE orders ADD COLUMN supplier_id INTEGER")
                )
                connection.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS "
                        "ix_orders_supplier_id ON orders (supplier_id)"
                    )
                )


def _enable_sqlite_foreign_keys(engine: Engine) -> None:
    """Enable SQLite foreign-key checks for existing and future connections."""
    if engine.dialect.name != "sqlite":
        return

    if not event.contains(engine, "connect", _set_sqlite_foreign_keys):
        event.listen(engine, "connect", _set_sqlite_foreign_keys)
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")


def init_db(engine: Optional[Engine] = None) -> None:
    """Create every table registered on ``Base.metadata`` if missing.

    The models are imported lazily so their table definitions are registered
    before ``create_all`` runs, avoiding a circular import at module load time.
    """
    from .. import models  # noqa: F401  # ensure models are registered
    from ..agents import models as agent_models  # noqa: F401

    target_engine = engine or get_engine()
    _enable_sqlite_foreign_keys(target_engine)
    Base.metadata.create_all(bind=target_engine, checkfirst=True)
    _apply_sqlite_migrations(target_engine)


__all__ = [
    "Base",
    "metadata",
    "init_db",
    "get_engine",
    "get_session_local",
    "get_database_url",
]
