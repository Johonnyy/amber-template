# Shortcuts for the things you do more than once.
#
# Everything here is a thin wrapper over a command you could type yourself; the
# point is that the flags are remembered, not hidden. `make help` lists targets.

COMPOSE     := docker compose
COMPOSE_ALL := docker compose -f docker-compose.yml -f docker-compose.prod.yml
PY          := .venv/bin/python
PIP         := .venv/bin/pip

.DEFAULT_GOAL := help
.PHONY: help venv install dev up down logs shell test lint fmt migrate revision build prod-config init clean

help:  ## List available targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

venv:  ## Create the local virtualenv
	python3 -m venv .venv

install: venv  ## Install runtime + dev dependencies, and seed .env
	$(PIP) install -e ".[dev]"
	@test -f .env || cp .env.example .env

dev: up  ## Alias for `up`

up:  ## Start the app and Postgres with hot reload
	$(COMPOSE) up --build -d
	@echo "http://localhost:8000/health"

down:  ## Stop the stack (volumes survive; add -v to drop them)
	$(COMPOSE) down

logs:  ## Follow the app's logs
	$(COMPOSE) logs -f app

shell:  ## A shell inside the running app container
	$(COMPOSE) exec app bash

test:  ## Run the test suite (no Postgres needed)
	$(PY) -m pytest

lint:  ## Check formatting and lint rules
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

fmt:  ## Apply formatting and autofixable lint rules
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

migrate:  ## Apply all migrations to the running database
	$(COMPOSE) exec app alembic upgrade head

revision:  ## Autogenerate a migration: make revision m="create items"
	@test -n "$(m)" || { echo 'usage: make revision m="what changed"'; exit 1; }
	$(COMPOSE) exec app alembic revision --autogenerate -m "$(m)"
	@echo "Review the generated file before committing — autogenerate misses type and index changes."

build:  ## Build the production image
	docker build -f docker/Dockerfile -t unnamed-agent:local .

prod-config:  ## Render the merged production compose config without starting anything
	$(COMPOSE_ALL) config

init:  ## Rename the template: make init name=finance_agent
	@test -n "$(name)" || { echo 'usage: make init name=your_app'; exit 1; }
	$(PY) scripts/init.py --name "$(name)" --yes

clean:  ## Remove caches and build artefacts
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
