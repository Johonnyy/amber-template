"""The health endpoint, through the real ASGI app."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import health as health_module
from app.config import Settings, get_settings
from app.db import get_session
from app.main import app


@pytest.fixture
def client():
    """A client whose database is SQLite in memory rather than Postgres.

    No tables are created: the only query the health route runs is ``SELECT 1``.
    Overriding the dependency rather than the settings leaves the real engine
    factory untouched, so nothing leaks into a later test.
    """
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, app_name="test_app", version="9.9.9"
    )
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_shallow_health_is_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "test_app", "version": "9.9.9"}


def test_shallow_health_reports_no_database(client):
    """Liveness must not depend on Postgres, or a brief blip restarts the container."""
    assert "database" not in client.get("/health").json()


def test_deep_health_checks_the_database(client):
    r = client.get("/health?deep=true")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"


def test_deep_health_degrades_rather_than_raising(client, monkeypatch):
    """A failing query is a 503 with a readable body, not a 500 traceback.

    Patched on `app.health`, the module that *uses* ``ping`` — patching
    `app.db` instead would leave the already-imported reference untouched and
    the test would pass while proving nothing.
    """

    async def broken_ping(session):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(health_module, "ping", broken_ping)

    r = client.get("/health?deep=true")
    assert r.status_code == 503
    assert r.json()["status"] == "degraded"
    assert r.json()["database"] == "unavailable"
