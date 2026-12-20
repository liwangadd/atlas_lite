#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
PROJECT_ROOT="$(resolve_project_root)"
cd "${PROJECT_ROOT}"

TARGET="${1:-all}"
PY="$(venv_python "${PROJECT_ROOT}")"

build_backend() {
  cd "${PROJECT_ROOT}/backend"
  "${PY}" -m compileall -q app
  echo "[atlas] 后端编译校验通过"
}

build_frontend() {
  cd "${PROJECT_ROOT}/frontend"
  npm run build
  echo "[atlas] 前端构建完成"
}

case "${TARGET}" in
  backend) build_backend ;;
  frontend) build_frontend ;;
  all)
    build_backend
    build_frontend
    ;;
  *)
    echo "用法: $0 [backend|frontend|all]" >&2
    exit 1
    ;;
esac
