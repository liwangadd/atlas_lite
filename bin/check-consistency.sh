#!/usr/bin/env bash
# 一致性检查（对应 AGENTS.md「硬不变量」）：
#   [1/8] LF 换行 / UTF-8 无 BOM
#   [2/8] CSS gap 声明概览
#   [3/8] services 跨域 import 内部模块校验
#   [4/8] models / schemas 包 __init__ 导出完整性
#   [5/8] 双端枚举与角色常量同步（scripts/check_dual_end_sync.py）
#   [6/8] pages 内联 style 概览（提示性）
#   [7/8] LLM 指令文档结构与 frontmatter
#   [8/8] 样式硬约束（scripts/check_style_rules.py：单归属/裸色值/flex gap/禁用选择器）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

PYTHON=""
if [ -x "${PROJECT_ROOT}/.venv/bin/python" ]; then
  PYTHON="${PROJECT_ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON=python3
fi

fail=0

echo "== [1/8] LF 换行 / UTF-8 无 BOM 检查 =="
if [ -n "${PYTHON}" ]; then
  "${PYTHON}" - <<'PY' || fail=1
from pathlib import Path
import sys

EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".sh", ".yaml", ".yml", ".css", ".html", ".txt"}
SKIP_DIRS = {".git", ".venv", "node_modules", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", "data", "logs", "offline-release"}
bad = False
for path in Path(".").rglob("*"):
    if any(part in SKIP_DIRS for part in path.parts):
        continue
    if not path.is_file() or path.suffix not in EXTS:
        continue
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        print(f"BOM   : {path}")
        bad = True
    if b"\r" in raw:
        print(f"CRLF  : {path}")
        bad = True
if bad:
    sys.exit(1)
PY
fi

echo "== [2/8] gap 用量概览 =="
if [ -d frontend/src/styles ]; then
  gap_total=$(grep -rhoE 'gap[[:space:]]*:' frontend/src/styles --include="*.css" 2>/dev/null | wc -l | tr -d ' ')
  echo "样式里的 gap 声明：${gap_total} 处（grid 合法；flex 违规由 [8/8] 判定）"
fi

echo "== [3/8] services 跨域 import 校验 =="
if [ -d backend/app ]; then
  hits=$(grep -rnE 'from app\.services\.[a-z_]+\._|from app\.services\.[a-z_]+ import _|import app\.services\.[a-z_]+\._' backend/app 2>/dev/null || true)
  if [ -n "${hits}" ]; then
    while IFS= read -r hit; do
      [ -n "${hit}" ] || continue
      file="${hit%%:*}"
      dom=$(printf '%s\n' "${hit}" | sed -E 's/^.*app\.services\.([a-z_]+)(\.| import ).*$/\1/')
      case "${file}" in
        backend/app/services/"${dom}"/*) ;;
        backend/app/services/*)
          echo "跨域 import（违规）：${hit}"
          fail=1
          ;;
        *)
          echo "提示（api 层直连内部模块）：${hit}"
          ;;
      esac
    done <<< "${hits}"
  fi
fi

echo "== [4/8] models / schemas 包导出完整性 =="
if [ -n "${PYTHON}" ] && [ -d backend/app ]; then
  "${PYTHON}" - <<'PY' || fail=1
import ast
from pathlib import Path
import sys

bad = False
for label, pkg in [("models", Path("backend/app/models")), ("schemas", Path("backend/app/schemas"))]:
    if not pkg.is_dir():
        continue
    init_file = pkg / "__init__.py"
    if not init_file.is_file():
        print(f"缺失 {init_file}")
        bad = True
        continue
    init_tree = ast.parse(init_file.read_text(encoding="utf-8"))
    exported = set()
    for node in init_tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                exported.add(alias.asname or alias.name)
    defined = set()
    for py in sorted(pkg.glob("*.py")):
        if py.name == "__init__.py" or py.name == "mixins.py":
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                defined.add(node.name)
    missing = sorted(defined - exported)
    if missing:
        print(f"{label} 未从 __init__.py 导出: {', '.join(missing)}")
        bad = True
if bad:
    sys.exit(1)
PY
fi

echo "== [5/8] 双端枚举与角色同步校验 =="
if [ -n "${PYTHON}" ] && [ -f scripts/check_dual_end_sync.py ]; then
  "${PYTHON}" scripts/check_dual_end_sync.py || fail=1
fi

echo "== [6/8] pages 内联 style 概览 =="
if [ -d frontend/src/pages ]; then
  hits=$(grep -rnE 'style=\{\{' frontend/src/pages 2>/dev/null | cut -d: -f1 | sort | uniq -c | awk '$1 > 5' || true)
  if [ -n "${hits}" ]; then
    echo "提示：以下页面内联 style 超过 5 处："
    echo "${hits}"
  fi
fi

echo "== [7/8] LLM 指令文档结构校验 =="
if [ -n "${PYTHON}" ]; then
  "${PYTHON}" - <<'PY' || fail=1
from pathlib import Path
import sys

bad = False
l0 = Path("AGENTS.md")
if not l0.is_file():
    print("缺失根 AGENTS.md")
    bad = True
else:
    lines = l0.read_text(encoding="utf-8").splitlines()
    if len(lines) > 120:
        print(f"AGENTS.md 行数过多（{len(lines)} > 120）")
        bad = True

l1_docs = [Path("backend/AGENTS.md"), Path("frontend/AGENTS.md")] + sorted(Path("docs/llm").glob("*.md"))
for doc in l1_docs:
    if not doc.is_file():
        print(f"缺失 L1 文档: {doc}")
        bad = True
        continue
    text = doc.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        print(f"L1 文档缺少 frontmatter: {doc}")
        bad = True
        continue
    head = text.split("---", 2)[1]
    for key in ("title:", "apply_to:", "summary:"):
        if key not in head:
            print(f"L1 文档 frontmatter 缺少 {key}: {doc}")
            bad = True
if bad:
    sys.exit(1)
PY
fi

echo "== [8/8] 样式硬约束校验 =="
if [ -n "${PYTHON}" ] && [ -f scripts/check_style_rules.py ]; then
  "${PYTHON}" scripts/check_style_rules.py || fail=1
fi

if [ "${fail}" -ne 0 ]; then
  echo "一致性检查失败"
  exit 1
fi
echo "一致性检查通过"
