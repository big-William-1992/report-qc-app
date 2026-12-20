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

# 界面里当图标/装饰用的符号（v4.5.0 已全部换成 SVG）。
# 范围刻意放宽：2026-12 审核发现初版只覆盖 U+1F300+/U+2600-27BF，
# 漏掉了 ▶(25B6) ◀(25C0) ↺(21BA) ↩(21A9) ⏰(23F0) ⏳(23F3) ℹ(2139) 等，
# 导致 12 处残留全绿通过。现在把箭头块、杂项技术符号块、几何图形块一并纳入。
#
# 保留（不算违规，故排除）：
#   →(2192) ←(2190)  正文里的流程说明（「识别 → 质控 → 入库」、注释、toast）
#   ① ② ③(U+2460-)   有序说明里的序号
#   ×(00D7) ·(00B7)  中文排版标点
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF"   # 表情、交通、符号
    "\u2600-\u27BF"            # 杂项符号、Dingbats（☀✅✏✨…）
    "\u2B00-\u2BFF"            # 箭头/星形杂项
    "\u2300-\u23FF"            # 技术符号（⏰闹钟 ⏳沙漏 ⌚⌨…）
    "\u2139-\u2139"            # ℹ 信息符号（审核漏掉的那类）
    "\u25A0-\u25FF"            # 几何图形（▶◀▲▼●◆…）
    "\u2190-\u21FF"            # 箭头块（↺↩↔↑↓…，但下面排除 →/←）
    "\uFE0F]"                  # 变体选择符（emoji 呈现）
)

# 在箭头块里放行的字符：仅正文说明用的 →/←
_ARROW_OK = set("\u2192\u2190")


def _find_icon_offenders(text):
    """返回该文本里所有「当图标用的符号」出现位置。

    箭头块里的 →/← 放行；① 等序号不在 _EMOJI_RE 范围内，天然放行。
    """
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in _EMOJI_RE.finditer(line):
            if m.group(0) in _ARROW_OK:
                continue
            hits.append((lineno, m.group(0), line.strip()))
    return hits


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
    """UI 源码不得再用 emoji / 装饰符号当图标 —— 用 sprite 里的 SVG 替代。"""
    offenders = []
    for name, text in _ui_sources():
        for lineno, sym, line in _find_icon_offenders(text):
            offenders.append(f"{name}:{lineno} 出现 {sym!r} (U+{ord(sym):04X}) → {line[:80]}")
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


# ---- 对比度（WCAG AA）----
def _lum(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = f(r), f(g), f(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(fg, bg):
    a, b = _lum(fg), _lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _css_block(css, selector):
    """取 CSS 里某个选择器块内的 token 定义（:root 或 [data-theme="dark"]）。"""
    import re
    m = re.search(re.escape(selector) + r"\s*\{(.*?)\n\}", css, re.S)
    assert m, f"找不到 CSS 块 {selector}"
    return {k: v for k, v in re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})", m.group(1))}


def test_status_text_tokens_exist_for_contrast():
    """状态色文字变体（-text）必须定义，且不再用原始状态色作文字色。"""
    css = _read(os.path.join(_STATIC, "css", "style.css"))
    for token in ("--success-text", "--warning-text", "--danger-text"):
        assert token in css, f"缺少对比度文字 token {token}"
    assert "--text-muted: #b2bec3" not in css, (
        "--text-muted 回退到了 #b2bec3（白底仅 1.90:1，不达 WCAG AA）"
    )


def test_light_theme_text_contrast_meets_aa():
    """亮色主题：所有文字色 token 在白底/浅徽章底上 ≥ 4.5:1。"""
    css = _read(os.path.join(_STATIC, "css", "style.css"))
    root = _css_block(css, ":root")
    checks = [
        ("--text-muted", root.get("--text-muted"), "#ffffff"),
        ("--success-text", root.get("--success-text"), root.get("--success-light")),
        ("--warning-text", root.get("--warning-text"), root.get("--warning-light")),
        ("--danger-text", root.get("--danger-text"), root.get("--danger-light")),
    ]
    bad = []
    for name, fg, bg in checks:
        assert fg and bg, f"{name} 或其浅底未定义"
        c = _contrast(fg, bg)
        if c < 4.5:
            bad.append(f"{name} {fg} on {bg} = {c:.2f}:1")
    assert not bad, "亮色主题对比度不足 4.5:1：\n  " + "\n  ".join(bad)


def test_dark_theme_text_contrast_meets_aa():
    """暗色主题：文字色 token 必须**在暗色块里被覆盖**且 ≥ 4.5:1。

    背景（2026-12 审核）：v4.5.0 初版只在 :root 加深了 -text，暗色没覆盖 →
    暗卡片上只有 3.1~3.5:1，比修复前（旧原色 4.4~7.1）更差。这条守着它。
    """
    css = _read(os.path.join(_STATIC, "css", "style.css"))
    root = _css_block(css, ":root")
    dark = _css_block(css, '[data-theme="dark"]')

    bad = []
    for token in ("--success-text", "--warning-text", "--danger-text"):
        if token not in dark:
            bad.append(f"{token} 未在暗色主题覆盖（会继承 :root 的深色，暗底不可读）")
            continue
        for bg_token in ("--card-bg", "--body-bg"):
            bg = dark.get(bg_token)
            c = _contrast(dark[token], bg)
            if c < 4.5:
                bad.append(f"{token} {dark[token]} on {bg_token} {bg} = {c:.2f}:1")

    if "--text-muted" in dark:
        c = _contrast(dark["--text-muted"], dark["--card-bg"])
        if c < 4.5:
            bad.append(f"--text-muted {dark['--text-muted']} on 暗卡片 = {c:.2f}:1")

    assert not bad, "暗色主题对比度不足 4.5:1：\n  " + "\n  ".join(bad)


def test_index_inline_sprite_matches_source_file():
    """index.html 内联的 sprite 必须与 icons/sprite.html **逐字节**一致。

    初版测试只比较 symbol 名字集合，改了 path / 描边却不改名字时静默通过，
    正是 AGENTS.md §7 说的「写了但从不生效」。现在直接比对整块内容。
    """
    import subprocess
    import sys
    tool = os.path.join(_ROOT, "tools", "sync_icons.py")
    r = subprocess.run([sys.executable, tool, "--check"], capture_output=True, text=True)
    assert r.returncode == 0, (
        "index.html 内联 sprite 与 icons/sprite.html 不同步：\n"
        + (r.stdout + r.stderr).strip()
        + "\n  改完 icons/sprite.html 后跑 `python tools/sync_icons.py`。"
    )


def test_no_dead_icons():
    """sprite 里的每个图标都必须至少被引用一次（死图标是 AGENTS.md §14.0 的死代码）。"""
    import re
    defined = _sprite_symbols()
    referenced = set()
    for _name, text in _ui_sources():
        referenced |= set(re.findall(r'#i-([\w-]+)', text))
        referenced |= set(re.findall(r"ico\('([\w-]+)'", text))
    # 动态引用（字面量抓不到）：
    #   SEV_META 的 ban/warning/info；qc.js _showQcError 按错误类型挑的图标
    referenced |= {"ban", "warning", "info", "globe", "wrench", "lock", "clock", "file"}
    dead = sorted(defined - referenced)
    assert not dead, (
        f"以下图标定义了但从未被引用，属死代码，请从 sprite.html 删除：{dead}"
    )
