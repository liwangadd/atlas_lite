#!/usr/bin/env bash
# 公共库：供 bin/*.sh 引用。

resolve_project_root() {
  local script_dir
  script_dir="$(cd "$(dirname "${BASH_SOURCE[1]}")" && pwd)"
  cd "${script_dir}/.." && pwd
}

ensure_config() {
  local root="$1"
  if [ ! -f "${root}/config.yaml" ] && [ -f "${root}/config.example.yaml" ]; then
    cp "${root}/config.example.yaml" "${root}/config.yaml"
    echo "[atlas] 已从 config.example.yaml 复制生成 config.yaml"
  fi
}

venv_python() {
  local root="$1"
  echo "${root}/.venv/bin/python"
}
