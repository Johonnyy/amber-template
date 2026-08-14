"""Database access — async SQLAlchemy over Postgres.

**Two stores, deliberately.** This module owns the app's own data, in Postgres.
`agent_mcp`'s per-call usage log is a *separate* SQLite file at
``mcp_usage_db_path``, because SQLite is the only sink that library ships. Usage
and cost logging staying local to each app is an ecosystem convention, not an
accident: there is no shared central database, and the spawner aggregates by
querying each app's ``/agent/usage`` summary instead.

The ``Item`` model here is a placeholder. Delete it, replace it with your real
schema, and keep the shape: whatever a dashboard view renders, an MCP resource
returns the same rows from the same query.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import DateTime, String, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base. Alembic autogenerate targets ``Base.metadata``."""


def _now() -> datetime:
    """UTC, timezone-aware. Naive datetimes compare wrongly across a deploy."""
    return datetime.now(UTC)


class Item(Base):
    """A placeholder row so the MCP resources and tools have something real to read."""

    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    def as_dict(self) -> dict:
        """The wire shape. MCP resources return plain JSON-able dicts, not ORM objects.

        The timestamp is forced back to UTC-aware. ``DateTime(timezone=True)``
        is honoured by Postgres but not by SQLite, which stores the value naive
        and hands it back with no offset — so without this the same row would
        serialise differently depending on the backend, and a consumer parsing
        the string would silently read a UTC time as local.
        """
        created = self.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        return {
            "id": self.id,
            "name": self.name,
            "created_at": created.isoformat(),
        }


@lru_cache
def get_engine() -> AsyncEngine:
    """Process-wide async engine.

    Cached because an engine owns a connection pool — building a second one per
    request would exhaust Postgres' connection limit under trivial load. Tests
    that want isolation build their own engine and sessionmaker rather than
    clearing this, so no global state leaks between them.
    """
    settings = get_settings()
    return create_async_engine(settings.database_url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Session factory bound to the shared engine."""
    # expire_on_commit=False: without it, attribute access after commit triggers
    # a refresh, which is an await that cannot happen inside a sync as_dict().
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a session that is closed on the way out."""
    async with get_sessionmaker()() as session:
        yield session


# --- queries: the single implementation both HTTP and MCP call ---
#
# These exist so an MCP tool and a route handler cannot drift. A tool that
# reimplemented "list the items" would eventually answer a different question
# from the screen a human is looking at, which is exactly what the "tools mirror
# real user actions, calling the same underlying function" convention forbids.


async def list_items(session: AsyncSession, limit: int = 20) -> list[dict]:
    """Most recent items first."""
    result = await session.execute(
        select(Item).order_by(Item.created_at.desc()).limit(max(1, limit))
    )
    return [row.as_dict() for row in result.scalars()]


async def add_item(session: AsyncSession, name: str) -> dict:
    """Create one item and return it."""
    item = Item(name=name)
    session.add(item)
    await session.commit()
    return item.as_dict()


async def ping(session: AsyncSession) -> bool:
    """True if the database answers. Used by the deep health check."""
    await session.execute(text("SELECT 1"))
    return True
