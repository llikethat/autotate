export APP_UID := $(shell id -u)
export APP_GID := $(shell id -g)
COMPOSE := docker compose --profile mock
# single-gpu: the VLM and the segmenter share one card. multi-gpu: one card each.
GPU_PROFILE ?= single-gpu
COMPOSE_GPU := docker compose --profile $(GPU_PROFILE)
ALL_PROFILES := docker compose --profile mock --profile single-gpu --profile multi-gpu
MOCK_SERVICES := segmenter
GPU_SERVICES := segmenter-single-gpu segmenter-multi-gpu vlm-single-gpu vlm-multi-gpu
# The backends follow the profile, whatever .env says.
export VLM_BACKEND := $(if $(filter up test-gpu,$(MAKECMDGOALS)),vllm,mock)
export SEGMENTER_BACKEND := $(if $(filter up test-gpu,$(MAKECMDGOALS)),real,mock)
RUN := uv run --frozen --group dev
WEB := cd services/web &&

.PHONY: up-mock up down test test-gpu lint format migrate types fixtures airgap-bundle deps dirs

deps:
	uv sync --frozen --group dev
	$(WEB) npm ci --no-audit --no-fund

dirs:
	mkdir -p .local/plates .local/uploads .local/data .local/models

# The mock and the real segmenter answer to the same name, so only one kind may run.
# nginx looks up the API's address once, at start, so `web` restarts after the API may have moved.
up-mock: dirs
	$(ALL_PROFILES) rm -sf $(GPU_SERVICES)
	$(COMPOSE) up -d --build --wait
	$(COMPOSE) restart web

up: dirs
	$(ALL_PROFILES) rm -sf $(MOCK_SERVICES)
	$(COMPOSE_GPU) up -d --build --wait
	$(COMPOSE_GPU) restart web

down:
	$(ALL_PROFILES) down

test: deps
	$(RUN) pytest -m "not gpu"
	$(WEB) npm test

# Runs inside the GPU segmenter image, which holds PyTorch and mounts the local models.
# Images hold no tests, so the test folder is mounted.
test-gpu:
	@if command -v nvidia-smi >/dev/null; then \
		$(COMPOSE_GPU) run --rm --no-deps --build \
			-v $(CURDIR)/services/segmenter/tests:/app/tests:ro segmenter-$(GPU_PROFILE) \
			python -m pytest -m gpu -p no:cacheprovider tests; \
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
