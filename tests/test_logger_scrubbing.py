"""
test_logger_scrubbing.py — 结构化日志落盘前的去标识回归（2026-12-17）

背景（真实缺口）：擦洗逻辑此前只住在 `error_reporter`，只有走
`report_exception` / `report_info` 的路径才享受得到。而 `logger.log_error()`
把 `traceback.format_exception()` 整段塞进 `app.log`，`_context()` 还会自动
带上 `sys.exc_info()` 的异常消息 —— **两条都不擦洗**。

异常消息里带患者姓名是常态（`ValueError: 患者姓名 张三 解析失败`），于是同一次
崩溃会出现「结构化错误报告是脱敏的，隔壁 app.log 却是原文」的分裂。

修复方式：把擦洗抽成 `src/scrub.py`，`error_reporter` 与 `logger` 共用一份，
并在 `_context()` 出口统一擦（调用方不必逐处记得）。
"""
import json
import logging
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, "src"), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import logger as lg          # noqa: E402
import scrub                 # noqa: E402


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())

    def payload(self, idx=-1):
        """取出最后一条日志中 `|` 之后的 JSON 上下文。"""
        msg = self.lines[idx]
        return json.loads(msg.split("|", 1)[1].strip())


@pytest.fixture()
def cap(monkeypatch):
    """把 logger 的全局单例换成一个只写内存的 logger。"""
    l = logging.getLogger("xingyan_qc_test_capture")
    l.setLevel(logging.INFO)
    l.propagate = False
    h = _Capture()
    l.addHandler(h)
    monkeypatch.setattr(lg, "_logger", l)
    return h


def test_shared_implementation_is_single_source():
    """error_reporter 与 logger 必须共用同一份擦洗（不能各写一套）。"""
    import error_reporter as er
    assert er._scrub_text is scrub.scrub_text, (
        "error_reporter 又有了自己的擦洗实现——两份口径必然漂移")
    assert lg._scrub_text is scrub.scrub_text, (
        "logger 又有了自己的擦洗实现——两份口径必然漂移")


def test_exception_message_is_scrubbed(cap):
    """异常消息里的患者标识不得原样落盘。"""
    try:
        raise ValueError("患者姓名：张三 解析失败，身份证 110101199001011234")
    except ValueError as exc:
        lg.log_error("qc.parse", msg="解析出错", exc=exc)

    p = cap.payload()
    blob = json.dumps(p, ensure_ascii=False)
    assert "张三" not in blob, f"患者姓名落盘了：{blob}"
    assert "110101199001011234" not in blob, f"身份证号落盘了（长数字未抹）：{blob}"


def test_traceback_is_scrubbed_but_keeps_location(cap):
    """traceback 要脱敏，但不能脱到没法定位——函数名/异常类型必须还在。"""
    def _boom():
        raise RuntimeError("患者 李四 的检查号 12345678 不存在")

    try:
        _boom()
    except RuntimeError as exc:
        lg.log_error("qc.boom", exc=exc)

    tb = cap.payload().get("traceback", "")
    assert "李四" not in tb, f"traceback 里的患者姓名未擦：{tb}"
    assert "12345678" not in tb, f"traceback 里的检查号未擦：{tb}"
    assert "RuntimeError" in tb, "异常类型必须保留（否则日志失去诊断价值）"
    assert "_boom" in tb, "函数名必须保留（否则定位不到出错位置）"


def test_extra_context_values_are_scrubbed(cap):
    """调用方塞进 extra 的字符串同样要擦——不能只擦 traceback。"""
    lg.warn_degraded("ocr.capture", reason="患者姓名 王五 未识别")
    p = cap.payload()
    assert "王五" not in json.dumps(p, ensure_ascii=False), f"extra 未擦洗：{p}"


def test_numbers_survive_scrubbing(cap):
    """计数/版本号这类数字不能被抹掉（否则日志读数全废）。"""
    lg.log_info("qc.done", msg="完成", count=42, version="4.4.1", ok=True)
    p = cap.payload()
    assert p["count"] == 42 and p["ok"] is True, p
    assert p["version"] == "4.4.1", p


def test_timestamps_survive_scrubbing():
    """备份文件名/ISO 时间戳必须保留——否则 app.log 看不出"哪一次"。

    2026-12-17 实测：`logger` 接入擦洗后 `qc.db.20261217_214206` 变成
    `qc.db.<数字已抹除>_<数字已抹除>`，运维主日志失去排查价值。
    只保护带结构的日期时间；裸长数字（检查号）仍必须抹掉。
    """
    assert scrub.scrub_text("/backups/qc.db.20261217_214206") == \
        "/backups/qc.db.20261217_214206"
    assert "2026-12-17T21:42:06" in scrub.scrub_text("2026-12-17T21:42:06 备份完成")
    # 裸 14 位数字不能被当成时间戳放过去（那是检查号/身份证的形态）
    assert "20261217214206" not in scrub.scrub_text("20261217214206")


def test_timestamp_protection_does_not_leak_placeholders():
    """截断/标签抹除不能把内部占位符留在产物里。"""
    out = scrub.scrub_text("x " + "2026-12-17T21:42:06 " + "y" * 50, 30)
    assert "\x00" not in out, f"内部占位符泄漏：{out!r}"
    out2 = scrub.scrub_text("患者 2026-12-17T21:42:06", 500)
    assert "\x00" not in out2, f"内部占位符泄漏：{out2!r}"


def test_scrub_module_is_not_a_phi_guarantee():
    """如实性守卫：scrub 只是降风险，正文段落认不出来——文档不能吹成"保证无 PHI"。"""
    out = scrub.scrub_text("右肺上叶见磨玻璃结节，建议随访")
    assert "磨玻璃结节" in out, (
        "如果这里被抹掉了，说明 scrub 的能力描述需要更新"
        "（它靠标签/正则，认不出纯正文段落）")
    assert "降低风险" in (scrub.scrub_text.__doc__ or "")
