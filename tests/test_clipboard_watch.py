#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「复制即质控」守卫（2026-12-21 重做）。

原实现有四个硬伤，这里逐条钉住：

1. 开关默认关且**不持久化**——`_CLIP_WATCH` 是 desktop_app.py 的进程内变量，
   `saveSettings()` 的 payload 里没有这个键 → 每次重启都要重新去设置页勾。
2. **零过滤**——复制个病人姓名、一条链接，都会立刻冲掉描述/诊断框并跑质控。
3. 结果跑完窗口在后面，医生看不见，等于没省事。
4. 无任何测试覆盖。

对应断言：
- `clip_watch` / `clip_watch_focus` 必须在后端默认设置里（否则 PUT 直接丢弃，
  永远存不进去）且 deps.py 不许再有第二份 `_DEFAULT_SETTINGS`（AGENTS.md §7/§14.0）。
- `onClipboardCopy` 必须先过 `isReportLike` 和 `_qcInputsDirty` 两道闸门才填框。
- 置前必须调桥方法 `show_app`（下划线）；写成 `showApp` 会静默失效
  （本仓此类事故已发生多次，见 AGENTS.md §7）。
- 启动恢复必须带 `immediate=false`，否则开机就把剪贴板里的旧报告跑一遍。
"""
import os
import re
import shutil
import subprocess

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MODULES = os.path.join(_ROOT, "web", "static", "js", "modules")
_QC = os.path.join(_MODULES, "qc.js")
_RULES = os.path.join(_MODULES, "rules.js")
_SETTINGS_JS = os.path.join(_MODULES, "settings.js")
_INDEX = os.path.join(_ROOT, "web", "static", "index.html")
_MAIN = os.path.join(_ROOT, "server", "main.py")
_DEPS = os.path.join(_ROOT, "server", "deps.py")
_DESKTOP = os.path.join(_ROOT, "desktop_app.py")
_NODE = shutil.which("node")


def _read(p) -> str:
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def _js_fn(src: str, name: str) -> str:
    """取出顶层 `[async] function name(...) { ... }` 的源码（顶格闭合括号为界）。"""
    m = re.search(r"^(?:async )?function %s\(.*?^\}\n" % re.escape(name), src, re.S | re.M)
    assert m, f"未找到函数 {name}"
    return m.group(0)


def _run_node(script: str) -> str:
    if not _NODE:
        pytest.skip("未安装 node，跳过 JS 行为测试")
    proc = subprocess.run([_NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


# ---------------------------------------------------------------- 闸门 1：报告识别

def test_is_report_like_rejects_non_reports():
    """复制姓名/链接/密码等普通文本不得触发质控（原实现会直接冲掉报告框）。

    判据是结构（诊断标题不在行首 → 前面有描述正文），不是长度。所以断言里既有
    「短但结构完整 → 收」也有「长但标题在行首 → 弃」，防止有人改回长度法。
    """
    src = _read(_QC)
    body = _js_fn(src, "isReportLike")
    min_line = re.search(r"^const CLIP_REPORT_MIN_CHARS = \d+;$", src, re.M).group(0)
    heading = re.search(r"^const CLIP_IMP_HEADING = .*?;$", src, re.M | re.S).group(0)
    script = f"""
{min_line}
{heading}
{body}
const cases = [
  // 普通文本：不是报告
  ["张三", false],
  ["https://pacs.example.com/report/123", false],
  ["床号12 李四 女 45岁 胸部CT平扫", false],
  ["", false],
  // 长文本但诊断标题在行首 → 没有描述正文，不是整段报告
  ["影像诊断：左肺上叶占位，建议增强扫描进一步明确性质，并结合临床随访观察变化情况。", false],
  // 精简但结构完整的真报告（曾因 40 字下限被误杀）
  ["检查所见：双肺纹理清晰。\\n影像诊断：胸部CT未见明显异常。", true],
  ["胸部CT平扫：\\n双肺纹理清晰，未见实质性病变，各叶段支气管通畅。\\n1.影像诊断：未见明显异常", true],
  // 换行前有正文、结论用「印象」措辞
  ["双肺门不大，纵隔居中。\\n印象：未见明显异常", true],
];
let bad = [];
for (const [t, want] of cases) {{
  const got = isReportLike(t);
  if (got !== want) bad.push(JSON.stringify(t).slice(0, 40) + " → " + got + " (want " + want + ")");
}}
if (bad.length) {{ console.error(bad.join("\\n")); process.exit(1); }}
console.log("ok");
"""
    assert _run_node(script) == "ok"


def test_paste_and_clip_share_one_heading_rule():
    """粘贴分栏与剪贴板监听必须用同一份判据——两份正则会漂，导致同一段文本两处结论不同。"""
    src = _read(_QC)
    paste_body = _js_fn(src, "_pasteAutoSplit")
    assert "CLIP_IMP_HEADING" in paste_body, (
        "_pasteAutoSplit 又写了自己的正则，改成复用 CLIP_IMP_HEADING")
    clip_body = _js_fn(src, "isReportLike")
    assert "CLIP_IMP_HEADING" in clip_body


# ---------------------------------------------------------------- 闸门 2：不覆盖手打内容

def test_dirty_check_protects_handwritten_input():
    """框里有手打内容时不得覆盖；剪贴板自动填入（带 fromClip 标记）可被下一份覆盖。"""
    src = _read(_QC)
    body = _js_fn(src, "_qcInputsDirty")
    script = f"""
function mk(value, fromClip) {{
  return {{ value: value, dataset: fromClip ? {{ fromClip: "1" }} : {{}} }};
}}
let els = {{}};
const document = {{ getElementById: (id) => els[id] || null }};
{body}
function check(findingsEl, impressionEl, want) {{
  els = {{ findingsText: findingsEl, impressionText: impressionEl }};
  const got = _qcInputsDirty();
  if (got !== want) {{
    console.error("got " + got + " want " + want);
    process.exit(1);
  }}
}}
check(mk("", false), mk("", false), false);          // 双空 → 不脏
check(mk("手打描述", false), mk("", false), true);    // 手打非空 → 脏
check(mk("", false), mk("手打结论", false), true);    // 手打结论 → 脏
check(mk("自动填入", true), mk("自动填入", true), false); // 全是剪贴板填的 → 不脏
check(mk("自动填", true), mk("手打改了", false), true);   // 一个改过 → 脏
console.log("ok");
"""
    assert _run_node(script) == "ok"


def test_fill_helper_sets_and_clears_clip_flag():
    """_fillFromText 第三参数必须双向生效：true 打标记、false 清除残留标记。

    只打不清的话，一键采纳修正后原本受保护的手打内容会被误标成「自动填入」，
    下一份剪贴板报告就把它覆盖了。
    """
    src = _read(_QC)
    body = _js_fn(src, "_fillFromText")
    script = f"""
function mk() {{ return {{ value: "", dataset: {{}} }}; }}
let f = mk(), i = mk();
const document = {{
  getElementById: (id) => id === "findingsText" ? f : id === "impressionText" ? i : null
}};
{body}
// 1. 默认（true）→ 打标记
_fillFromText("描述", "结论");
if (f.dataset.fromClip !== "1" || i.dataset.fromClip !== "1") {{
  console.error("默认未打 fromClip 标记"); process.exit(1);
}}
// 2. 显式 false → 清除既有标记（不是「不清」）
_fillFromText("描述2", "结论2", false);
if ("fromClip" in f.dataset || "fromClip" in i.dataset) {{
  console.error("fromClip=false 未清除残留标记"); process.exit(1);
}}
// 3. 字数统计跟随
if (f.value !== "描述2") {{ console.error("值未写入"); process.exit(1); }}
console.log("ok");
"""
    assert _run_node(script) == "ok"


def test_fix_preserves_overwrite_protection():
    """一键采纳修正不得改变覆盖保护：手打内容改完后仍受保护。

    判据必须用 _qcInputsDirty（保守：任一框手打即保护），而不是
    「某个框带标记就算自动填入」——后者会把另一个框的手打内容一起放开。
    """
    src = _read(_RULES)
    assert "_qcInputsDirty" in src, "rules.js 未复用 _qcInputsDirty 判据"
    for fn in ("applyFindingFix", "applyAllFixes"):
        body = _js_fn(src, fn)
        assert "keepProtection" in body, f"{fn} 未沿用覆盖保护状态"
        assert "_fillFromText(parts." in body, f"{fn} 未走统一的 _fillFromText"
        # 判据必须真的**传进** _fillFromText（只声明变量不用 = 白算）
        m = re.search(r"_fillFromText\([^)]*\)", body)
        assert m and "keepProtection" in m.group(0), (
            f"{fn} 算了 keepProtection 却没传给 _fillFromText，保护状态被丢弃")
        # 判据必须在改写之前取，否则读到的已是新值
        i_check = body.index("_qcInputsDirty()")
        i_fill = body.index("_fillFromText(")
        assert i_check < i_fill, f"{fn} 在改写之后才判脏，读到的是新内容"


def test_onclipboard_checks_gates_before_fill():
    """两道闸门必须在 _fillFromText 之前——顺序反了等于没拦。"""
    src = _read(_QC)
    body = _js_fn(src, "onClipboardCopy")
    i_report = body.index("isReportLike(")
    i_dirty = body.index("_qcInputsDirty(")
    i_fill = body.index("_fillFromText(")
    assert i_report < i_fill, "onClipboardCopy 未先过 isReportLike"
    assert i_dirty < i_fill, "onClipboardCopy 未先过 _qcInputsDirty"
    assert i_report < i_dirty, "应先判报告再判脏（非报告文本不该弹覆盖警告）"


def test_manual_edit_clears_clip_flag():
    """用户手动编辑后必须清 fromClip 标记，否则下次剪贴板会覆盖他改过的内容。"""
    src = _read(_QC)
    for el_id in ("findingsText", "impressionText"):
        pat = re.compile(
            r"getElementById\('%s'\)\.addEventListener\('input'.*?delete this\.dataset\.fromClip"
            % el_id, re.S)
        assert pat.search(src), f"{el_id} 的 input 监听未清除 fromClip 标记"


# ---------------------------------------------------------------- 持久化

def test_clip_watch_keys_in_backend_defaults():
    """PUT /api/v1/settings 只接受 _DEFAULT_SETTINGS 里的键——不在里面就永远存不进去。"""
    main = _read(_MAIN)
    m = re.search(r"^_DEFAULT_SETTINGS = \{(.*?)^\}", main, re.S | re.M)
    assert m, "未找到 server/main.py 的 _DEFAULT_SETTINGS"
    block = m.group(1)
    assert '"clip_watch"' in block, "clip_watch 未进默认设置 → 重启后开关丢失"
    assert '"clip_watch_focus"' in block, "clip_watch_focus 未进默认设置 → 置前选项存不住"


def test_paste_split_shortcut_in_backend_defaults():
    """paste_split 重绑要能持久化：PUT 的 shortcuts 白名单来自 _DEFAULT_SETTINGS。

    设置页有「粘贴全文并分栏」这一行，但后端默认 shortcuts 少 paste_split 时，
    用户重绑保存后该动作会被静默丢弃（2027-01-01 补）。
    """
    main = _read(_MAIN)
    m = re.search(r"\"shortcuts\": \{(.*?)\n    \}", main, re.S)
    assert m, "未找到 server/main.py 的 _DEFAULT_SETTINGS['shortcuts']"
    block = m.group(1)
    for act in ("run_qc", "save_sample", "paste_split", "ocr_capture", "toggle_theme"):
        assert f'"{act}"' in block, f"后端默认 shortcuts 缺少 {act} → 重绑保存后会被丢弃"


def test_no_duplicate_default_settings():
    """deps.py 曾有一份从未被 import 的 _DEFAULT_SETTINGS 副本（AGENTS.md §14.0）。"""
    assert "_DEFAULT_SETTINGS" not in _read(_DEPS), (
        "server/deps.py 又长出第二份 _DEFAULT_SETTINGS —— 改它不会生效")


def test_toggle_persists_and_startup_restores():
    js = _read(_QC)
    body = _js_fn(js, "toggleClipWatch")
    assert "clip_watch" in body and "_persistSetting(" in body, (
        "toggleClipWatch 未写回后端持久化——重启后开关丢失")
    focus_body = _js_fn(js, "toggleClipWatchFocus")
    assert "clip_watch_focus" in focus_body and "_persistSetting(" in focus_body, (
        "toggleClipWatchFocus 未写回后端持久化")
    st = _read(_SETTINGS_JS)
    assert "setClipWatch(true, false)" in st, (
        "启动恢复必须 immediate=false，否则开机就质控剪贴板里的旧报告")


def test_browser_mode_does_not_persist_watch():
    """浏览器环境没有原生桥：开关点了不生效，**绝不能落库**。

    否则存下 clip_watch=true，下次在桌面版启动时会自动开启剪贴板监听——
    用户从没同意过，等保上说不清。
    """
    body = _js_fn(_read(_QC), "toggleClipWatch")
    i_guard = body.index("if (!bridge || !bridge.setClipWatch)")
    i_early_return = body.index("return;", i_guard)
    i_persist = body.index("_persistSetting(")
    assert i_early_return < i_persist, (
        "无原生桥时未提前 return，仍会写 clip_watch 到后端——下次桌面版启动会自动开启监听")


def test_settings_payload_carries_focus_option():
    st = _read(_SETTINGS_JS)
    assert "setClipWatchFocus" in st and "clip_watch_focus" in st, (
        "saveSettings/openSettings 未接 clip_watch_focus")
    html = _read(_INDEX)
    assert 'id="setClipWatchFocus"' in html, "设置页缺少「复制后自动置前」开关"


def test_inline_onchange_handlers_are_exposed_on_window():
    """index.html 用行内 onchange 调的函数必须挂到 window，否则点击时 ReferenceError。

    本仓高发：函数在模块里定义了但没进 Object.assign(window, ...)，
    界面看着有开关、点了没反应（与 §7「写了但从不生效」同类）。
    """
    html = _read(_INDEX)
    js = _read(_QC)
    onassign = re.search(r"Object\.assign\(window, \{(.*?)\}\)", js, re.S)
    assert onassign, "qc.js 缺少 Object.assign(window, ...)"
    exposed = set(x.strip() for x in onassign.group(1).split(",") if x.strip())
    for m in re.finditer(r'onchange="(\w+)\(', html):
        fn = m.group(1)
        if fn in ("toggleClipWatch", "toggleClipWatchFocus"):
            assert fn in exposed, f"{fn} 被行内 onchange 调用却未挂到 window"


def test_focus_off_does_not_steal_page_or_window():
    """关闭「自动置前」时，复制报告不得切页面、不得 show_app。"""
    js = _read(_QC)
    body = _js_fn(js, "onClipboardCopy")
    # 取出 if (focusOn) { ... } 块内容，两条打断动作必须都在块内
    m = re.search(r"if \(focusOn\) \{(.*?)\n  \}", body, re.S)
    assert m, "onClipboardCopy 里找不到 if (focusOn) { ... } 块"
    block = m.group(1)
    assert "switchPage(" in block, (
        "switchPage 不在 focusOn 块内——关闭置前后仍会打断当前页面")
    assert "api.show_app(" in block, (
        "show_app 不在 focusOn 块内——关闭置前后仍会抢焦点")


# ---------------------------------------------------------------- 置前

def test_focus_uses_correct_bridge_method_name():
    """桥方法名是 show_app（下划线）。写成 showApp 会静默失效——本仓高发事故。"""
    js = _read(_QC)
    assert "api.show_app(" in js, "置前未调用桥方法 show_app"
    assert "showApp(" not in js.replace("show_app(", ""), (
        "出现驼峰 showApp —— 该桥方法不存在，置前会静默失效")


def test_focus_respects_setting():
    js = _read(_QC)
    assert "clip_watch_focus" in js, "置前未读取用户设置"


# ---------------------------------------------------------------- 桌面壳

def test_desktop_restore_skips_stale_clipboard(monkeypatch):
    """immediate=False 时必须把当前剪贴板记为已处理，避免开机跑旧报告。"""
    import desktop_app as da

    monkeypatch.setattr(da, "_get_clipboard_text", lambda: "检查所见：旧报告内容")
    monkeypatch.setattr(da, "_CLIP_WATCH", False)
    monkeypatch.setattr(da, "_CLIP_LAST", "")
    bridge = da.Bridge()
    bridge.setClipWatch(True, False)
    assert da._CLIP_WATCH is True
    assert da._CLIP_LAST == "检查所见：旧报告内容", (
        "启动恢复未跳过剪贴板里的陈旧内容")

    # 用户主动开启（immediate=True）则应当立刻处理手上这份
    monkeypatch.setattr(da, "_CLIP_LAST", "x")
    bridge.setClipWatch(True, True)
    assert da._CLIP_LAST == "", "主动开启时应清空去重标记，立即处理当前剪贴板"
    bridge.setClipWatch(False)
    assert da._CLIP_WATCH is False
