# -*- coding: utf-8 -*-
"""标准规范类规则 R27–R34（2027-01-02 新增，逐条对应标准条款）。

来源（详细依据见 docs/质控规则来源与证据.md 与 rule_sources.py）：
  · 北京市地方标准 DB11/T 2505—2025《医学放射影像检查结果质量要求》第 7 章
  · 国家卫健委《放射影像专业医疗质量控制指标（2024 年版）》指标三
  · RCR 2025 Standards for interpretation and reporting of imaging investigations
  · Sci Rep 2026 Jiang et al.（中文放射报告 4 大类 13 条规则）

规则清单：
  R27-DENSITY            密度/信号描述不规范（程度用词/缺参照组织，DB11 7.4.3.1–7.4.3.2；含原 R43）
  R28-ENHANCEMENT        强化描述不规范（模糊强化词 + 增强检查缺强化描述，DB11 7.4.3.3 + Sci Rep 规则 4）
  R29-ADVICE-VAGUE       空泛建议（「建议结合临床」，RCR 2025）
  R30-COMPARE-DATE       提及较前/既往对比但未写明时间（DB11 7.5.6）
  R31-IMP-ORDER          诊断结论未按临床意义（阴性/次要条目排在阳性之前，DB11 7.5.2 + Sci Rep 规则 13）
  R32-OPTION-COUNT       同一病灶可能性诊断超过三个（DB11 7.5.4(c)）
  R33-STAGING            恶性肿瘤未给出影像学分期（DB11 7.5.5）
  R34-DIAG-IN-FINDINGS   影像所见段使用疾病诊断术语（Sci Rep 2026 规则 12）

全部为 low 级提示（规范性建议），总开关 rules_config.enable_standard_rules；
词表在 rules_config.standard_terms（缺省用 rule_sources.DEFAULT_STANDARD_TERMS）。
"""
import re
from typing import List

from .models import Finding
from .rule_sources import DEFAULT_STANDARD_TERMS
from .textsplit import _sectionize

# 否定/不确定前缀（与全引擎口径一致：不把已否定或仅「可能」的表述当确诊）
_NEG_RE = re.compile(r"(?:未见|未见明显|未发现|无|排除|否认)[^，。；;\n]{0,6}$")
_HEDGE_RE = re.compile(r"(?:考虑|符合|提示|疑|拟|可能|待排|不除外|倾向|？|\?)[^，。；;\n]{0,6}$")

_DATE_RE = re.compile(
    r"(?:\d{4}\s*[-/.年]\s*\d{1,2}(?:\s*[-/.月]\s*\d{1,2}\s*日?)?"
    r"|\d{1,2}\s*月\s*\d{1,2}\s*日"
    r"|\d+\s*(?:个月|周|天|年)\s*(?:前|余|后)?"
    r"|半年前|去年|前年|上月|上个月|今年)"
)

_NUM_ITEM_RE = re.compile(r"(?:^|[\n\r；;。]|\s{2,})\s*(\d{1,2})\s*[.、．)）]\s*")

_NEG_ONLY_ITEM_RE = re.compile(
    r"未见(?:明显)?异常|未见(?:明显)?病变|未见占位|未见明显异常|无异常|"
    r"未见明显改变|大致正常|未见明显异常信号|未见异常信号"
)
_POS_ITEM_RE = re.compile(
    r"结节|肿块|占位|增大|增多|积液|积气|出血|梗死|缺血|骨折|钙化|结石|囊肿|"
    r"息肉|增厚|扩张|狭窄|水肿|坏死|强化|异常信号|异常密度|低密度|高密度|"
    r"混杂密度|磨玻璃|实变|渗出|毛刺|分叶|肿大|淋巴结|肿瘤|癌|瘤|炎|疝|"
    r"脱位|断裂|撕裂|穿孔|梗阻|栓塞|血栓"
)

_NEG_CLAUSE_RE = re.compile(r"(?:未见|未发现|无明显|无|不伴)[^，。；;]*")

_LIST_ITEM = r"[^，。；、\s]{2,14}"
_CANDIDATE_AFTER_RE = re.compile(
    r"(" + _LIST_ITEM + r"(?:[、或及]" + _LIST_ITEM + r"){3,})\s*(?:可能|待排|待除外|不除外|待查|？|\?)"
)
_CANDIDATE_BEFORE_RE = re.compile(
    r"(?:考虑|不除外|除外|待排|鉴别诊断|鉴别)\s*("
    + _LIST_ITEM + r"(?:[、或及]" + _LIST_ITEM + r"){3,})"
)

_MALIGNANCY_RE = re.compile(
    r"(?:肺|肝|胃|结肠|直肠|食管|胰腺|乳腺|甲状腺|宫颈|卵巢|子宫内膜|前列腺|肾|膀胱|鼻咽|喉|胆囊|胆管|脑)?癌"
    r"|恶性肿瘤|恶性病变|淋巴瘤|骨髓瘤|肉瘤|胶质母细胞瘤|转移瘤"
)
_STAGING_RE = re.compile(
    r"分期|TNM|T\s*[0-4]\s*N\s*[0-3]|N\s*[0-3]\s*M|c?T[0-4]|cN[0-3]|cM[01]|"
    r"[ⅠⅡⅢⅣIVX]+期|[一二三四]期|早期|晚期|局限期|广泛期|原位癌"
)


def _terms(cfg: dict, key: str) -> List[str]:
    """从 rules_config.standard_terms 取词表（缺失时回退内置默认）。"""
    std = (cfg or {}).get("standard_terms")
    if isinstance(std, dict) and isinstance(std.get(key), list):
        return [str(x) for x in std[key] if str(x).strip()]
    return list(DEFAULT_STANDARD_TERMS.get(key, []))


def _parse_numbered_items(imp: str) -> List[str]:
    """解析结论段里的编号条目（1. / 1、/ 1)），要求从 1 开始逐条递增。

    只认连续编号，避免把「大小约 3.5cm」里的 3. 当成条目号。
    """
    if not imp:
        return []
    ms = list(_NUM_ITEM_RE.finditer(imp))
    picked, want = [], 1
    for m in ms:
        if int(m.group(1)) == want:
            picked.append(m)
            want += 1
    if len(picked) < 2:
        return []
    items = []
    for i, m in enumerate(picked):
        end = picked[i + 1].start() if i + 1 < len(picked) else len(imp)
        t = imp[m.end():end].strip().strip("；;。 ")
        if t:
            items.append(t)
    return items


class StandardRulesMixin:
    # ---------------- R27 密度/信号程度用词不规范 ----------------
    def _r27_degree_word(self, text) -> List[Finding]:
        if not text:
            return []
        bad = _terms(self.rules_config, "density_degree_nonstandard")
        if not bad:
            return []
        alt = "|".join(re.escape(w) for w in sorted(bad, key=len, reverse=True))
        # 必须与「密度/信号/序列」同句邻近，避免把「偏高」等其他语境误判
        pat = re.compile(r"(?:密度|信号|信号强度|T1WI|T2WI|FLAIR|DWI)[^，。；;\n]{0,8}?(" + alt + r")")
        out, seen = [], set()
        for m in pat.finditer(text):
            w = m.group(1)
            if w in seen:
                continue
            seen.add(w)
            out.append(Finding(
                "R27-DENSITY", "程度用词不规范", "low",
                f"密度/信号程度宜用规范分度（明显低、稍低、等、稍高、明显高），"
                f"『{w}』不在规范词表内",
                text[max(0, m.start() - 8): m.end() + 8], (-1, -1),
                explain=[f"命中不规范程度词：{w}",
                         "规范分度：明显低 / 稍低 / 等 / 稍高 / 明显高"],
            ))
        return out

    # ---------------- R28 强化描述模糊 ----------------
    def _r28_vague_enhancement(self, text) -> List[Finding]:
        if not text:
            return []
        vague = _terms(self.rules_config, "enhancement_vague")
        if not vague:
            return []
        out, covered = [], []
        for w in sorted(vague, key=len, reverse=True):
            idx = text.find(w)
            while idx != -1:
                span = (idx, idx + len(w))
                if any(a <= span[0] < b or a < span[1] <= b for a, b in covered):
                    idx = text.find(w, idx + 1)
                    continue
                covered.append(span)
                out.append(Finding(
                    "R28-ENHANCEMENT", "强化描述不规范", "low",
                    f"强化程度宜按「无强化 / 轻度强化 / 中度强化 / 明显强化」分度，"
                    f"『{w}』属模糊描述，建议写明具体强化程度",
                    text[max(0, idx - 10): idx + len(w) + 10], (-1, -1),
                    explain=[f"命中模糊强化词：{w}",
                             "规范强化分度：无强化 / 轻度强化 / 中度强化 / 明显强化"],
                ))
                break
        return out

    # ---------------- R29 空泛建议 ----------------
    def _r29_vague_advice(self, text) -> List[Finding]:
        if not text:
            return []
        words = _terms(self.rules_config, "vague_advice")
        if not words:
            return []
        target = self._split_for_r5(text).get("impression") or text
        for w in sorted(words, key=len, reverse=True):
            idx = target.find(w)
            if idx == -1:
                continue
            return [Finding(
                "R29-ADVICE-VAGUE", "建议空泛", "low",
                f"『{w}』属空泛建议；建议写明具体处理：复查项目与时间、进一步检查方式或转诊科室",
                target[max(0, idx - 10): idx + len(w) + 10], (-1, -1),
                explain=[f"命中空泛建议：{w}",
                         "RCR 2025 明确反对 blanket『clinical correlation advised』式表述，建议应具体、可执行"],
            )]
        return []

    # ---------------- R30 对比未注明时间 ----------------
    def _r30_comparison_date(self, text) -> List[Finding]:
        if not text:
            return []
        words = _terms(self.rules_config, "comparison_words")
        if not words:
            return []
        hit_word, hit_pos = None, -1
        for w in sorted(words, key=len, reverse=True):
            idx = text.find(w)
            if idx != -1:
                hit_word, hit_pos = w, idx
                break
        if not hit_word:
            return []
        if _DATE_RE.search(text):
            return []
        return [Finding(
            "R30-COMPARE-DATE", "对比时间缺失", "low",
            f"提及『{hit_word}』但全文未写明对比检查的具体时间（如 2026-03-01、2026年3月或 3 个月前）",
            text[max(0, hit_pos - 10): hit_pos + len(hit_word) + 10], (-1, -1),
            explain=[f"命中对比用语：{hit_word}", "全文未匹配到日期/时长表述",
                     "既往有相同或类似检查时，应注明对比的具体时间并逐诊断比较"],
        )]

    # ---------------- R31 结论条目排序 ----------------
    def _r31_impression_order(self, text) -> List[Finding]:
        if not text:
            return []
        imp = self._split_for_r5(text).get("impression") or ""
        items = _parse_numbered_items(imp)
        if len(items) < 2:
            return []
        flags = []
        for t in items:
            pos = bool(_POS_ITEM_RE.search(_NEG_CLAUSE_RE.sub("", t)))
            neg = bool(_NEG_ONLY_ITEM_RE.search(t)) and not pos
            flags.append("neg" if neg else ("pos" if pos else "other"))
        # 阴性/正常类条目排在阳性条目之前 → 未按临床意义从重到轻排序
        first_neg = next((i for i, f in enumerate(flags) if f == "neg"), None)
        last_pos = max((i for i, f in enumerate(flags) if f == "pos"), default=None)
        if first_neg is not None and last_pos is not None and first_neg < last_pos:
            return [Finding(
                "R31-IMP-ORDER", "结论排序不当", "low",
                "诊断结论宜按临床意义从重到轻排列：当前有阴性/正常类条目排在阳性结论之前",
                items[first_neg][:60], (-1, -1),
                explain=[f"第 {first_neg + 1} 条为阴性/正常类：{items[first_neg][:40]}",
                         f"其后仍有阳性结论（第 {last_pos + 1} 条）：{items[last_pos][:40]}"],
            )]
        return []

    # ---------------- R32 可能性诊断超过三个 ----------------
    def _r32_option_count(self, text) -> List[Finding]:
        if not text:
            return []
        imp = self._split_for_r5(text).get("impression") or ""
        if not imp:
            return []
        spans = []
        for pat in (_CANDIDATE_AFTER_RE, _CANDIDATE_BEFORE_RE):
            for m in pat.finditer(imp):
                seg = m.group(1)
                parts = [p for p in re.split(r"[、或及]", seg) if p.strip()]
                if len(parts) >= 4:
                    spans.append((m.start(1), m.end(1), len(parts), seg[:60]))
        if not spans:
            return []
        spans.sort()
        start, end, n, sample = spans[0]
        return [Finding(
            "R32-OPTION-COUNT", "可能性诊断过多", "low",
            f"同一病灶列出 {n} 个可能性诊断；规范要求可能性诊断不宜超过三个，"
            f"建议按可能性排序保留前 3 个并给出进一步检查建议",
            sample, (-1, -1),
            explain=[f"识别到 {n} 个候选诊断：{sample}",
                     "同一病灶可能性诊断不宜超过三个；给不出明确可能性时应给出明确的进一步检查建议"],
        )]

    # ---------------- R33 恶性肿瘤未分期 ----------------
    def _r33_staging(self, text) -> List[Finding]:
        if not text:
            return []
        imp = self._split_for_r5(text).get("impression") or ""
        if not imp:
            return []
        if _STAGING_RE.search(imp):
            return []
        for m in _MALIGNANCY_RE.finditer(imp):
            term = m.group(0)
            pre = imp[max(0, m.start() - 10): m.start()]
            post = imp[m.end(): m.end() + 6]
            hedge = r"(?:不除外|待排|疑|可能|？|\?)"
            if _NEG_RE.search(pre) or re.search(hedge, pre) or re.search(hedge, post):
                continue
            return [Finding(
                "R33-STAGING", "肿瘤未分期", "low",
                f"结论提及『{term}』但未给出影像学分期（如 cT2N1M0 / Ⅱ期）；"
                f"恶性肿瘤宜给出影像学分期",
                imp[max(0, m.start() - 10): m.end() + 10], (-1, -1),
                explain=[f"命中恶性肿瘤词：{term}", "结论段未匹配到 TNM / 分期 / 早期 / 晚期等表述"],
            )]
        return []

    # ---------------- R34 所见段写疾病诊断术语 ----------------
    def _r34_diag_in_findings(self, text) -> List[Finding]:
        if not text:
            return []
        terms = _terms(self.rules_config, "diagnosis_terms_in_findings")
        if not terms:
            return []
        secs = _sectionize(text)
        f_span = next(((s, e) for sec, s, e in secs if sec == "findings"), None)
        i_span = next(((s, e) for sec, s, e in secs if sec == "impression"), None)
        if not f_span or not i_span or f_span[0] >= i_span[0]:
            return []
        f_txt = text[f_span[0]:i_span[0]]
        out = []
        for term in sorted(terms, key=len, reverse=True):
            idx = f_txt.find(term)
            while idx != -1:
                pre = f_txt[max(0, idx - 10): idx]
                post = f_txt[idx + len(term): idx + len(term) + 5]
                if (_NEG_RE.search(pre) or _HEDGE_RE.search(pre)
                        or re.match(r"\s*(?:可能|待排|不除外|？|\?)", post)):
                    idx = f_txt.find(term, idx + 1)
                    continue
                out.append(Finding(
                    "R34-DIAG-IN-FINDINGS", "所见段写诊断术语", "low",
                    f"影像所见段出现疾病诊断术语『{term}』：所见段宜客观描述影像征象，"
                    f"诊断性结论写在结论段",
                    f_txt[max(0, idx - 12): idx + len(term) + 12], (-1, -1),
                    explain=[f"命中诊断术语：{term}",
                             "影像所见段不得直接使用疾病诊断术语（可在结论段给出）"],
                ))
                break
        return out
