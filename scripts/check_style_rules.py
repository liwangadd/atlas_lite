"""校验 frontend/src/styles 下的样式硬约束：
1. tokens.css 之外禁裸十六进制色值
2. display: flex / inline-flex 规则块内禁 gap 声明
3. 禁止 Chrome 83 不兼容的特性（inset / aspect-ratio / :has() / :is() / :where()）
4. 自定义类单文件归属（同一 .cls 顶层选择器不在多份文件重复定义）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STYLES_DIR = ROOT / "frontend" / "src" / "styles"

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
FORBIDDEN_PROPS = [
    (re.compile(r"(?<![a-zA-Z-])inset\s*:"), "inset (Chrome 87+)"),
    (re.compile(r"(?<![a-zA-Z-])aspect-ratio\s*:"), "aspect-ratio (Chrome 88+)"),
    (re.compile(r"(?<![a-zA-Z-])scrollbar-gutter\s*:"), "scrollbar-gutter (Chrome 94+)"),
    (re.compile(r"(?<![a-zA-Z-])content-visibility\s*:"), "content-visibility (Chrome 85+)"),
    (re.compile(r":has\("), ":has() (Chrome 105+)"),
    (re.compile(r":is\("), ":is() (Chrome 88+)"),
    (re.compile(r":where\("), ":where() (Chrome 88+)"),
]


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _iter_blocks(css: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    depth = 0
    buf_sel = []
    buf_body = []
    for ch in css:
        if ch == "{":
            if depth == 0:
                buf_body = []
            else:
                buf_body.append(ch)
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                blocks.append(("".join(buf_sel).strip(), "".join(buf_body).strip()))
                buf_sel = []
                buf_body = []
            else:
                buf_body.append(ch)
        else:
            if depth == 0:
                buf_sel.append(ch)
            else:
                buf_body.append(ch)
    return blocks


def main() -> int:
    if not STYLES_DIR.is_dir():
        print("跳过样式检查（frontend/src/styles 不存在）")
        return 0
    css_files = sorted(STYLES_DIR.rglob("*.css"))
    bad = False
    class_owners: dict[str, set[str]] = {}

    for path in css_files:
        rel = str(path.relative_to(ROOT))
        raw = _strip_comments(path.read_text(encoding="utf-8"))
        is_tokens = path.name == "tokens.css"
        is_overrides = path.name == "antd-v4-overrides.css"

        # 1. 裸色值
        if not is_tokens:
            for m in HEX_RE.finditer(raw):
                print(f"裸色值 [{rel}]: {m.group(0)}（请迁入 tokens.css）")
                bad = True

        # 2. 禁用 Chrome 84+ 特性
        for pat, desc in FORBIDDEN_PROPS:
            if pat.search(raw):
                print(f"不兼容 Chrome 83 [{rel}]: {desc}")
                bad = True

        # 3. flex 容器禁 gap & 顶层单类归属
        for sel, body in _iter_blocks(raw):
            if sel.startswith("@media"):
                sub_blocks = _iter_blocks(body)
            else:
                sub_blocks = [(sel, body)]
            for s, b in sub_blocks:
                if re.search(r"display\s*:\s*(inline-)?flex\b", b):
                    if re.search(r"(?<![a-zA-Z-])(row-|column-)?gap\s*:", b):
                        print(f"flex 容器禁 gap [{rel}]: {s}")
                        bad = True
                if not is_overrides and not is_tokens and not sel.startswith("@"):
                    for part in s.split(","):
                        part = part.strip()
                        if re.fullmatch(r"\.[a-z][a-z0-9-]*", part):
                            if not part.startswith(".ant-"):
                                class_owners.setdefault(part, set()).add(rel)

    for cls, owners in sorted(class_owners.items()):
        if len(owners) > 1:
            print(f"重复类定义 {cls}: {', '.join(sorted(owners))}")
            bad = True

    if bad:
        return 1
    print(f"样式硬约束通过（扫描 {len(css_files)} 份 CSS）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
