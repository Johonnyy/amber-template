"""Settings, and the guard that keeps a half-configured install from crashing."""

from __future__ import annotations

from app.config import Settings


def _settings(**over) -> Settings:
    """Build settings without touching disk, so a developer's .env cannot fail CI."""
    return Settings(_env_file=None, **over)


def test_defaults_are_safe_to_boot_with():
    s = _settings()
    assert s.app_name == "unnamed_agent"
    assert s.feature_mcp is False
    assert s.mcp_keys == ""


def test_mcp_needs_keys_as_well_as_the_flag():
    """The flag alone must not enable the server.

    agent-mcp-py refuses to build an unauthenticated app, so without this guard
    flipping the flag and forgetting the keys would take the whole service down
    at startup rather than leaving MCP quietly unmounted.
    """
    assert _settings(feature_mcp=True, mcp_keys="").mcp_enabled is False
    assert _settings(feature_mcp=True, mcp_keys="   ").mcp_enabled is False
    assert _settings(feature_mcp=False, mcp_keys="a:b").mcp_enabled is False
    assert _settings(feature_mcp=True, mcp_keys="a:b").mcp_enabled is True


def test_unrelated_env_vars_are_ignored(monkeypatch):
    """A co-tenant library's variables must not be a validation error."""
    monkeypatch.setenv("AGENT_MCP_KEYS", "someone:else")
    monkeypatch.setenv("APP_UNKNOWN_KNOB", "1")
    assert _settings().mcp_keys == ""


def test_the_app_name_is_a_legal_mcp_namespace():
    """The default must satisfy agent-mcp-py, or the template fails at construction."""
    from agent_mcp.schema import validate_app_name

    validate_app_name(_settings().app_name)
