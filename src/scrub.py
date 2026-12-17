"""
scrub.py — 日志/上报落盘前的去标识（PHI 擦洗）单一实现（2026-12-17）

为什么有这个模块：擦洗逻辑原先只住在 `error_reporter`，只有走
`report_exception` / `report_info` 的路径才享受得到。而 `logger.log_error()`
把 `traceback.format_exception()` 整段塞进 `app.log`，`_context()` 还会自动
带上 `sys.exc_info()` 的异常消息——**两条都不擦洗**。异常消息里带患者姓名是
常态（`ValueError: 患者姓名 张三 解析失败`），于是结构化错误日志有擦洗，
同一次崩溃的 traceback 却在隔壁文件里原样落盘。

现在两边共用这一份：`error_reporter` 与 `logger` 都从这里 import。

⚠️ 边界（必须继续写在调用方脸上）：这是**降低风险**，不是保证无 PHI。
正则认不出「右肺上叶见磨玻璃结节」这种正文。调用方不要往日志里塞报告正文。
"""
from __future__ import annotations

import re
from typing import Any

# 需要整体抹掉的模式。注意：这是「减少误存」而不是强匿名化 —— 错误上报只应
# 记录异常本身，调用方不要往 context 里塞报告正文。
SCRUB_PATTERNS = (
    re.compile(r"(姓名|患者姓名|病人姓名)\s*[:：]\s*\S+"),
    re.compile(r"(男|女)[性]?\s*[,，]?\s*\d{0,3}\s*岁"),
    re.compile(r"\b\d{1,3}\s*岁"),
    re.compile(r"(patient_id|name|exam_no|accession)\s*[=:]\s*\S+", re.I),
    re.compile(r"(检查号|住院号|门诊号|病案号)\s*[:：]?\s*\S+"),
    re.compile(r"(影像所见|检查所见|诊断意见|诊断印象)\s*[:：].*", re.S),
)

# 去标识标签：命中后把该标签之后的内容整体抹除
PHI_LABELS = (
    "姓名", "患者", "病人", "病案号", "住院号", "门诊号", "身份证", "电话", "手机",
    "patient", "name=", "patient_id=", "mrn", "id_card",
)

LONG_DIGITS_RE = re.compile(r"\d{6,}")

# 紧凑时间戳必须**先保护起来**再抹长数字，否则会被当成检查号一起抹掉。
# 2026-12-17：`logger` 接入擦洗后实测 `qc.db.20261217_214206` →
# `qc.db.<数字已抹除>_<数字已抹除>`，`app.log` 是运维主日志，读不出"哪次备份"
# 就失去排查价值。只保护**能确认为时间**的形态（带分隔符/ISO 结构），
# 裸长数字串一律照旧抹除——不能为了好读把检查号放过去。
_TS_PROTECT_RE = re.compile(
    r"(?<!\d)("
    r"\d{8}[_T]\d{6}"                             # 20261217_214206（备份文件名）
    r"|\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"    # 2026-12-17T21:42:06（ISO 日志）
    r")(?!\d)")
_TS_TOKEN_RE = re.compile(r"\x00TS(\d+)\x00")


def scrub(text: Any, max_len: int = 500) -> str:
    """抹掉患者标识/年龄/检查号/报告段落，并按长度截断。"""
    if text is None:
        return ""
    out = str(text)
    for pat in SCRUB_PATTERNS:
        out = pat.sub("[已脱敏]", out)
    return out[:max_len]


def scrub_text(value: Any, max_len: int = 500) -> str:
    """粗粒度去标识：正则抹除 + 标签截断 + 抹掉长数字串。

    ⚠️ 这是「降低风险」而非「保证无 PHI」：一段完整报告正文无法靠正则识别。
    调用方有责任不要把报告正文塞进日志/上报 context。
    """
    if not isinstance(value, str):
        value = str(value)
    # 先跑结构化正则（SCRUB_PATTERNS 认得出的模式比标签匹配更精确）
    out = scrub(value, max_len * 4)
    # 时间戳先换成占位符，避免被下面的长数字规则误伤（见 _TS_PROTECT_RE 注释）
    stamps: list[str] = []

    def _stash(m):
        stamps.append(m.group(1))
        return f"\x00TS{len(stamps) - 1}\x00"

    out = _TS_PROTECT_RE.sub(_stash, out)
    for label in PHI_LABELS:
        idx = out.find(label)
        if idx >= 0:
            out = out[:idx] + f"{label}=<已抹除>"
            break
    out = LONG_DIGITS_RE.sub("<数字已抹除>", out)
    out = _TS_TOKEN_RE.sub(lambda m: stamps[int(m.group(1))], out)
    return out[:max_len]
