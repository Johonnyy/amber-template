"""The query helpers both HTTP and MCP call.

Runs against SQLite in memory so ``pytest`` needs no Postgres. CI's service
container exercises the real asyncpg driver; these tests cover the logic.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db import Base, add_item, list_items, ping


@pytest_asyncio.fixture
async def session():
    """A session on a fresh in-memory database.

    StaticPool because every new connection to ``:memory:`` would otherwise get
    its own empty database, and the tables created here would vanish.
    """
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        yield s
    await engine.dispose()


async def test_ping_answers(session):
    assert await ping(session) is True


async def test_list_is_empty_before_anything_is_added(session):
    assert await list_items(session) == []


async def test_add_then_list_round_trips(session):
    created = await add_item(session, "first")
    assert created["name"] == "first"
    assert created["id"] is not None

    items = await list_items(session)
    assert [i["name"] for i in items] == ["first"]
    assert items[0]["created_at"].endswith("+00:00")


async def test_limit_is_at_least_one(session):
    """A zero or negative limit must not become ``LIMIT 0`` and silently return nothing."""
    await add_item(session, "only")
    assert len(await list_items(session, limit=0)) == 1
    assert len(await list_items(session, limit=-5)) == 1


@pytest.mark.parametrize("limit", [1, 2, 10])
async def test_limit_caps_the_result(session, limit):
    for n in range(5):
        await add_item(session, f"item-{n}")
    assert len(await list_items(session, limit=limit)) == min(limit, 5)
