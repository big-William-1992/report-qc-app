#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""前端产物门禁：模块语法 + bundle 同步 + 真解析。

背景（2026-12）：shell.js 曾把语句写进模板字面量，产生未闭合反引号，
app.bundle.js 整体 SyntaxError → SPA 白屏。tools/rebuild_bundle.py 的正则
校验（import/export 残留、顶层重复声明）查不出这种错误，测试也全绿，
直到用 node 才发现。这里把「真解析」补进测试，杜绝再次带病发布。
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MODULES = os.path.join(_ROOT, "web", "static", "js", "modules")
_BUNDLE = os.path.join(_ROOT, "web", "static", "js", "app.bundle.js")
_INDEX = os.path.join(_ROOT, "web", "static", "index.html")
_NODE = shutil.which("node")


def _bundle_text() -> str:
    with open(_BUNDLE, encoding="utf-8") as fh:
        return fh.read()


def test_index_loads_bundle_as_classic_script():
    """index.html 必须用经典脚本方式加载 bundle（file:// 下 ES 模块会被 CORS 拦）。"""
    html = open(_INDEX, encoding="utf-8").read()
    assert "js/app.bundle.js" in html, "index.html 未加载 app.bundle.js"
    for m in re.finditer(r"<script[^>]*src=[\"']js/app\.bundle\.js[^>]*>", html):
        assert 'type="module"' not in m.group(0), (
            "app.bundle.js 被当成 ES 模块加载——file:// 下会被 CORS 拦截")


def test_bundle_has_no_top_level_import_export():
    """经典脚本里 import/export 是语法错误（本次事故的直接原因）。"""
    bad = re.findall(r"^(?:import|export)\s.*$", _bundle_text(), re.M)
    assert not bad, (
        "app.bundle.js 含顶层 import/export，浏览器会 SyntaxError 导致整个前端不执行：\n"
        + "\n".join(bad[:5])
        + "\n修复：python3 tools/rebuild_bundle.py")


def _node_check(path):
    r = subprocess.run([_NODE, "--check", path],
                       capture_output=True, text=True, timeout=60)
    return r.returncode, (r.stderr or r.stdout or "").strip()


def test_bundle_in_sync_with_modules():
    """modules/*.js 改了必须重新跑 tools/rebuild_bundle.py。"""
    r = subprocess.run(
        [sys.executable, os.path.join(_ROOT, "tools", "rebuild_bundle.py"),
         "--check"],
        capture_output=True, text=True, cwd=_ROOT, timeout=120)
    assert r.returncode == 0, (
        f"bundle 与模块不同步或校验失败：\n{r.stdout}\n{r.stderr}")


def test_both_bundle_entrypoints_agree():
    """`build_bundle.py` 与 `rebuild_bundle.py` 必须给出同样的判定。

    2026-12-17 实例：两个脚本各有一份独立实现，对空行处理不同 → 产物逐字节
    不同。AGENTS.md / `scripts/check_all.sh` 让人跑前者，CI 跑后者，于是
    **照文档做反而生成 CI 拒绝的产物**，本机还全绿。现只保留
    `rebuild_bundle.py` 一份实现，`build_bundle.py` 退化为转发壳；
    本用例防止它再长出第二套实现。
    """
    results = {}
    for name in ("rebuild_bundle.py", "build_bundle.py"):
        r = subprocess.run(
            [sys.executable, os.path.join(_ROOT, "tools", name), "--check"],
            capture_output=True, text=True, cwd=_ROOT, timeout=120)
        results[name] = r.returncode
    assert results["rebuild_bundle.py"] == results["build_bundle.py"] == 0, (
        f"两个打包入口判定不一致（说明 build_bundle.py 又有了自己的实现）：{results}")


@pytest.mark.skipif(not _NODE, reason="本机无 node，跳过 JS 语法解析")
def test_every_module_parses():
    failures = []
    for name in sorted(os.listdir(_MODULES)):
        if not name.endswith(".js"):
            continue
        rc, err = _node_check(os.path.join(_MODULES, name))
        if rc != 0:
            failures.append(f"{name}:\n{err}")
    assert not failures, "模块存在语法错误：\n" + "\n".join(failures)


@pytest.mark.skipif(not _NODE, reason="本机无 node，跳过 JS 语法解析")
def test_bundle_parses():
    """整包必须能被当成经典脚本解析（AGENTS.md §1：不能是 ES 模块）。"""
    assert os.path.isfile(_BUNDLE), "缺少 app.bundle.js"
    rc, err = _node_check(_BUNDLE)
    assert rc == 0, f"app.bundle.js 语法错误：\n{err}"


@pytest.mark.skipif(not _NODE, reason="本机无 node，跳过 JS 语法解析")
def test_bundle_has_no_module_syntax():
    """产物必须是经典脚本：file:// 下 ES 模块会被 CORS 拦截。"""
    text = open(_BUNDLE, encoding="utf-8").read()
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        assert not (s.startswith("import ") or s.startswith("export ")), \
            f"第 {i} 行残留模块语法：{s[:80]}"


def test_bundle_runs_startup_gate():
    """bundle 必须在顶层调用 bootstrapGate()。

    启动调用原本只写在 app.js 里，而 app.js 不参与打包 → 调用整体丢失：
    全新安装直接落进工作台且显示「未登录」，免责声明/建号闸门永远不出现。
    这里按「顶格（无缩进）的调用」断言，排除 gateAccept 内部那次调用。
    """
    lines = open(_BUNDLE, encoding="utf-8").read().splitlines()
    calls = [i for i, line in enumerate(lines, 1) if line == "bootstrapGate();"]
    assert calls, "app.bundle.js 顶层缺少启动调用 bootstrapGate();"


def test_bundle_auto_update_check_wiring():
    """启动时 + 每 24h 自动检查更新必须接线（VERSION_LIFECYCLE §5 第 1 步）。

    此前只有设置页的手动按钮，文档承诺的定时检查一直没实现。
    """
    text = open(_BUNDLE, encoding="utf-8").read()
    assert "setInterval(autoCheckUpdate," in text, "缺少 24h 定时复查"
    assert "xy-update-last-check" in text, "缺少 24h 去重时间戳"
    assert "if (!AUTH.empId || !_updCheckDue()) return false;" in text, \
        "自动检查缺少登录态 / 24h 节流守卫"
    assert "_startAutoUpdateCheck();" in text, "未在 refreshUserUI 接入自动检查"


def test_auto_update_check_failure_backoff():
    """自动检查失败必须写时间戳并退避 1h（不是每次启动都重试）。

    2026-12-15 前失败路径不写时间戳 → 服务端不可达时每个工作台会话启动
    都会重打 /update/check，医院多机同出口会白烧 GitHub 配额。
    成功仍走 24h 窗口；旧格式纯数字时间戳按成功处理（迁移兼容）。
    """
    text = open(_BUNDLE, encoding="utf-8").read()
    assert "_UPD_RETRY_MS" in text, "缺少失败退避窗口常量"
    assert "_markUpdCheck(false)" in text, "失败路径未写时间戳"
    assert text.count("_markUpdCheck(false)") >= 2, \
        "http 错误与网络异常两条失败路径都要退避"
    assert "_markUpdCheck(true)" in text, "成功路径未写时间戳"
    assert "o.ok !== false" in text, "缺少旧格式时间戳的迁移兼容"
    assert "ok ? _UPD_CHECK_MS : _UPD_RETRY_MS" in text, \
        "成功/失败必须使用不同复查窗口"


def test_modal_keyboard_contract():
    """模态键盘契约：Esc 关任意可关闭模态 + Tab 焦点陷阱 + 焦点归还。

    原先 Esc 只认 OCR/确认框（设置、规则、导出、样本、更新都关不掉），
    且打开模态时焦点留在底层页面，Tab 会跳进被遮住的内容。
    """
    text = open(_BUNDLE, encoding="utf-8").read()
    assert "key !== 'Tab'" in text, "缺少 Tab 焦点陷阱"
    assert "topModalOverlay(true)" in text, "Esc 未走通用模态关闭"
    assert "_modalObserver" in text, "缺少模态开/关的焦点观察器"
    assert ".sc-rebind.capturing" in text, "快捷键捕获时焦点陷阱未让路"
    assert "function topModalOverlay(" in text, "topModalOverlay 未打进产物"


def test_toast_variants_have_css():
    """JS 里用到的 toast 变体必须在 CSS 里有对应背景色。

    2026-12-17 实例：`toast(msg, 'warn')` 全仓有 17 处调用，而 style.css 只定义了
    `.toast.success/.error/.info` —— `.toast.warn` 没有背景色，toast 基础样式是
    `color:#fff` 且无 background → **白字白底，等于没提示**。此类"用了但没定义"
    不会报错，只会让告警静默消失。
    """
    import re as _re

    bundle = open(_BUNDLE, encoding="utf-8").read()
    css = open(os.path.join(_ROOT, "web", "static", "css", "style.css"),
               encoding="utf-8").read()
    used = set(_re.findall(r"toast\([^)]*?,\s*['\"]([a-z]+)['\"]", bundle))
    assert used, "没扫到任何 toast 变体，守卫可能失效"
    missing = sorted(v for v in used if f".toast.{v}" not in css)
    assert not missing, (
        f"这些 toast 变体在 style.css 里没有定义（会渲染成白字无背景）：{missing}")
