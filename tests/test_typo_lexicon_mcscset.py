"""MCSCSet 混淆集扩充回归测试（2026-12-24，词表 185 → 695 条）。

守住三件事：
1. **条目自洽** —— 无自映射、无反向冲突、本批次纯中文且键值等长。
2. **真错字能检出** —— 新词条在放射语境内确实触发 R8，且给出正确的建议词。
3. **不误伤合法表述** —— 干净报告零 R8 命中；人工复核剔除的语义事故项没有偷偷回流。

数据来源与筛选口径见 src/typo_lexicon.py 中「MCSCSet 混淆集扩充批次」段的注释。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from typo_lexicon import TYPO_MAP_DEFAULT, _MCSCSET_TYPO_BATCH  # noqa: E402
from engine import RuleEngine  # noqa: E402

eng = RuleEngine()


def _r8(text):
    """返回 R8 命中列表 [(错写, 建议词), ...]。"""
    return [(f.snippet, f.suggestion)
            for f in eng.run(text, {}) if f.rule_id == "R8-TYPO"]


# ---------------------------------------------------------------------------
# A. 条目自洽性
# ---------------------------------------------------------------------------
class TestLexiconIntegrity:
    def test_no_self_mapping(self):
        """错写侧与正确侧不得相同（自映射等于永远报同一处）。"""
        bad = [k for k, v in TYPO_MAP_DEFAULT.items() if k == v]
        assert not bad, f"自映射条目：{bad}"

    def test_no_reverse_conflict(self):
        """不得出现 A→B 同时 B→A（双向替换会互相抵消）。"""
        bad = [(k, v) for k, v in TYPO_MAP_DEFAULT.items()
               if TYPO_MAP_DEFAULT.get(v) == k]
        assert not bad, f"反向冲突：{bad}"

    def test_correct_side_never_a_wrong_key(self):
        """任何一个「正确词」都不该同时是别的条目的「错写」。

        否则 R8 先按错词报一次、auto_fix 改完又变成另一个错词。
        MCSCSet 词对来自真实语料，天然会有语义交叠，必须在入库前挡住。
        """
        keys = set(TYPO_MAP_DEFAULT)
        clash = sorted({v for v in TYPO_MAP_DEFAULT.values() if v in keys})
        assert not clash, f"正确侧与错写侧冲突：{clash}"

    def test_batch_is_chinese_and_equal_length(self):
        """本批次键值纯中文且等长。

        等长是 MCSCSet 标注的特征（错写与正确是同一个词的两种写法）；不等长
        说明标注被截断了，如「胸腔里→胸腔」「上腹不→上腹部」——那类条目一旦
        进 auto_fix 会删字，务必挡在入库前。

        注：旧的人工词表里 `强升→强回声`、`前腺→前列腺`、`复查看→复查` 是
        刻意的不等长映射，故本断言只约束 MCSCSet 批次。
        """
        bad = []
        for k, v in _MCSCSET_TYPO_BATCH.items():
            if not all("\u4e00" <= ch <= "\u9fff" for ch in k + v):
                bad.append((k, v, "非中文"))
            elif len(k) != len(v):
                bad.append((k, v, f"长度不等 {len(k)}→{len(v)}"))
        assert not bad, f"异常条目：{bad[:10]}"

    def test_batch_merged_into_default(self):
        """批次必须真的并进对外词表（防止只定义不合并的死数据）。"""
        for k, v in _MCSCSET_TYPO_BATCH.items():
            assert TYPO_MAP_DEFAULT.get(k) == v, f"{k} 未并入 TYPO_MAP_DEFAULT"

    def test_lexicon_expanded(self):
        """扩充后规模应显著大于旧版 185 条（防止误回滚）。"""
        assert len(_MCSCSET_TYPO_BATCH) >= 500, len(_MCSCSET_TYPO_BATCH)
        assert len(TYPO_MAP_DEFAULT) >= 690, len(TYPO_MAP_DEFAULT)


# ---------------------------------------------------------------------------
# B. 新词条真的生效
# ---------------------------------------------------------------------------
class TestNewEntriesFire:
    def test_lumbar_disc_herniation(self):
        hits = _r8("检查所见：腰锥间盘突出，硬膜囊受压。\n诊断印象：腰椎间盘突出。")
        assert ("腰锥间盘突出", "腰椎间盘突出") in hits

    def test_pulmonary_tuberculosis(self):
        hits = _r8("检查所见：右肺上叶见斑片影，考虑肺洁核。\n诊断印象：肺结核。")
        assert ("肺洁核", "肺结核") in hits

    def test_kidney_stone(self):
        hits = _r8("检查所见：右肾内见强回声，考虑肾洁石。\n诊断印象：肾结石。")
        assert ("肾洁石", "肾结石") in hits

    def test_liver_cirrhosis(self):
        hits = _r8("检查所见：肝脏体积缩小，表面不光整，符合干硬化。\n诊断印象：肝硬化。")
        assert ("干硬化", "肝硬化") in hits

    def test_venous_varices(self):
        hits = _r8("检查所见：双下肢可见静脉屈张。\n诊断印象：静脉曲张。")
        assert ("静脉屈张", "静脉曲张") in hits

    def test_two_char_entry(self):
        """2 字条目路线也要通（长词优先匹配后仍需兜住短词）。"""
        hits = _r8("检查所见：心赃大小形态如常。\n诊断印象：心脏未见异常。")
        assert ("心赃", "心脏") in hits

    def test_suggestion_is_the_correct_word(self):
        """auto_fix 依赖 suggestion 做替换，值必须可直接落文本。"""
        hits = _r8("检查所见：甲状腺洁节。\n诊断印象：甲状腺结节。")
        assert hits and hits[0][1] == "甲状腺结节"


# ---------------------------------------------------------------------------
# C. 不误伤合法表述（语义事故项已被人工剔除，不得回流）
# ---------------------------------------------------------------------------
# 这些「错写」在真实中文里是合法词/合法片段，收录会让 auto_fix 把正确表述改错。
SEMANTIC_TRAPS = [
    ("复部", "恢复部分"),      # 「恢|复部|分」
    ("除血", "排除血栓"),      # 「排|除血|栓」
    ("集液", "收集液体"),      # 「收|集液|体」
    ("类骨", "类骨质"),        # osteoid 是病理术语
    ("肝瘤", "肝血管瘤"),      # 血管瘤良性，改成「肝癌」是语义升级
    ("上枝", "上支"),          # 上支/下支是合法解剖分支名
    ("乳线", "乳线"),          # 乳线是合法解剖名
    ("鼻烟", "鼻烟"),          # 鼻烟是真实名词
    ("奇形", "奇形怪状"),      # 成语
    ("结界", "结界"),          # 常见词（claims.py 已按常见合法词处理）
    ("种块", "接种块"),        # 「接|种块|」
    ("枝扩", "支扩"),          # 目标侧是缩写，不规范
]


class TestNoSemanticTraps:
    def test_traps_absent_from_lexicon(self):
        present = [(k, ctx) for k, ctx in SEMANTIC_TRAPS if k in TYPO_MAP_DEFAULT]
        assert not present, f"语义事故项回流词表：{present}"

    def test_traps_do_not_fire_in_legit_context(self):
        """即便日后有人手工加回，也要在这些合法句上零命中。"""
        for wrong, legit in SEMANTIC_TRAPS:
            text = f"检查所见：{legit}。\n诊断印象：未见异常。"
            hits = [w for w, _ in _r8(text)]
            assert wrong not in hits, f"合法表述「{legit}」被误判为「{wrong}」"

    def test_clean_report_no_false_positive(self):
        """干净报告应零 R8 命中（扩充不得引入噪声）。"""
        clean = [
            "检查所见：双肺纹理清晰，未见明显异常密度影。气管及主支气管通畅，"
            "纵隔未见肿大淋巴结。心脏大小形态如常，双侧胸腔未见积液。\n"
            "诊断印象：胸部CT平扫未见明显异常。",
            "检查所见：脑实质内未见明显异常信号。脑室系统形态大小正常，中线结构居中。\n"
            "诊断印象：颅脑MRI未见明显异常。",
            "检查所见：肝脏大小形态正常，实质回声均匀。胆囊壁光滑，腔内未见结石。"
            "胰腺、脾脏未见异常。双肾未见积水。\n诊断印象：腹部超声未见明显异常。",
            "检查所见：腰椎生理曲度存在，椎体边缘骨质增生，椎间隙未见明显狭窄。\n"
            "诊断印象：腰椎退行性改变。",
        ]
        for text in clean:
            hits = _r8(text)
            assert not hits, f"干净报告误报：{hits} ← {text[:30]}"
