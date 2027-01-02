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


def test_gate_forms_submit_on_enter():
    """登录 / 创建账号 / 激活 / 解锁的输入框必须支持回车提交（2026-12-31 用户反馈）。

    此前这些输入框都没绑 keydown：输完工号密码按回车毫无反应，只能拿鼠标点按钮。
    守卫两件事：① auth.js 里有统一的 Enter 绑定且覆盖各输入框；
    ② 绑定的 input id 在 index.html 里真实存在（节点缺失则绑定静默失效）。
    """
    auth = open(os.path.join(_ROOT, "web", "static", "js", "modules", "auth.js"),
                encoding="utf-8").read()
    assert "_bindGateEnterKey" in auth, "auth.js 缺少回车提交绑定"
    assert "e.key !== 'Enter'" in auth and "e.isComposing" in auth, \
        "回车绑定未排除中文输入法选词回车"
    html = _html()
    for el_id in ("glEmpId", "glPwd", "gaEmpId", "gaPwd", "gaPwd2",
                  "gActCode", "lockPwd"):
        assert f"id=\"{el_id}\"" in html, f"index.html 缺少 #{el_id}（回车绑定会失效）"
        assert f"'{el_id}'" in auth, f"auth.js 的回车绑定未覆盖 #{el_id}"


def test_shortcut_settings_complete_and_capture_ignores_modifiers():
    """设置页快捷键重绑（2027-01-01 用户反馈「自定义快捷键没了」）。

    1. 每个可配置动作（SHORTCUT_ACTIONS）都要在设置页有一行可重绑，
       resetShortcuts 的默认值要与 core.js 的 APP_SETTINGS.shortcuts 一致；
    2. 捕获时不能把修饰键本身的 keydown（e.key === 'Control'）当成主键——
       否则点重绑后按 Ctrl+Shift+R 会捕获成 Ctrl+Control，自定义形同失效。
    """
    html = _html()
    settings = open(os.path.join(_ROOT, "web", "static", "js", "modules", "settings.js"),
                    encoding="utf-8").read()
    core = open(os.path.join(_ROOT, "web", "static", "js", "modules", "core.js"),
                encoding="utf-8").read()
    actions = re.findall(r"^\s{2}(\w+):\s*\{\s*label:", settings, re.M)
    assert set(actions) >= {"run_qc", "save_sample", "paste_split", "ocr_capture", "toggle_theme"}, \
        f"SHORTCUT_ACTIONS 不完整：{actions}"
    for a in actions:
        assert f'data-action="{a}"' in html, f"设置页缺少可重绑行：{a}"
        assert f"_startCapture('{a}'" in html, f"设置页缺少重绑按钮：{a}"
    # 默认值一致：core.js 里有的 key，_DEFAULT_SHORTCUTS 里也要有（resetShortcuts 用它）
    for a in re.findall(r"(\w+):\s*\{\s*mods:", core):
        if a in ("run_qc", "save_sample", "paste_split", "ocr_capture", "toggle_theme"):
            assert re.search(rf"_DEFAULT_SHORTCUTS\s*=\s*\{{[\s\S]*?{a}:\s*\{{", settings), \
                f"_DEFAULT_SHORTCUTS 漏了默认快捷键 {a}"
    assert "resetShortcuts" in settings and "_mergeShortcutDefaults({})" in settings, \
        "resetShortcuts 应使用统一默认值（_mergeShortcutDefaults）"
    assert "_MODIFIER_KEYS" in settings and "Control: 1" in settings, \
        "快捷键捕获未过滤修饰键 keydown（Ctrl+Shift+R 会变成 Ctrl+Control）"
    # 后台热键未授权（macOS 辅助功能/输入监控）时设置页要能给出提示
    assert html.count('id="setHotkeyHint"') == 1, "设置页快捷键区缺少（或重复）后台热键状态提示位"
    assert "globalHotkeyStatus" in settings, "settings.js 未查询后台热键授权状态"


def test_shortcuts_dedicated_page():
    """2027-01-02：快捷键设置从系统设置模态里独立成页面（侧栏「快捷键设置」）。

    用户反馈「设置界面里设置每一个功能的快捷键」找不到入口——原写法埋在
    系统设置模态的滚动区底部。现为独立页面，必须有导航、保存按钮，
    且配置列表只此一份（移出模态后不能残留第二份，否则两处显示会分叉）。
    """
    html = _html()
    assert 'data-page="shortcuts"' in html and 'id="page-shortcuts"' in html, \
        "缺少快捷键设置页或其侧栏导航项"
    assert 'onclick="saveShortcutsPage()"' in html, "快捷键设置页缺少保存按钮"
    assert html.count('class="shortcut-list"') == 1, "快捷键列表重复（模态里应已移除）"
    i_page = html.index('id="page-shortcuts"')
    i_list = html.index('class="shortcut-list"')
    i_modal = html.index('id="settingsModal"')
    assert i_page < i_list < i_modal, "快捷键列表应在独立页面内，而不是系统设置模态里"
    settings = open(os.path.join(_ROOT, "web", "static", "js", "modules", "settings.js"),
                    encoding="utf-8").read()
    assert "function saveShortcutsPage" in settings, "settings.js 缺少 saveShortcutsPage"
    body = settings.split("async function saveShortcutsPage", 1)[1].split("\n}", 1)[0]
    assert "/api/v1/settings" in body and "shortcuts: APP_SETTINGS.shortcuts" in body, \
        "保存快捷键页应只提交 shortcuts（不能把未打开的系统设置表单一起提交）"
    assert "applyGlobalHotkeys" in body, "保存后未同步桌面壳全局热键"
    assert "saveShortcutsPage" in settings.split("Object.assign(window,", 1)[1], \
        "saveShortcutsPage 未挂到 window（按钮是行内 onclick）"
    core = open(os.path.join(_ROOT, "web", "static", "js", "modules", "core.js"),
                encoding="utf-8").read()
    assert "shortcuts:" in core.split("PAGE_TITLES = {", 1)[1].split("};", 1)[0], \
        "PAGE_TITLES 缺少 shortcuts 页标题"
    shell = open(os.path.join(_ROOT, "web", "static", "js", "modules", "shell.js"),
                 encoding="utf-8").read()
    assert "pageName === 'shortcuts'" in shell, "switchPage 未加载快捷键设置页"


def test_add_user_ui():
    """2027-01-02：用户管理页「添加用户」界面（工号/姓名/角色/科室/初始密码）。"""
    html = _html()
    assert 'id="addUserModal"' in html, "缺少添加用户模态"
    assert 'onclick="openAddUser()"' in html, "用户管理页缺少「添加用户」按钮"
    for el_id in ("addUserEmpId", "addUserName", "addUserRole", "addUserDept",
                  "addUserPwd", "btnAddUser", "addUserErr"):
        assert f'id="{el_id}"' in html, f"添加用户界面缺少 #{el_id}"
    assert 'value="12345"' in html.split('id="addUserPwd"', 1)[1].split(">", 1)[0], \
        "初始密码应默认填 12345"
    shell = open(os.path.join(_ROOT, "web", "static", "js", "modules", "shell.js"),
                 encoding="utf-8").read()
    for fn in ("openAddUser", "closeAddUser", "submitAddUser"):
        assert f"function {fn}" in shell or f"async function {fn}" in shell, f"shell.js 缺少 {fn}"
    assert "openAddUser, closeAddUser, submitAddUser" in shell, "添加用户函数未挂到 window"
    body = shell.split("async function submitAddUser", 1)[1].split("\n}\n", 1)[0]
    assert "'/api/v1/accounts'" in body and "role" in body and "dept_id" in body, \
        "submitAddUser 未提交 role / dept_id 到 /api/v1/accounts"

