#!/usr/bin/env bash
set -euo pipefail

# 加载公共函数库：先判存在，避免 `source` 失败时 set -e 只留下无上下文退出码。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -f "${SCRIPT_DIR}/lib/common.sh" ]]; then
  echo "ERROR: 缺少 ${SCRIPT_DIR}/lib/common.sh" >&2
  exit 1
fi
# shellcheck source=lib/common.sh
source "${SCRIPT_DIR}/lib/common.sh"

# ---------- 默认参数 ----------
output_dir="${PROJECT_ROOT}/offline-release"
package_name="atlas-lite-offline-$(date +%Y%m%d%H%M%S)"
skip_npm_ci="${SKIP_NPM_CI:-0}"
python_cmd="${PYTHON_BIN:-python3}"
target_platforms_raw=""
python_version=""
abi_tag=""
auto_fallback=0

# 目标架构 / glibc（主接口；--target-platform 仍是低层逃生口）
arch_raw="${ARCH:-}"
glibc_raw="${GLIBC:-}"
arch=""
pip_arch=""
glibc_floor=""
glibc_minor=""
pip_platforms=()
# 后端 wheel 是否走「按目标标签下载」路径（否则走本地 pip wheel）
use_download=0

# 构建机架构（作为 --arch 的默认值来源）；detect_host_arch 由 lib/common.sh 提供
detect_host_arch

# ---------- 帮助信息 ----------
usage() {
  cat <<'USAGE'
用法:
  package-offline.sh [选项] [输出目录] [包名]

选项:
  -h, --help                显示本帮助并退出。
  --skip-npm-ci             跳过 'npm ci'（复用已有 node_modules）。
  --output-dir DIR          设置输出目录（默认: PROJECT_ROOT/offline-release）。
  --package-name NAME       设置包名（默认: atlas-lite-offline-<时间戳>）。
  --arch ARCH               目标部署机的 CPU 架构，可选 x64（别名 amd64、x86_64）
                            或 arm64（别名 aarch64）。只影响后端 wheel 的平台标签；
                            前端 dist 始终在构建机上编译，不受影响。
                            默认: 构建机架构。给出 --arch 或 --glibc 才会切换到
                            「按目标平台下载 wheel」路径；两者都不给时保持本地
                            'pip wheel' 路径。
  --glibc VER               目标部署机的最低 glibc 版本，例如 2.28（也可只写 28）。
                            它设置后端 wheel manylinux 平台标签的上界：pip 的
                            --platform 是精确标签过滤而非兼容区间，超过目标 glibc
                            的标签会选中目标机装不上的 wheel。
                            默认: 目标架构等于构建机架构时探测本机 glibc；跨架构
                            打包必须显式给出。
  --target-platform PLAT    逃生口: 显式指定 pip 平台标签（逗号分隔），用于
                            --arch/--glibc 表达不了的目标（例如 musllinux）。
                            与 --arch/--glibc 互斥。
  --auto-fallback           仅配合 --target-platform 使用: 当标签是 manylinux 标签时
                            追加回退平台（manylinux_2_17、manylinux2014、manylinux2010）。
  --python-version VER      目标机的 Python 版本（例如 3.9）。仅在走 wheel 下载
                            路径（--arch/--glibc 或 --target-platform）时生效。
                            默认: 当前 Python 的 major.minor。
  --abi ABI                 ABI 标签（例如 cp39）。默认: cp{major}{minor}。

位置参数:
  输出目录                  输出目录（会被 --output-dir 覆盖）。
  包名                      包名（会被 --package-name 覆盖）。

环境变量:
  PYTHON_BIN                构建用的 Python 解释器。
  SKIP_NPM_CI               置为 1 时跳过 npm ci。
  ARCH                      默认目标架构（同 --arch）。
  GLIBC                     默认 glibc 下限（同 --glibc）。

示例:
  # 按当前平台本地构建 wheel（默认）
  package-offline.sh

  # 为运行 glibc 2.28 的 aarch64 部署机构建
  package-offline.sh --arch arm64 --glibc 2.28

  # 逃生口: --arch/--glibc 无法表达的标签
  package-offline.sh --target-platform musllinux_1_2_x86_64

  # 为 x86_64 + Python 3.9 构建（glibc 下限取构建机的）
  package-offline.sh --arch x64 --python-version 3.9 --abi cp39
USAGE
}

# ---------- 解析命令行参数 ----------
cli_output_dir=""
cli_package_name=""
cli_skip_npm_ci=""
cli_arch=""
cli_glibc=""
cli_platform=""
cli_platform_set=0
cli_python_version=""
cli_abi=""
cli_auto_fallback=0

# 取选项值：缺值直接打印用法并以可读错误退出，避免每个分支各写一遍。
# 通过全局 OPTION_VALUE 返回而不是 stdout，避开命令替换子 shell 里 exit 无法终止父进程的问题。
OPTION_VALUE=""
need_value() {
  local option="$1" value="${2:-}"
  if [[ -z "${value}" ]]; then
    usage >&2
    fail "${option} 需要一个参数"
  fi
  OPTION_VALUE="${value}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --skip-npm-ci)
      cli_skip_npm_ci=1
      shift
      ;;
    --arch)
      need_value --arch "${2:-}"
      cli_arch="${OPTION_VALUE}"
      shift 2
      ;;
    --glibc)
      need_value --glibc "${2:-}"
      cli_glibc="${OPTION_VALUE}"
      shift 2
      ;;
    --target-platform|--platform)
      # --platform 是旧版未文档化的写法，保留为别名，避免旧调用方突然报未知选项。
      if [[ "$1" == "--platform" ]]; then
        warn "--platform 已废弃，请使用 --target-platform"
      fi
      need_value "$1" "${2:-}"
      cli_platform="${OPTION_VALUE}"
      cli_platform_set=1
      shift 2
      ;;
    --output-dir)
      need_value --output-dir "${2:-}"
      cli_output_dir="${OPTION_VALUE}"
      shift 2
      ;;
    --package-name)
      need_value --package-name "${2:-}"
      cli_package_name="${OPTION_VALUE}"
      shift 2
      ;;
    --python-version)
      need_value --python-version "${2:-}"
      cli_python_version="${OPTION_VALUE}"
      shift 2
      ;;
    --abi)
      need_value --abi "${2:-}"
      cli_abi="${OPTION_VALUE}"
      shift 2
      ;;
    --auto-fallback)
      cli_auto_fallback=1
      shift
      ;;
    --)
      shift
      break
      ;;
    -*)
      usage >&2
      fail "未知选项: $1"
      ;;
    *)
      if [[ -z "${cli_output_dir}" ]]; then
        cli_output_dir="$1"
      elif [[ -z "${cli_package_name}" ]]; then
        cli_package_name="$1"
      else
        fail "位置参数过多: $*"
      fi
      shift
      ;;
  esac
done

# `--` 之后的剩余参数按位置参数处理（输出目录、包名），不再静默忽略。
for arg in "$@"; do
  if [[ -z "${cli_output_dir}" ]]; then
    cli_output_dir="${arg}"
  elif [[ -z "${cli_package_name}" ]]; then
    cli_package_name="${arg}"
  else
    fail "位置参数过多: ${arg}"
  fi
done

# SKIP_NPM_CI 只接受 0/1：写错时报错，不要静默按「不跳过」执行（会多跑一次 npm ci）。
# 放在参数解析之后，--help 不受无关环境变量影响。
if [[ "${skip_npm_ci}" != "0" && "${skip_npm_ci}" != "1" ]]; then
  fail "SKIP_NPM_CI 只能是 0 或 1，收到: ${skip_npm_ci}"
fi

# 应用命令行参数
[[ -n "${cli_output_dir}" ]] && output_dir="${cli_output_dir}"
[[ -n "${cli_package_name}" ]] && package_name="${cli_package_name}"
[[ -n "${cli_skip_npm_ci}" ]] && skip_npm_ci="${cli_skip_npm_ci}"
[[ -n "${cli_arch}" ]] && arch_raw="${cli_arch}"
[[ -n "${cli_glibc}" ]] && glibc_raw="${cli_glibc}"
[[ -n "${cli_python_version}" ]] && python_version="${cli_python_version}"
[[ -n "${cli_abi}" ]] && abi_tag="${cli_abi}"
[[ "${cli_auto_fallback}" -eq 1 ]] && auto_fallback=1

# --target-platform 与 --arch/--glibc 互斥：提前拒绝，避免先做完整构建再报错。
if [[ "${cli_platform_set}" -eq 1 && ( -n "${arch_raw}" || -n "${glibc_raw}" ) ]]; then
  fail "--target-platform 不能与 --arch/--glibc 同时使用，二选一"
fi
if [[ "${cli_platform_set}" -eq 1 ]]; then
  cli_platform="$(trim "${cli_platform}")"
  # 只拦截空值与 shell 元字符；具体标签是否被 pip 接受交给 pip 诊断，避免误伤合法逃生口。
  platform_tag_re='^[A-Za-z0-9_.]+$'
  IFS=',' read -ra _platform_tags <<< "${cli_platform}"
  for _tag in "${_platform_tags[@]}"; do
    [[ "$(trim "${_tag}")" =~ ${platform_tag_re} ]] ||
      fail "无效的 --target-platform 标签: ${_tag}（应形如 manylinux_2_28_x86_64）"
  done
  unset _platform_tags _tag
fi

# 目标架构 / glibc 在参数阶段就解析：它们要等到前端构建与 pip install 之后才被用到，
# 写错时会白跑一次构建。resolve_target 由 lib/common.sh 提供（含跨架构必须显式 --glibc
# 与构建机 glibc 探测；macOS 探测不到时会在这里提前失败）。
if [[ -n "${arch_raw}" || -n "${glibc_raw}" ]]; then
  use_download=1
  resolve_target "${arch_raw}" "${glibc_raw}"
fi

# --python-version / --abi 同在参数阶段校验，理由同上。
# 允许 3.12 与 3.12.1 两种写法：后者取 major.minor。
if [[ -n "${python_version}" ]]; then
  [[ "${python_version}" =~ ^([0-9]+)\.([0-9]+)(\.[0-9]+)?$ ]] ||
    fail "--python-version 必须是 major.minor（例如 3.12），收到: ${python_version}"
  python_version="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}"
fi
if [[ -n "${abi_tag}" && ! "${abi_tag}" =~ ^[A-Za-z0-9_.]+$ ]]; then
  fail "--abi 含有非法字符: ${abi_tag}"
fi

output_dir="$(abspath "${output_dir}")"

# 校验包名：只接受简单目录名，避免 ../ 逃逸出输出目录。
if [[ ! "${package_name}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  fail "包名必须是简单目录名: ${package_name}"
fi

package_path="${output_dir}/${package_name}"
archive_path="${output_dir}/${package_name}.tar.gz"

# ---------- 依赖检查 ----------
require_cmd "${python_cmd}"
require_cmd npm
require_cmd tar
require_checksum_cmd

# PROJECT_ROOT/BACKEND_DIR/FRONTEND_DIR 由 lib/common.sh 提供；缺失说明 source 被跳过，
# 早失败比带着空路径开始构建更安全。
for var in PROJECT_ROOT BACKEND_DIR FRONTEND_DIR; do
  [[ -n "${!var:-}" ]] || fail "内部错误: ${var} 为空（lib/common.sh 未加载）"
done
for dir in "${PROJECT_ROOT}" "${BACKEND_DIR}" "${FRONTEND_DIR}"; do
  [[ -d "${dir}" ]] || fail "缺少项目目录: ${dir}"
done
[[ -f "${BACKEND_DIR}/requirements.txt" ]] || fail "缺少 ${BACKEND_DIR}/requirements.txt"
[[ -f "${FRONTEND_DIR}/package-lock.json" ]] || fail "缺少 ${FRONTEND_DIR}/package-lock.json（npm ci 需要）"
[[ -f "${PROJECT_ROOT}/config.example.yaml" ]] || fail "缺少 ${PROJECT_ROOT}/config.example.yaml"
[[ -f "${PROJECT_ROOT}/docs/OFFLINE_DEPLOYMENT.md" ]] || fail "缺少 ${PROJECT_ROOT}/docs/OFFLINE_DEPLOYMENT.md"

# ---------- 输出冲突检查 ----------
if [[ -e "${package_path}" || -e "${archive_path}" ]]; then
  fail "输出已存在: ${package_path} 或 ${archive_path}"
fi

# ---------- 显式平台标签 ----------
# --target-platform 是低层逃生口（musllinux 等 --arch/--glibc 表达不了的目标）。
if [[ "${cli_platform_set}" -eq 1 ]]; then
  target_platforms_raw="$(trim "${cli_platform}")"
  log "显式目标平台: ${target_platforms_raw}"
fi

# ---------- 准备临时目录 ----------
# 输出目录延后到真正写归档前再创建：前置步骤失败时不留下空目录。
staging_dir="$(mktemp -d "${TMPDIR:-/tmp}/atlas-offline.XXXXXX")"
# 幂等清理：成功路径先释放一次，随后 rm -rf 同一目录是空操作；失败路径由 EXIT 兜底。
cleanup_staging() {
  [[ -n "${staging_dir:-}" && -d "${staging_dir}" ]] || return 0
  rm -rf "${staging_dir}"
}
trap cleanup_staging EXIT

package_root="${staging_dir}/${package_name}"
wheel_dir="${package_root}/backend/wheels"
mkdir -p "${package_root}/backend" "${package_root}/frontend" "${wheel_dir}"

# ---------- 构建前端 ----------
log "构建前端"
(
  cd "${FRONTEND_DIR}"
  if [[ "${skip_npm_ci}" != "1" ]]; then
    log "执行 npm ci"
    npm ci
  else
    log "已跳过 npm ci（复用现有 node_modules）"
  fi
  npm run build
)
if [[ ! -d "${FRONTEND_DIR}/dist" ]]; then
  fail "前端构建未生成 ${FRONTEND_DIR}/dist"
fi

# ---------- 解析后端依赖 ----------
log "解析后端运行时依赖"
builder_venv="${staging_dir}/builder-venv"
"${python_cmd}" -m venv "${builder_venv}"
builder_python="${builder_venv}/bin/python"

"${builder_python}" -m pip install -r "${BACKEND_DIR}/requirements.txt"
"${builder_python}" -m pip freeze --local > "${package_root}/backend/requirements.lock.txt"

# --target-platform 是低层逃生口（musllinux 等 --arch/--glibc 表达不了的目标），互斥关系
# 已在参数解析阶段校验；--arch/--glibc 的解析也已在参数阶段完成。
if [[ -n "${target_platforms_raw}" ]]; then
  use_download=1
fi

# ---------- 获取 Python 版本和 ABI ----------
if [[ "${use_download}" -eq 1 ]]; then
  if [[ -z "${python_version}" ]]; then
    python_version="$("${builder_python}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    log "自动识别 Python 版本: ${python_version}"
  else
    log "使用指定 Python 版本: ${python_version}"
  fi

  if [[ -z "${abi_tag}" ]]; then
    major="${python_version%%.*}"
    minor="${python_version#*.}"
    [[ "${major}" =~ ^[0-9]+$ && "${minor}" =~ ^[0-9]+$ ]] ||
      fail "--python-version 必须是 major.minor（例如 3.12），收到: ${python_version}"
    abi_tag="cp${major}${minor}"
    log "自动生成 ABI 标签: ${abi_tag}"
  else
    log "使用指定 ABI 标签: ${abi_tag}"
  fi
fi

# ---------- 汇总目标平台标签 ----------
# 纯函数：不碰全局，便于单独推演；输入逗号分隔，输出逗号分隔（保持顺序去重）。
expand_platform_tags() {
  local raw="$1" fallback="$2"
  local plat plat_clean plat_arch major minor
  # 显式初始化为空数组：bash 4.4+ 在 set -u 下对未赋值数组做 ${#arr[@]} 会报 unbound。
  local -a input=() expanded=() unique=()
  local seen=" "
  IFS=',' read -ra input <<< "${raw}"
  for plat in "${input[@]}"; do
    plat_clean="$(trim "${plat}")"
    [[ -n "${plat_clean}" ]] || continue
    expanded+=("${plat_clean}")
    [[ "${fallback}" -eq 1 ]] || continue
    if [[ "${plat_clean}" =~ ^manylinux_([0-9]+)_([0-9]+)_(.*)$ ]]; then
      major="$((10#${BASH_REMATCH[1]}))"
      minor="$((10#${BASH_REMATCH[2]}))"
      plat_arch="${BASH_REMATCH[3]}"
      if (( major > 2 )) || (( major == 2 && minor > 17 )); then
        expanded+=("manylinux_2_17_${plat_arch}" "manylinux2014_${plat_arch}")
      fi
      if (( major > 2 )) || (( major == 2 && minor > 12 )); then
        expanded+=("manylinux2010_${plat_arch}")
      fi
    elif [[ "${plat_clean}" =~ ^manylinux2014_(.*)$ ]]; then
      plat_arch="${BASH_REMATCH[1]}"
      expanded+=("manylinux_2_17_${plat_arch}" "manylinux2010_${plat_arch}")
    fi
  done
  # 去重（保持顺序）。平台标签通常不到 10 个，用定界字符串做成员判断即可，
  # 不引入关联数组（bash 3.2 / macOS 自带 bash 不支持 `declare -A`）。
  # 空数组在 bash 3.2 + set -u 下展开会报 unbound，先判长度再遍历。
  if [[ ${#expanded[@]} -gt 0 ]]; then
    for plat in "${expanded[@]}"; do
      [[ "${seen}" == *" ${plat} "* ]] && continue
      seen+="${plat} "
      unique+=("${plat}")
    done
  fi
  local IFS=','
  if [[ ${#unique[@]} -eq 0 ]]; then
    printf '\n'
  else
    printf '%s\n' "${unique[*]}"
  fi
}

target_platforms_final=""
if [[ -n "${target_platforms_raw}" ]]; then
  target_platforms_final="$(expand_platform_tags "${target_platforms_raw}" "${auto_fallback}")"
  if [[ "${auto_fallback}" -eq 1 ]]; then
    log "展开后的平台: ${target_platforms_final}"
  fi
elif [[ "${use_download}" -eq 1 ]]; then
  # 由 --arch/--glibc 推出的 manylinux 标签阶梯（无 --target-platform 时）
  target_platforms_final="$(IFS=,; echo "${pip_platforms[*]}")"
  log "目标平台（来自 --arch/--glibc）: ${target_platforms_final}"
fi

# ---------- 获取或构建 wheel ----------
log "准备后端 wheel"
if [[ -n "${target_platforms_final}" ]]; then
  IFS=',' read -ra platform_list <<< "${target_platforms_final}"
  log "目标平台: ${platform_list[*]}"
  download_opts=()
  for plat in "${platform_list[@]}"; do
    plat="$(trim "${plat}")"
    [[ -n "${plat}" ]] || continue
    download_opts+=(--platform "${plat}")
  done
  download_opts+=(--python-version "${python_version}")
  download_opts+=(--abi "${abi_tag}")
  download_opts+=(--only-binary :all:)
  download_opts+=(--no-deps)
  download_opts+=(-d "${wheel_dir}")
  download_opts+=(-r "${package_root}/backend/requirements.lock.txt")

  "${builder_python}" -m pip download "${download_opts[@]}"
else
  log "为当前平台构建 wheel"
  "${builder_python}" -m pip wheel \
    --no-deps \
    --wheel-dir "${wheel_dir}" \
    -r "${package_root}/backend/requirements.lock.txt"
fi

# ---------- 检查后端源码 ----------
log "检查后端源码语法"
PYTHONPYCACHEPREFIX="${staging_dir}/pycache" \
  "${builder_python}" -m compileall -q \
    "${BACKEND_DIR}/app" \
    "${BACKEND_DIR}/alembic"

# ---------- 组装离线包 ----------
log "组装离线包"
cp -R "${BACKEND_DIR}/app" "${package_root}/backend/"
cp -R "${BACKEND_DIR}/alembic" "${package_root}/backend/"
cp "${BACKEND_DIR}/alembic.ini" "${package_root}/backend/"
cp "${BACKEND_DIR}/requirements.txt" "${package_root}/backend/"
cp -R "${FRONTEND_DIR}/dist" "${package_root}/frontend/"
cp "${PROJECT_ROOT}/config.example.yaml" "${package_root}/"
cp "${PROJECT_ROOT}/docs/OFFLINE_DEPLOYMENT.md" "${package_root}/"

# 源码目录里可能已存在 __pycache__（本地开发遗留），打包时一并剔除。
find "${package_root}/backend/app" "${package_root}/backend/alembic" \
  -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true

# ---------- 生成包信息 ----------
python_version_build="$("${builder_python}" -c 'import platform, sys; print(f"{platform.python_implementation()} {sys.version.split()[0]}")')"
platform_info="$("${builder_python}" -c 'import platform; print(f"{platform.system()} {platform.machine()}")')"
cat > "${package_root}/PACKAGE_INFO.txt" <<INFO
Package: ${package_name}
Created: $(date '+%Y-%m-%d %H:%M:%S %z')
Build Python: ${python_version_build}
Build Platform: ${platform_info}
Target Platforms (wheels): ${target_platforms_final:-<built on build system>}
Target glibc floor: ${glibc_floor:-<build machine>}
Target Python version: ${python_version:-<same as build>}
Target ABI: ${abi_tag:-<same as build>}

The wheelhouse is platform-specific. Deploy on a compatible Python, OS, and CPU architecture.
See OFFLINE_DEPLOYMENT.md for installation and startup instructions.
INFO

# ---------- 生成 SHA256 校验和 ----------
log "生成 SHA256SUMS"
write_checksums "${package_root}"

# ---------- 创建归档并保留目录副本 ----------
log "创建归档"
mkdir -p "${output_dir}"
# macOS 自带 tar 会把扩展属性写成 ._ 文件，关闭后包内更干净。
COPYFILE_DISABLE=1 tar -C "${staging_dir}" -czf "${archive_path}" "${package_name}"
cp -R "${package_root}" "${package_path}"
cleanup_staging

# ---------- 完成 ----------
log "离线包已生成"
log "目录:   ${package_path}"
log "压缩包: ${archive_path}"
