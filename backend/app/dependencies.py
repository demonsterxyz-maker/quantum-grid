"""Shared FastAPI dependencies for Quantum Grid."""

from __future__ import annotations

from typing import Generator

from sqlalchemy.orm import Session

from .database.config import get_session_local


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a SQLAlchemy session."""
    db = get_session_local()()
    try:
        yield db
    finally:
        db.close()
