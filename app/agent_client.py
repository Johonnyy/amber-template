"""Delegating heavy work to `agent-spawner`, for apps that do not embed a loop.

An app has two ways to do agentic work. It can import `agent-runtime` and run
the loop in-process — appropriate when the work is central to what the app is —
or it can hand a task to the spawner over MCP and stay a plain service. This
module is the second option, and it is the right default: most apps publish
tools and let something else do the thinking.

**This does not work yet, and that is expected.** `agent-spawner` is step 5 in
the ecosystem build order and has not been built; no ``run_task`` tool exists
anywhere. Until it does, and until ``APP_MCP_PEERS`` contains a ``spawner=...``
entry, :func:`delegate_task` raises ``PeerCallRefused`` naming the peers that
*are* configured. The helper ships anyway so the call shape is written down once,
correctly, rather than guessed at in each new app.

Note what is absent from the signature: ``conversation_id`` and ``depth``.
`agent_mcp` threads both through ``X-Conversation-Id`` / ``X-Agent-Depth``
headers, taken from the ambient call scope — so calling this from inside one of
your own MCP tools automatically joins the same exchange and increments the hop
count, and the 5-hop cap that stops agents calling each other in circles applies
without you passing anything. Passing them explicitly would send them as
*arguments to the peer's tool*, which is not the same thing at all.
"""

from __future__ import annotations

from app.mcp import get_mcp_server

#: The peer name looked up in ``APP_MCP_PEERS``. Static entries always win over
#: anything discovered from the sync store, so a local override during an
#: incident sticks.
SPAWNER_PEER = "spawner"


async def delegate_task(description: str, *, timeout_s: float | None = None) -> str:
    """Ask the spawner to carry out a task, and return what it reports back.

    Raises ``agent_mcp.PeerCallRefused`` if the spawner is not a configured peer
    or if this call would exceed the conversation-depth cap. Errors *from* the
    peer come back as text prefixed ``"Error from peer: "`` rather than as
    exceptions, so check the string if the distinction matters to you.
    """
    return await get_mcp_server().call_peer(
        SPAWNER_PEER,
        "run_task",
        description=description,
        timeout_s=timeout_s,
    )
