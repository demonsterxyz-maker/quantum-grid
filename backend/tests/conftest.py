"""Pytest configuration for the Quantum Grid backend test suite."""

from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path
from typing import Generator

import pytest

TEST_API_ACCESS_TOKEN = secrets.token_urlsafe(32)


def make_authenticated_test_client(app):
    """Create a client carrying the generated, test-only access token."""
    from fastapi.testclient import TestClient

    return TestClient(
        app,
        headers={"Authorization": f"Bearer {TEST_API_ACCESS_TOKEN}"},
    )


@pytest.fixture(scope="session", autouse=True)
def setup_database() -> Generator[None, None, None]:
    """Create a temporary, seeded SQLite database for the test session.

    Tables are created by the application's own ``init_db`` and reference data
    by ``seed_all`` so tests exercise exactly the same setup as the server.
    The application database configured by the developer is never touched.
    """
    previous_database_url = os.environ.get("DATABASE_URL")
    previous_api_access_token = os.environ.get("API_ACCESS_TOKEN")
    temporary_directory = tempfile.TemporaryDirectory(
        prefix="quantum-grid-tests-"
    )
    database_path = Path(temporary_directory.name) / "quantum_grid_tests.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"
    os.environ["API_ACCESS_TOKEN"] = TEST_API_ACCESS_TOKEN
    engine = None
    try:
        from backend.app.database.config import (
            get_engine,
            get_session_local,
            init_db,
        )
        from backend.app.services.seed_service import seed_all

        engine = get_engine()
        init_db(engine)

        session = get_session_local()()
        try:
            seed_all(session)
        finally:
            session.close()

        yield
    finally:
        if engine is not None:
            engine.dispose()
        if previous_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_database_url
        if previous_api_access_token is None:
            os.environ.pop("API_ACCESS_TOKEN", None)
        else:
            os.environ["API_ACCESS_TOKEN"] = previous_api_access_token
        temporary_directory.cleanup()


@pytest.fixture()
def db_session() -> Generator:
    """Provide a SQLAlchemy session for test data setup and cleanup."""
    from backend.app.database.config import get_session_local

    session = get_session_local()()
    try:
        yield session
    finally:
        session.close()
