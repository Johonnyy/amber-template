"""Delegation to agent-spawner — which does not exist yet.

This pins the current, honest state: the call shape is written down and the
failure is the specific, informative one, not an AttributeError or an import
error. When the spawner lands, the first test here should start failing and be
replaced with a real round trip.
"""

from __future__ import annotations

import pytest
from agent_mcp import PeerCallRefused

from app import agent_client
from app import mcp as mcp_module
from app.agent_client import SPAWNER_PEER, delegate_task
from app.config import Settings


@pytest.fixture(autouse=True)
def clear_singleton():
    mcp_module.get_mcp_server.cache_clear()
    yield
    mcp_module.get_mcp_server.cache_clear()


def _install(monkeypatch, **over) -> None:
    """Point get_mcp_server at a server built from explicit settings.

    Patched on `app.agent_client`, the module that *uses* the function.
    `app.agent_client` binds it with ``from app.mcp import get_mcp_server`` at
    import time, so patching `app.mcp` instead leaves that binding untouched —
    the call would quietly go to the real server built from the real settings,
    and the test would pass while proving nothing.
    """
    settings = Settings(
        _env_file=None,
        feature_mcp=True,
        mcp_keys="t:s",
        mcp_usage_db_path=":memory:",
        **over,
    )
    monkeypatch.setattr(agent_client, "get_mcp_server", lambda: mcp_module.build_server(settings))


async def test_an_unconfigured_spawner_is_refused_by_name(monkeypatch):
    _install(monkeypatch)
    with pytest.raises(PeerCallRefused) as exc:
        await delegate_task("summarise the quarter")
    assert SPAWNER_PEER in str(exc.value)


async def test_the_refusal_lists_the_peers_that_do_exist(monkeypatch):
    """So the operator sees immediately that the name is wrong, or the map is empty."""
    _install(monkeypatch, mcp_peers="amber=https://amber.example")
    with pytest.raises(PeerCallRefused, match="amber"):
        await delegate_task("anything")


def test_the_helper_does_not_take_conversation_id_or_depth():
    """Both are threaded through headers from the ambient call scope. Passing them
    explicitly would send them as arguments to the peer's own tool instead."""
    import inspect

    params = set(inspect.signature(delegate_task).parameters)
    assert params == {"description", "timeout_s"}
