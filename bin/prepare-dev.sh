#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
PROJECT_ROOT="$(resolve_project_root)"
cd "${PROJECT_ROOT}"

TARGET="${1:-all}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

prepare_backend() {
  ensure_config "${PROJECT_ROOT}"
  mkdir -p "${PROJECT_ROOT}/data"
  if [ "${FORCE_RECREATE_VENV:-0}" = "1" ] && [ -d "${PROJECT_ROOT}/.venv" ]; then
    rm -rf "${PROJECT_ROOT}/.venv"
  fi
  if [ ! -d "${PROJECT_ROOT}/.venv" ]; then
    echo "[atlas] 创建 Python 虚拟环境 .venv..."
    "${PYTHON_BIN}" -m venv "${PROJECT_ROOT}/.venv"
  fi
  "$(venv_python "${PROJECT_ROOT}")" -m pip install --upgrade pip -q
  "$(venv_python "${PROJECT_ROOT}")" -m pip install -r "${PROJECT_ROOT}/backend/requirements-dev.txt"
  echo "[atlas] 后端依赖准备完成"
}

prepare_frontend() {
  echo "[atlas] 安装前端依赖..."
  cd "${PROJECT_ROOT}/frontend"
  npm install
  cd "${PROJECT_ROOT}"
  echo "[atlas] 前端依赖准备完成"
}

case "${TARGET}" in
  backend) prepare_backend ;;
  frontend) prepare_frontend ;;
  all)
    prepare_backend
    prepare_frontend
    ;;
  *)
    echo "用法: $0 [backend|frontend|all]" >&2
    exit 1
    ;;
esac
