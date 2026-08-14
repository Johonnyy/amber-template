"""FastAPI application: routes, and the optional MCP server beside them.

With ``APP_FEATURE_MCP=false`` this is an ordinary FastAPI service that never
imports the agent stack — which is the core principle of the ecosystem, not a
convenience. Cloning this repo and running it must require nothing from any
other repo.

Switching the flag on mounts two things:

* ``/mcp`` — this app's MCP server, from `app.mcp`.
* ``/agent/usage`` — the per-call usage and latency summary, behind the same
  bearer auth, which is how the spawner will eventually aggregate cost without a
  shared database.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import Settings, get_settings
from app.health import router as health_router

settings = get_settings()
logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(settings.app_name)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run the MCP server's own lifecycle alongside the HTTP app.

    This is mandatory, not decorative: a mounted sub-app's lifespan never runs,
    so unless the host enters it here the MCP session manager is never started
    and the very first MCP request fails. `agent_mcp` bundles that, sync-store
    registration and the heartbeat into one context manager.

    When MCP is disabled this is an empty context and the HTTP app is unaffected.
    """
    if not get_settings().mcp_enabled:
        # Deliberately does not name the env vars: the prefix is renamed per app,
        # and a long one would push this line past the formatter's limit.
        logger.info("MCP server disabled (feature flag off, or no keys configured)")
        yield
        return

    # Imported here, not at module scope, so a deployment with the flag off never
    # pulls in the MCP stack at all.
    from app.mcp import get_mcp_server

    async with get_mcp_server().lifespan():
        logger.info("MCP server mounted at /mcp")
        yield


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
app.include_router(health_router)


def _mount_mcp(app: FastAPI, settings: Settings) -> None:
    """Attach the MCP server and its usage endpoint, if enabled.

    Routes rather than ``app.mount``: ``Mount("/mcp")`` matches ``/mcp/...`` but
    not a bare ``POST /mcp``, so the host router answers that with a 307 which
    real MCP clients do not follow — it surfaces as an unhelpful "unexpected
    content type" error. ``routes()`` claims both forms.
    """
    if not settings.mcp_enabled:
        return
    from app.mcp import get_mcp_server

    mcp = get_mcp_server()
    app.router.routes.extend(mcp.routes())
    app.router.routes.extend(mcp.usage_routes())


_mount_mcp(app, settings)
