# CLAUDE.md — The Amber Ecosystem

The section above the `---` is the ecosystem-wide reference, shared verbatim
across every repo. Keep it in sync rather than editing it locally. Everything
below the `---` describes **this** repo and is yours to rewrite.

## What this is

A personal, open-source ecosystem of independent apps (finance, school, project
tracking, FreeCallMe's dashboard, etc.), each usable completely standalone, that also
expose themselves to a personal AI layer via MCP. **Amber** is the orchestrating
voice/text agent that knows Johnny and can query or act across every connected app.
**Lucidity** is the unifying Electron shell that ties the apps together visually and
manages device config/sync. Every app can be cloned and run alone by anyone — the
agent layer is always an opt-in extension, never a dependency.

## Core principle (do not violate)

**Every app must run standalone with zero knowledge the ecosystem exists.** If `git
clone`-ing a single app and running it requires anything from another repo, that's a
bug in the design. The agent/MCP layer is always optional, toggled by a feature flag,
off by default.

## The reframe that resolved most early confusion

Two different things were being conflated: **the mechanism** that lets an LLM call
tools and loop (build once, shared) vs. **the specific tools/data each app exposes**
(unique per app, but standardized via protocol). MCP is the shared protocol.
`agent-runtime` is the shared mechanism (a library). Every app just needs to expose
*its own* data/actions as MCP tools and resources — it does not need its own copy of
the loop logic.

## Naming reference

| Name | What it is |
|---|---|
| **Amber** | Personal orchestrating agent — voice pipeline, memory, backend-only, no frontend |
| **Lucidity** | Electron shell app — unifying UI, device-local config store, import/export/sync |
| **agent-spawner** | Service wrapping `agent-runtime` — decides model tier, routes tasks, tracks cost centrally |
| **notification-relay** | Push notification fan-out (Redis pub/sub → APNs → iOS) |
| **finance-agent, school-agent, outpost, freecallme, etc.** | Individual domain apps, each with their own frontend + MCP server |

Naming style for future apps: single clean nouns, consistent with
Outpost/ThinkTank/Lucidity (Forge, Sentinel, Herald, Atlas, etc. — check for
collisions before assigning).

## Repo list

- `amber` — the agent itself
- `agent-mcp-py` — shared library: wraps the MCP Python SDK with auth, depth-guard,
  usage logging, sync-store registration. Every Python app's MCP server is built on this.
- `agent-runtime` — shared library: the actual agentic loop (call model → tool call →
  execute → repeat), built on OpenRouter's OpenAI-compatible endpoint. Imported
  directly (not called over network) by Amber and agent-spawner.
- `agent-spawner` — service, imports `agent-runtime` in-process, exposes task
  delegation as an MCP tool for apps that don't want to embed the runtime themselves.
- `notification-relay` — service, Redis pub/sub, single `send_notification` endpoint
  (also exposed as an MCP tool).
- `amber-infra` — deployment backbone: Caddy config, install script, backup scripts,
  CI templates, the hosted config sync store.
- `amber-template` — scaffold repo, pre-wired with `agent-mcp-py`, Docker, CI,
  backups. **This repo is a clone of it.**
- `lucidity` — Electron shell.
- Individual app repos (`finance-agent`, `outpost`, etc.) — each standalone, each
  optionally MCP-enabled.
- `freecallme` — existing Next.js/Vercel/Supabase app, **not rewritten**; gets a small
  TypeScript MCP sidecar added.

## Tech stack decisions

- **New backend-heavy apps default to Python (FastAPI)** — this is what lets them
  share `agent-mcp-py` and `agent-runtime` with Amber and the spawner.
- **Frontends default to Next.js (React)** for anything with a dashboard.
- **Existing apps are not rewritten to match the pattern.** FreeCallMe stays Next.js;
  it gets an MCP server written in TypeScript (`@modelcontextprotocol/sdk`) as a
  sidecar, not a port to Python. MCP is the interop layer specifically so language
  doesn't have to match everywhere — only the protocol does.
- **Lucidity** is Electron + React, frontend-only, not itself an MCP server.
- **Registry / service discovery** is not a static YAML file — it's a small hosted sync
  store that Lucidity edits through a UI and every headless agent reads directly.
  Lucidity's on-device storage is a cache; it is never the only copy, since headless
  services must work even when Lucidity isn't open.

## Conventions every app must follow

- **Resource URIs mirror real dashboard views.** If a screen shows data, there's a
  matching MCP resource returning the same data (e.g. `finance://transactions/recent`).
  No separate "agent-only" version of the data.
- **Tools mirror real user actions.** If a human can click it, there's a tool that does
  the same thing, calling the same underlying function as the UI — not a parallel code
  path that can drift.
- **Query tools are marked `read_only=True`.** Action tools that are risky get
  `requires_confirmation=True`, gated by an `X-Confirmed` header set only after
  explicit approval.
- **Conversation depth is tracked via `X-Conversation-Id` and `X-Agent-Depth`
  headers**, capped at 5 hops, to prevent agent-to-agent call loops.
  `call_peer()` handles threading these automatically for any server-to-server
  composition.
- **External integrations (Stripe, PostHog, etc.) are composed, not re-implemented.** An
  app's own MCP server acts as a client to third-party MCP servers internally and
  re-exposes clean, domain-specific tools on top.
- **Usage and cost logging stay local to each app's own DB** — no shared central
  database, consistent with the independence principle. The spawner aggregates cost
  views by querying each app's own usage summary, not a shared table.
- **Model selection uses named tiers** (`cheap` / `balanced` / `strong`) resolved
  through `agent_runtime.model_router`, never hardcoded model strings scattered across
  apps.

## Deployment

**Target state:** two OVH servers. Server A (core/always-on): Amber, agent-spawner,
notification-relay, config sync store, Caddy. Server B (apps): individual app agents,
also behind Caddy. Every subdomain (`amber.johnny.dev`, `finance.johnny.dev`, etc.)
routes via one Caddy instance per server with per-app config snippets. Docker Compose
per app, pinned image tags (never `latest`), Watchtower for auto-updates initially,
migrating core services to GitHub Actions webhook deploys once stable.

---

# This repo: unnamed-agent

> Rewrite this half. It is a stub describing the scaffold as shipped; once the app
> does something real, this section should describe *that*, the way Amber's
> CLAUDE.md describes her voice loop.

## What this app is

*(One paragraph: what it does, who uses it, what it is not.)*

## Core architecture

The scaffold is a plain FastAPI service plus an optional MCP server.

```
HTTP client → FastAPI (app/main.py) → query helpers (app/db.py) → Postgres
agent       → /mcp   (app/mcp.py)   ↗
```

Both paths converge on the same helpers in `app/db.py`. That convergence is the
point: a tool that reimplemented a query would eventually answer a different
question from the screen a human is looking at.

## Config

All settings go through [app/config.py](app/config.py) (env prefix `APP_`, plus
`.env`). **One prefix, two consumers.** This app embeds `agent_mcp`, which can
read its own `AGENT_MCP_*` environment and is deliberately not allowed to:
`app.mcp.mcp_settings` builds its settings object from the values here with
`_env_file=None`. Add a knob to `app/config.py` and inject it — never a second
prefix in `.env`.

`feature_mcp` defaults to **false**. The core principle above is why.

## Commands

Stack: FastAPI + async SQLAlchemy on Postgres, Python 3.11+. Source in `app/`,
tests in `tests/`.

```bash
python -m venv .venv
source .venv/bin/activate         # .venv/Scripts/activate on Windows
pip install -e ".[dev]"
cp .env.example .env

pytest                            # whole suite; runs on SQLite, no Postgres needed
pytest tests/test_mcp.py          # one file
uvicorn app.main:app --reload     # health: GET /health

make up                           # app + Postgres in Docker, hot reload
make migrate                      # alembic upgrade head
make revision m="create items"    # autogenerate a migration
make lint / make fmt / make test
```

Key modules: [app/config.py](app/config.py) (all keys and flags),
[app/mcp.py](app/mcp.py) (the MCP server), [app/db.py](app/db.py) (models and the
shared query helpers), [app/main.py](app/main.py) (FastAPI, lifespan, mounting).

## Things worth knowing

* **The MCP lifespan is mandatory.** A mounted sub-app's lifespan never runs, so
  `app/main.py` enters `get_mcp_server().lifespan()` itself. Without it the
  session manager never starts and the first MCP request fails.
* **Routes, not `app.mount`.** `Mount("/mcp")` does not match a bare `POST /mcp`;
  the host router answers 307 and real MCP clients do not follow it. `routes()`
  claims both forms.
* **The MCP server needs keys to mount at all.** `agent-mcp-py` fails closed, so
  `mcp_enabled` requires `APP_MCP_KEYS` as well as the feature flag — otherwise a
  half-configured install would crash at startup instead of quietly not exposing
  a server nobody had finished setting up.
* **`X-Confirmed` has no source yet.** There is no UI able to approve anything,
  so no tool is marked `requires_confirmation` — it would make the tool
  permanently uncallable rather than safely gated. Revisit when a real frontend
  exists.
* **`agent-spawner` does not exist.** [app/agent_client.py](app/agent_client.py)
  ships inert on purpose; its test pins the current failure so it starts failing
  when the spawner lands.
* **Two stores.** App data in Postgres; `agent_mcp`'s usage log in SQLite at
  `mcp_usage_db_path`, because that is the only sink the library ships. In Docker
  that path needs a volume.

## Current state

- Scaffold only. No domain models beyond the placeholder `Item`, no real tools.
- Pinned to `agent-mcp-py` by **commit SHA**, not tag — the repo is not tagged
  yet. Switch the pin in `pyproject.toml` to `@v0.1.0` once it is.
- The hosted sync store is not built, so `APP_MCP_PEERS` is the discovery
  mechanism. That is the designed fallback, not a workaround.
