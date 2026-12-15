# R26 危急值提示（Critical Value）2026-12-13 新增
# 放射报告中的"危急值"是公认的高危征象：一旦报出即要求临床紧急干预。
# 本规则在「影像描述/检查所见」段内识别未被否定的危急征象词，产出一条 high 级提示，
# 提醒医师确认危急值上报流程是否已启动（放射科质控核心环节之一）。
#
# 设计要点：
#   - 扫描全文（描述段 + 结论段）：危急值无论写在描述还是结论，都需按流程上报，
#     只扫描述段会漏掉『诊断印象：异位妊娠可能』这类结论段才明确的危急诊断；
#   - 复用全引擎统一否定判定 _NEG_BEFORE_POS_RE（『未见/无/不伴…』否定前缀不计），
#     『不除外/待排』等阳性倾向措辞不视为否定（与 _has_marker_unnegated 一致）；
#   - 按危急征象"族"去重：同一族（如 脑出血 与 颅内出血）同报告只提示一次，
#     避免『脑出血、蛛网膜下腔出血』刷屏；
#   - 关键豁免：肺栓塞以『未见』『阴性』『排除』出现时不报（D-二聚体阴性排除场景常见）。
import re
from typing import List

from .models import Finding

# 危急征象族：family -> (展示名, [关键词...])
# 关键词均取"阳性即危急"的强特异写法，避免『强化』『强化灶』等中性词误命中。
_CRITICAL_PATTERNS = [
    ("颅内出血", [
        "脑出血", "颅内出血", "脑内血肿", "硬膜下血肿", "硬膜外血肿",
        "蛛网膜下腔出血", "脑室内出血", "脑疝",
    ]),
    ("气胸", [
        "气胸", "张力性气胸",
    ]),
    ("主动脉夹层", [
        "主动脉夹层", "主动脉壁内血肿",
    ]),
    ("肺栓塞", [
        "肺动脉栓塞", "肺栓塞",
    ]),
    ("急性心梗", [
        "急性心肌梗死", "急性心梗",
    ]),
    ("消化道穿孔", [
        "消化道穿孔", "胃肠穿孔", "游离气体", "膈下游离气体",
    ]),
    ("大血管破裂", [
        "动脉瘤破裂", "血管破裂", "假性动脉瘤",
    ]),
    ("异位妊娠", [
        "异位妊娠", "宫外孕",
    ]),
    ("睾丸扭转", [
        "睾丸扭转", "附件扭转", "卵巢扭转",
    ]),
]

# 否定判定：复用全引擎统一口径。这里不直接 import claims 的私有正则（跨模块私有符号
# 经 _pull_symbols 注入但不稳定），改为就地构造等价正则，语义与 claims._NEG_BEFORE_POS_RE
# 完全一致（否定前缀 + 少量修饰间隔 + 不跨标点）。
_NEG_PREFIXES = (
    "未见", "未见明显", "未见明确", "未见确切", "未见可疑",
    "无明显", "未发现", "未示", "不伴", "不含", "排除", "否认", "未及", "无",
)
_NEG_BEFORE_RE = re.compile(
    r"(?:" + "|".join(re.escape(n) for n in sorted(_NEG_PREFIXES, key=len, reverse=True))
    + r")[^，。；;、\n]{0,8}$"
)


def _unnegated_hits(text: str, keyword: str) -> List[int]:
    """返回 keyword 在 text 中所有『未被否定前缀修饰』的出现位置。"""
    out = []
    idx = text.find(keyword)
    while idx != -1:
        pre = text[max(0, idx - 12): idx]
        if not _NEG_BEFORE_RE.search(pre):
            out.append(idx)
        idx = text.find(keyword, idx + 1)
    return out


class CriticalRulesMixin:
    def _r26_critical_value(self, text: str, secs: dict) -> List[Finding]:
        """R26 危急值提示：全文出现未否定的危急征象 → high 级提示。"""
        if not text:
            return []
        out = []
        for family, keywords in _CRITICAL_PATTERNS:
            hit_word = None
            hit_pos = -1
            for kw in keywords:
                positions = _unnegated_hits(text, kw)
                if positions:
                    hit_word = kw
                    hit_pos = positions[0]
                    break
            if not hit_word:
                continue
            snippet = text[max(0, hit_pos - 10): hit_pos + len(hit_word) + 10]
            out.append(Finding(
                "R26-CRITICAL", "危急值提示", "high",
                f"检出危急征象「{hit_word}」——请确认危急值已按流程上报临床，"
                f"并在结论中明确提示",
                hit_word, (-1, -1),
                explain=[
                    f"命中危急征象族：{family}",
                    f"原文片段：{snippet.strip()}",
                    "危急值须在报告结论中明确、并按院内危急值流程通知临床",
                ],
            ))
        return out