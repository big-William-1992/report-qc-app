"""
星衍AI放射质控 · 桌面端 WebView 壳
====================================
启动本地 FastAPI 服务（uvicorn 子进程），用系统原生 WebView 加载
`web/static/` 同一套 SPA 前端，实现「桌面端与 Web 端 UI 统一」：
一套前端代码，双端运行。Tkinter 版 app.py 自此退役（保留作历史参考）。

新增能力：
- 全局快捷键（后台热键）：用 pynput 注册系统级热键，即使焦点在 PACS/RIS 窗口，
  也能触发 runQC / saveToLibrary / toggleTheme / ocrHotkey。未装 pynput 时自动降级为
  仅 SPA 内快捷键（窗口聚焦时可用）。
- 原生桥 Bridge：暴露 hide_app/show_app/minimize_app 给前端 JS，供 OCR 采集前台
  窗口前让出焦点（避免截到/读到本应用自身）。

依赖：pip install pywebview pynput（macOS 用系统 WKWebView，无需额外浏览器引擎；
pynput 用于全局热键，缺失不影响主流程）

启动：python desktop_app.py   或双击「启动星衍质控软件.command」
"""
import os
import sys
import subprocess
import threading
import time
import tempfile
import atexit
import urllib.request
import socket
from pathlib import Path

# 资源根目录：冻结（PyInstaller）后为 exe 所在目录（或 _MEIPASS），
# 普通源码运行则用本文件所在目录。冻结后 __file__ 指向 PYZ 合成路径，不能用于回溯。
if getattr(sys, "frozen", False):
    ROOT = Path(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable))))
else:
    ROOT = Path(__file__).resolve().parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
# 冻结（PyInstaller）后：把 exe 所在目录加入 path，确保 `from server import db`
# 这类「包内绝对导入」在 exe 内能解析（server 随 datas 平铺在 exe 目录）。
if getattr(sys, "frozen", False) and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Windows 冻结关键修复：pywebview 6.x 在 Windows 上强制走 winforms/edgechromium
# 后端，两者都 import clr（pythonnet）。clr_loader 在 PyInstaller 打包后找不到
# Python.Runtime.dll 的加载目录，会抛：
#   RuntimeError: Failed to resolve Python.Runtime.Loader.Initialize ...
# 必须在 import webview 之前，把 pythonnet 的 runtime 目录显式加入 DLL 搜索路径。
# （onedir 模式下 DLL 位于 <exe 同目录>/_internal/pythonnet/runtime/）
if getattr(sys, "frozen", False) and sys.platform.startswith("win"):
    # ---- pythonnet 运行时探测与兜底 ----
    # 1) 默认走 netfx（.NET Framework）：Win10/11 系统自带 4.8，多数机器可用。
    # 2) 若 netfx 加载失败（老系统/环境问题），自动切 coreclr（.NET Core）——但
    #    需要系统装了 .NET Core Runtime 才能成功。
    # 3) 两者都失败：程序降级到系统浏览器模式并给出明确诊断，绝不崩溃。
    _pn_runtime = "netfx"
    _dll_dirs = [
        os.path.join(ROOT, "pythonnet", "runtime"),
        os.path.join(ROOT, "_internal", "pythonnet", "runtime"),
        os.path.join(ROOT, "clr_loader"),
        os.path.join(ROOT, "_internal", "clr_loader"),
    ]
    for _dd in _dll_dirs:
        if os.path.isdir(_dd):
            try:
                os.add_dll_directory(_dd)
            except Exception:
                pass
    def _diag_clr_dll():
        """定位 pythonnet 的 Python.Runtime.dll 并做导出符号探测，返回 (路径, 诊断文本)。
        直接对应用户报错「Failed to resolve Python.Runtime.Loader.Initialize」——
        若 DLL 被 UPX 压缩破坏导出表，ctypes 能 LoadLibrary 但 GetProcAddress 失败。"""
        cands = [
            os.path.join(ROOT, "_internal", "pythonnet", "runtime", "Python.Runtime.dll"),
            os.path.join(ROOT, "pythonnet", "runtime", "Python.Runtime.dll"),
            os.path.join(ROOT, "_internal", "Python.Runtime.dll"),
            os.path.join(ROOT, "Python.Runtime.dll"),
        ]
        for p in cands:
            if os.path.isfile(p):
                msgs = [f"Python.Runtime.dll 存在：{p}（{os.path.getsize(p)} bytes）"]
                try:
                    import ctypes as _ct
                    _lib = _ct.CDLL(p)
                    try:
                        _sym = getattr(_lib, "Python.Runtime.Loader.Initialize")
                        msgs.append(f"导出符号 Python.Runtime.Loader.Initialize 可解析：{_sym}")
                    except Exception as _ge:
                        msgs.append("导出符号 Python.Runtime.Loader.Initialize 解析失败！"
                                    "典型原因：.NET 程序集被 UPX 压缩破坏导出表（本版已修复，"
                                    "请从最新 Release 重新下载）。")
                except Exception as _le:
                    msgs.append(f"ctypes 加载 DLL 失败：{_le}。"
                                "可能缺少 VC++ 运行库（vcruntime140/msvcp140）或 .NET Framework 4.8。")
                return p, " | ".join(msgs)
        return None, "未找到 Python.Runtime.dll（打包缺失？请重新下载最新版）"

    try:
        # 预探测 netfx 能否加载 pythonnet；失败则切 coreclr 再试。
        os.environ["PYTHONNET_RUNTIME"] = "netfx"
        import clr  # noqa: F401
        _pn_runtime = "netfx"
    except Exception as _nfx_err:
        _diag_path, _diag_txt = _diag_clr_dll()
        print(f"[clr] netfx 加载失败：{_nfx_err!r}")
        print(f"[clr] 诊断：{_diag_txt}")
        try:
            os.environ["PYTHONNET_RUNTIME"] = "coreclr"
            import clr  # noqa: F401
            _pn_runtime = "coreclr"
        except Exception as _ce:
            # 记录最终失败原因，供 fallback 诊断；保持环境变量为 coreclr
            # （pywebview 的 winforms/edgechromium import clr 失败时会自己重试 coreclr）
            os.environ["PYTHONNET_RUNTIME"] = "coreclr"
            print("[clr] coreclr 也加载失败：%r" % (_ce,))
            print(f"[clr] 诊断：{_diag_txt}")
            print("[clr] pythonnet 加载失败（netfx 与 coreclr 均不可用）→ 将降级浏览器模式")
    print(f"[clr] pythonnet 运行时模式 = {_pn_runtime}")
    # 标记 pythonnet 是否可用，供 main() 决定是否跳过 pywebview 直接降级浏览器
    _CLR_OK = (_pn_runtime in ("netfx", "coreclr"))
    globals()["_CLR_OK"] = _CLR_OK
else:
    globals()["_CLR_OK"] = True


# ---------------------- 冻结版崩溃可见化 ----------------------
# 默认 console=False（无控制台黑窗），任何未捕获异常都会被静默吞掉，
# 表现为「双击 exe 没反应」。这里把异常写 crash.log 并弹系统错误框。
def _crash_path() -> str:
    try:
        if getattr(sys, "frozen", False):
            base = os.path.dirname(os.path.abspath(sys.executable))
        else:
            base = os.path.dirname(os.path.abspath(__file__))
    except Exception:
        base = "."
    return os.path.join(base, "crash.log")


# crash.log 轮转阈值（2026-08-23 长稳兜底）：此前无限追加，长期驻留 + 反复崩溃
# 会把日志写到大几百 MB 拖垮磁盘。超过 5MB 时整体轮转为 crash.log.1（仅保留一份，
# 简单 size 检查 + rename，不引入 logging handler）。
_CRASH_LOG_MAX_BYTES = 5 * 1024 * 1024


def _rotate_crash_log(path: str, max_bytes: int = None) -> bool:
    """path 超过阈值时轮转：crash.log → crash.log.1（覆盖旧 .1）。返回是否轮转。"""
    max_bytes = max_bytes or _CRASH_LOG_MAX_BYTES
    try:
        if not os.path.exists(path) or os.path.getsize(path) < max_bytes:
            return False
        os.replace(path, path + ".1")  # 原子替换：直接顶掉上一代 .1
        return True
    except Exception:
        return False  # 轮转失败不影响崩溃信息写入


def show_fatal(title: str, text: str) -> None:
    """弹系统错误框（Windows 优先），并把内容追加写入同目录 crash.log。"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, str(text), str(title), 0x10)
    except Exception:
        pass
    try:
        p = _crash_path()
        _rotate_crash_log(p)
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"\n[{title}] @ {__import__('datetime').datetime.now().isoformat()}\n{text}\n")
    except Exception:
        pass


def _excepthook(et, ev, tb) -> None:
    import traceback as _tb
    show_fatal("星衍质控 启动失败", "".join(_tb.format_exception(et, ev, tb)))


sys.excepthook = _excepthook


def _free_preferred_port(port: int):
    """尽力释放被占用的端口——但只杀本应用的残留实例，绝不误杀无关进程。

    判断依据：占用进程的命令行含本应用特征（exe 名 / desktop_app.py / uvicorn server.main）。
    仅 macOS / Linux 生效（用 lsof + ps 查命令行）；失败静默忽略，不影响后续流程。
    Windows 不调用此函数（单实例锁走端口绑定分支），此处加守卫防止误入。
    """
    if sys.platform.startswith("win"):
        return  # Windows 用端口绑定判定单实例，不走此路径
    def _is_ours(cmdline: str) -> bool:
        return any(tok in cmdline for tok in (
            "desktop_app", "report_qc", "server.main", "星衍质控", "report-qc-app",
        ))

    try:
        out = subprocess.run(["lsof", "-ti", f"tcp:{port}"],
                             capture_output=True, text=True).stdout.strip()
        if out:
            for pid in out.split():
                try:
                    cmd = subprocess.run(["ps", "-o", "command=", "-p", pid],
                                         capture_output=True, text=True).stdout or ""
                except Exception:
                    continue
                if not _is_ours(cmd):
                    continue  # 别人的进程，不碰
                try:
                    os.kill(int(pid), 15)
                except Exception:
                    pass
            time.sleep(0.6)
    except Exception:
        pass


def _resolve_port(preferred: int) -> int:
    """选一个可用端口：优先 preferred；被占用则尝试释放后复用，仍失败则让系统分配。

    避免「上一个实例没退出 / 测试遗留进程占用 8500」导致新实例 uvicorn 绑定失败、
    后端起不来、桌面窗口永远弹不出（表现为"软件打不开"）。
    """
    def _open(p):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", p))
            return s
        except OSError:
            s.close()
            return None

    s = _open(preferred)
    if s:
        s.close()
        return preferred
    _free_preferred_port(preferred)
    s = _open(preferred)
    if s:
        s.close()
        return preferred
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


HOST = "127.0.0.1"
PREFERRED_PORT = int(os.environ.get("XY_QC_PORT", "8500"))
# 端口解析推迟到 main()（2027-01-01 修复）：此前在模块导入时就算 PORT，而
# _resolve_port() 在 8500 被占时会 _free_preferred_port()——把命令行含 desktop_app
# 的运行中进程 SIGTERM 掉。于是只要有任何东西 import desktop_app（pytest 收集、
# 工具脚本、检查脚本），正在使用的桌面版就自己退出（无报错栈、锁文件残留）。
# 单实例判定交给 main() 里的 _acquire_singleton()：锁文件 PID 存活时直接提示退出。
PORT = PREFERRED_PORT
BASE = f"http://{HOST}:{PORT}"

# 全局热键库（pynput）；缺失时降级
try:
    from pynput import keyboard as _pynput_kb
    _HAVE_PYNPUT = True
except Exception:
    _pynput_kb = None
    _HAVE_PYNPUT = False

# 默认全局热键（与 SPA 默认快捷键一致）。
# 设置页重绑后经 Bridge.applyGlobalHotkeys 同步到这里（后台热键跟随自定义）。
GLOBAL_HOTKEYS = {
    "<ctrl>+<enter>": "runQC()",
    "<ctrl>+s": "saveToLibrary()",
    "<ctrl>+t": "toggleTheme()",
    "<ctrl>+<shift>+o": "ocrHotkey()",
}
# 当前生效的全局热键映射（默认=上面；设置页保存后替换）
_ACTIVE_HOTKEYS = dict(GLOBAL_HOTKEYS)
_HOTKEY_LOCK = threading.Lock()          # 保护 _ACTIVE_HOTKEYS 并发读写
_HOTKEY_LISTENER = None                  # pynput GlobalHotKeys 实例（需在 Listener 线程运行）


def _ax_is_trusted() -> bool:
    """macOS：当前进程是否已获「辅助功能 / 输入监控」授权（pynput 监听全局键盘的前提）。

    pynput 在未授权时只在日志里打一行 warning，然后照常返回 ready、却收不到
    任何按键——用户看到的就是「后台快捷键没反应」。这里主动探测，供设置页
    明确提示要授权给谁，而不是让快捷键静默失效。非 macOS 无此权限模型，直接 True。
    """
    if not sys.platform.startswith("darwin"):
        return True
    try:
        from ApplicationServices import AXIsProcessTrusted   # pyobjc（venv 已装）
        return bool(AXIsProcessTrusted())
    except Exception:
        pass
    try:
        import ctypes
        import ctypes.util
        lib_path = ctypes.util.find_library("ApplicationServices")
        if not lib_path:
            return True          # 查不到框架：无法判定，不误报
        lib = ctypes.cdll.LoadLibrary(lib_path)
        lib.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(lib.AXIsProcessTrusted())
    except Exception:
        return True              # 探测失败不误报「未授权」


def global_hotkey_status() -> dict:
    """后台全局热键的可用状态（设置页提示 / 详情用）。

    available: pynput 是否已安装（未装则后台热键完全不可用）
    trusted:   macOS 辅助功能/输入监控是否已授权（未授权时监听器收不到任何按键）
    reason:    不可用/未授权时给用户看的中文说明；正常时为空串
    short:     一行短提示（启动 toast 用）
    """
    if not _HAVE_PYNPUT:
        return {"available": False, "trusted": False,
                "short": "未安装 pynput：后台快捷键不可用，窗口内快捷键仍生效",
                "reason": "未安装 pynput，后台热键不可用（窗口聚焦时快捷键仍生效）"}
    if _ax_is_trusted():
        return {"available": True, "trusted": True, "short": "", "reason": ""}
    return {"available": True, "trusted": False,
            "short": "后台快捷键未生效：macOS 需在 系统设置 → 隐私与安全性 → "
                     "辅助功能 / 输入监控 授权本终端后重启（窗口内快捷键不受影响）",
            "reason": "系统未授权后台热键：请到 系统设置 → 隐私与安全性 → "
                      "辅助功能 / 输入监控 勾选启动本软件的终端（或 Python），"
                      "然后重启软件；窗口聚焦时快捷键不受影响"}


def _mods_to_pynput(mods, key) -> str:
    """把 SPA 的 {mods:['ctrl','shift'], key:'o'} 转成 pynput 组合串
    '<ctrl>+<shift>+o'。key 只取单个字符（如 'Enter'→'<enter>'）。"""
    parts = []
    for m in (mods or []):
        m = str(m).lower()
        if m == 'ctrl': parts.append('<ctrl>')
        elif m == 'shift': parts.append('<shift>')
        elif m == 'alt': parts.append('<alt>')
        elif m == 'meta': parts.append('<cmd>')
    k = str(key or '').strip()
    if not k:
        return ''
    k_low = k.lower()
    if len(k) == 1 and k.isalnum():
        parts.append(k_low)
    else:
        # Enter/Tab/F1..F12/空格 等命名键
        named = {'enter': 'enter', 'tab': 'tab', 'space': 'space', 'esc': 'esc',
                 'escape': 'esc', 'up': 'up', 'down': 'down', 'left': 'left',
                 'right': 'right', 'delete': 'delete', 'backspace': 'backspace',
                 'home': 'home', 'end': 'end', 'pageup': 'page_up', 'pagedown': 'page_down',
                 'insert': 'insert'}
        if k_low in named:
            parts.append('<' + named[k_low] + '>')
        elif k_low.startswith('f') and k_low[1:].isdigit():
            parts.append('<' + k_low + '>')
        else:
            parts.append(k_low)   # 兜底
    return '+'.join(parts)


def apply_global_hotkeys(shortcuts: dict) -> bool:
    """设置页保存快捷键后调用：把自定义组合同步到全局后台热键。
    shortcuts 形如 {run_qc:{mods:['ctrl'],key:'Enter'}, ocr_capture:{mods:['ctrl','shift'],key:'o'}, ...}"""
    if not _HAVE_PYNPUT:
        return False
    mapping = {}
    actions = {
        'run_qc': 'runQC()',
        'save_sample': 'saveToLibrary()',
        'paste_split': 'pasteAndSplit()',
        'ocr_capture': 'ocrHotkey()',
        'toggle_theme': 'toggleTheme()',
    }
    for act, js in actions.items():
        sc = (shortcuts or {}).get(act)
        if not sc or not sc.get('key'):
            continue
        combo = _mods_to_pynput(sc.get('mods'), sc.get('key'))
        if combo:
            mapping[combo] = js
    with _HOTKEY_LOCK:
        global _ACTIVE_HOTKEYS
        _ACTIVE_HOTKEYS = mapping or dict(GLOBAL_HOTKEYS)
    _restart_hotkey_listener()
    return True


def _restart_hotkey_listener():
    """停止并重启全局热键监听器（在独立线程），使新映射立即生效。"""
    global _HOTKEY_LISTENER
    try:
        if _HOTKEY_LISTENER is not None:
            _HOTKEY_LISTENER.stop()
    except Exception:
        pass
    _HOTKEY_LISTENER = None
    threading.Thread(target=_run_hotkey_listener, daemon=True).start()


def _run_hotkey_listener():
    global _HOTKEY_LISTENER
    try:
        with _HOTKEY_LOCK:
            mapping = dict(_ACTIVE_HOTKEYS)
        bindings = {combo: (lambda js=js: _eval_js(js))
                    for combo, js in mapping.items()}
        if not bindings:
            print("[全局热键] 无自定义快捷键，使用默认")
            bindings = {combo: (lambda js=js: _eval_js(js))
                        for combo, js in GLOBAL_HOTKEYS.items()}
        hot = _pynput_kb.GlobalHotKeys(bindings)
        _HOTKEY_LISTENER = hot
        st = global_hotkey_status()
        if st["available"] and st["trusted"]:
            print(f"[全局热键] 已注册 {len(bindings)} 个：", ", ".join(bindings.keys()))
        else:
            # 未授权时 pynput 仍会「注册成功」但一个按键都收不到：必须说清楚
            print(f"[警告] 全局热键已注册 {len(bindings)} 个但当前不生效：{st['reason']}")
        hot.run()   # 阻塞直到 stop()
    except Exception as e:
        print(f"[警告] 全局热键启动失败（可能缺少辅助功能/输入监控权限）：{e}")

# pywebview 模块引用（main 中按需导入后写入，便于后台线程调用）
_WEBVIEW = None


# ---------------------- 剪贴板监听（复制即质控） ----------------------
# 浏览器 JS 受安全模型限制，无法在后台监听系统剪贴板；由桌面壳轮询实现：
# 检测到剪贴板出现新报告文本 → 通过 evaluate_js 推给前端自动分栏 + 质控。
_CLIP_WATCH = False          # 监听开关（前端设置页控制）
_CLIP_LAST = ""              # 上次已处理文本（去重）
_CLIP_COOLDOWN = 0.0         # 防抖：同一时刻不重复处理
_CLIP_LOCK = threading.Lock()   # 保护上述跨线程共享状态（监听线程 vs WebView 桥线程）


def _norm_clip(s: str) -> str:
    if not s:
        return ""
    return s.replace("\r\n", "\n").replace("\r", "\n").strip()


def _get_clipboard_text() -> str:
    """跨平台读取系统剪贴板纯文本（零第三方依赖）。
    - macOS:  pbpaste（Tk 在 macOS 读剪贴板有缺陷，用系统命令最稳）
    - Windows: ctypes Win32 CF_UNICODETEXT（读 Unicode 文本）
    - Linux:  xclip / wl-paste
    """
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["pbpaste"], capture_output=True, timeout=2).stdout
            return out.decode("utf-8", "ignore")
        if sys.platform.startswith("win"):
            import ctypes
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            CF_UNICODETEXT = 13
            if not user32.OpenClipboard(None):
                return ""
            try:
                if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                    return ""
                h = user32.GetClipboardData(CF_UNICODETEXT)
                if not h:
                    return ""
                ptr = kernel32.GlobalLock(h)
                if not ptr:
                    return ""
                try:
                    # 读前先用 GlobalSize 约束长度，防异常巨型剪贴板内容读到超长串
                    size = kernel32.GlobalSize(h)
                    if size and size > 0 and size < 8 * 1024 * 1024:
                        return ctypes.wstring_at(ptr)
                    return ""
                finally:
                    kernel32.GlobalUnlock(h)
            finally:
                user32.CloseClipboard()
        for cmd in (["xclip", "-selection", "clipboard", "-o"], ["wl-paste"]):
            try:
                out = subprocess.run(cmd, capture_output=True, timeout=2).stdout
                return out.decode("utf-8", "ignore")
            except Exception:
                continue
    except Exception:
        return ""
    return ""


def _clipwatch_loop():
    """后台线程：每 1s 轮询剪贴板，发现新文本推给前端 onClipboardCopy。"""
    global _CLIP_LAST, _CLIP_COOLDOWN
    while True:
        try:
            with _CLIP_LOCK:
                watch = _CLIP_WATCH
            if watch:
                data = _norm_clip(_get_clipboard_text())
                now = time.time()
                with _CLIP_LOCK:
                    last, cooldown = _CLIP_LAST, _CLIP_COOLDOWN
                if data and data != last and now - cooldown > 2.0:
                    with _CLIP_LOCK:
                        _CLIP_LAST = data
                        _CLIP_COOLDOWN = now
                    import json as _json
                    # json.dumps 产出合法 JS 字符串字面量，换行/引号/反斜杠均安全
                    _eval_js("window.onClipboardCopy && onClipboardCopy("
                             + _json.dumps(data) + ")")
            time.sleep(1.0)
        except Exception:
            time.sleep(1.0)


class Bridge:
    """暴露给前端 JS 的原生桥：隐藏/显示/最小化窗口 + 剪贴板监听开关。

    OCR 采集「前台 PACS 窗口」前需先让出焦点，否则会截到/读到本应用自身。
    """

    @staticmethod
    def _each(fn):
        if _WEBVIEW is None:
            return
        for w in _WEBVIEW.windows:
            try:
                fn(w)
            except Exception:
                pass

    def hide_app(self):
        Bridge._each(lambda w: w.hide())

    def show_app(self):
        Bridge._each(lambda w: w.show())

    def minimize_app(self):
        Bridge._each(lambda w: w.minimize())

    def setClipWatch(self, on: bool, immediate: bool = True):
        """前端设置页开关：开启后后台监听剪贴板，复制报告即自动质控。

        immediate=False 用于「启动时恢复上次状态」：不处理当前剪贴板里可能
        停了几小时的陈旧内容（否则一开机就自动质控一份旧报告），只把当前
        内容记为已处理，之后新复制的内容才触发。用户在设置页主动开启时
        仍是 immediate=True —— 勾上就立刻跑手上这份，符合直觉。
        """
        global _CLIP_WATCH, _CLIP_LAST, _CLIP_COOLDOWN
        # 读剪贴板放在锁外：Windows 下 OpenClipboard 可能与其他程序争用，
        # 持锁期间阻塞会连带卡住 WebView 桥线程上的 getClipWatch。
        stale = "" if (not on or immediate) else _norm_clip(_get_clipboard_text())
        with _CLIP_LOCK:
            _CLIP_WATCH = bool(on)
            if on:
                if immediate:
                    _CLIP_LAST = ""   # 开启即刻处理当前剪贴板里已复制的内容
                else:
                    _CLIP_LAST = stale   # 记为已处理，跳过陈旧内容
                _CLIP_COOLDOWN = 0.0
                print("[剪贴板] 监听已开启（复制即质控）" + ("" if immediate else "·恢复上次状态，跳过已有内容"))
            else:
                print("[剪贴板] 监听已关闭")

    def getClipWatch(self):
        with _CLIP_LOCK:
            return _CLIP_WATCH

    def applyGlobalHotkeys(self, shortcuts: dict):
        """设置页保存快捷键后调用：把自定义组合同步到全局后台热键并即时生效。"""
        try:
            ok = apply_global_hotkeys(shortcuts or {})
            return ok
        except Exception as e:  # noqa: BLE001
            print("[全局热键] applyGlobalHotkeys 失败:", e)
            return False

    def globalHotkeyStatus(self):
        """设置页查询后台热键是否真的生效（pynput 是否可用 + macOS 是否已授权）。"""
        try:
            return global_hotkey_status()
        except Exception as e:  # noqa: BLE001
            return {"available": False, "trusted": False, "reason": str(e)}


def _eval_js(js: str):
    if _WEBVIEW is None:
        return
    for w in _WEBVIEW.windows:
        try:
            w.evaluate_js(js)
        except Exception:
            pass


def _start_hotkeys():
    """后台线程：注册系统级全局热键（支持设置页自定义重绑），触发时调用 SPA 内对应函数。"""
    if not _HAVE_PYNPUT:
        print("[提示] 未安装 pynput，全局快捷键（后台热键）不可用；"
              "窗口聚焦时仍可用 SPA 内快捷键。安装：pip install pynput")
        return
    _run_hotkey_listener()


# 冻结（PyInstaller，console=False）后 sys.stdout/sys.stderr 为 None。
# 许多库会调用 sys.stdout.isatty()（典型：uvicorn 的日志 formatter），
# 对 None 调用即抛 AttributeError: 'NoneType' object has no attribute 'isatty'，
# 导致后端日志初始化失败、整个后端起不来、桌面窗口打不开。
# 这里在进程早期把 None 的流重定向到 crash.log（UTF-8、行缓冲），
# 既解决 isatty 崩溃，也便于后续排查。源码运行（非冻结）不动。
def _ensure_std_streams():
    if not getattr(sys, "frozen", False):
        return
    if sys.stdout is not None and sys.stderr is not None and sys.stdin is not None:
        return
    try:
        _f = open(_crash_path(), "a", encoding="utf-8", buffering=1)
    except OSError:
        _f = None
    if sys.stdout is None and _f is not None:
        sys.stdout = _f
    if sys.stderr is None and _f is not None:
        sys.stderr = _f
    # stdin 也一并兜底：冻结版(console=False)下 sys.stdin 为 None，
    # 任何库/traceback 若读 stdin 会抛 RuntimeError: lost sys.stdin，
    # 会盖住真正的错误。给一个最小可读文件避免彻底崩溃。
    if sys.stdin is None:
        try:
            sys.stdin = open(os.devnull, "r")
        except OSError:
            pass


# uvicorn 默认 formatter 在 use_colors=None 时会调用 sys.stdout.isatty()，
# 冻结环境 sys.stdout 为 None 即崩溃。这里显式 use_colors=False 规避。
def _build_uvicorn_log_config():
    import uvicorn
    cfg = dict(uvicorn.config.LOGGING_CONFIG)
    for _name in ("default", "access"):
        _fmt = cfg.get("formatters", {}).get(_name)
        if isinstance(_fmt, dict):
            _fmt["use_colors"] = False
    return cfg


# 后台 uvicorn 线程的启动异常。daemon 线程内的异常不会冒泡到主线程，
# 且 console=False（冻结版无控制台）时 stderr 无处可去，异常会被静默吞掉——
# 结果是用户只看到「20s 内未就绪」，crash.log 里却没有任何根因。这里显式留存。
_UVICORN_ERROR: dict = {}


def _start_uvicorn():
    """在后台线程运行 FastAPI（复用当前解释器的 uvicorn）。"""
    try:
        import uvicorn
        config = uvicorn.Config("server.main:app", host=HOST, port=PORT,
                                log_level="warning", log_config=_build_uvicorn_log_config())
        uvicorn.Server(config).run()
    except BaseException:  # noqa: BLE001  含 SystemExit：端口绑定失败时 uvicorn 会直接退出
        import traceback as _tb
        _UVICORN_ERROR["tb"] = _tb.format_exc()


def _wait_ready(timeout: int = 60) -> bool:
    """轮询 health 接口，直到后端就绪。

    2026-08-23 冷启动兜底：20s 对慢盘/杀毒扫描/首启解压（onedir 首次复制
    WebView2 数据、OCR 模型加载）太紧，用户机器上误报「启动失败」；放宽到 60s。
    """
    url = f"{BASE}/api/v1/health"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def _get_screen_work_area():
    """跨平台获取屏幕工作区（排除任务栏）尺寸，返回 (w, h) 逻辑像素；失败返回 None。

    - Windows：用 ctypes Win32 取工作区物理像素，并校正 DPI 缩放（125%/150% 等）为逻辑像素，
      pywebview 的 width/height 是逻辑像素，需这样换算窗口才不会超出屏幕。
    - macOS：用 Quartz.CGDisplayBounds 取主屏尺寸，避免 tkinter 初始化在主线程里 abort。
    - Linux：回退到 tkinter 的 winfo_screenwidth/screenheight。
    任何一步失败都返回 None，由调用方回退到默认窗口尺寸，保证不影响启动。
    """
    try:
        if sys.platform.startswith("win"):
            import ctypes
            # 优先按显示器启用 DPI 感知，确保 GetSystemMetrics 返回真实物理像素；
            # 重复调用幂等无害（与 pywebview 内部设置兼容）。
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
            except Exception:
                try:
                    ctypes.windll.user32.SetProcessDPIAware()
                except Exception:
                    pass
            u32 = ctypes.windll.user32
            phys_w = u32.GetSystemMetrics(0x30)  # SM_CXWORKAREA
            phys_h = u32.GetSystemMetrics(0x31)  # SM_CYWORKAREA
            scale = 1.0
            try:
                dpi = u32.GetDpiForSystem()
                scale = dpi / 96.0 if dpi > 0 else 1.0
            except Exception:
                pass
            return phys_w / scale, phys_h / scale
        elif sys.platform == "darwin":
            import Quartz
            bounds = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
            return bounds.size.width, bounds.size.height
        else:
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            try:
                w, h = r.winfo_screenwidth(), r.winfo_screenheight()
            finally:
                r.destroy()
            return w, h
    except Exception:
        return None




# 单实例锁文件（仅 macOS/Linux 分支使用；Windows 改用端口判定，不依赖此文件）
SINGLETON_LOCK = os.path.join(tempfile.gettempdir(), "xingyan_qc_singleton.lock")


def _acquire_singleton() -> bool:
    """跨平台单实例锁。

    Windows（2026-08-23 修复隐患）：此前用锁文件 PID + os.kill(pid, 0) 探活，但
    Windows 的 os.kill 对非 CTRL_C/CTRL_BREAK 信号一律调用 TerminateProcess——
    sig=0 会把上一个正在运行的实例**直接杀掉**。故 Windows 改用「端口绑定」判定：
    尝试 bind 首选端口（127.0.0.1:<XY_QC_PORT 或 8500>）失败 ⇒ 已有实例（或端口
    被其他程序占用），返回 False 由 main() 弹提示退出；单例模式下不允许静默换端口
    （模块级 PORT 解析已跳过 _resolve_port 的临时端口兜底）。进程退出时操作系统
    自动释放监听 socket，无需锁文件清理，天然免疫残留锁/僵尸 PID。
    macOS / Linux：保留原「锁文件 + os.kill(pid, 0) 探活」逻辑（POSIX 上 sig=0
    是标准探活语义，安全），行为与历史版本完全一致。
    """
    if sys.platform.startswith("win"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind((HOST, PREFERRED_PORT))
            finally:
                s.close()
            return True
        except Exception:
            return False

    lock = SINGLETON_LOCK

    def _pid_alive(pid):
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
        except Exception:
            return False

    try:
        if os.path.isfile(lock):
            try:
                with open(lock, encoding="utf-8") as f:
                    old_pid = int((f.read().strip() or "0"))
                if old_pid > 0 and _pid_alive(old_pid):
                    return False  # 已有活跃实例
            except Exception:
                pass  # 锁文件损坏/不可读：接管
        with open(lock, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        return True  # 无法写锁文件（权限等）时放行，不阻塞启动

    def _cleanup():
        try:
            if os.path.isfile(lock):
                with open(lock, encoding="utf-8") as f:
                    cur = f.read().strip()
                if cur == str(os.getpid()):
                    os.remove(lock)
        except Exception:
            pass

    atexit.register(_cleanup)
    return True


def main():
    # 单实例锁：已有实例在运行则提示退出（跨平台，防双开并发写库）
    if not _acquire_singleton():
        show_fatal("已有实例在运行",
                   "星衍质控已在运行（或默认端口 %d 被其他程序占用），"
                   "请先退出原实例后再启动。\n"
                   "（单实例保护：防止两个实例并发写数据库导致数据损坏）" % PREFERRED_PORT)
        sys.exit(0)
    # 端口解析放在单实例锁之后（仅 macOS/Linux）：锁被存活实例持有时上面已经退出，
    # 不会误杀正在使用的桌面版；走到这里说明没有活实例，才清理 8500 上的残留进程。
    # Windows 用端口绑定判定单例，PORT 固定为 PREFERRED_PORT，不做兜底换端口。
    if not sys.platform.startswith("win"):
        global PORT, BASE
        PORT = _resolve_port(PREFERRED_PORT)
        BASE = f"http://{HOST}:{PORT}"
    # Windows 冻结（PyInstaller）下需尽早调用，避免子进程/线程相关异常。
    try:
        import multiprocessing
        multiprocessing.freeze_support()
    except Exception:
        pass

    # 冻结版无控制台，sys.stdout/stderr 为 None，尽早重定向到 crash.log，
    # 否则 uvicorn 等库初始化日志时调用 isatty() 会崩、后端起不来。
    _ensure_std_streams()

    print("星衍AI放射质控 · 启动中…")

    # 全局异常钩子（2026-10 修复）：install_excepthook 此前全仓无调用点，
    # ARCHITECTURE §2.5 承诺的「崩溃落盘 + 错误报告」实际不成立。
    # 必须在依赖预检之前安装，这样后端导入失败也能留下结构化记录。
    try:
        import log_utils
        log_utils.install_excepthook()
    except Exception:
        pass

    # 依赖预检：后端模块（含 cv2 / uvicorn / fastapi / sqlalchemy 等）必须可导入，
    # 否则后端起不来、health 永远不通、_wait_ready 超时后整个进程静默退出，
    # 表现为"软件打不开"。提前 import 一次，缺依赖时给出明确指引而不是干等。
    try:
        import server.main  # noqa: F401  触发后端全部依赖的导入
    except Exception as e:  # noqa: BLE001
        import traceback as _tb
        msg = ("后端依赖缺失或导入失败：\n" + repr(e) +
               "\n\n请先安装运行依赖：pip install -r requirements.txt\n"
               "Windows 用户可双击「启动星衍质控.bat」自动安装。\n"
               "详细错误已写入同目录 crash.log。")
        show_fatal("启动失败", msg + "\n\n" + _tb.format_exc())
        sys.exit(2)

    srv = threading.Thread(target=_start_uvicorn, daemon=True)
    srv.start()
    if not _wait_ready():
        # 带上后端线程的真实堆栈：否则 crash.log 里只有「未就绪」这句话本身，
        # 用户按提示去看日志却仍然定位不到根因（端口占用 / 运行期异常等）。
        detail = _UVICORN_ERROR.get("tb") or (
            "后台线程未抛出异常，后端可能仍在初始化或 health 未正常响应。\n"
            "请确认端口未被占用：Windows `netstat -ano | findstr :%d`，"
            "macOS/Linux `lsof -i :%d`。" % (PORT, PORT))
        show_fatal("启动失败",
                   "后端服务启动失败（60s 内未就绪）。\n"
                   f"监听地址：{BASE}\n"
                   "请检查依赖：pip install fastapi uvicorn pywebview\n"
                   "或查看同目录 crash.log 了解具体原因。\n\n"
                   "-- 后端线程详情 --\n" + detail)
        sys.exit(1)

    url = f"{BASE}/"
    # 若 pythonnet 两种运行时都不可用（winforms/edgechromium 都依赖 clr），
    # 直接跳过 pywebview 降级浏览器，避免 create_window 内的崩溃噪音。
    if not globals().get("_CLR_OK", True):
        import webbrowser
        print("[降级] pythonnet 不可用（netfx/coreclr 均加载失败），改用系统浏览器打开")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        show_fatal("星衍质控 启动降级",
                   "原生窗口所需的组件（pythonnet/clr）在本机无法加载。\n"
                   "已改用系统浏览器打开质控界面。\n\n"
                   "若您希望使用桌面窗口，请：\n"
                   "1) 确认已安装 Microsoft .NET Framework 4.8（Windows 10/11 自带）\n"
                   "2) 或安装 .NET Core Runtime\n"
                   "3) 重新下载最新版（本版已做兼容处理）\n\n"
                   "浏览器模式功能完整，可正常使用。")
        return

    try:
        import webview as _wv
        global _WEBVIEW
        _WEBVIEW = _wv
        # 启动全局热键监听（后台线程，不阻塞 WebView 主事件循环）
        threading.Thread(target=_start_hotkeys, daemon=True).start()
        # 剪贴板监听（复制即质控）：默认关闭，由前端设置页开关控制
        threading.Thread(target=_clipwatch_loop, daemon=True).start()
        try:
            # 自适应窗口尺寸：检测屏幕工作区，避免在小屏 / 高 DPI 缩放下窗口超屏导致功能被裁切。
            win_w, win_h = 1280, 860
            min_w, min_h = 1024, 700
            area = _get_screen_work_area()
            if area:
                aw, ah = area
                # 窗口不超过工作区，留边距避开任务栏/窗口边框；下限保护避免 UI 不可用。
                max_w, max_h = int(aw * 0.96), int(ah * 0.92)
                win_w = max(min(win_w, max_w), 800)
                win_h = max(min(win_h, max_h), 600)
                min_w = max(min(min_w, win_w), 640)
                min_h = max(min(min_h, win_h), 560)
            _wv.create_window("星衍AI放射质控", url, width=win_w, height=win_h,
                              min_size=(min_w, min_h), js_api=Bridge())
            _wv.start()
        except Exception as e:  # noqa: BLE001
            # WebView2 / Edge 运行时缺失、pythonnet(clr) 打包问题等导致原生窗口创建失败：
            # 降级到系统浏览器，而不是让进程崩溃（否则用户只看到"闪一下打不开"）。
            import webbrowser
            print(f"[警告] 原生窗口创建失败（{e}），改用系统浏览器打开：{url}")
            print("        若提示缺少 WebView2，请安装 Edge WebView2 运行时：")
            print("        https://developer.microsoft.com/zh-cn/microsoft-edge/webview2/")
            try:
                webbrowser.open(url)
            except Exception:
                pass
            # 冻结版（console=False）下 sys.stdin 为 None，input() 会抛
            # RuntimeError: lost sys.stdin，造成「二次崩溃」盖住真实错误。这里兜底。
            if getattr(sys, "frozen", False):
                show_fatal("星衍质控 启动降级",
                           "原生窗口创建失败，已尝试改用系统浏览器打开。\n\n"
                           f"详情：{e}\n\n"
                           "若提示缺少 WebView2，请安装 Edge WebView2 运行时：\n"
                           "https://developer.microsoft.com/zh-cn/microsoft-edge/webview2/")
            else:
                try:
                    input("按 Enter 退出…")
                except Exception:
                    pass
    except ImportError:
        # 未安装 pywebview 时回退到系统浏览器
        import webbrowser
        print(f"[提示] 未安装 pywebview，改用浏览器打开：{url}")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        if not getattr(sys, "frozen", False):
            try:
                input("按 Enter 退出…")
            except Exception:
                pass


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        import traceback as _tb
        show_fatal("星衍质控 未捕获异常", _tb.format_exc())
        raise
