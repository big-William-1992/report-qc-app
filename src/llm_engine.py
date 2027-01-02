"""
LLM 质控引擎（Qwen 系列 / 通义千问 API 兼容）。

对接方式：
  QC_ENGINE=api     → 走通义千问云端 API（qwen-turbo / qwen-plus）
  QC_ENGINE=local   → 走本地 ollama / llama.cpp 兼容接口（OpenAI 格式）

输出格式与现有 engine.RuleEngine 的 run() 完全一致（List[Finding]），
可在 server/deps.py:_run_qc() 中通过开关切换。

依赖：
  pip install httpx    # 轻量 HTTP 客户端，无 async 要求
"""

import json
import os
import re
import time
from typing import List, Optional

# 从现有引擎复用 Finding dataclass
from engine import Finding

# ---------- .env 自动加载（优先级：环境变量 > .env 文件 > 默认值） ----------
def parse_env_text(text: str) -> dict:
    """解析 .env 文本为 dict（不落 os.environ，便于测试）。

    解析规则（2026-12-17 修）：`#` 前有空白视为行内注释并剥掉，否则保留。
    此前不剥注释，`QC_LLM_TIMEOUT=30   # 超时` 会整串当作值，
    下游 int() 直接 ValueError —— .env.example 的写法正好全中。
    值里不带空白的 `#`（如密码、URL fragment）仍原样保留。
    """
    out: dict = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, _, v = line.partition("=")
            v = re.split(r"\s+#", v, maxsplit=1)[0]
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _load_env():
    """从项目根目录加载 .env 文件（不存在则静默跳过）。"""
    import pathlib
    for p in (pathlib.Path(__file__).resolve().parent.parent / ".env",
              pathlib.Path.cwd() / ".env"):
        if p.is_file():
            for k, v in parse_env_text(p.read_text(encoding="utf-8")).items():
                os.environ.setdefault(k, v)
            break

_load_env()

# ---------- 环境变量 ----------
QC_ENGINE = os.environ.get("QC_ENGINE", "rule")         # rule | api | local
QC_LLM_API_KEY = os.environ.get("QC_LLM_API_KEY", "")   # 通义千问 API Key
QC_LLM_BASE_URL = os.environ.get("QC_LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
QC_LLM_MODEL = os.environ.get("QC_LLM_MODEL", "qwen-turbo-1101")  # 或 qwen-plus / qwen2.5-7b-instruct
QC_LLM_TIMEOUT = int(os.environ.get("QC_LLM_TIMEOUT", "30"))
QC_LLM_MAX_RETRIES = int(os.environ.get("QC_LLM_MAX_RETRIES", "2"))
QC_LLM_FALLBACK = os.environ.get("QC_LLM_FALLBACK", "1")  # "1"=LLM 失败时降级到规则引擎

# 规则号白名单（2027-01-02 同步）：此前只写到 R22-UNIT，R24–R47 及合并后的现行
# 规则号会被 parse_llm_findings 静默丢弃。现与 server/routes/route_qc.qc_rules_get
# 的 40 条现行规则号对齐；合并/下线的旧号单独放兼容集合（旧模型输出仍可能出现）。
CANONICAL_RULE_IDS = frozenset({
    "R1-GENDER", "R2-LATERALITY", "R3-SCORE", "R4-UNIT",
    "R5-CONSISTENCY", "R6-SITE", "R8-TYPO", "R9-CONFLICT",
    "R10-TEMPLATE", "R12-SENTENCE", "R14-NATURE", "R14-COUNT",
    "R15-NORMAL", "R15-PRESENCE", "R16-FOLLOWUP", "R17-PERREGION",
    "R18-COVERAGE", "R19-HOMOPHONE", "R21-GENDER-SITE", "R22-SIZE",
    "R22-SIZE-MISSING", "R23-TRADITIONAL", "R24-ADVICE", "R25-TEMPORAL",
    "R26-CRITICAL", "R27-DENSITY", "R28-ENHANCEMENT", "R29-ADVICE-VAGUE",
    "R30-COMPARE-DATE", "R31-IMP-ORDER", "R32-OPTION-COUNT", "R33-STAGING",
    "R34-DIAG-IN-FINDINGS", "R36-SIZE-CONFLICT", "R38-FORMAT",
    "R39-POSTOP-SITE", "R40-CLINICAL-INFO", "R41-TECH-DESC",
    "R44-RADS", "R47-FLEISCHNER",
})
_LEGACY_COMPAT_RULE_IDS = frozenset({
    # 更早版本存在过的规则号
    "R7-INTERNAL", "R11-ABNORMAL", "R11-SIDE", "R11-GENDER",
    "R14-NORMAL", "R14-SIDE", "R15-SIDE", "R19-WHITELIST",
    "R20-TEMPLATE", "R21-GENDER",
    # 2027-01-02 合并前的旧号（R22-UNIT/R37→R4-UNIT、R22-QUAL→R22-SIZE、
    # R27-DEGREE-WORD/R43→R27-DENSITY、R28-ENHANCE-VAGUE/R35→R28-ENHANCEMENT、
    # R42→R22-SIZE-MISSING、R46→R38-FORMAT、R44-RADS-MISSING/R45→R44-RADS）
    "R22-UNIT", "R22-QUAL", "R27-DEGREE-WORD", "R28-ENHANCE-VAGUE",
    "R35-ENHANCE-MISSING", "R37-MEASURE-MIXED", "R38-PUNCT-FORMAT",
    "R42-SINGLE-DIAM", "R43-DENSITY-REF", "R44-RADS-MISSING",
    "R45-RADS-ACTION", "R46-DUP-TEXT",
})

# ---------- Prompt 模板 ----------
_SYSTEM_PROMPT = """你是放射科报告质控专家。检查报告质控缺陷，输出 JSON。

## 规则清单

R1-GENDER 性别矛盾 — 描述与患者性别不符
R2-LATERALITY 左右侧混淆 — 左右描述混乱
R3-SCORE 评分缺失 — 应有 RADS/评分分类但未给出
R4-UNIT 计量单位问题 — 单位错误/混用/小数位不统一/尺寸单位疑似误写
R5-CONSISTENCY 描述-结论矛盾 — 描述段与诊断印象矛盾
R6-SITE 登记部位不符 — 正文与登记检查部位/侧别不符
R8-TYPO 同音错别字 — 明显错别字
R9-CONFLICT 自定义互斥冲突 — 互斥诊断同时出现
R10-TEMPLATE 模板合规 — 缺少必需段落或段落顺序不符
R12-SENTENCE 句内自相矛盾 — 同一句前后矛盾
R14-NATURE 良恶性定性矛盾 — 良恶性描述前后矛盾
R14-COUNT 病灶数量矛盾 — 病灶数量前后矛盾
R15-NORMAL 段首正常段内阳性 — 段首说正常、段内描述阳性
R15-PRESENCE 先见后无 — 前文有阳性、后文称未见
R16-FOLLOWUP 随访缺失 — 阳性发现未给出随访/复查建议
R17-PERREGION 逐部位描述-结论矛盾 — 逐器官比对描述与结论
R18-COVERAGE 部位器官漏写 — 登记部位应含器官未描述
R19-HOMOPHONE 形近错字 — 同音/形近字误写
R21-GENDER-SITE 性别-部位联动 — 性别与部位/器官冲突
R22-SIZE 尺寸-术语/定性矛盾 — 病灶术语或定性词与实测尺寸矛盾
R22-SIZE-MISSING 病灶尺寸不全 — 阳性病灶缺测量值或仅单径
R23-TRADITIONAL 繁体字提示 — 出现繁体/异体字
R24-ADVICE 建议强度矛盾 — 建议与结论/随访矛盾
R25-TEMPORAL 时序方向矛盾 — 较前增大/缩小与结论矛盾
R26-CRITICAL 危急值提示 — 危急征象需确认上报
R27-DENSITY 密度/信号描述不规范 — 程度用词不规范或缺参照组织
R28-ENHANCEMENT 强化描述不规范 — 模糊强化词或增强未见强化描述
R29-ADVICE-VAGUE 建议空泛 — 「建议结合临床」类空泛建议
R30-COMPARE-DATE 对比时间缺失 — 提及较前/既往对比但未写时间
R31-IMP-ORDER 结论排序不当 — 阴性条目排在阳性结论之前
R32-OPTION-COUNT 可能性诊断过多 — 同一病灶可能性诊断超过三个
R33-STAGING 肿瘤未分期 — 恶性肿瘤未给影像学分期
R34-DIAG-IN-FINDINGS 所见段写诊断术语 — 所见段使用疾病诊断名称
R36-SIZE-CONFLICT 结论尺寸不一致 — 结论与所见测量值不一致
R38-FORMAT 文本格式/重复 — 重复标点、括号不成对、重复句段
R39-POSTOP-SITE 术后改变未写部位 — 术后改变未说明解剖部位/术式
R40-CLINICAL-INFO 缺临床资料 — 缺临床资料/检查目的
R41-TECH-DESC 检查技术描述过简 — 检查技术段内容过简
R44-RADS RADS 规范 — 阳性缺 PI-RADS/BI-RADS，或分类与处置/随访不一致
R47-FLEISCHNER 肺结节随访间隔不符 — 实性结节 ≥8mm 随访间隔不符 Fleischner 2017

## 输出格式

严格输出 JSON：
{"findings": [
  {
    "rule_id": "规则编码",
    "error_type": "矛盾|漏写|误写|错误|不规范|随访|不一致|重复|歧义|模板缺失|模糊|缺陷",
    "severity": "high|medium|low",
    "message": "问题描述",
    "snippet": "报告原文片段",
    "span": [起始字符偏移, 结束字符偏移],
    "suggestion": "修改建议"
  }
]}

无缺陷时输出 {"findings": []}。只输出 JSON，不要其他文字。"""


def _build_user_prompt(report: str, meta: dict) -> str:
    """构建用户输入，将报告和元数据一起传给模型。"""
    parts = [f"患者信息：{meta.get('patient', '未知')}，{meta.get('gender', '未知')}，{meta.get('age', '未知')}岁"]
    parts.append(f"检查方式：{meta.get('modality', '未知')}")
    parts.append(f"检查部位：{meta.get('applied_site', '未知')}")
    parts.append("")
    parts.append("报告正文：")
    parts.append(report)
    return "\n".join(parts)


def _call_llm_api(messages: List[dict], model: str = None) -> Optional[str]:
    """调用通义千问 API（兼容 OpenAI 格式）。"""
    import httpx

    base_url = QC_LLM_BASE_URL.rstrip("/")
    api_key = QC_LLM_API_KEY
    if not api_key:
        return None

    url = f"{base_url}/chat/completions"
    payload = {
        "model": model or QC_LLM_MODEL,
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": 2048,
        "response_format": {"type": "json_object"},
    }

    for attempt in range(QC_LLM_MAX_RETRIES + 1):
        try:
            resp = httpx.post(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=QC_LLM_TIMEOUT,
            )
            if resp.status_code == 429:
                time.sleep(1.5 ** attempt)
                continue
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return content.strip()
        except Exception as e:
            if attempt < QC_LLM_MAX_RETRIES:
                time.sleep(1.0)
                continue
            return None
    return None


def _call_ollama(messages: List[dict], model: str = None) -> Optional[str]:
    """调用本地 ollama 兼容接口（OpenAI 格式）。"""
    import httpx

    base_url = QC_LLM_BASE_URL.rstrip("/")
    if not base_url.endswith("/v1"):
        base_url = base_url.rstrip("/") + "/v1"

    # 如果用户没设 base_url，默认用 ollama 地址
    if "dashscope" in base_url:
        base_url = "http://localhost:11434/v1"

    url = f"{base_url}/chat/completions"
    payload = {
        "model": model or QC_LLM_MODEL,
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": 2048,
        "stream": False,
    }

    try:
        resp = httpx.post(url, json=payload, timeout=QC_LLM_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def _parse_findings(raw: str) -> Optional[List[Finding]]:
    """解析 LLM 的 JSON 输出为 List[Finding]，含校验和兜底。"""
    if not raw:
        return None

    # 尝试提取 JSON 部分（模型可能输出多余文字）
    json_match = re.search(r"\{[\s\S]*\}", raw)
    if not json_match:
        return None

    try:
        data = json.loads(json_match.group())
    except json.JSONDecodeError:
        # 尝试修复常见 JSON 问题
        fixed = raw.strip()
        # 去掉首尾非 JSON 字符
        fixed = re.sub(r"^[^{]*", "", fixed)
        fixed = re.sub(r"[^}]*$", "", fixed)
        try:
            data = json.loads(fixed)
        except json.JSONDecodeError:
            return None

    findings = data.get("findings", [])
    if not isinstance(findings, list):
        return None

    result = []
    ALLOWED_RULE_IDS = set(CANONICAL_RULE_IDS) | _LEGACY_COMPAT_RULE_IDS
    ALLOWED_ERROR_TYPES = {"矛盾", "漏写", "误写", "错误", "不规范", "随访",
                           "不一致", "重复", "歧义", "模板缺失", "模糊", "缺陷"}

    for f in findings:
        if not isinstance(f, dict):
            continue
        rule_id = str(f.get("rule_id", "")).strip()
        if rule_id not in ALLOWED_RULE_IDS:
            continue
        error_type = str(f.get("error_type", "")).strip()
        if error_type not in ALLOWED_ERROR_TYPES:
            continue
        severity = str(f.get("severity", "medium")).strip()
        if severity not in ("high", "medium", "low"):
            severity = "medium"
        message = str(f.get("message", "")).strip()
        snippet = str(f.get("snippet", "")).strip()
        span_raw = f.get("span", [-1, -1])
        if isinstance(span_raw, list) and len(span_raw) == 2:
            span = [int(span_raw[0]), int(span_raw[1])]
        else:
            span = [-1, -1]
        suggestion = str(f.get("suggestion", "")).strip()

        result.append(Finding(
            rule_id=rule_id,
            error_type=error_type,
            severity=severity,
            message=message,
            snippet=snippet,
            span=span,
            suggestion=suggestion,
        ))

    return result


class LLMEngine:
    """LLM 质控引擎，与 RuleEngine 接口对齐。"""

    def __init__(self):
        self._rule_engine = None  # 兜底用

    def _get_fallback(self):
        """懒加载规则引擎兜底。"""
        if self._rule_engine is None:
            from engine import RuleEngine
            self._rule_engine = RuleEngine()
        return self._rule_engine

    def run(self, text: str, meta: dict) -> List[Finding]:
        """
        主入口：用 LLM 做质控返回 List[Finding]。
        与 RuleEngine.run() 签名完全一致。
        """
        engine_mode = QC_ENGINE
        findings = []

        # 1) LLM 推理
        if engine_mode == "api":
            findings = self._run_api(text, meta)
        elif engine_mode == "local":
            findings = self._run_local(text, meta)
        else:
            # 未知模式，降级到规则引擎
            return self._get_fallback().run(text, meta)

        # 2) LLM 输出为空或解析失败 → 降级
        if findings is None or len(findings) == 0:
            # 空 findings 可能是真的无缺陷，也可能是 LLM 没输出
            # 回退到规则引擎做一次确定性检查
            if QC_LLM_FALLBACK == "1":
                return self._get_fallback().run(text, meta)
            return []

        # 3) 去重（同一 rule_id + 同一 snippet 只保留一条）
        seen = set()
        deduped = []
        for f in findings:
            key = (f.rule_id, f.snippet)
            if key not in seen:
                seen.add(key)
                deduped.append(f)

        # 4) 合并规则引擎的确定性结果（错别字/侧别等规则强项）
        if QC_LLM_FALLBACK == "1":
            rule_findings = self._get_fallback().run(text, meta)
            # 保留规则引擎的确定性错误（R8-TYPO, R19-HOMOPHONE, R2-LATERALITY 等）
            # 规则引擎的同类发现覆盖 LLM 的
            rule_keyed = {}
            for rf in rule_findings:
                key = (rf.rule_id, rf.snippet)
                rule_keyed[key] = rf

            merged = []
            deduped_keyed = {}
            for df in deduped:
                key = (df.rule_id, df.snippet)
                deduped_keyed[key] = df

            # 先加入规则引擎的确定性结果
            for key, rf in rule_keyed.items():
                merged.append(rf)

            # 再加入 LLM 独有的发现（规则引擎没报的）
            for key, df in deduped_keyed.items():
                if key not in rule_keyed:
                    merged.append(df)

            # 再次去重
            seen2 = set()
            final = []
            for f in merged:
                key = (f.rule_id, f.snippet)
                if key not in seen2:
                    seen2.add(key)
                    final.append(f)
            return final

        return deduped

    def _run_api(self, text: str, meta: dict) -> Optional[List[Finding]]:
        """调用通义千问云端 API。"""
        if not QC_LLM_API_KEY:
            return None

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(text, meta)},
        ]

        raw = _call_llm_api(messages)
        if not raw:
            return None
        return _parse_findings(raw)

    def _run_local(self, text: str, meta: dict) -> Optional[List[Finding]]:
        """调用本地 ollama / llama.cpp 兼容接口。"""
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(text, meta)},
        ]

        raw = _call_ollama(messages)
        if not raw:
            return None
        return _parse_findings(raw)

    def auto_fix(self, text: str, findings: List[Finding]):
        """
        自动修正。
        LLM 引擎的 auto_fix 策略与规则引擎不同：
        - 确定性错误（R8-TYPO, R19-HOMOPHONE）→ 按规则引擎替换
        - 语义类错误 → 不自动改，给出建议
        """
        # 规则引擎的 auto_fix 处理确定性错误
        return self._get_fallback().auto_fix(text, findings)

    def reload_rules(self):
        """接口对齐，LLM 模式下无意义。"""
        pass


# ---------- 快捷测试 ----------
if __name__ == "__main__":
    import sys

    report = sys.argv[1] if len(sys.argv) > 1 else (
        "双肺纹理清晰，走行自然，未见明显实质性病变。"
        "双侧肺门不大，纵隔居中，未见肿大淋巴结。"
        "心脏大小形态正常。双侧胸膜未见增厚，胸腔未见积液。"
        "所示骨骼未见异常。"
        "肝内见类圆形低密度灶，边界模糊，增强后未见明显强化，考虑囊肿可能。"
        "\n\n诊断意见：右肺下叶结节，建议定期复查。"
    )
    meta = {"patient": "张三", "gender": "男", "age": "45",
            "modality": "CT", "applied_site": "胸部"}

    engine = LLMEngine()
    findings = engine.run(report, meta)
    print(f"Findings: {len(findings)}")
    for f in findings:
        print(f"  [{f.severity}] {f.rule_id}: {f.message}")
        if f.suggestion:
            print(f"    → {f.suggestion}")