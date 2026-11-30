"""Shared FastAPI dependencies for Quantum Grid."""

from __future__ import annotations

import os
import secrets
from typing import Generator

from fastapi import Header, HTTPException, status
from sqlalchemy.orm import Session

from .database.config import get_session_local


def require_api_access_token(
    authorization: str | None = Header(default=None),
) -> None:
    """Require the configured bearer token without revealing credential details."""
    expected_token = os.getenv("API_ACCESS_TOKEN")
    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API access is not configured.",
        )

    scheme, separator, supplied_token = (authorization or "").partition(" ")
    if (
        scheme.lower() != "bearer"
        or not separator
        or not secrets.compare_digest(
            supplied_token.strip().encode("utf-8"),
            expected_token.encode("utf-8"),
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a SQLAlchemy session."""
    db = get_session_local()()
    try:
        yield db
    finally:
        db.close()
