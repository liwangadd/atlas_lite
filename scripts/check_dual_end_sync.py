"""校验后端 core/constants.py 与前端 utils/metaOptions.ts 中的枚举集合完全一致。"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONSTANTS_PY = ROOT / "backend" / "app" / "core" / "constants.py"
OPTIONS_TS = ROOT / "frontend" / "src" / "utils" / "metaOptions.ts"

ENUM_NAMES = (
    "USER_ROLES",
    "DATA_SOURCE_TYPES",
    "TABLE_TYPES",
    "ENTITY_TYPES",
    "PROCESS_TYPES",
    "LINEAGE_DIRECTIONS",
    "AUDIT_ACTIONS",
)


def _extract_py_tuples(path: Path) -> dict[str, list[str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in ENUM_NAMES:
                    if isinstance(node.value, (ast.Tuple, ast.List)):
                        vals = [
                            elt.value
                            for elt in node.value.elts
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                        ]
                        result[target.id] = vals
    return result


def _extract_ts_arrays(path: Path) -> dict[str, list[str]]:
    text = path.read_text(encoding="utf-8")
    result: dict[str, list[str]] = {}
    for name in ENUM_NAMES:
        m = re.search(rf"export const {name}\s*=\s*\[([^\]]*)\]", text, re.S)
        if m:
            vals = re.findall(r'"([^"]+)"', m.group(1))
            result[name] = vals
    return result


def main() -> int:
    if not CONSTANTS_PY.is_file() or not OPTIONS_TS.is_file():
        print("跳过双端同步检查（常量文件尚未创建）")
        return 0
    py_enums = _extract_py_tuples(CONSTANTS_PY)
    ts_enums = _extract_ts_arrays(OPTIONS_TS)
    bad = False
    for name in ENUM_NAMES:
        pv = py_enums.get(name)
        tv = ts_enums.get(name)
        if pv is None:
            print(f"后端缺失枚举: {name}")
            bad = True
        elif tv is None:
            print(f"前端缺失枚举: {name}")
            bad = True
        elif pv != tv:
            print(f"枚举不一致 {name}:\n  backend : {pv}\n  frontend: {tv}")
            bad = True
    if bad:
        return 1
    print(f"双端枚举一致（共 {len(ENUM_NAMES)} 组）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
