#!/usr/bin/env bash
set -Eeuo pipefail

# Isolated verification only. This script never calls `down`, `stop`, `rm`,
# writes to the source CSV, or connects to the default Compose project.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT="${WEKEY_STEP23_PROJECT:-wekey-step23-verify}"
CSV="${WEKEY_JOBS_CSV:-$ROOT/../wanted_jobs_merged_160.csv}"
EXPECTED_SHA256="d02996d9ba631ca92fb65f867cba42aa5337147b3102b40434d0e1fd49627a6e"
COMPOSE=(docker compose -p "$PROJECT" -f "$ROOT/docker-compose.yml")
ROLE_COMPOSE=(docker compose -p "$PROJECT" -f "$ROOT/docker-compose.yml" -f "$ROOT/docker-compose.roles.yml")
BATCH_COMPOSE=(docker compose -p "$PROJECT" -f "$ROOT/data/docker-compose-batch.yml")
FAILURES=0

record() {
  local name="$1"
  shift
  echo "===== $name ====="
  if "$@"; then
    echo "$name=PASS"
  else
    local code=$?
    echo "$name=FAIL EXIT_CODE=$code"
    FAILURES=$((FAILURES + 1))
  fi
}

echo "STEP23_PROJECT=$PROJECT"
echo "STEP23_WORKSPACE=$ROOT"
echo "STEP23_CSV=$CSV"

record csv_sha256 bash -c 'test -f "$1" && test "$(sha256sum "$1" | awk "{print \$1}")" = "$2"' _ "$CSV" "$EXPECTED_SHA256"
record git_clean git -C "$ROOT" diff --exit-code -- data/common data/tests/jobs
record compose_service_config "${COMPOSE[@]}" config --quiet

if [[ -n "${WEKEY_ROLE_MODEL_PATH:-}" ]]; then
  MODEL="$WEKEY_ROLE_MODEL_PATH"
else
  MODEL="$ROOT/backend/role_model.json"
fi
if [[ -f "$MODEL" ]]; then
  echo "MODEL_ARTIFACT=$MODEL"
  record model_metadata test -s "$MODEL"
else
  echo "MODEL_ARTIFACT=BLOCKED missing:$MODEL"
  FAILURES=$((FAILURES + 1))
fi

if docker info >/dev/null 2>&1; then
  echo "DOCKER=AVAILABLE"
  record isolated_backend_stack "${ROLE_COMPOSE[@]}" up -d --no-build postgres redis backend-init backend
  record backend_migrations "${ROLE_COMPOSE[@]}" run --rm backend python manage.py migrate --check
  record backend_jobs_tests "${ROLE_COMPOSE[@]}" run --rm backend pytest -q apps/jobs/tests
  record data_jobs_tests "${BATCH_COMPOSE[@]}" run --rm spark-master python -m pytest -q /opt/wekey/tests/jobs
  record model_contract "${ROLE_COMPOSE[@]}" run --rm backend python -c 'import json,os; p=os.environ["JOB_ROLE_MODEL_FILE"]; m=json.load(open(p,encoding="utf8")); assert isinstance(m["vocabulary"],list) and isinstance(m["roles"],list)'
else
  echo "DOCKER=BLOCKED docker info failed"
  FAILURES=$((FAILURES + 1))
fi

if command -v npm >/dev/null 2>&1; then
  record frontend_tests bash -c 'cd "$1" && npm test -- --run' _ "$ROOT/frontend"
  record frontend_build bash -c 'cd "$1" && npm run build' _ "$ROOT/frontend"
else
  echo "FRONTEND=BLOCKED npm missing"
  FAILURES=$((FAILURES + 1))
fi

echo "STEP23_FAILURES=$FAILURES"
if (( FAILURES > 0 )); then
  exit 2
fi
echo "STEP23_RESULT=PASS"
