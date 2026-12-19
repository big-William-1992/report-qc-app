#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UI 一致性守卫：图标系统 + 对比度 token。

背景（2026-12，v4.5.0）：界面原先用 137 处 emoji 当图标（📋📥📊🔗…），
在不同 Windows 医院终端上渲染不一致、可能缺字或变黑白轮廓，且无法跟随主题色。
现统一为 web/static/icons/sprite.html 里的自绘 SVG（58 个 symbol，1.75 描边，
currentColor 跟随明暗主题）。本测试守住三件事，防止后续改动回退：

1. 源码里不再出现 emoji（在 `web/static/index.html` 与 `js/modules/*.js`）；
2. 每个 `<use href="#i-xxx">` / `ico('xxx')` 引用的图标都真实定义在 sprite 里；
3. sprite 里的描边宽度统一（避免混入 1px/2px 造成视觉不一致）。
"""
import os
import re

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STATIC = os.path.join(_ROOT, "web", "static")
_INDEX = os.path.join(_STATIC, "index.html")
_SPRITE = os.path.join(_STATIC, "icons", "sprite.html")
_MODULES = os.path.join(_STATIC, "js", "modules")

# emoji / 装饰符号范围（覆盖常见表情、杂项符号、Dingbats、变体选择符）。
# 不含中文标点、箭头 →（正文里的流程说明）与分页箭头 ◀ ▶。
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF"   # 表情、交通、符号
    "\u2600-\u27BF"            # 杂项符号、Dingbats（☀✅✏✨…）
    "\u2B00-\u2BFF"            # 箭头/星形杂项
    "\uFE0F]"                  # 变体选择符（emoji 呈现）
)


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _ui_sources():
    """返回 [(相对名, 文本)]：index.html + 所有 JS 模块。"""
    out = [("index.html", _read(_INDEX))]
    for name in sorted(os.listdir(_MODULES)):
        if name.endswith(".js"):
            out.append((f"modules/{name}", _read(os.path.join(_MODULES, name))))
    return out


def _sprite_symbols():
    """sprite 里定义的全部图标名。"""
    return set(re.findall(r'<symbol id="i-([\w-]+)"', _read(_SPRITE)))


def test_no_emoji_icons_in_ui_sources():
    """UI 源码不得再用 emoji 当图标 —— 用 sprite 里的 SVG 替代。"""
    offenders = []
    for name, text in _ui_sources():
        for lineno, line in enumerate(text.splitlines(), 1):
            m = _EMOJI_RE.search(line)
            if m:
                offenders.append(f"{name}:{lineno} 出现 {m.group(0)!r} → {line.strip()[:80]}")
    assert not offenders, (
        "UI 源码里出现 emoji（v4.5.0 已统一换为 SVG 图标）：\n  " + "\n  ".join(offenders[:20])
        + "\n  请改用 ico('name') 或 <svg class=\"ico\"><use href=\"#i-name\"/></svg>，"
          "图标定义在 web/static/icons/sprite.html。"
    )


def test_all_referenced_icons_are_defined():
    """每个被引用的图标（use href 或 ico() 调用）都必须在 sprite 里定义。"""
    defined = _sprite_symbols()
    assert defined, "sprite 里没有任何 symbol，图标系统未生效"

    referenced = set()
    for _name, text in _ui_sources():
        referenced |= set(re.findall(r'#i-([\w-]+)', text))
        referenced |= set(re.findall(r"ico\('([\w-]+)'", text))

    # SEV_META 在 shell.js 里以数据形式给出图标名，正则抓不到字面量 ico('x')，
    # 这里显式补上三个严重度图标。
    referenced |= {"ban", "warning", "info"}

    missing = sorted(referenced - defined)
    assert not missing, (
        f"以下图标被引用但未在 sprite 中定义：{missing}\n"
        f"  已定义：{sorted(defined)}"
    )


def test_sprite_icons_use_uniform_stroke():
    """sprite 图标描边宽度统一为 1.75（圆点/实心填充的 path 除外）。"""
    sprite = _read(_SPRITE)
    # 收集所有 stroke-width 值；允许 1.5（次要装饰线），不允许出现 1 / 2 / 3 等异类
    widths = set()
    for m in re.finditer(r'stroke-width="([\d.]+)"', sprite):
        widths.add(float(m.group(1)))
    allowed = {1.75, 1.5}
    extra = widths - allowed
    assert not extra, (
        f"sprite 里出现非统一描边宽度 {sorted(extra)}，"
        f"只允许 {sorted(allowed)}（保持图标视觉一致）"
    )


def test_index_inlines_current_sprite():
    """index.html 内联的 sprite 必须与 icons/sprite.html 同步（symbol 集合一致）。"""
    index_syms = set(re.findall(r'<symbol id="i-([\w-]+)"', _read(_INDEX)))
    sprite_syms = _sprite_symbols()
    assert index_syms == sprite_syms, (
        "index.html 内联 sprite 与 icons/sprite.html 不同步。\n"
        f"  仅在 index：{sorted(index_syms - sprite_syms)}\n"
        f"  仅在 sprite：{sorted(sprite_syms - index_syms)}\n"
        "  改完 icons/sprite.html 后需重新内联进 index.html。"
    )


def test_status_text_tokens_exist_for_contrast():
    """状态色文字变体（-text）必须定义，且不再用原始状态色作文字色。"""
    css = _read(os.path.join(_STATIC, "css", "style.css"))
    for token in ("--success-text", "--warning-text", "--danger-text"):
        assert token in css, f"缺少对比度文字 token {token}"
    # text-muted 不得回退到不可读的 #b2bec3
    assert "--text-muted: #b2bec3" not in css, (
        "--text-muted 回退到了 #b2bec3（白底仅 1.90:1，不达 WCAG AA）"
    )
