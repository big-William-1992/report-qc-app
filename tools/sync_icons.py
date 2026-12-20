#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 web/static/icons/sprite.html 内联进 index.html（图标系统的唯一同步入口）。

背景（2026-12，v4.5.0 代码审核）：<use href="#i-x"> 只能引用**同一文档内**的
symbol，所以 sprite 必须内联进 index.html。但若两处各改一份，就会变成 AGENTS.md §7
禁止的「第二套实现」——改了 sprite.html 而 index.html 没跟上，界面静默不生效。

本脚本把 icons/sprite.html 定为**唯一源**，index.html 里的内联块是它的生成产物：

    python tools/sync_icons.py          # 从 sprite.html 重新生成 index.html 内联块
    python tools/sync_icons.py --check  # 只校验是否同步（CI 用），不同步则退出码 1

index.html 里的内联块由下面两个标记界定，勿手改：
    <!-- BEGIN:icons-sprite -->  ...  <!-- END:icons-sprite -->
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPRITE = ROOT / "web" / "static" / "icons" / "sprite.html"
INDEX = ROOT / "web" / "static" / "index.html"

BEGIN = "<!-- BEGIN:icons-sprite -->"
END = "<!-- END:icons-sprite -->"
_BLOCK_RE = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _render_block(sprite_text: str) -> str:
    """把 sprite.html 渲染成 index.html 里的内联块。

    sprite.html 顶层是 <svg ...> ... </svg>，内联时补上 id/display 等属性。
    """
    inner = sprite_text.split(">", 1)[1] if sprite_text.lstrip().startswith("<svg") else sprite_text
    # 去掉末尾的 </svg>，内联块自己收尾
    inner = inner.rsplit("</svg>", 1)[0]
    return (
        BEGIN + "\n"
        '<svg id="svg-sprite" xmlns="http://www.w3.org/2000/svg" '
        'style="display:none" aria-hidden="true">'
        + inner.rstrip()
        + "\n</svg>\n"
        + END
    )


def _current_block(index_text: str) -> str | None:
    m = _BLOCK_RE.search(index_text)
    return m.group(0) if m else None


def main(argv: list[str]) -> int:
    check = "--check" in argv
    if not SPRITE.exists():
        print(f"✗ 找不到 {SPRITE}", file=sys.stderr)
        return 1
    if not INDEX.exists():
        print(f"✗ 找不到 {INDEX}", file=sys.stderr)
        return 1

    sprite_text = _read(SPRITE)
    index_text = _read(INDEX)
    new_block = _render_block(sprite_text)
    old_block = _current_block(index_text)

    if old_block is None:
        print(
            f"✗ index.html 里找不到标记 {BEGIN} / {END}，无法同步。\n"
            f"  请在 <body> 后加入这两个标记再运行。",
            file=sys.stderr,
        )
        return 1

    if check:
        if old_block != new_block:
            print(
                "✗ index.html 内联的 sprite 与 icons/sprite.html 不同步。\n"
                "  运行 `python tools/sync_icons.py` 重新生成。",
                file=sys.stderr,
            )
            return 1
        print(f"✅ index.html 内联 sprite 与 icons/sprite.html 同步（{sprite_text.count('<symbol id=')} 个图标）")
        return 0

    if old_block == new_block:
        print("✅ 已是最新，无需改动")
        return 0
    index_text = index_text.replace(old_block, new_block, 1)
    INDEX.write_text(index_text, encoding="utf-8")
    print(f"✅ 已同步 {sprite_text.count('<symbol id=')} 个图标到 index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
