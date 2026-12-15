"""2026-12-13 回归：性别合写器官 NER + 胸部区域词表。

- 性别专属器官长词优先匹配：『双附件 / 双侧附件 / 附件区』不再被短侧别词『双』抢占，
  男性报告写这些词应报 R1-GENDER（否定语境仍豁免）。
- 裸『附件』文档用语不误报。
- R18 胸部词表补 胸腔/胸廓/肋骨：『左侧胸腔少量积液』胸片不再误报区域器官漏写。
"""
import engine
from engine import RuleEngine


def _run(text, meta=None):
    return RuleEngine().run(text, meta or {})


def _has(findings, rid):
    return any(f.rule_id == rid for f in findings)


def test_r1_male_bilateral_adnexa_asserted():
    # 男性 + 双附件（断言性描述）→ 报 R1
    f = _run("检查所见：双附件区见囊性灶。\n诊断印象：附件区囊性病变。", {"gender": "男"})
    assert _has(f, "R1-GENDER"), [x.message for x in f]


def test_r1_male_bilateral_adnexa_negated_exempt():
    # 男性 + 双附件（『未见』否定语境）→ 不报
    f = _run("检查所见：双附件未见异常。\n诊断印象：盆腔未见异常。", {"gender": "男"})
    assert not _has(f, "R1-GENDER"), [x.message for x in f]


def test_r1_male_uterus_and_adnexa():
    # 『子宫及双附件』合写：子宫先命中即报，不再依赖附件是否被切分
    f = _run("检查所见：子宫及双附件区见多发囊性灶。\n诊断印象：盆腔囊性病变。", {"gender": "男"})
    assert _has(f, "R1-GENDER"), [x.message for x in f]


def test_document_attachment_word_not_flagged():
    # 『见附件1』是文档用语，不是女性附件器官
    f = _run("检查所见：见附件1。\n诊断印象：正常。", {"gender": "男"})
    assert not _has(f, "R1-GENDER"), [x.message for x in f]


def test_r18_pleural_effusion_chest_xray_no_false_positive():
    # 胸腔积液是胸部阳性描述，不应判『胸部器官全部漏写』
    f = _run("检查所见：左侧胸腔少量积液。\n诊断印象：左侧胸腔积液。",
             {"applied_site": "胸部"})
    assert not _has(f, "R18-COVERAGE"), [x.message for x in f]


def test_r18_rib_fracture_chest_no_false_positive():
    f = _run("检查所见：右侧第5肋骨折。\n诊断印象：右肋骨折。", {"applied_site": "胸部"})
    assert not _has(f, "R18-COVERAGE"), [x.message for x in f]


def test_r18_followup_comparison_exempt():
    # 2026-12-13：复查/对比片只写变化，不逐字点名全部结构要素，不应报必查要素漏写
    f1 = _run("检查所见：与2025-06-01片对比，右肺上叶结节较前增大。\n诊断印象：右肺结节较前增大，建议复查。",
              {"applied_site": "胸部CT"})
    assert not _has(f1, "R18-COVERAGE"), [x.message for x in f1]
    f2 = _run("检查所见：与上次CT比较，右侧基底节区低密度灶较前无明显变化。\n诊断印象：腔隙性脑梗死，较前相仿。",
              {"applied_site": "头颅CT"})
    assert not _has(f2, "R18-COVERAGE"), [x.message for x in f2]


def test_r18_normal_incomplete_still_fires():
    # 非复查的普通不完整报告仍须报 R18（豁免不能过度放宽）
    f = _run("检查所见：右肺上叶见磨玻璃影。\n诊断印象：磨玻璃结节，建议随访。",
             {"applied_site": "胸部CT"})
    assert _has(f, "R18-COVERAGE"), [x.message for x in f]