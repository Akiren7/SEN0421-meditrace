"""Shared pytest fixtures for API tests (A6.4) - used by the tests of all members.

``app``           fresh application with demo users (one per role); in-memory SQLite,
                  or the PostgreSQL database in ``TEST_DATABASE_URL`` (CI job
                  ``backend-postgres``), whose tables are dropped and re-created per test.
``client``        ``TestClient`` with the application started (tables, demo users).
``auth_headers``  ``auth_headers("Nurse") -> {"Authorization": "Bearer ..."}`` (logs in as
                  the demo user of that role).
``auth_clock``    fake clock of the login lockout (``auth_clock.advance(minutes=15)``).

Keys and passwords below are fixed **test-only** values; Argon2 uses fast
parameters only here (production: library defaults).
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from argon2 import PasswordHasher, Type
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.auth.service import DEMO_USERNAMES  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import make_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.storage.repository import Repository, open_repository  # noqa: E402

TEST_PASSWORD = "test-only-password"  # demo users in tests; not a real password
TEST_DATA_KEY = bytes(range(32))
TEST_INDEX_KEY = bytes(range(32, 64))
TEST_JWT_SECRET = b"test-only-jwt-secret-0123456789abcdef"
FAST_HASHER = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1, type=Type.ID)


def test_database_url() -> str:
    """``TEST_DATABASE_URL`` if set (PostgreSQL in CI), else in-memory SQLite."""
    return os.environ.get("TEST_DATABASE_URL", "").strip() or "sqlite://"


def make_test_settings(database_url: str | None = None, **overrides) -> Settings:
    """Settings with the fixed test keys and the demo users enabled."""
    values = {
        "database_url": database_url or test_database_url(),
        "data_key": TEST_DATA_KEY,
        "index_key": TEST_INDEX_KEY,
        "jwt_secret": TEST_JWT_SECRET,
        "demo_users": True,
        "demo_password": TEST_PASSWORD,
    }
    values.update(overrides)
    return Settings(**values)


def _reset_database(database_url: str) -> None:
    """Start every test with an empty schema on a shared (PostgreSQL) test database."""
    if database_url.startswith("sqlite"):
        return  # in-memory SQLite is new for every app
    engine = make_engine(database_url)
    try:
        Base.metadata.drop_all(engine)
    finally:
        engine.dispose()


class FakeClock:
    """Callable clock for the login lockout; starts at a fixed UTC time."""

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 11, 28, 9, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def app() -> Iterator[FastAPI]:
    """Fresh application (not started yet: use ``client`` to run start-up)."""
    database_url = test_database_url()
    _reset_database(database_url)
    application = create_app(make_test_settings(database_url), password_hasher=FAST_HASHER)
    application.state.database.create_all()
    yield application
    application.state.database.dispose()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """``TestClient`` with start-up done (tables and demo users exist)."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(client: TestClient) -> Callable[[str], dict[str, str]]:
    """``auth_headers(role)``: bearer header of the demo user of ``role`` (cached per test)."""
    cache: dict[str, dict[str, str]] = {}

    def headers(role: str) -> dict[str, str]:
        role = role.capitalize()
        if role not in cache:
            response = client.post(
                "/auth/login", json={"username": DEMO_USERNAMES[role], "password": TEST_PASSWORD}
            )
            assert response.status_code == 200, response.text
            cache[role] = {"Authorization": f"Bearer {response.json()['access_token']}"}
        return dict(cache[role])

    return headers


@pytest.fixture
def auth_clock(app: FastAPI) -> FakeClock:
    """Replace the lockout clock of ``app`` by a fake one."""
    clock = FakeClock()
    app.state.auth_service.clock = clock
    return clock


@pytest.fixture
def repo(app: FastAPI) -> Iterator[Repository]:
    """Direct access to the Encrypted Data Layer of ``app`` (assertions on stored data)."""
    state = app.state
    with open_repository(state.database, state.cipher, state.settings.index_key) as repository:
        yield repository
