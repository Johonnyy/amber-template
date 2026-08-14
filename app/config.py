"""Every knob this app has, in one place.

**One prefix, two consumers.** This app embeds `agent_mcp`, which can read its
own ``AGENT_MCP_*`` environment. It is deliberately not allowed to: `app.mcp`
builds an ``AgentMCPSettings`` from the values here with ``_env_file=None``.
Two config surfaces would eventually disagree — most damagingly about which
database to write — and there would be no obvious winner. Add a knob here and
inject it; never introduce a second prefix into ``.env``.

The ``APP_`` prefix is a placeholder. ``scripts/init.py`` rewrites it to the real
app name, so a deployed ``finance-agent`` reads ``FINANCE_AGENT_DATABASE_URL``
and cannot collide with a sibling service sharing the host.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration, read from the environment and ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        # Load-bearing: this process may also carry AGENT_MCP_* and AMBER_*
        # variables belonging to embedded libraries or a co-tenant service.
        # Without this, an unrelated variable is a hard validation error at boot.
        extra="ignore",
    )

    # --- App ---
    # Doubles as the MCP namespace and the resource URI scheme, so it must be
    # snake_case and <= 22 chars. agent-mcp-py validates it when the server is
    # constructed; scripts/init.py validates it earlier, at rename time.
    app_name: str = "unnamed_agent"
    version: str = "0.1.0"
    port: int = 8000
    log_level: str = "info"

    # --- Database ---
    # Must carry the +asyncpg driver: app/db.py builds an *async* engine and a
    # bare postgresql:// URL raises at startup. The default points at the
    # docker-compose Postgres.
    database_url: str = "postgresql+asyncpg://postgres:dev@localhost:5432/app_dev"

    # --- MCP server (opt-in; the whole ecosystem layer is optional) ---
    # Off by default, unlike Amber's flags. The core principle is that every app
    # runs standalone with zero knowledge the ecosystem exists; the agent layer
    # is an extension you switch on, never a dependency.
    feature_mcp: bool = False

    # Comma-separated bearer keys for inbound calls, as bare tokens or
    # "caller:token" pairs. Empty is safe — see mcp_enabled below.
    mcp_keys: str = Field(default="", description="Bearer keys for inbound MCP calls.")

    # This app's externally reachable base URL. Sync-store registration is
    # skipped without it, since a registration with no address is useless.
    mcp_public_url: str = ""

    # The hosted sync store — not built yet, so these stay empty and mcp_peers
    # below is the real discovery mechanism. That is the designed fallback.
    mcp_sync_store_url: str = ""
    mcp_sync_store_token: str = ""

    # Peers this app may call, as "name=https://host" pairs. Parsed by
    # agent_mcp.registry.load_static_peers — this app does not invent a second
    # format for the same thing.
    mcp_peers: str = ""
    mcp_peer_token: str = ""

    # The per-call usage log GET /agent/usage reads. SQLite, because that is the
    # only sink agent-mcp-py ships. It is *not* the app's Postgres database:
    # usage stays local and cheap, and the spawner aggregates by querying each
    # app's own summary rather than through a shared table.
    mcp_usage_db_path: str = "data/agent_mcp.db"

    @property
    def mcp_enabled(self) -> bool:
        """True only when the MCP server is both wanted and configured.

        agent-mcp-py fails closed: ``asgi_app()`` raises rather than serve an
        unauthenticated app. Without this second condition, flipping the flag
        without setting keys would crash the whole service at startup instead of
        quietly not exposing a server nobody had finished configuring.
        """
        return self.feature_mcp and bool(self.mcp_keys.strip())


@lru_cache
def get_settings() -> Settings:
    """Process-wide settings singleton.

    Cached so that reading config is free anywhere. Tests that need a different
    environment clear it with ``get_settings.cache_clear()``, or — better —
    construct ``Settings(_env_file=None, **overrides)`` directly and pass it in,
    which touches no global state at all.
    """
    return Settings()


settings = get_settings()
