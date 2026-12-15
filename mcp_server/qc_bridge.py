"""星衍放射质控 · MCP 桥接层 (qc_bridge)

把仓库内的规则引擎 (src/engine) 与 LLM 语义质控层 (src/llm_qc)
桥接为与 MCP 工具一一对应的纯函数。本模块：

  - 自动把仓库 src/ 注入 sys.path，使 `import engine` / `import llm_qc` 可用；
  - 统一序列化 Finding -> dict（[f.__dict__ for f in ...]）；
  - 离线优先：规则引擎确定性、零网络；LLM 不可用时优雅降级；
  - 不联网、不上传任何患者数据（PHI 安全红线）。

对外暴露给 MCP server 的四个能力：
  qc_rules_only(report, meta, auto_fix) -> dict
  qc_batch(reports, meta)              -> list[dict]
  qc_full(report, meta, rag_kind)      -> dict
  qc_rules_catalog()                   -> dict
"""
from __future__ import annotations

import os
import sys
import json
import logging

# ── 路径注入：让 engine / llm_qc 可导入 ──────────────────────────────
_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.abspath(os.path.join(_HERE, "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

logger = logging.getLogger("qc_bridge")

# 延迟导入真实引擎（首次调用时导入，避免模块顶层 import 副作用）。
_ENGINE = None
_LLM_QC = None
_ENGINE_VERSION = "unknown"
_EXTRACT_META = None


def _ensure_engine():
    """懒加载引擎（仅一次），把模块级字典 `_ENGINE` 填好（无返回值）。

    导入失败会抛异常，由 MCP 层转成 JSON-RPC 错误 —— 不要在 import 期调用，
    否则引擎依赖缺失时整个服务进程会直接退出。
    """
    global _ENGINE, _LLM_QC, _ENGINE_VERSION, _EXTRACT_META
    if _ENGINE is not None:
        return
    # 抑制引擎构造期间可能打印到 stdout 的告警（避免污染 MCP 帧），改走 logger。
    import io
    import contextlib

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        from engine import (
            RuleEngine,
            extract_meta,
            score,
            score_summary,
            error_type_counts,
        )
        import llm_qc as _llm_qc_mod
    for line in buf.getvalue().splitlines():
        if line.strip():
            logger.warning("[engine] %s", line)

    try:
        from version import APP_VERSION
        _ENGINE_VERSION = APP_VERSION
    except Exception:
        _ENGINE_VERSION = "unknown"

    _ENGINE = {
        "RuleEngine": RuleEngine,
        "extract_meta": extract_meta,
        "score": score,
        "score_summary": score_summary,
        "error_type_counts": error_type_counts,
    }
    _LLM_QC = _llm_qc_mod
    _EXTRACT_META = extract_meta


def get_engine_version() -> str:
    _ensure_engine()
    return _ENGINE_VERSION


def _build_meta(report: str, meta) -> dict:
    """meta 为空/未提供时，由引擎自动从报告文本抽取元信息。"""
    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    if not meta:
        try:
            meta = _EXTRACT_META(report)
        except Exception as e:  # 兜底：抽取失败不影响主流程
            logger.warning("extract_meta 失败，改用空 meta: %s", e)
            meta = {}
    return meta


def _run_rules(report: str, meta: dict, auto_fix: bool = False) -> dict:
    """复刻 server/main.py::_run_qc 的规则引擎路径（确定性、离线）。"""
    eng = _ENGINE["RuleEngine"]()
    findings = eng.run(report, meta)
    sc = _ENGINE["score"](findings)
    data = {
        "findings": [f.__dict__ for f in findings],
        "score": _ENGINE["score_summary"](sc),
        "error_counts": _ENGINE["error_type_counts"](findings),
        "fixed": None,
    }
    if auto_fix:
        fixed_text, n_fixed, n_manual, details = eng.auto_fix(report, findings)
        data["fixed"] = {
            "text": fixed_text,
            "auto_fixed": n_fixed,
            "needs_review": n_manual,
            "details": details,
        }
    return data


def qc_rules_only(report: str, meta: dict | None = None, auto_fix: bool = False) -> dict:
    """单份报告规则引擎质控（离线、确定性）。"""
    _ensure_engine()
    meta = _build_meta(report, meta)
    return _run_rules(report, meta, auto_fix=auto_fix)


def qc_batch(reports: list[str], meta: dict | None = None) -> list[dict]:
    """批量规则引擎质控，逐份返回。"""
    _ensure_engine()
    results = []
    for i, rep in enumerate(reports):
        m = _build_meta(rep, meta)
        try:
            results.append({"index": i, "ok": True, "result": _run_rules(rep, m)})
        except Exception as e:
            results.append({"index": i, "ok": False, "error": str(e)})
    return results


def qc_full(report: str, meta: dict | None = None, rag_kind: str = "simple") -> dict:
    """规则 + LLM 融合质控。LLM（本地 Ollama）不可用时优雅降级为纯规则结果。"""
    _ensure_engine()
    meta = _build_meta(report, meta)
    buf = __import__("io").StringIO()
    import contextlib
    with contextlib.redirect_stdout(buf):
        res = _LLM_QC.run_full_qc(
            report, meta=meta, run_rules=True, run_llm=True, rag_kind=rag_kind
        )
    for line in buf.getvalue().splitlines():
        if line.strip():
            logger.warning("[llm_qc] %s", line)

    import types
    rule_dicts = res.get("rule_findings") or []
    # run_full_qc 返回的 rule_findings 已是标准化 dict；engine.score 需要对象属性，
    # 用 SimpleNamespace 桥接（score/error_type_counts 仅读 severity/rule_id/error_type）。
    ns = [types.SimpleNamespace(**d) for d in rule_dicts]
    score_d = _ENGINE["score_summary"](_ENGINE["score"](ns))
    return {
        "findings": res.get("fused") or [],          # 标准化融合清单（JSON 就绪）
        "rule_findings": rule_dicts,
        "counts": res.get("counts"),
        "score": score_d,
        "llm_available": res.get("llm_available"),
        "llm_error": res.get("llm_error"),
        "llm_model": res.get("llm_model"),
    }


# ── 规则目录（qc_rules 工具返回） ────────────────────────────────────
# 依据 src/engine/engine_core.py::RuleEngine.run() 实际启用规则整理。
RULE_CATALOG = [
    {"code": "R1", "id": "R1-GENDER", "name": "性别一致性",
     "desc": "患者性别与报告中性别指向/性别专属器官（如子宫、前列腺）矛盾。"},
    {"code": "R2", "id": "R2-LATERALITY", "name": "左右侧别一致性",
     "desc": "描述段左右侧标注与器官族矛盾（中英文文本级 + NER 器官族去重）。"},
    {"code": "R3", "id": "R3-SCORE", "name": "评分标准完整性",
     "desc": "报告应含评分标准/分级（如 Lung-RADS、BI-RADS）缺失告警。"},
    {"code": "R4", "id": "R4-UNIT", "name": "单位规范",
     "desc": "计量单位不规范（mm/cm 混用、缺失、疑似笔误）。"},
    {"code": "R5", "id": "R5-CONSISTENCY", "name": "描述-结论一致性",
     "desc": "影像描述所见与诊断印象内容矛盾。"},
    {"code": "R6", "id": "R6-SITE", "name": "检查部位一致性",
     "desc": "申请/登记部位与报告描述部位不符。"},
    {"code": "R8", "id": "R8-TYPO", "name": "错别字（词典）",
     "desc": "放射专业词典命中错别字；确定性可自动修正（auto_fix）。"},
    {"code": "R9", "id": "R9-CONFLICT", "name": "自定义互斥冲突",
     "desc": "用户自定义的互斥词对（rules_config.json）在同一范围内同时出现。"},
    {"code": "R10", "id": "R10-TEMPLATE", "name": "模板完整性",
     "desc": "结构化报告缺失必要段落（影像所见/诊断印象）。"},
    {"code": "R12", "id": "R12-SENTENCE", "name": "句子级规范",
     "desc": "句子级规范与男女专属器官误用（并入原 R7）。"},
    {"code": "R14", "id": "R14-CROSS", "name": "跨段性质/数量矛盾",
     "desc": "描述-结论性质（R14-NATURE）/数量（R14-COUNT）矛盾。"},
    {"code": "R15", "id": "R15-INTERNAL", "name": "单段内部一致性",
     "desc": "单段描述内部自相矛盾。"},
    {"code": "R17", "id": "R17-PERREGION", "name": "逐部位精确比对",
     "desc": "描述↔结论按 器官+侧别 逐部位精确比对（承接原 R11/R14 段级逻辑）。"},
    {"code": "R18", "id": "R18-COVERAGE", "name": "检查部位器官漏写",
     "desc": "登记区域声明→描述段应含该区域器官/必查要素（并入原 R20）。"},
    {"code": "R19", "id": "R19-HOMOPHONE", "name": "同音/形近错字",
     "desc": "读音/形近推导错字；默认开启，确定性可自动修正（auto_fix）。"},
    {"code": "R21", "id": "R21-GENDER-SITE", "name": "性别-部位一致性",
     "desc": "性别与检查部位/器官组合矛盾。"},
    {"code": "R22", "id": "R22-LESION-SIZE", "name": "病灶尺寸规范",
     "desc": "病灶大小描述不规范/缺失/前后矛盾。"},
    {"code": "R23", "id": "R23-TRADITIONAL", "name": "繁体/异体提示",
     "desc": "检测繁体/异体字，提示转简体后重试（词典为简体）。"},
    {"code": "R24", "id": "R24-ADVICE", "name": "建议强度矛盾",
     "desc": "定性良性 vs 强处置建议等前后强度矛盾（2026-08-23 新增）。"},
    {"code": "R25", "id": "R25-TEMPORAL", "name": "时序方向矛盾",
     "desc": "『较前』随访时序方向矛盾（R25-TEMPORAL-DIRECTION 等，2026-08-23 新增）。"},
    {"code": "R16", "id": "R16-FOLLOWUP", "name": "随访时限缺失",
     "desc": "可选规则，默认关闭；『定期复查』类缺具体时限时告警。"},
    {"code": "R13", "id": None, "name": "预留编号",
     "desc": "当前无对应规则，不产出。"},
    {"code": "R7/R11/R20", "id": None, "name": "已并入上述规则",
     "desc": "R7→R12、R11→R1/R2/R17、R20→R18，不再单独产出。"},
]


def qc_rules_catalog() -> dict:
    """返回规则目录 + 合规红线说明。"""
    return {
        "engine_version": get_engine_version(),
        "compliance": (
            "仅提示、不断诊。本工具不输出任何诊断结论，所有发现仅供放射科"
            "医师人工复核参考；不得用于替代医师诊断，亦不得自动改写诊断意见。"
        ),
        "phi": "离线运行，不联网、不上传任何患者数据。",
        "rules": RULE_CATALOG,
    }


if __name__ == "__main__":
    # 自检
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(qc_rules_only("患者男，45岁。胸部CT：右肺上叶见结节。印象：右肺上叶结节。"),
                     ensure_ascii=False, indent=2))
    print(json.dumps(qc_rules_catalog(), ensure_ascii=False, indent=2)[:500])
