# -*- coding: utf-8 -*-
"""指南/规范类规则 R35–R47（2027-01-02 第二批）。

来源（依据见 rule_sources.RULE_BASIS 与 docs/质控规则来源与证据.md）：
  · Sci Rep 2026 Jiang et al.（中文放射报告 4 大类 13 条规则：增强须写强化、术后须补部位、
    乳腺/前列腺阳性须 RADS 分类、文本格式等）
  · DB11/T 2505—2025《医学放射影像检查结果质量要求》7.2/7.3/7.4.3.1/7.4.3.5/7.4.3.6
  · ESR 2011 Good practice for radiological reporting；ACR Practice Parameter 2025
  · ACR RADS 词典（PI-RADS v2.1 / BI-RADS 5th / LI-RADS / TI-RADS / Lung-RADS v2022）
  · Fleischner Society 2017 肺结节随访指南（Radiology 2017;284:228-243）
  · Vosshenrich 2021 Eur Radiol（复制粘贴残留/重复文本）

规则清单（2027-01-02 合并后：正文字号以括号内为准；R40/R43/R47 默认关闭）：
  R28-ENHANCEMENT       强化描述不规范（含原 R35：模糊强化词 + 增强检查缺强化描述）
  R36-SIZE-CONFLICT     结论尺寸与所见测量不一致
  R4-UNIT               计量单位问题（本模块负责原 R37：cm/mm 混用、小数位不统一）
  R38-FORMAT            文本格式（本模块负责原 R46：重复标点 / 括号不成对 / 重复句段）
  R39-POSTOP-SITE       提及术后改变但附近未说明解剖部位/术式
  R40-CLINICAL-INFO     缺临床资料/检查目的（默认关）
  R41-TECH-DESC         检查技术段过简（仅当报告含检查技术段时检查）
  R22-SIZE-MISSING      病灶尺寸不全（本模块负责原 R42：只给单径未测短径，默认关）
  R27-DENSITY          密度/信号描述不规范（本模块负责原 R43 的「缺参照组织」检查，默认关子开关）
  R44-RADS              RADS 规范（缺 PI-RADS/BI-RADS 分级 + 分类与处置/随访不一致）
  R47-FLEISCHNER        实性肺结节 ≥8mm 的随访间隔疑似不符 Fleischner 2017（默认关）
"""
import re
from typing import List, Optional, Tuple

from _lexicons import MODALITY_ALIASES, MODALITY_SCORE

from .models import Finding
from .rules_standard import _NEG_RE
from .textsplit import _sectionize

# --------------------------------------------------------------------------- 共用
_DIM_COMPOUND_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米)?\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米)(?![A-Za-z])"
)
_DIM_SIMPLE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米)(?![A-Za-z])")

_NEG_WORDS = ("未见", "未见明显", "无明显", "未发现", "未示", "不伴", "排除", "否认", "未及")


def _2cm(val: float, unit: str) -> float:
    return val / 10.0 if unit in ("mm", "毫米") else val


def _decimals(num_str: str) -> int:
    return len(num_str.split(".", 1)[1]) if "." in num_str else 0


def _is_mm(unit: str) -> bool:
    return unit in ("mm", "毫米")


def _extract_dims(text: str) -> List[dict]:
    """抽取文本里的长度测量值（cm/mm/厘米/毫米），返回 cm 值与原始数值/单位/小数位。"""
    out: List[dict] = []
    covered: List[Tuple[int, int]] = []

    def _add(num_s: str, unit: str, m_start: int, m_end: int, raw: str):
        out.append({
            "cm": _2cm(float(num_s), unit), "unit": "mm" if _is_mm(unit) else "cm",
            "decimals": _decimals(num_s), "start": m_start, "end": m_end, "raw": raw,
        })

    for m in _DIM_COMPOUND_RE.finditer(text):
        u2 = m.group(4)
        u1 = m.group(2) or u2
        _add(m.group(1), u1, m.start(), m.end(), m.group(0))
        _add(m.group(3), u2, m.start(), m.end(), m.group(0))
        covered.append((m.start(), m.end()))
    for m in _DIM_SIMPLE_RE.finditer(text):
        if any(a <= m.start() < b for a, b in covered):
            continue
        _add(m.group(1), m.group(2), m.start(), m.end(), m.group(0))
    out.sort(key=lambda d: d["start"])
    return out


def _explicit_sections(text: str):
    """返回 (findings_txt, impression_txt)：仅当报告**同时有**「所见」与「结论」段头且所见在前。"""
    spans = _sectionize(text)
    f = next(((s, e) for sec, s, e in spans if sec == "findings"), None)
    i = next(((s, e) for sec, s, e in spans if sec == "impression"), None)
    if not f or not i or f[0] >= i[0]:
        return None
    return text[f[0]:i[0]], text[i[0]:]


def _unnegated_hit(text: str, pattern: str) -> Optional[re.Match]:
    """返回 pattern 的第一个「未被否定词修饰」的命中。"""
    for m in re.finditer(pattern, text):
        pre = text[max(0, m.start() - 10): m.start()]
        if any(pre.endswith(w) or re.search(re.escape(w) + r"[^，。；;\n]{0,6}$", pre) for w in _NEG_WORDS):
            continue
        return m
    return None


def _split_sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"[。；;！!？?\n\r]+", text or "") if s.strip()]


# --------------------------------------------------------------------------- 常量
_ENHANCE_EXAM_RE = re.compile(
    r"增强扫描|增强后|增强\s?CT|增强\s?MR(?:I)?|动态增强|对比增强|增强检查|增强期|CTA\b|CTV\b|MRA\b|CT血管成像|MR血管成像"
)
_ENHANCE_DESC_RE = re.compile(
    r"强化|强化方式|强化程度|强化模式|不均匀强化|均匀强化|环形强化|边缘强化|渐进性?强化|快进快出|洗脱|延迟强化"
)
_SUGGEST_BEFORE_RE = re.compile(r"(?:建议|可行|必要时|需|应|宜|待|进一步)[^，。；;\n]{0,6}$")
_NEG_REPORT_RE = re.compile(r"未见(?:明显)?异常|未见病变|未见明显病变|未见占位")
_POSITIVE_LESION_RE = re.compile(
    r"结节|肿块|占位|病灶|异常信号|囊肿|结石|钙化|增厚|肿大|扩张|息肉|瘤|癌|积液|出血|梗死"
)

_DUP_PUNCT_RE = re.compile(r"([，。；、：,;:！？!?])\1+")
_BRACKET_PAIRS = (("（", "）"), ("(", ")"), ("【", "】"), ("[", "]"))

_POSTOP_RE = re.compile(r"术后改变|术后复查|术后状态|术后表现|手术后改变|术后残留|术后残端|术后术区")
_ANATOMY_WORDS = (
    "肝", "胆", "胰", "脾", "肾", "肾上腺", "胃", "结肠", "直肠", "阑尾", "小肠", "食管",
    "肺", "气管", "纵隔", "乳腺", "子宫", "卵巢", "宫颈", "前列腺", "膀胱", "输尿管",
    "甲状腺", "甲状旁腺", "脑", "颅", "脊柱", "颈椎", "腰椎", "胸椎", "肩", "髋", "膝",
    "踝", "腕", "肘", "血管", "主动脉", "心脏", "心包", "睾丸", "阴囊", "盆腔", "腹腔",
    "胸腔", "颈部", "腋窝", "腹股沟", "肢体", "四肢", "术区", "残胃", "残端",
)

_CLINICAL_INFO_RE = re.compile(r"临床资料|临床病史|病史|检查目的|临床诊断|主诉|现病史|临床要求|申请单|临床拟诊|临床印象")
_TECH_HEADER_RE = re.compile(r"(?:检查技术|检查方法|影像技术|扫描技术|扫描方法|成像技术|检查过程)\s*[:：]\s*([^\n]{0,80})")
_TECH_SPLIT_RE = re.compile(r"(?:检查所见|影像所见|影像描述|检查描述|诊断印象|诊断意见|影像诊断|结论)\s*[:：]")
_TECH_WORD_RE = re.compile(r"平扫|增强|扫描|序列|T1|T2|DWI|FLAIR|层厚|重建|造影|对比剂|范围|部位|体位|投照|窗宽|窗位|MPR|CTA|MRA")

_DENSITY_TERM_RE = re.compile(r"(?:明显高|明显低|稍高|稍低|等|高|低)(?:密度|信号)(?:影|灶)?|T1WI\s*[高低]信号|T2WI\s*[高低]信号")
_REFERENCE_RE = re.compile(r"(?:与|较)[^，。；;\n]{1,12}?(?:密度|信号)")

_RADS_ACTION_FURTHER = re.compile(
    r"活检|穿刺|病理|手术|切除|进一步|专科|外科|靶向|泌尿外科|PSA|FNA|细针|PET"
    r"|建议[^。；\n]{0,12}(?:MRI|磁共振|超声)"
)
_RADS_ACTION_PI = re.compile(r"活检|穿刺|靶向|泌尿|PSA|多学科|进一步|手术")
_RADS_ACTION_FOLLOW = re.compile(r"随访|复查|随诊|观察")
_SECTION_HEAD_RE = re.compile(
    r"^\s*(?:检查所见|影像所见|影像描述|检查描述|诊断印象|诊断意见|诊断结论|影像诊断|印象|结论)\s*[:：]")
_BI_RADS_RE = re.compile(r"BI-?RADS\s*(?:分级|分类|类别|评分)?\s*[:：]?\s*[（(]?\s*([0-6])\s*([abcABC])?", re.I)
_PI_RADS_RE = re.compile(r"PI-?RADS\s*(?:分级|分类|类别|评分)?\s*[:：]?\s*([1-5])", re.I)
_TI_RADS_RE = re.compile(r"TI-?RADS\s*(?:分级|分类|类别|评分)?\s*[:：]?\s*([1-5])", re.I)
_LI_RADS_RE = re.compile(r"LI-?RADS\s*(?:分级|分类|类别|评分)?\s*[:：]?\s*([1-5])\s*([A-Za-z])?", re.I)
_LUNG_RADS_RE = re.compile(r"Lung-?RADS\s*(?:分级|分类|类别|评分)?\s*[:：]?\s*([1-4])\s*([ABXabx])?", re.I)


# =========================================================================== Mixin
class GuideRulesMixin:
    # ---------------- R35 增强检查未描述强化 ----------------
    def _r35_enhance_missing(self, text, secs) -> List[Finding]:
        if not text:
            return []
        exam_area = secs.get("impression") and secs.get("findings") or text
        m = None
        for cand in _ENHANCE_EXAM_RE.finditer(exam_area):
            if _SUGGEST_BEFORE_RE.search(exam_area[max(0, cand.start() - 12): cand.start()]):
                continue
            m = cand
            break
        if not m:
            return []
        if _ENHANCE_DESC_RE.search(text):
            return []
        if _NEG_REPORT_RE.search(text) and not _POSITIVE_LESION_RE.search(text):
            return []
        return [Finding(
            "R28-ENHANCEMENT", "增强未见强化描述", "low",
            "报告提及增强检查，但全文未描述病灶强化程度/强化方式"
            "（建议按无强化、轻度强化、中度强化、明显强化或强化模式描述）",
            exam_area[max(0, m.start() - 8): m.end() + 12], (-1, -1),
            explain=[f"命中增强检查：{m.group(0)}", "全文未匹配到「强化」相关描述",
                     "规范强化分度：无强化 / 轻度强化 / 中度强化 / 明显强化；多期动态增强应描述强化模式"],
        )]

    # ---------------- R36 结论-所见尺寸不一致 ----------------
    def _r36_size_conflict(self, text) -> List[Finding]:
        if not text:
            return []
        secs = _explicit_sections(text)
        if not secs:
            return []
        f_txt, i_txt = secs
        f_dims, i_dims = _extract_dims(f_txt), _extract_dims(i_txt)
        if not f_dims or not i_dims:
            return []
        for iv in i_dims:
            for fv in f_dims:
                if abs(iv["cm"] - fv["cm"]) <= max(0.5, 0.2 * max(iv["cm"], fv["cm"])):
                    return []   # 存在匹配的尺寸对 → 不报（避免多病灶/短径误报）
        iv = max(i_dims, key=lambda d: d["cm"])
        fmax = max(f_dims, key=lambda d: d["cm"])
        return [Finding(
            "R36-SIZE-CONFLICT", "结论尺寸不一致", "low",
            f"结论中的测量值（{iv['raw'].strip()}）与描述段测量值（最大 {fmax['raw'].strip()}）不一致，"
            f"请核对是否为同一病灶或笔误",
            i_txt[max(0, iv["start"] - 10): iv["end"] + 10], (-1, -1),
            explain=[f"结论尺寸：{iv['raw'].strip()}（{iv['cm']:.1f}cm）",
                     f"描述段最大尺寸：{fmax['raw'].strip()}（{fmax['cm']:.1f}cm）",
                     "同一病灶大小测量应在描述与结论保持一致"],
        )]

    # ---------------- R37 测量单位/小数位混用 ----------------
    def _r37_measure_mixed(self, text) -> List[Finding]:
        if not text:
            return []
        dims = _extract_dims(text)
        if len(dims) < 2:
            return []
        out = []
        units = {d["unit"] for d in dims}
        if units == {"cm", "mm"}:
            sample = "、".join(d["raw"].strip() for d in dims[:3])
            out.append(Finding(
                "R4-UNIT", "测量单位混用", "low",
                "同一报告同时使用 cm 与 mm 标注长度，测量单位宜统一（如统一用 cm 或 mm）",
                sample, (-1, -1),
                explain=[f"测量值示例：{sample}", "DB11/T 2505-2025 7.4.3.5：测量所得数字的单位应统一"],
            ))
        for unit in ("cm", "mm"):
            grp = [d for d in dims if d["unit"] == unit]
            if len(grp) >= 2:
                decs = [d["decimals"] for d in grp]
                if max(decs) - min(decs) >= 2:
                    out.append(Finding(
                        "R4-UNIT", "测量小数位不统一", "low",
                        f"同一报告以 {unit} 标注的测量值小数位不统一（0 位与 {max(decs)} 位混排），"
                        f"宜统一保留小数位数",
                        "、".join(d["raw"].strip() for d in grp[:3]), (-1, -1),
                        explain=[f"{unit} 测量小数位：{decs}",
                                 "DB11/T 2505-2025 7.4.3.5：测量所得数字保留小数点位数应统一"],
                    ))
        return out

    # ---------------- R38 标点/括号格式 ----------------
    def _r38_punct_format(self, text) -> List[Finding]:
        if not text:
            return []
        out = []
        m = _DUP_PUNCT_RE.search(text)
        if m:
            out.append(Finding(
                "R38-FORMAT", "重复标点", "low",
                f"出现重复标点「{m.group(0)}」，请检查是否输入失误",
                text[max(0, m.start() - 8): m.end() + 8], (-1, -1),
                explain=[f"命中：{m.group(0)}"],
            ))
        for a, b in _BRACKET_PAIRS:
            if text.count(a) != text.count(b):
                out.append(Finding(
                    "R38-FORMAT", "括号不成对", "low",
                    f"括号「{a}{b}」数量不成对（{a}×{text.count(a)}，{b}×{text.count(b)}），请检查是否漏写括号",
                    "", (-1, -1)))
        return out

    # ---------------- R39 术后改变未写部位 ----------------
    def _r39_postop_site(self, text) -> List[Finding]:
        if not text:
            return []
        for m in _POSTOP_RE.finditer(text):
            window = text[max(0, m.start() - 14): min(len(text), m.end() + 10)]
            if any(w in window for w in _ANATOMY_WORDS):
                continue
            return [Finding(
                "R39-POSTOP-SITE", "术后改变未写部位", "low",
                f"提及『{m.group(0)}』但未说明具体解剖部位或术式（如『胆囊切除术后改变』）",
                window.strip(), (-1, -1),
                explain=[f"命中：{m.group(0)}", "近 14 字内未出现解剖部位/器官词"],
            )]
        return []

    # ---------------- R40 缺临床资料/检查目的（默认关） ----------------
    def _r40_clinical_info(self, text) -> List[Finding]:
        if not self.rules_config.get("enable_r40_clinical_info"):
            return []
        if not text or _CLINICAL_INFO_RE.search(text):
            return []
        return [Finding(
            "R40-CLINICAL-INFO", "缺临床资料", "low",
            "报告未包含临床资料/检查目的（病史、临床诊断或申请目的），不符合 ESR 报告五段与 DB11 7.2 要求",
            "", (-1, -1),
            explain=["ESR 2011 报告五段：临床资料 / 技术 / 所见 / 结论 / 建议",
                     "DB11/T 2505-2025 7.2.1：患者基本信息与临床诊断/检查目的应完整"],
        )]

    # ---------------- R41 检查技术段过简 ----------------
    def _r41_tech_desc(self, text) -> List[Finding]:
        if not text:
            return []
        m = _TECH_HEADER_RE.search(text)
        if not m:
            return []
        content = _TECH_SPLIT_RE.split(m.group(1))[0].strip(" 。；;，,：:")
        if content and _TECH_WORD_RE.search(content):
            return []
        return [Finding(
            "R41-TECH-DESC", "检查技术描述过简", "low",
            f"『{m.group(0)[:8].rstrip('：: ')}』段内容过简（{content or '空'}），"
            f"宜写明检查方法（平扫/增强）、扫描范围、序列或对比剂使用",
            m.group(0)[:50], (-1, -1),
            explain=["DB11/T 2505-2025 7.3：检查技术应描述扫描方式/范围/序列/对比剂等",
                     "ESR 2011：技术段应包含对比剂种类、剂量、途径与不良反应"],
        )]

    # ---------------- R42 单径测量（默认关） ----------------
    def _r42_single_diameter(self, text) -> List[Finding]:
        if not self.rules_config.get("enable_r42_single_diameter"):
            return []
        if not text:
            return []
        secs = self._split_for_r5(text)
        f_txt = secs["findings"]
        for sent in _split_sentences(f_txt):
            if not re.search(r"结节|肿块|病灶|占位|结节影", sent):
                continue
            if re.search(r"[×xX*]\s*\d", sent):
                continue
            m = re.search(r"大小(?:约|约为)?\s*(\d+(?:\.\d+)?)\s*(cm|mm|厘米|毫米)(?!\s*[×xX*])", sent)
            if not m:
                continue
            return [Finding(
                "R22-SIZE-MISSING", "病灶单径测量", "low",
                f"病灶仅给出单一径线（{m.group(0)}），规范要求测最长径+垂直短径（如 ×短径）",
                sent[:60], (-1, -1),
                explain=["DB11/T 2505-2025 7.4.3.6：形状规则的病灶测最长径及垂直短径",
                         "若病灶为圆形以「直径」描述可豁免（本规则仅匹配「大小约 Xcm」）"],
            )]
        return []

    # ---------------- R43 密度/信号无参照组织（默认关） ----------------
    def _r43_density_ref(self, text) -> List[Finding]:
        if not self.rules_config.get("enable_r43_density_ref"):
            return []
        if not text:
            return []
        for m in _DENSITY_TERM_RE.finditer(text):
            clause_start = max(text.rfind("，", 0, m.start()), text.rfind("。", 0, m.start()),
                               text.rfind("；", 0, m.start()), text.rfind("\n", 0, m.start())) + 1
            clause_end_candidates = [x for x in (text.find("，", m.end()), text.find("。", m.end()),
                                                 text.find("；", m.end()), text.find("\n", m.end())) if x != -1]
            clause_end = min(clause_end_candidates) if clause_end_candidates else len(text)
            clause = text[clause_start:clause_end]
            if _REFERENCE_RE.search(clause):
                continue
            return [Finding(
                "R27-DENSITY", "密度/信号缺参照", "low",
                f"『{m.group(0)}』未说明参照组织；规范要求密度/信号高低应指定参照组织"
                f"（如『与肌肉等密度』『较脑实质稍低信号』）",
                clause[:60], (-1, -1),
                explain=["DB11/T 2505-2025 7.4.3.1：密度/信号应指定参照组织",
                         f"命中：{m.group(0)}；同句未见「与/较 … 密度/信号」的参照"],
            )]
        return []

    # ---------------- R44 前列腺/乳腺阳性病灶缺 RADS 分级 ----------------
    def _r44_rads_missing(self, text, meta) -> List[Finding]:
        if not text:
            return []
        meta = meta or {}
        modality = (meta.get("modality") or meta.get("applied_site") or "").strip().lower()
        modality = MODALITY_ALIASES.get(modality, modality)
        req_meta = MODALITY_SCORE.get(modality)
        out = []
        # 前列腺 MRI 阳性病灶须 PI-RADS
        if "前列腺" in text and re.search(r"MRI|MR\b|磁共振|mpMRI|多参数|DWI|T2WI|ADC", text, re.I):
            if not re.search(r"PI-?RADS", text, re.I) and req_meta != "PI-RADS":
                hit = _unnegated_hit(text, r"结节|肿块|占位|异常信号灶?|异常强化|低信号灶|包膜.{0,2}(?:突破|受累)|"
                                          r"精囊.{0,2}(?:侵犯|受累)|可疑.{0,6}癌|前列腺癌")
                if hit:
                    out.append(Finding(
                        "R44-RADS", "前列腺缺 PI-RADS", "low",
                        f"前列腺 MRI 提及阳性表现『{hit.group(0)}』但未给出 PI-RADS 分级"
                        f"（规范要求对可疑病灶给出 1–5 分）",
                        text[max(0, hit.start() - 10): hit.end() + 10], (-1, -1),
                        explain=[f"命中：{hit.group(0)}", "SCI Rep 2026 规则 7；2024 指标六（PI-RADS 分类率）"],
                    ))
        # 乳腺影像阳性病灶须 BI-RADS
        if re.search(r"乳腺|乳房", text) and re.search(r"钼靶|乳腺X线|乳腺X光|乳腺摄影|超声|彩超|MRI|磁共振|BI-?RADS", text, re.I):
            if not re.search(r"BI-?RADS", text, re.I) and req_meta != "BI-RADS":
                hit = _unnegated_hit(text, r"结节|肿块|占位|结构扭曲|异常回声|异常信号|低回声结节|"
                                          r"簇状钙化|微钙化|可疑.{0,6}癌|乳腺癌|病灶")
                if hit:
                    out.append(Finding(
                        "R44-RADS", "乳腺缺 BI-RADS", "low",
                        f"乳腺影像提及阳性表现『{hit.group(0)}』但未给出 BI-RADS 分类"
                        f"（规范要求给出 0–6 类）",
                        text[max(0, hit.start() - 10): hit.end() + 10], (-1, -1),
                        explain=[f"命中：{hit.group(0)}", "Sci Rep 2026 规则 8；2024 指标七（BI-RADS 分类率）"],
                    ))
        return out

    # ---------------- R45 RADS 分类与处置/随访一致性 ----------------
    def _r45_rads_action(self, text) -> List[Finding]:
        if not text:
            return []
        out = []
        # 处置/随访建议只在结论段里找（避免把「所见」里的增强扫描、手术史等当成建议）
        imp = self._split_for_r5(text).get("impression") or text

        def add(rule_msg: str, msg: str, snip: str, why: List[str]):
            out.append(Finding("R44-RADS", rule_msg, "low", msg, snip, (-1, -1), explain=why))

        # BI-RADS
        mb = _BI_RADS_RE.search(text)
        if mb:
            cat = int(mb.group(1))
            snip = text[max(0, mb.start() - 8): mb.end() + 12]
            if cat in (4, 5, 6) and not _RADS_ACTION_FURTHER.search(imp):
                add("RADS 处置不一致",
                    f"BI-RADS {cat} 提示可疑恶性，但报告未给出进一步处理建议（穿刺活检/手术/进一步影像评估）",
                    snip, [f"命中分类：{mb.group(0).strip()}",
                           "ACR BI-RADS：4/5/6 类应建议组织学诊断或进一步评估"])
            elif cat == 3 and not _RADS_ACTION_FOLLOW.search(imp):
                add("RADS 随访缺失",
                    "BI-RADS 3 类宜给出短期随访建议（如 6 个月复查）",
                    snip, [f"命中分类：{mb.group(0).strip()}", "ACR BI-RADS：3 类建议短期随访（常为 6 个月）"])
            elif cat == 0 and not (_RADS_ACTION_FURTHER.search(imp) or re.search(r"复查|补充|附加", imp)):
                add("RADS 处置不一致",
                    "BI-RADS 0 类（评估不完全）应建议补充影像检查（附加体位/超声/放大摄影等）",
                    snip, [f"命中分类：{mb.group(0).strip()}", "ACR BI-RADS：0 类需进一步影像评估"])
            elif cat in (1, 2) and re.search(r"(?:建议|需|应|宜|可行)[^。；\n]{0,10}(?:活检|穿刺|手术)", imp):
                add("RADS 处置不当",
                    "BI-RADS 1/2 类为阴性/良性，不应建议活检或手术",
                    snip, [f"命中分类：{mb.group(0).strip()}", "ACR BI-RADS：1/2 类仅需常规筛查"])
        # PI-RADS
        mp = _PI_RADS_RE.search(text)
        if mp:
            cat = int(mp.group(1))
            snip = text[max(0, mp.start() - 8): mp.end() + 12]
            if cat in (4, 5) and not (_RADS_ACTION_PI.search(imp) or re.search(r"随访|泌尿外科|PSA|多学科", imp)):
                add("RADS 处置不一致",
                    f"PI-RADS {cat} 提示临床有意义前列腺癌可能，但报告未给出进一步处理建议"
                    f"（靶向穿刺活检/泌尿外科/结合 PSA）",
                    snip, [f"命中分类：{mp.group(0).strip()}", "ACR PI-RADS v2.1：4/5 分建议结合临床考虑靶向穿刺"])
            elif cat in (1, 2) and re.search(r"(?:建议|需|应|宜)[^。；\n]{0,10}(?:活检|穿刺)", imp):
                add("RADS 处置不当",
                    f"PI-RADS {cat} 为阴性/低风险，不建议穿刺活检",
                    snip, [f"命中分类：{mp.group(0).strip()}", "ACR PI-RADS v2.1：1/2 分无需靶向穿刺"])
        # TI-RADS
        mt = _TI_RADS_RE.search(text)
        if mt:
            cat = int(mt.group(1))
            snip = text[max(0, mt.start() - 8): mt.end() + 12]
            if cat in (4, 5) and not (_RADS_ACTION_FURTHER.search(imp) or _RADS_ACTION_FOLLOW.search(imp)):
                add("RADS 处置缺失",
                    f"TI-RADS {cat} 类结节宜给出处理建议（细针穿刺 FNA 或超声随访）",
                    snip, [f"命中分类：{mt.group(0).strip()}", "ACR TI-RADS：4/5 类需结合大小决定 FNA 或随访"])
        # LI-RADS
        ml = _LI_RADS_RE.search(text)
        if ml:
            cat = ml.group(1)
            snip = text[max(0, ml.start() - 8): ml.end() + 12]
            if cat == "5" and not re.search(r"HCC|肝细胞癌", imp, re.I):
                add("RADS 结论不一致",
                    "LI-RADS 5 类对应肝细胞癌（HCC），结论应明确写出 HCC/肝细胞癌",
                    snip, [f"命中分类：{ml.group(0).strip()}", "ACR LI-RADS：LR-5 = 影像学确诊 HCC"])
        # Lung-RADS
        mg = _LUNG_RADS_RE.search(text)
        if mg:
            cat = mg.group(1)
            sub = (mg.group(2) or "").upper()
            snip = text[max(0, mg.start() - 8): mg.end() + 12]
            key = cat + sub
            if key == "3" and not re.search(r"6\s*个?月|半年", imp):
                add("RADS 随访不一致",
                    "Lung-RADS 3 类建议 6 个月复查低剂量 CT，报告未写明",
                    snip, [f"命中分类：{mg.group(0).strip()}", "ACR Lung-RADS v2022：3 类 → 6 个月 LDCT"])
            elif key == "4A" and not re.search(r"3\s*个?月|PET|增强|活检|穿刺|进一步", imp):
                add("RADS 随访不一致",
                    "Lung-RADS 4A 类建议 3 个月复查 LDCT 或 PET-CT/组织学评估，报告未写明",
                    snip, [f"命中分类：{mg.group(0).strip()}", "ACR Lung-RADS v2022：4A 类 → 3 个月 LDCT / PET-CT"])
            elif key in ("4B", "4X") and not re.search(r"增强|PET|活检|穿刺|进一步|胸外科|手术|支气管镜", imp):
                add("RADS 随访不一致",
                    f"Lung-RADS {key} 类建议胸部增强 CT / PET-CT / 组织学评估，报告未写明",
                    snip, [f"命中分类：{mg.group(0).strip()}", "ACR Lung-RADS v2022：4B/4X 类 → 增强 CT / PET-CT / 组织学"])
        return out

    # ---------------- R46 重复句/段落 ----------------
    def _r46_dup_text(self, text) -> List[Finding]:
        if not text:
            return []
        pairs = _explicit_sections(text)
        blocks = [("所见", pairs[0]), ("结论", pairs[1])] if pairs else [("全文", text)]
        for name, block in blocks:
            block = _SECTION_HEAD_RE.sub("", block.strip())
            counts = {}
            for sent in _split_sentences(block):
                norm = re.sub(r"\s+", "", sent).strip("，,、：: ")
                if len(norm) >= 10:
                    counts[norm] = counts.get(norm, 0) + 1
            dups = sorted(((s, c) for s, c in counts.items() if c >= 2), key=lambda x: -x[1])
            if dups:
                s, c = dups[0]
                return [Finding(
                    "R38-FORMAT", "重复文本", "low",
                    f"{name}段出现重复句子/段落（×{c}）：『{s[:30]}…』，请检查是否复制粘贴残留",
                    s[:40], (-1, -1),
                    explain=[f"重复内容：{s[:60]}", f"出现次数：{c}",
                             "Vosshenrich 2021：复制粘贴残留是报告常见修改点之一"],
                )]
        return []

    # ---------------- R47 Fleischner 2017 肺结节随访（默认关） ----------------
    def _r47_fleischner(self, text) -> List[Finding]:
        if not self.rules_config.get("enable_r47_fleischner"):
            return []
        if not text:
            return []
        # 2027-01-02 修复：随访间隔/无需随访只在「该结节所在句」或结论段里找。
        # 此前在全文 re.search 取首个匹配：一句话写 3 个月、另一枚结节写 12 个月时
        # 永远只看到第一个「3 个月」，漏掉第二枚结节的 12 个月；反之亦然。
        imp = self._split_for_r5(text).get("impression") or ""
        _month_re = re.compile(r"(\d+)\s*(?:个)?月|半年|(\d+)\s*年")
        _nofu_re = re.compile(r"(?:无需|不需|不必|不建议)(?:特殊)?(?:随访|复查)")
        for sent in _split_sentences(text):
            if "肺" not in sent or "结节" not in sent:
                continue
            if re.search(r"磨玻璃|GGO|亚实性|部分实性|混杂", sent, re.I):
                continue        # 仅处理实性结节（Fleischner 对亚实性另有规则）
            dims = _extract_dims(sent)
            if not dims:
                continue
            cm = max(d["cm"] for d in dims)
            if cm < 0.8:
                continue
            # 报告给出的复查间隔：优先本句，本句没有再看结论段
            m_int = _month_re.search(sent) or (_month_re.search(imp) if imp else None)
            months = None
            if m_int:
                if m_int.group(1):
                    months = int(m_int.group(1))
                elif m_int.group(2):
                    months = int(m_int.group(2)) * 12
                elif "半年" in m_int.group(0):
                    months = 6
            no_follow = _nofu_re.search(sent) or (_nofu_re.search(imp) if imp else None)
            if months is not None and months >= 12:
                return [Finding(
                    "R47-FLEISCHNER", "肺结节随访间隔", "low",
                    f"实性肺结节约 {cm * 10:.0f}mm（≥8mm），Fleischner 2017 建议 3 个月复查 LDCT 或进一步评估"
                    f"（PET-CT/组织学）；报告写 {months} 个月复查，请核对",
                    sent[:60], (-1, -1),
                    explain=[f"结节最大径约 {cm:.1f}cm", f"报告随访间隔：{months} 个月",
                             "Fleischner Society 2017：实性结节 ≥8mm → 3 个月 LDCT、PET-CT 或组织学评估"],
                )]
            if no_follow:
                return [Finding(
                    "R47-FLEISCHNER", "肺结节随访缺失", "low",
                    f"实性肺结节约 {cm * 10:.0f}mm（≥8mm），Fleischner 2017 建议 3 个月复查 LDCT 或进一步评估；"
                    f"报告写『无需随访/复查』，请核对",
                    sent[:60], (-1, -1),
                    explain=["Fleischner Society 2017：实性结节 ≥8mm 不应直接判定无需随访"],
                )]
        return []
