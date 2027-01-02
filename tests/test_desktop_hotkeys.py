"""后台全局热键状态/转换回归（2027-01-01 自定义快捷键失效排查）。

背景：macOS 上 pynput 未获「辅助功能/输入监控」授权时，GlobalHotKeys 照样
「注册成功」但一个按键都收不到——设置页必须能查到这个状态并告诉用户，
否则用户只会觉得「自定义快捷键没用」。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import desktop_app  # noqa: E402


def test_mods_to_pynput_combos():
    assert desktop_app._mods_to_pynput(["ctrl"], "Enter") == "<ctrl>+<enter>"
    assert desktop_app._mods_to_pynput(["ctrl", "shift"], "o") == "<ctrl>+<shift>+o"
    assert desktop_app._mods_to_pynput(["alt"], "F4") == "<alt>+<f4>"
    assert desktop_app._mods_to_pynput(["meta"], "s") == "<cmd>+s"
    assert desktop_app._mods_to_pynput([], "") == ""


def test_global_hotkey_status_without_pynput(monkeypatch):
    monkeypatch.setattr(desktop_app, "_HAVE_PYNPUT", False)
    st = desktop_app.global_hotkey_status()
    assert st["available"] is False and st["trusted"] is False
    assert "pynput" in st["reason"]
    assert st["short"]


def test_global_hotkey_status_untrusted(monkeypatch):
    """未授权：available=True 但 trusted=False，且 reason 指明去哪授权。"""
    monkeypatch.setattr(desktop_app, "_HAVE_PYNPUT", True)
    monkeypatch.setattr(desktop_app, "_ax_is_trusted", lambda: False)
    st = desktop_app.global_hotkey_status()
    assert st["available"] is True and st["trusted"] is False
    assert "辅助功能" in st["reason"] and "辅助功能" in st["short"]


def test_global_hotkey_status_trusted(monkeypatch):
    monkeypatch.setattr(desktop_app, "_HAVE_PYNPUT", True)
    monkeypatch.setattr(desktop_app, "_ax_is_trusted", lambda: True)
    st = desktop_app.global_hotkey_status()
    assert st["available"] is True and st["trusted"] is True
    assert st["reason"] == "" and st["short"] == ""


def test_bridge_exposes_hotkey_status():
    """设置页通过 pywebview.api 查询状态：Bridge 必须暴露 globalHotkeyStatus。"""
    bridge = desktop_app.Bridge.__dict__
    assert "globalHotkeyStatus" in bridge
    assert callable(bridge["globalHotkeyStatus"])
