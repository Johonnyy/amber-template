"""This app's own MCP server — how it exposes itself to the agent layer.

There are no bespoke ``/agent/query`` or ``/agent/capabilities`` routes. An app
publishes itself by mounting an `agent_mcp.AgentMCPServer` and nothing else: MCP
is the protocol, so the mechanism is shared and only the tools and resources are
this app's own.

Two conventions shape what belongs here:

* **Resource URIs mirror real views.** If a screen renders data, a resource
  returns the same rows from the same query. There is no agent-only version of
  the data that could drift from what a human sees.
* **Tools mirror real user actions, calling the same underlying function.** The
  tools below dispatch into `app.db`, the identical helpers an HTTP route would
  use. A parallel implementation is the exact thing this convention prevents.

Everything is configured by injection from `app.config`, never from
``AGENT_MCP_*`` environment variables — this app has one config surface.

**On ``requires_confirmation``.** ``add_item`` changes state but is not marked
for confirmation. That gate is only satisfied by an inbound ``X-Confirmed: true``
header, and a template has no channel through which a human could approve
anything, so marking it would make the tool permanently uncallable rather than
safely gated. Turn it on in a real app once there is a UI that can ask.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from agent_mcp import AgentMCPServer, AgentMCPSettings

from app.config import Settings, get_settings
from app.db import add_item, get_sessionmaker, list_items

logger = logging.getLogger(__name__)


def mcp_settings(settings: Settings | None = None) -> AgentMCPSettings:
    """Build `agent_mcp`'s settings from this app's own.

    ``_env_file=None`` so nothing is read from disk: every value comes from
    `app.config`, which is the only prefix this app has.

    Note what is *not* used: ``auth_keys_env``. That parameter names an
    environment variable which the library reads through ``os.environ``, but
    pydantic-settings loads ``.env`` into the model without exporting it — so a
    key written only to ``.env`` would be invisible, auth would fail closed, and
    the server would refuse to start. It works under Docker, where compose
    exports the file, and breaks under a local ``uvicorn``. Passing ``keys=``
    behaves identically in both.
    """
    settings = settings or get_settings()

    # The sink opens this file eagerly when the server is constructed, and
    # sqlite3 will not create a missing directory — a fresh clone with the
    # default `data/agent_mcp.db` would otherwise die at startup with a bare
    # "unable to open database file" that says nothing about which path.
    usage_path = Path(settings.mcp_usage_db_path)
    if usage_path.parent != Path(""):
        usage_path.parent.mkdir(parents=True, exist_ok=True)

    return AgentMCPSettings(
        _env_file=None,
        app_name=settings.app_name,
        version=settings.version,
        keys=settings.mcp_keys,
        allow_anonymous=False,
        public_url=settings.mcp_public_url,
        sync_store_url=settings.mcp_sync_store_url,
        sync_store_token=settings.mcp_sync_store_token,
        peers=settings.mcp_peers,
        peer_token=settings.mcp_peer_token,
        usage_db_path=settings.mcp_usage_db_path,
        usage_enabled=True,
    )


def build_server(settings: Settings | None = None) -> AgentMCPServer:
    """Construct the MCP server with every resource and tool registered.

    Not cached itself — see :func:`get_mcp_server` — so tests can build an
    isolated instance without clearing a singleton.
    """
    settings = settings or get_settings()
    scheme = settings.app_name
    mcp = AgentMCPServer(
        app_name=settings.app_name,
        version=settings.version,
        settings=mcp_settings(settings),
        # Written for a model, not a human: say what this server knows and when
        # calling it beats asking the user. It is the only description an
        # aggregating agent sees before it decides whether to call you.
        instructions=(
            f"{settings.app_name} is an app in Johnny's personal ecosystem. "
            "Replace this text with what it actually holds and when another "
            "agent should query it."
        ),
    )

    # --- resources: the same data a dashboard view renders ---

    @mcp.resource(f"{scheme}://example")
    def example_resource() -> dict:
        """A placeholder resource. Replace with something this app really holds."""
        return {"placeholder": True}

    @mcp.resource(f"{scheme}://items{{?limit}}")
    async def recent_items(limit: int = 20) -> list[dict]:
        """The most recently created items, newest first."""
        async with get_sessionmaker()() as session:
            return await list_items(session, limit)

    # Note the ``{?limit}`` above. A static URI on a function that declares
    # parameters is a hard ValueError in agent-mcp-py — the MCP SDK rejects it —
    # so a parameterised resource must use the query-template form.

    # --- tools: the same actions, through the same helpers ---

    @mcp.tool(read_only=True)
    async def list_recent_items(limit: int = 10) -> str:
        """List the most recently created items."""
        async with get_sessionmaker()() as session:
            items = await list_items(session, limit)
        if not items:
            return "No items yet."
        return "\n".join(f"- [{i['id']}] {i['name']}" for i in items)

    @mcp.tool(read_only=False)
    async def create_item(name: str) -> str:
        """Create a new item with the given name."""
        async with get_sessionmaker()() as session:
            item = await add_item(session, name)
        return f"Created item {item['id']}: {item['name']}"

    logger.info(
        "%s MCP server ready: %d tool(s), %d resource(s)",
        settings.app_name,
        len(mcp.tool_policies()),
        len(mcp.resource_policies()),
    )
    return mcp


@lru_cache
def get_mcp_server() -> AgentMCPServer:
    """Process-wide MCP server singleton.

    Cached because ``asgi_app()`` must be built exactly once — two calls would
    create two session managers, and the lifespan would run the one that is not
    serving traffic, so every request would fail in a way that looks like a
    protocol bug. Tests clear it with ``get_mcp_server.cache_clear()``.
    """
    return build_server()
