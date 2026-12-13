"""R26 危急值提示规则测试（2026-12-13 新增）。

覆盖：
- 阳性：脑出血/气胸/主动脉夹层/肺栓塞/消化道穿孔/异位妊娠（描述段或结论段均可命中）
- 否定豁免：未见气胸 / 排除肺栓塞 不报
- 阳性倾向措辞：不除外肺栓塞 / 待排 仍报
- 同族去重：脑出血 + 蛛网膜下腔出血 同报告只报一条
- 反例：普通阴性报告不误报
"""
import engine
from engine import RuleEngine


def _run(text, meta=None):
    return RuleEngine().run(text, meta or {})


def _crit(findings):
    return [f for f in findings if f.rule_id == "R26-CRITICAL"]


def test_critical_brain_hemorrhage():
    f = _run("检查所见：右侧基底节区见高密度影，考虑脑出血。\n诊断印象：脑出血。")
    hits = _crit(f)
    assert len(hits) == 1, [x.message for x in hits]
    assert hits[0].severity == "high"
    assert "脑出血" in hits[0].snippet


def test_critical_pneumothorax():
    f = _run("检查所见：右侧胸腔见气体影，肺组织压缩约40%，提示气胸。\n诊断印象：右侧气胸。")
    assert _crit(f), [x.message for x in f]


def test_critical_aortic_dissection():
    f = _run("检查所见：主动脉弓至腹主动脉见内膜片影，考虑主动脉夹层。\n诊断印象：主动脉夹层。")
    assert _crit(f), [x.message for x in f]


def test_critical_pulmonary_embolism():
    f = _run("检查所见：右肺动脉分支见低密度充盈缺损。\n诊断印象：肺栓塞。")
    assert _crit(f), [x.message for x in f]


def test_critical_ectopic_pregnancy_impression_only():
    # 仅结论段明确（描述段无「异位妊娠」字样）——仍须报危急值
    f = _run("检查所见：右侧附件区见混合回声包块，盆腔积液。\n诊断印象：异位妊娠可能。")
    assert _crit(f), [x.message for x in f]


def test_critical_perforation_free_gas():
    f = _run("检查所见：膈下见游离气体。\n诊断印象：消化道穿孔可能。")
    assert _crit(f), [x.message for x in f]


def test_negation_no_false_positive():
    # 阴性声明（未见/排除）一律不报
    assert not _crit(_run("检查所见：双侧胸腔未见气胸及胸腔积液。\n诊断印象：胸部未见异常。"))
    assert not _crit(_run("检查所见：肺动脉主干及分支未见充盈缺损，可排除肺栓塞。\n诊断印象：肺动脉未见异常。"))


def test_positive_tendency_still_fires():
    # 『不除外/待排』是阳性倾向，不能当否定
    assert _crit(_run("检查所见：右肺动脉分支见低密度充盈缺损，不除外肺栓塞。\n诊断印象：肺栓塞待排。"))


def test_same_family_deduplicated():
    f = _run("检查所见：脑出血伴蛛网膜下腔出血。\n诊断印象：颅内出血。")
    assert len(_crit(f)) == 1, [x.message for x in _crit(f)]


def test_normal_report_not_flagged():
    assert not _crit(_run("检查所见：双肺纹理清晰，未见实质性病变。\n诊断印象：胸部未见异常。"))


def test_r19_no_boundary_artifact_on_critical_report():
    # 2026-12-13：『右侧气胸』滑窗从「侧」起切出『侧气胸』→ 近音误报『液气胸』。
    # 跨白名单词边界的切词伪影不应报 R19；真错字（膜玻璃→磨玻璃）仍须报。
    f = _run("检查所见：右侧胸腔见气体影，提示气胸。\n诊断印象：右侧气胸。")
    assert not any(x.rule_id == "R19-HOMOPHONE" for x in f), [x.message for x in f]
    f2 = _run("检查所见：右肺上叶见膜玻璃结节。\n诊断印象：右肺上叶结节。")
    assert any(x.rule_id == "R19-HOMOPHONE" for x in f2), [x.message for x in f2]