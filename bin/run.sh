#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
PROJECT_ROOT="$(resolve_project_root)"
cd "${PROJECT_ROOT}"

TARGET="${1:-all}"
BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
BACKEND_PORT="${BACKEND_PORT:-8080}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
RUN_MIGRATIONS="${RUN_MIGRATIONS:-1}"

PY="$(venv_python "${PROJECT_ROOT}")"

run_migrations() {
  ensure_config "${PROJECT_ROOT}"
  mkdir -p "${PROJECT_ROOT}/data"
  cd "${PROJECT_ROOT}/backend"
  "${PY}" -m alembic upgrade head
  cd "${PROJECT_ROOT}"
}

run_seed() {
  run_migrations
  cd "${PROJECT_ROOT}/backend"
  PYTHONPATH=. "${PY}" "${PROJECT_ROOT}/scripts/seed_demo.py"
  cd "${PROJECT_ROOT}"
}

run_backend() {
  if [ "${RUN_MIGRATIONS}" = "1" ]; then
    run_migrations
  fi
  cd "${PROJECT_ROOT}/backend"
  exec "${PY}" -m uvicorn app.main:app --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" --reload
}

run_frontend() {
  cd "${PROJECT_ROOT}/frontend"
  exec npm run dev -- --port "${FRONTEND_PORT}"
}

case "${TARGET}" in
  seed) run_seed ;;
  migrate) run_migrations ;;
  backend) run_backend ;;
  frontend) run_frontend ;;
  all)
    ensure_config "${PROJECT_ROOT}"
    mkdir -p "${PROJECT_ROOT}/data"
    if [ "${RUN_MIGRATIONS}" = "1" ]; then
      run_migrations
    fi
    trap 'kill 0' EXIT INT TERM
    (cd "${PROJECT_ROOT}/backend" && "${PY}" -m uvicorn app.main:app --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" --reload) &
    (cd "${PROJECT_ROOT}/frontend" && npm run dev -- --port "${FRONTEND_PORT}") &
    wait
    ;;
  *)
    echo "用法: $0 [backend|frontend|migrate|seed|all]" >&2
    exit 1
    ;;
esac
