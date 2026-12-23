#!/bin/sh
# Checks a running mock stack. Start it first with
#   PLATES_HOST_DIR=./tests/fixtures/plates make up-mock
set -eu
curl -fsS "http://127.0.0.1:${API_PORT:-8000}/healthz"; echo
curl -fsS "http://127.0.0.1:${SEGMENTER_PORT:-8001}/healthz"; echo
curl -fsS "http://127.0.0.1:${SEGMENTER_PORT:-8001}/readyz"; echo
curl -fsS "http://127.0.0.1:${WEB_PORT:-8080}/api/healthz"; echo
curl -fsS "http://127.0.0.1:${WEB_PORT:-8080}/" | grep -q "<title>Autotate</title>"
python3 tests/e2e/ingest_smoke.py "http://127.0.0.1:${WEB_PORT:-8080}/api"
docker compose --profile mock exec -T worker python -c \
  "from autotate_worker.app import app; assert app.send_task('autotate.ping').get(timeout=20) == 'pong'"
echo "mock stack ok"
