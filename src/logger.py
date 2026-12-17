"""
logger.py — 结构化日志模块（P0 改造，2026-09-12）

替代全项目 log_quiet 的「静默吞异常」模式，提供结构化、可见的降级/错误记录。

设计要点：
- 向后兼容：log_quiet() 保留签名，但内部改为 WARNING 级别 + 结构化 JSON 上下文
- 新 API：warn_degraded() / log_error() / log_info() 供新代码使用
- 日志输出到与 log_utils 相同的滚动文件（1MB x 5）
- 零外部依赖，纯标准库
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import platform
import sys
import time
import traceback
from typing import Any, Optional

# 与 error_reporter 共用同一份去标识实现（2026-12-17 抽出 src/scrub.py）。
# 日志落盘前必须擦洗：异常消息里带患者姓名是常态。
# 观测层自身绝不能因为 import 失败搞挂业务，所以退回不间断的原样输出。
try:
    from scrub import scrub_text as _scrub_text
except Exception:  # silent-except-ok: 擦洗模块缺失时降级为不擦，不能阻断日志本身
    def _scrub_text(value, max_len: int = 500) -> str:
        return str(value)[:max_len]

# 与 log_utils 共用同一个 logger 名。两个模块各自给同一个 app.log 挂
# RotatingFileHandler 时，两个轮转器会并发改写 app.log.1..5，互相覆盖丢日志。
# 谁先初始化谁装 handler，另一个直接复用。
_LOGGER_NAME = "xingyan_qc"
_logger: Optional[logging.Logger] = None


def _log_dir() -> str:
    try:
        import paths
        return os.path.join(paths.log_user_dir(), "logs")
    except Exception:
        return os.path.join(os.path.expanduser("~"), ".local", "xingyan_qc", "logs")


def _ensure_logger() -> logging.Logger:
    global _logger
    if _logger is not None:
        return _logger

    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # 已有 handler（通常由 log_utils.setup_logging 安装）就复用，绝不重复挂
    if logger.handlers:
        _logger = logger
        return logger

    d = _log_dir()
    os.makedirs(d, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    try:
        fh = logging.handlers.RotatingFileHandler(
            os.path.join(d, "app.log"), maxBytes=1_000_000, backupCount=5, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except Exception:
        pass  # 文件不可写不阻断

    try:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(sh)
    except Exception:
        pass

    _logger = logger
    return logger


def get_logger() -> logging.Logger:
    return _ensure_logger()


# ─── 上下文构建 ────────────────────────────────────────────

def _context(where: str, **extra: Any) -> dict:
    ctx = {
        "where": where,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": platform.system(),
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
    }
    # 2026-09-30：自动带上"当前正在处理的异常"与其发生位置。
    # 背景：此前 degraded 日志只有 where+环境，没有异常类型/消息/行号 ——
    # 于是"功能不生效但没人知道为什么"（健康探针 TypeError、恢复 ImportError、
    # 反馈表 no such table 等）在日志里都看不出来。全仓 71 个降级调用点
    # 无需修改，统一在此获得异常上下文。
    if "exc" not in extra:
        _e = sys.exc_info()[1]
        if _e is not None:
            # 2026-12-17：异常消息含患者标识是常态（`ValueError: 患者姓名 张三 解析失败`）。
            # 擦洗统一在 _context() 出口做（见 _scrub_context），此处不重复处理。
            ctx["exc"] = f"{type(_e).__name__}: {_e}"
            try:
                # 向上找到**真正的调用方**（跳过 logger/log_utils 自身的转发帧），
                # 这样日志里的行号指向业务代码，而不是观测层。
                _fr = sys._getframe(1)
                while _fr is not None and os.path.basename(
                        _fr.f_code.co_filename) in ("logger.py", "log_utils.py"):
                    _fr = _fr.f_back
                if _fr is not None:
                    ctx["at"] = "%s:%d" % (os.path.basename(_fr.f_code.co_filename),
                                           _fr.f_lineno)
            except Exception:
                pass
    ctx.update(extra)
    return _scrub_context(ctx)


def _scrub_context(ctx: dict) -> dict:
    """落盘前把所有字符串值过一遍去标识（2026-12-17）。

    此前只有 `error_reporter` 擦洗，而 `logger` 是另一套实现 —— 于是同一次
    崩溃，结构化错误报告里是脱敏的，`app.log` 里的 `msg` / `reason` / 自动捕获
    的 `exc` 却是原文。这里统一在**出口**擦，调用方无需逐处记得。

    数字/布尔原样保留（版本号、计数、行号要可读）；超长值截断到 500。
    """
    out = {}
    for k, v in ctx.items():
        if v is None or isinstance(v, (int, float, bool)):
            out[k] = v
        else:
            out[k] = _scrub_text(v, 500)
    return out


# ─── 公开 API ──────────────────────────────────────────────

def log_quiet(where: str, **extra: Any) -> None:
    """向后兼容入口：替代原来的 DEBUG 静默，现在以 WARNING 级别输出结构化信息。

    原有调用 `log_quiet(__name__)` 仍然正常工作，但现在会在日志文件中留下记录。
    新代码建议改用 warn_degraded() 或 log_error()。
    """
    try:
        lg = _ensure_logger()
        ctx = _context(where, **extra)
        lg.warning("degraded:%s | %s", where, json.dumps(ctx, ensure_ascii=False, default=str))
    except Exception:
        pass  # 观测本身绝不能引入新故障


def warn_degraded(where: str, reason: str = "", **extra: Any) -> None:
    """记录功能降级（可选依赖缺失、外部服务不可达等）。"""
    try:
        lg = _ensure_logger()
        ctx = _context(where, reason=reason, **extra)
        lg.warning("degraded:%s | %s", where, json.dumps(ctx, ensure_ascii=False, default=str))
    except Exception:
        pass


def log_error(where: str, msg: str = "", exc: Optional[Exception] = None, **extra: Any) -> None:
    """记录错误事件（带异常栈）。"""
    try:
        lg = _ensure_logger()
        ctx = _context(where, msg=msg, **extra)
        if exc is not None:
            tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
            # 2026-12-17：traceback 里含异常消息原文，同样要去标识。
            # 只损失 PHI 片段，不影响定位（file:line / 函数名 / 异常类型都保留）。
            ctx["traceback"] = _scrub_text("".join(tb), 2000)
        lg.error("error:%s | %s", where, json.dumps(ctx, ensure_ascii=False, default=str))
    except Exception:
        pass


def log_info(where: str, msg: str = "", **extra: Any) -> None:
    """记录信息事件（备份完成、更新开始等运维关注点）。"""
    try:
        lg = _ensure_logger()
        ctx = _context(where, msg=msg, **extra)
        lg.info("info:%s | %s", where, json.dumps(ctx, ensure_ascii=False, default=str))
    except Exception:
        pass
