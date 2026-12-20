#!/usr/bin/env bash
# 公共库：供 bin/*.sh 引用。

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BACKEND_DIR="${PROJECT_ROOT}/backend"
FRONTEND_DIR="${PROJECT_ROOT}/frontend"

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

# ---------- 打包脚本共用基础设施 ----------

log() {
  printf '[atlas] %s\n' "$*"
}

warn() {
  printf '[atlas] WARN: %s\n' "$*" >&2
}

fail() {
  printf '[atlas] ERROR: %s\n' "$*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || fail "缺少必需命令: $1"
}

# 去掉首尾空白。不用 sed/awk：这些脚本里会在循环中调用，避免每个条目起一次进程。
trim() {
  local value="$1"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  printf '%s\n' "${value}"
}

# 把相对路径转成基于 PROJECT_ROOT 的绝对路径；已是绝对路径时原样返回。
abspath() {
  if [[ "$1" == /* ]]; then
    printf '%s\n' "$1"
  else
    printf '%s\n' "${PROJECT_ROOT}/$1"
  fi
}

# 校验系统里存在可用的 sha256 命令（打包脚本生成 SHA256SUMS 前调用）。
require_checksum_cmd() {
  if ! command -v sha256sum >/dev/null 2>&1 && ! command -v shasum >/dev/null 2>&1; then
    fail "缺少校验命令: sha256sum 或 shasum"
  fi
}

# 在指定目录内生成 SHA256SUMS（覆盖该目录下全部文件，排除 SHA256SUMS 自身）。
# 用子 shell 包住 cd，避免改变调用方的工作目录。
write_checksums() {
  local dir="$1"
  local -a checksum_cmd
  if command -v sha256sum >/dev/null 2>&1; then
    checksum_cmd=(sha256sum)
  else
    checksum_cmd=(shasum -a 256)
  fi

  # 先写临时文件再改名：中途失败不会留下半截 SHA256SUMS，目标机校验时也不会误以为是完整清单。
  # 临时文件与目标同目录，保证 mv 是原子的；find 要排除它，否则会把清单自身也算进去。
  local tmp=".atlas-sha256sums.$$"
  if ! (
    set -o pipefail
    cd "${dir}" || exit 1
    find . -type f ! -name 'SHA256SUMS' ! -name '.atlas-sha256sums.*' -print \
      | sort \
      | while IFS= read -r file; do
          "${checksum_cmd[@]}" "${file}" || exit 1
        done > "${tmp}"
  ); then
    rm -f "${dir}/${tmp}"
    return 1
  fi
  mv -f "${dir}/${tmp}" "${dir}/SHA256SUMS"
}

# 把 --arch 的原始写法解析成各侧要用的架构名：arch（规范名 x64/arm64）、
# pip_arch（pip 平台标签里的 x86_64/aarch64）。失败即 fail。
resolve_arch() {
  local raw
  raw="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
  case "${raw}" in
    x64|amd64|x86_64)
      arch="x64"
      pip_arch="x86_64"
      ;;
    arm64|aarch64)
      arch="arm64"
      pip_arch="aarch64"
      ;;
    *)
      fail "不支持的架构: $1（可选: x64, arm64）"
      ;;
  esac
}

# 解析 --glibc（接受 2.28 或裸次版本 28），设置 glibc_minor / glibc_floor。
parse_glibc() {
  local raw
  raw="$(trim "$1")"
  if [[ "${raw}" =~ ^2\.([0-9]+)$ ]]; then
    glibc_minor="$((10#${BASH_REMATCH[1]}))"
  elif [[ "${raw}" =~ ^([0-9]+)$ ]]; then
    glibc_minor="$((10#${BASH_REMATCH[1]}))"
  else
    fail "--glibc 需形如 2.28（或只写次版本号 28），收到: ${raw}"
  fi
  (( glibc_minor >= 17 )) ||
    fail "--glibc ${raw} 低于 manylinux2014 基线（glibc 2.17），不支持"
  (( glibc_minor <= 99 )) || fail "无效的 --glibc: ${raw}"
  glibc_floor="2.${glibc_minor}"
}

# 由目标 glibc 次版本号生成 manylinux 标签阶梯，写入全局数组 pip_platforms
# （依赖调用方已设好的 arch / pip_arch）。pip 的 --platform 是精确标签过滤而非兼容区间，
# 所以必须枚举出「目标机 glibc ≥ 下限时可装的全部标签」：manylinux_2_{17..下限}_<arch> + legacy 别名；
# 上界必须卡在目标 glibc，标签超过它会选中目标机装不上的 wheel。
build_platform_ladder() {
  local floor_minor="$1" m
  pip_platforms=()
  for ((m = 17; m <= floor_minor; m++)); do
    # 注意用 pip_arch（x86_64 / aarch64），不是 --arch 的规范名（x64 / arm64）
    pip_platforms+=("manylinux_2_${m}_${pip_arch}")
  done
  pip_platforms+=("manylinux2014_${pip_arch}")
  if [[ "${arch}" == "x64" ]]; then
    # legacy 别名：manylinux2010 = glibc 2.12、manylinux1 = glibc 2.5，恒低于 2.17 下限
    pip_platforms+=("manylinux2010_x86_64")
    pip_platforms+=("manylinux1_x86_64")
  fi
}

# 探测构建机架构，设置 host_machine（uname -m 原值）与 host_arch（规范名 x64/arm64，未知时为空）。
detect_host_arch() {
  host_machine="$(uname -m)"
  case "$(printf '%s' "${host_machine}" | tr '[:upper:]' '[:lower:]')" in
    x86_64|amd64) host_arch="x64" ;;
    aarch64|arm64) host_arch="arm64" ;;
    *) host_arch="" ;;
  esac
}

# 解析目标架构 + glibc 下限并生成后端 manylinux 标签阶梯。
# 输入：$1 = --arch 原值（空则回退构建机架构），
#       $2 = --glibc 原值（空则：目标架构 == 构建机时探测本机 glibc，跨架构时要求显式给出）。
# 设置 arch / pip_arch / glibc_minor / glibc_floor / pip_platforms；失败即 fail。
# 需先调用 detect_host_arch 设好 host_machine / host_arch。
resolve_target() {
  local arch_raw="$1" glibc_raw="$2" detected_glibc
  if [[ -z "${arch_raw}" ]]; then
    if [[ -z "${host_arch}" ]]; then
      fail "无法识别构建机架构，请通过 --arch x64|arm64 显式指定"
    fi
    arch_raw="${host_arch}"
    log "自动识别构建机架构: ${host_arch}"
  fi
  resolve_arch "${arch_raw}"
  log "目标架构: ${arch}"

  if [[ -n "${glibc_raw}" ]]; then
    parse_glibc "${glibc_raw}"
    log "glibc 下限: ${glibc_floor}（显式指定）"
  elif [[ "${arch}" == "${host_arch}" ]]; then
    detected_glibc="$(getconf GNU_LIBC_VERSION 2>/dev/null || true)"
    if [[ ! "${detected_glibc}" =~ ^glibc[[:space:]]+2\.([0-9]+)$ ]]; then
      fail "无法探测构建机 glibc（getconf GNU_LIBC_VERSION 返回 '${detected_glibc}'）
请显式传入 --glibc，例如 --glibc 2.28"
    fi
    glibc_minor="$((10#${BASH_REMATCH[1]}))"
    glibc_floor="2.${glibc_minor}"
    log "glibc 下限: ${glibc_floor}（自动探测构建机；目标机 glibc 更旧时请显式传 --glibc）"
  else
    fail "跨架构打包（构建机 ${host_machine}，目标 --arch ${arch}）必须显式给出 --glibc
构建机 glibc 不能代表目标机 glibc；请传入目标机最低 glibc，例如 --glibc 2.28"
  fi

  build_platform_ladder "${glibc_minor}"
  log "后端平台标签（${#pip_platforms[@]} 个）: ${pip_platforms[*]}"
}
