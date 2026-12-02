# Magistrate developer interface. Run `make` (or `make help`) to list targets.

SHELL := /bin/bash
.DEFAULT_GOAL := help

UV := uv run --frozen

.PHONY: help
help: ## List the available targets
	@awk 'BEGIN {FS = ":.*##"; printf "Usage: make <target>\n\n"} \
	  /^[a-zA-Z_-]+:.*##/ { printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

# ------------------------------------------------------------------ quality gates

.PHONY: fmt
fmt: ## Format the code and apply safe lint fixes
	@$(UV) ruff format .
	@$(UV) ruff check --fix .

.PHONY: lint
lint: ## Lint the code
	@$(UV) ruff check .

.PHONY: typecheck
typecheck: ## Type-check the code (mypy strict)
	@$(UV) mypy

.PHONY: test
test: ## Run the tests with coverage (minimum 85% on the core)
	@$(UV) pytest

.PHONY: test-postgres
test-postgres: ## Run the store and API tests on Postgres (MAGISTRATE_TEST_DATABASE_URL must be set)
	@test -n "$$MAGISTRATE_TEST_DATABASE_URL" || { echo "set MAGISTRATE_TEST_DATABASE_URL (see docs/api.md)"; exit 2; }
	@$(UV) pytest tests/api --no-cov

.PHONY: schemas
schemas: ## Regenerate the JSON Schemas and the OpenAPI document in schemas/ from the models
	@$(UV) python -m magistrate_contracts.schemas schemas

.PHONY: judge-demo
judge-demo: ## Regenerate the judge recordings of examples/simple-agent (scripted, no network)
	@$(UV) python examples/simple-agent/scripts/record_judge.py

.PHONY: chronicle-contract
chronicle-contract: ## Regenerate the recorded contract messages of examples/chronicle (no network)
	@$(UV) python examples/chronicle/scripts/record_contract.py

.PHONY: build
build: ## Build the wheels and sdists of every workspace member into dist/
	@uv build --all-packages --out-dir dist

.PHONY: check
check: ## Format check, lint, type-check and tests; stops at the first failure
	@echo "==> format"    && $(UV) ruff format --check .
	@echo "==> lint"      && $(UV) ruff check .
	@echo "==> typecheck" && $(UV) mypy
	@echo "==> tests"     && $(UV) pytest

# ------------------------------------------------------------------ dashboard (Node 22, npm)

.PHONY: dashboard
dashboard: ## Run the dashboard in dev mode on :3100 (the API is expected on :8000)
	@cd apps/dashboard && npm run dev

.PHONY: dashboard-check
dashboard-check: ## Dashboard: install, lint, type-check, tests and production build
	@cd apps/dashboard && echo "==> install"   && npm ci
	@cd apps/dashboard && echo "==> lint"      && npm run lint
	@cd apps/dashboard && echo "==> typecheck" && npm run typecheck
	@cd apps/dashboard && echo "==> tests"     && npm run test
	@cd apps/dashboard && echo "==> build"     && npm run build
