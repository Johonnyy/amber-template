"""The MCP server: what it registers, and the ways it deliberately refuses.

Most of these are regression tests for mistakes that are easy to make and hard
to notice — a server that builds twice, a static resource URI with parameters, an
unauthenticated app that serves anyway.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from fastapi import FastAPI

from app import config as config_module
from app import mcp as mcp_module
from app.config import Settings
from app.main import _mount_mcp


def _settings(**over) -> Settings:
    # An in-memory usage log, so building a server here never leaves a stray
    # SQLite file in the working tree.
    base = {
        "feature_mcp": True,
        "mcp_keys": "tester:secret",
        "mcp_usage_db_path": ":memory:",
    }
    base.update(over)
    return Settings(_env_file=None, **base)


@pytest.fixture(autouse=True)
def clear_singleton():
    """The server is process-wide and also writes into agent_mcp's peer registry."""
    mcp_module.get_mcp_server.cache_clear()
    yield
    mcp_module.get_mcp_server.cache_clear()


# --- registration ---


def test_the_expected_tools_and_resources_are_registered():
    mcp = mcp_module.build_server(_settings())
    assert {t.name for t in mcp.tool_policies()} == {"list_recent_items", "create_item"}
    assert len(mcp.resource_policies()) == 2


def test_query_tools_are_marked_read_only():
    """A caller decides whether it may retry or cache from this flag alone."""
    policies = {t.name: t for t in mcp_module.build_server(_settings()).tool_policies()}
    assert policies["list_recent_items"].read_only is True
    assert policies["create_item"].read_only is False


def test_no_tool_demands_a_confirmation_nothing_can_supply():
    """``requires_confirmation`` is only satisfiable by an inbound X-Confirmed
    header. With no UI able to send one, a marked tool would be permanently
    uncallable rather than safely gated."""
    for policy in mcp_module.build_server(_settings()).tool_policies():
        assert policy.requires_confirmation is False


def test_every_tool_carries_a_description():
    """The docstring becomes the wire description, and is the only thing an
    aggregating agent sees before deciding whether to call the tool.

    Read off the private ``_descriptions`` map because ``ToolPolicy`` carries
    only the enforcement flags — this is the same dict the sync-store descriptor
    is built from, so it is what a peer would actually receive.
    """
    mcp = mcp_module.build_server(_settings())
    descriptions = mcp._descriptions
    for policy in mcp.tool_policies():
        assert descriptions.get(policy.name), f"{policy.name} has no description"


def test_the_resource_uri_scheme_follows_the_app_name():
    """Renaming the app must rename its resources, or two apps collide."""
    mcp = mcp_module.build_server(_settings(app_name="other_app"))
    uris = {str(r.uri) for r in mcp.resource_policies()}
    assert all(u.startswith("other_app://") for u in uris), uris


# --- the fail-closed guarantees ---


def test_settings_are_injected_not_read_from_the_environment(monkeypatch):
    """agent_mcp must never see its own AGENT_MCP_* variables here.

    Two config surfaces would eventually disagree about which database to write,
    with no obvious winner.
    """
    monkeypatch.setenv("AGENT_MCP_KEYS", "sneaky:value")
    monkeypatch.setenv("AGENT_MCP_USAGE_DB_PATH", "/tmp/wrong.db")
    built = mcp_module.mcp_settings(_settings(mcp_usage_db_path="right.db"))
    assert built.keys == "tester:secret"
    assert built.usage_db_path == "right.db"


def test_serving_without_keys_is_refused():
    """agent-mcp-py would rather not start than serve an open server."""
    mcp = mcp_module.build_server(_settings(mcp_keys=""))
    with pytest.raises(RuntimeError, match="no bearer keys"):
        mcp.asgi_app()


def test_the_server_is_built_exactly_once(tmp_path, monkeypatch):
    """Two asgi_app() calls would create two session managers, and the lifespan
    would run the one that is not serving traffic.

    This exercises the real singleton, so it goes through real settings — hence
    the environment, redirected at a tmp path so the run leaves no usage log in
    the working tree.
    """
    monkeypatch.setenv("APP_FEATURE_MCP", "true")
    monkeypatch.setenv("APP_MCP_KEYS", "tester:secret")
    monkeypatch.setenv("APP_MCP_USAGE_DB_PATH", str(tmp_path / "usage.db"))
    config_module.get_settings.cache_clear()
    try:
        assert mcp_module.get_mcp_server() is mcp_module.get_mcp_server()
    finally:
        config_module.get_settings.cache_clear()


# --- mounting ---


def test_disabled_mcp_adds_no_routes():
    app = FastAPI()
    before = len(app.router.routes)
    _mount_mcp(app, _settings(feature_mcp=False))
    assert len(app.router.routes) == before


def test_a_flag_without_keys_adds_no_routes():
    app = FastAPI()
    before = len(app.router.routes)
    _mount_mcp(app, _settings(mcp_keys=""))
    assert len(app.router.routes) == before


def test_enabled_mcp_claims_both_the_bare_and_nested_paths(monkeypatch):
    """``Mount("/mcp")`` alone does not match a bare ``POST /mcp``; the host
    router answers 307 and real MCP clients do not follow it."""
    monkeypatch.setattr(mcp_module, "get_mcp_server", lambda: mcp_module.build_server(_settings()))
    app = FastAPI()
    _mount_mcp(app, _settings())

    paths = [getattr(r, "path", None) for r in app.router.routes]
    assert paths.count("/mcp") == 2
    assert "/agent/usage" in paths


def test_the_app_runs_standalone_without_touching_the_agent_stack(tmp_path):
    """The one inviolable ecosystem rule, enforced.

    Run in a subprocess because the assertion is about what is *absent* from
    ``sys.modules``, and the rest of this file imports `app.mcp` — in-process
    the check could only ever pass vacuously.
    """
    script = textwrap.dedent(
        """
        import sys
        from fastapi.testclient import TestClient
        from app.main import app

        paths = [getattr(r, "path", None) for r in app.router.routes]
        assert "/mcp" not in paths, paths
        assert "/agent/usage" not in paths, paths

        with TestClient(app) as client:
            assert client.get("/health").status_code == 200

        # Not merely unmounted — never imported. A deployment with the flag off
        # must not depend on the agent layer being installable at all.
        assert "app.mcp" not in sys.modules
        assert "agent_mcp" not in sys.modules
        print("ok")
        """
    )
    env = {**os.environ, "APP_FEATURE_MCP": "false", "APP_MCP_KEYS": ""}
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parent.parent,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout
