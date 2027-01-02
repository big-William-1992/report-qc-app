# -*- coding: utf-8 -*-
"""屏幕 / 窗口采集（多显示器 + 指定窗口）。

背景（2027-01-02）：
- 此前 `ImageGrab.grab()` 只截主显示器；PACS 放副屏时截到主屏/空屏，混合 DPI
  下框位还会错位。
- 全屏截图会把其它窗口（患者列表、聊天、通知）一起拍进去；按窗口截 PACS
  报告窗口既准又少隐私面。

接口：
    list_displays() -> [{id, index, name, x, y, width, height, scale, primary}]
    list_windows()  -> [{id, title, app, x, y, width, height}]   （可能为空）
    capture(capture_cfg) -> PIL.Image

capture_cfg 形如：
    {"mode": "screen", "display_id": <id|null>}
    {"mode": "window", "window_id": "<id>"}
为空时退化为抓主屏（与旧行为一致）。

平台：
- macOS：screencapture -D <N> 抓指定显示器；-l <windowid> 抓指定窗口
  （需「屏幕录制」权限；未授权时 screencapture 报错，由上层转成可读提示）。
- Windows：ImageGrab.grab(all_screens=True) + bbox 抓指定显示器；
  ImageGrab.grab(window=hwnd) 抓指定窗口。
- Linux/其它：仅支持单主屏兜底。
"""
import os
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional

from PIL import Image, ImageGrab

_DARWIN = sys.platform.startswith("darwin")
_WIN = sys.platform.startswith("win")
_MAC_UI_OWNERS = {
    "Window Server", "Dock", "程序坞", "通知中心", "控制中心", "Control Center",
    "SystemUIServer", "Spotlight", "TextInputMenuAgent", "System Events",
}


def _int(v: Any, default: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):  # silent-except-ok: 纯数值转换兜底，非法值按默认处理
        return default


def _mac_displays() -> List[Dict[str, Any]]:
    try:
        import Quartz
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return []
    try:
        err, ids, _cnt = Quartz.CGGetActiveDisplayList(16, None, None)
        if err:
            return []
        main = Quartz.CGMainDisplayID()
        out: List[Dict[str, Any]] = []
        for idx, did in enumerate(ids):
            b = Quartz.CGDisplayBounds(did)
            pw = int(Quartz.CGDisplayPixelsWide(did))
            ph = int(Quartz.CGDisplayPixelsHigh(did))
            lw = int(round(b.size.width)) or pw
            lh = int(round(b.size.height)) or ph
            out.append({
                "id": int(did), "index": idx + 1,
                # 名字：主屏 / 副屏 1…（Quartz 在无权限时也拿不到显示器名，统一编号）
                "name": "主显示器" if did == main else f"显示器 {idx + 1}",
                "x": int(round(b.origin.x)), "y": int(round(b.origin.y)),
                "width": pw, "height": ph,
                "logical_width": lw, "logical_height": lh,
                "scale": round(pw / lw, 2) if lw else 1.0,
                "primary": bool(did == main),
            })
        return out
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return []


def _win_displays() -> List[Dict[str, Any]]:
    if not _WIN:
        return []
    try:
        import ctypes
        user32 = ctypes.windll.user32

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        monitors: List[Dict[str, Any]] = []
        PROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
                                  ctypes.POINTER(RECT), ctypes.c_double)

        def _cb(hmon, hdc, lprect, data):
            r = lprect.contents
            monitors.append({"hmon": int(hmon), "left": int(r.left), "top": int(r.top),
                             "right": int(r.right), "bottom": int(r.bottom)})
            return 1

        user32.EnumDisplayMonitors(0, 0, PROC(_cb), 0)
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        out: List[Dict[str, Any]] = []
        for idx, m in enumerate(monitors):
            w = m["right"] - m["left"]
            h = m["bottom"] - m["top"]
            primary = (m["left"] == 0 and m["top"] == 0 and w == sw and h == sh)
            out.append({
                "id": m["hmon"], "index": idx + 1,
                "name": "主显示器" if primary else f"显示器 {idx + 1}",
                "x": m["left"], "y": m["top"], "width": w, "height": h,
                "logical_width": w, "logical_height": h, "scale": 1.0,
                "primary": primary,
            })
        return out
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return []


def list_displays() -> List[Dict[str, Any]]:
    """枚举显示器（macOS/Windows）；失败或其它平台返回主屏兜底。"""
    if _DARWIN:
        out = _mac_displays()
        if out:
            return out
    elif _WIN:
        out = _win_displays()
        if out:
            return out
    try:
        img = ImageGrab.grab()
        return [{"id": 0, "index": 1, "name": "主显示器", "x": 0, "y": 0,
                 "width": img.width, "height": img.height,
                 "logical_width": img.width, "logical_height": img.height,
                 "scale": 1.0, "primary": True}]
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return [{"id": 0, "index": 1, "name": "主显示器", "x": 0, "y": 0,
                 "width": 0, "height": 0, "logical_width": 0, "logical_height": 0,
                 "scale": 1.0, "primary": True}]


def _mac_windows() -> List[Dict[str, Any]]:
    try:
        import Quartz
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return []
    try:
        opts = (Quartz.kCGWindowListOptionOnScreenOnly
                | Quartz.kCGWindowListExcludeDesktopElements)
        infos = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return []
    out: List[Dict[str, Any]] = []
    for w in infos:
        try:
            if _int(w.get("kCGWindowLayer", 0)) != 0:
                continue
            owner = str(w.get("kCGWindowOwnerName") or "").strip()
            if owner in _MAC_UI_OWNERS:
                continue
            wid = _int(w.get("kCGWindowNumber", 0))
            b = w.get("kCGWindowBounds") or {}
            ww = _int(b.get("Width", 0))
            hh = _int(b.get("Height", 0))
            if wid <= 0 or ww < 120 or hh < 80:
                continue
            name = str(w.get("kCGWindowName") or "").strip()
            title = name or owner or f"窗口 {wid}"
            out.append({
                "id": str(wid), "title": title, "app": owner,
                "label": (f"{owner} · {title}" if owner and title and owner != title else title),
                "x": _int(b.get("X", 0)), "y": _int(b.get("Y", 0)),
                "width": ww, "height": hh,
            })
        except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
            continue
    # 去重 + 按 app/title 排序，最多 60 个（避免前端下拉过长）
    seen = set()
    uniq = []
    for it in sorted(out, key=lambda x: (x["app"], x["title"])):
        key = (it["app"], it["title"], it["width"], it["height"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    return uniq[:60]


def _win_windows() -> List[Dict[str, Any]]:
    if not _WIN:
        return []
    try:
        import ctypes
        user32 = ctypes.windll.user32
        out: List[Dict[str, Any]] = []
        PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        def _cb(hwnd, lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                n = user32.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                title = (buf.value or "").strip()
                if not title:
                    return True
                r = RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    return True
                ww, hh = r.right - r.left, r.bottom - r.top
                if ww < 120 or hh < 80:
                    return True
                pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                out.append({
                    "id": str(int(hwnd)), "title": title, "app": "",
                    "label": title, "x": int(r.left), "y": int(r.top),
                    "width": int(ww), "height": int(hh),
                })
            except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
                pass
            return True

        user32.EnumWindows(PROC(_cb), 0)
        return out[:60]
    except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
        return []


def list_windows() -> List[Dict[str, Any]]:
    """枚举可见顶层窗口（macOS/Windows）；失败返回 []。"""
    if _DARWIN:
        return _mac_windows()
    if _WIN:
        return _win_windows()
    return []


def _mac_capture_display(index_1based: Optional[int]) -> Image.Image:
    if not index_1based or index_1based <= 1:
        return ImageGrab.grab()
    fh, path = tempfile.mkstemp(suffix=".png")
    os.close(fh)
    try:
        r = subprocess.run(["screencapture", "-x", "-D", str(index_1based), path],
                           capture_output=True, timeout=15)
        if r.returncode != 0 or not os.path.exists(path) or os.path.getsize(path) == 0:
            # -D 失败（部分系统对编号敏感）→ 退回主屏
            return ImageGrab.grab()
        im = Image.open(path)
        im.load()
        return im
    finally:
        try:
            os.remove(path)
        except OSError:  # silent-except-ok: 临时截图文件清理失败无害
            pass


def _composite_white(im: Image.Image) -> Image.Image:
    """窗口截图常带透明圆角/阴影 alpha；铺白底，避免变成黑底影响 OCR。"""
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return im.convert("RGB")


def _capture_window(window_id: Any) -> Image.Image:
    wid = str(window_id or "").strip()
    if not wid:
        raise ValueError("未指定窗口")
    # Pillow 12：macOS 用 screencapture -l <windowid>，Windows 用 PrintWindow/GDI
    im = ImageGrab.grab(window=int(wid) if wid.isdigit() else wid)
    return _composite_white(im)


def _capture_display(display_id: Any) -> Image.Image:
    displays = list_displays()
    target = None
    if display_id is not None and str(display_id) != "":
        for d in displays:
            if str(d.get("id")) == str(display_id):
                target = d
                break
    if target is None:
        target = next((d for d in displays if d.get("primary")), displays[0] if displays else None)
    if _DARWIN:
        return _mac_capture_display(int(target.get("index", 1)) if target else 1)
    if _WIN:
        try:
            if target and not target.get("primary"):
                x, y = _int(target.get("x")), _int(target.get("y"))
                w, h = _int(target.get("width")), _int(target.get("height"))
                return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).convert("RGB")
        except Exception:  # silent-except-ok: 平台能力探测/枚举失败时降级，不阻断主流程
            pass
        return ImageGrab.grab(all_screens=True).convert("RGB")
    return ImageGrab.grab().convert("RGB")


def capture(capture_cfg: Optional[Dict[str, Any]] = None) -> Image.Image:
    """按配置抓屏：window 优先；否则 screen（指定显示器 / 默认主屏）。"""
    cfg = capture_cfg or {}
    mode = str(cfg.get("mode") or "screen").lower()
    if mode == "window":
        wid = cfg.get("window_id")
        if not wid:
            raise ValueError("窗口截屏模式缺少 window_id")
        return _capture_window(wid)
    return _capture_display(cfg.get("display_id"))


def describe_capture(capture_cfg: Optional[Dict[str, Any]] = None) -> str:
    """给日志/响应用的可读来源名。"""
    cfg = capture_cfg or {}
    if str(cfg.get("mode") or "").lower() == "window":
        return str(cfg.get("label") or f"窗口 {cfg.get('window_id', '')}").strip()
    did = cfg.get("display_id")
    for d in list_displays():
        if did is not None and str(d.get("id")) == str(did):
            return str(d.get("name") or "显示器")
    return "主显示器"