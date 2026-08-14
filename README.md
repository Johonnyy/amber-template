# unnamed-agent

Scaffold for an app in the Amber ecosystem: a FastAPI service with a Postgres
database that can optionally expose itself to the personal agent layer over MCP.

**It runs standalone.** With `APP_FEATURE_MCP=false` — the default — this is an
ordinary web service that never imports the agent stack and needs nothing from
any other repo. That is the ecosystem's one inviolable rule: the agent layer is
an opt-in extension, never a dependency.

Switching the flag on adds two endpoints and changes nothing else:

```
POST /mcp            this app's MCP server — its resources and tools
GET  /agent/usage    per-call usage and latency, behind the same bearer auth
```

## Start here

```bash
python scripts/init.py --name finance_agent --yes
```

That rewrites the three placeholder tokens (`unnamed_agent`, `unnamed-agent`,
and the `APP_` env prefix) across the repo in one pass, validating the name
against the same rule `agent-mcp-py` applies when it builds a server. Then
`rm -rf .git && git init`.

## Layout

| Path | Role |
|---|---|
| [app/config.py](app/config.py) | Every knob, one `APP_` prefix. Embedded libraries are configured from here by injection |
| [app/main.py](app/main.py) | FastAPI app, lifespan, conditional MCP mounting |
| [app/db.py](app/db.py) | Async SQLAlchemy, the models, and the query helpers both HTTP and MCP call |
| [app/health.py](app/health.py) | `/health` liveness, `/health?deep=true` readiness |
| [app/mcp.py](app/mcp.py) | This app's MCP server — resources and tools |
| [app/agent_client.py](app/agent_client.py) | Delegating work to `agent-spawner` (which does not exist yet) |
| [migrations/](migrations/) | Alembic, pointed at `app.config` rather than `alembic.ini` |
| [scripts/init.py](scripts/init.py) | The rename step |
| [docker/](docker/) | Production and development images |

## Shared libraries

`agent-mcp-py` supplies bearer auth, the conversation-depth guard, per-call
usage logging and sync-store registration — all of it arriving with the
decorators in [app/mcp.py](app/mcp.py) rather than being reimplemented here. It
is pinned by commit SHA, not tag, because the repo is not tagged yet.

`agent-runtime` is listed but commented out in [pyproject.toml](pyproject.toml).
Add it only if this app needs its own agentic loop; most apps publish tools and
let Amber or the spawner do the thinking.

**Configured by injection, not environment.** Both libraries would happily read
their own `AGENT_MCP_*` / `AGENT_RUNTIME_*` variables, and neither is allowed
to: `app/mcp.py` builds an `AgentMCPSettings` from `app/config.py` with
`_env_file=None`. Two config surfaces would eventually disagree — most
damagingly about which database to write — and there would be no obvious winner.
Add a knob to `app/config.py` and inject it; never introduce a second prefix.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate          # .venv/Scripts/activate on Windows
pip install -e ".[dev]"
cp .env.example .env

pytest                             # needs no Postgres — the suite runs on SQLite
uvicorn app.main:app --reload      # http://127.0.0.1:8000/health
```

Or the whole stack, app plus Postgres, with hot reload:

```bash
make up
make migrate
make logs
```

`make help` lists the rest.

## Enabling the MCP server

Set both, because either alone does nothing:

```bash
APP_FEATURE_MCP=true
APP_MCP_KEYS=amber:some-long-secret     # "caller:token" pairs, comma-separated
```

Keys are mandatory by design — `agent-mcp-py` refuses to build an
unauthenticated app. The `mcp_enabled` property in `app/config.py` turns a
missing key into "MCP stays unmounted" rather than "the whole service fails to
start".

```bash
curl -H "Authorization: Bearer some-long-secret" localhost:8000/agent/usage
```

Name callers rather than using bare tokens (`amber:tok` beats `tok`): the usage
log then attributes each call to a name instead of a hash.

## Adding your own tools and resources

Two conventions, both in [app/mcp.py](app/mcp.py):

- **Resource URIs mirror real views.** If a screen renders data, a resource
  returns the same rows from the same query. No agent-only copy that can drift.
- **Tools mirror real user actions, calling the same underlying function.** The
  tools call helpers in `app/db.py` — the same ones an HTTP route would use.

Two things that will bite you otherwise: a parameterised resource must use the
query-template URI form (`app://items{?limit}`), because a static URI on a
function that declares parameters is a hard error; and mark query tools
`read_only=True`, since that flag is all a caller has to decide whether it may
retry or cache.

## Deploy

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

The overlay pins the image tag, drops the source bind mount, and stops
publishing any port — Caddy terminates TLS and proxies over the compose network.
Set `POSTGRES_PASSWORD` in the deploy environment; the overlay refuses to start
without it.
