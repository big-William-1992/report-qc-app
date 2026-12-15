#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""index.html 结构契约：前端 JS 依赖的 DOM 节点必须真实存在。

背景（2026-12）：#confirmModal 的结构从未写进 index.html，而 core.js 的
confirmAction() 依赖它——节点缺失时直接 resolve(false)，于是全站 11 处
`if (!(await confirmAction(...))) return;` 全部静默失效：删除样本、恢复备份、
停用账号、安装更新… 点了等于取消，且没有任何提示。这类「JS 找不到节点」的
错误单测查不出，这里用结构断言把关键节点锁住。
"""
import os
import re

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_INDEX = os.path.join(_ROOT, "web", "static", "index.html")


def _html():
    return open(_INDEX, encoding="utf-8").read()


def test_confirm_modal_markup_exists():
    """#confirmModal 及 core.js 依赖的子节点必须在 index.html 中。"""
    html = _html()
    for el_id in ("confirmModal", "confirmModalTitle", "confirmModalMsg",
                  "confirmModalOk"):
        assert f'id="{el_id}"' in html, f"index.html 缺少 #{el_id}"
    # 关闭/取消走 false，确定走 true——接错线会让确认框恒等于「取消」
    assert 'onclick="confirmModalResolve(false)"' in html, \
        "确认框缺少 onclick=confirmModalResolve(false)"
    assert 'onclick="confirmModalResolve(true)"' in html, \
        "确认框缺少 onclick=confirmModalResolve(true)"


def test_every_modal_overlay_has_dismiss_control():
    """每个可关闭的模态都要有 .modal-close，否则 Esc/读屏器无从关闭。

    lockModal（会话锁）刻意不可关闭，反向断言它没有关闭按钮，防止误加。
    """
    html = _html()
    overlays = re.findall(
        r'<div class="modal-overlay"[^>]*id="([^"]+)"[^>]*>(.*?)(?=<div class="modal-overlay"|<!-- Toast)',
        html, re.S)
    assert overlays, "index.html 未匹配到任何 .modal-overlay"
    checked = 0
    for oid, body in overlays:
        if oid == "lockModal":
            assert 'class="modal-close"' not in body, \
                "lockModal 是会话锁，不应提供关闭按钮"
            continue
        checked += 1
        assert 'class="modal-close"' in body, f"{oid} 缺少 .modal-close 关闭按钮"
    assert checked >= 5, f"只解析到 {checked} 个可关闭模态，正则可能失效"


def test_modal_aria_coverage():
    """每个模态都要有 role=dialog / aria-modal / aria-labelledby，关闭按钮有可读名。

    UI-ALIGNMENT-CHECKLIST §1 曾把这三行标成 ✅，实际只有 confirmModal 有——
    状态标记必须由测试兜底，否则文档会再次漂移。
    """
    html = _html()
    dialogs = html.count('role="dialog"')
    assert dialogs >= 10, f"只有 {dialogs} 个 role=dialog"
    assert html.count('aria-modal="true"') == dialogs, "aria-modal 数量与 role=dialog 不一致"
    assert html.count("aria-labelledby=") == dialogs, "aria-labelledby 数量与 role=dialog 不一致"
    closes = html.count('class="modal-close"')
    labelled = len(re.findall(r'<button class="modal-close"[^>]*aria-label="关闭"', html))
    assert labelled == closes, f"{closes - labelled} 个关闭按钮缺 aria-label"
    assert '<nav class="sidebar-nav" aria-label=' in html, "侧边导航缺 aria-label"
