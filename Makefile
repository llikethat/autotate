export APP_UID := $(shell id -u)
export APP_GID := $(shell id -g)
COMPOSE := docker compose --profile mock
RUN := uv run --frozen --group dev
WEB := cd services/web &&

.PHONY: up-mock up down test test-gpu lint format migrate types fixtures airgap-bundle deps dirs

deps:
	uv sync --frozen --group dev
	$(WEB) npm ci --no-audit --no-fund

dirs:
	mkdir -p .local/plates .local/uploads .local/data .local/models

up-mock: dirs
	$(COMPOSE) up -d --build --wait

up:
	@echo "Real model backends are built in Phase 6. Use 'make up-mock'." >&2; exit 1

down:
	$(COMPOSE) down

test: deps
	$(RUN) pytest -m "not gpu"
	$(WEB) npm test

test-gpu:
	@if command -v nvidia-smi >/dev/null; then echo "No GPU tests yet (Phase 6)."; \
	else echo "No GPU found: skipped."; fi

lint: deps
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(RUN) mypy packages/common services/api/autotate_api services/worker/autotate_worker \
		services/segmenter/autotate_segmenter
	$(WEB) npm run lint

format: deps
	$(RUN) ruff check --fix .
	$(RUN) ruff format .
	$(WEB) npx prettier --write .

migrate: dirs
	$(COMPOSE) run --rm --build migrate

types: deps
	PYTHONPATH=packages:services/api $(RUN) python -m autotate_api.openapi > services/web/openapi.json
	$(WEB) npm run types

fixtures: deps
	$(RUN) python tests/fixtures/make_fixtures.py

airgap-bundle:
	@echo "The air-gap bundle is built in Phase 7." >&2; exit 1
