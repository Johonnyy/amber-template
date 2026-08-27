# Production image. Multi-stage so the compiler toolchain that asyncpg needs
# does not ship to the server.
#
# The base is pinned to an exact patch version, never `latest`. The stronger
# form is a digest pin (python:3.11.13-slim-bookworm@sha256:...), which is what
# the ecosystem deploy plan calls for — resolve one with
#   docker buildx imagetools inspect python:3.11.13-slim-bookworm
# and paste it here. It is left as a version tag rather than a made-up digest
# so this file builds as shipped.
FROM python:3.11.13-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# git: the agent-mcp-py dependency is a git URL, not a PyPI release.
# build-essential: asyncpg builds a C extension where no wheel matches.
RUN apt-get update \
    && apt-get install --no-install-recommends -y git build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Dependency metadata first: this layer is cached until pyproject.toml changes,
# so an ordinary source edit does not re-clone the git dependencies.
COPY pyproject.toml ./
COPY app/__init__.py ./app/

# THE CACHE-BUST. pyproject pins agent-mcp-py (and agent-runtime, if you uncomment
# it) to `@main`. That string never changes — and the layer above is cached *until
# pyproject.toml changes*, which is precisely the condition that no longer moves. A
# build whose only change is a library commit would be a cache hit, ship stale
# library code, succeed, and say nothing.
#
# The resolved commits arrive as build args and are written above the install. An
# ARG a RUN references is part of that layer's cache key, so a moved library
# invalidates this and everything after it. CI fills these with `git ls-remote`;
# the `main` defaults keep a hand-run `docker build` working, at the cost of caching.
ARG AGENT_RUNTIME_SHA=main
ARG AGENT_MCP_SHA=main
RUN echo "agent-runtime $AGENT_RUNTIME_SHA" > /opt/venv/.dep-lock \
    && echo "agent-mcp-py  $AGENT_MCP_SHA"  >> /opt/venv/.dep-lock

RUN pip install .

COPY . .
RUN pip install --no-deps .


FROM python:3.11.13-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# libpq5 only — the runtime half of what asyncpg linked against in the builder.
RUN apt-get update \
    && apt-get install --no-install-recommends -y libpq5 curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

COPY --from=builder /opt/venv /opt/venv

WORKDIR /srv
COPY --chown=appuser:appuser . .

# The SQLite usage log lives here. Mount a volume over it in compose or the log
# is lost on every restart.
RUN mkdir -p /srv/data && chown appuser:appuser /srv/data

USER appuser
EXPOSE 8000

# Shallow probe on purpose: `?deep=true` would make a Postgres blip restart the
# container into the same blip. Readiness gating belongs in compose, not here.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
