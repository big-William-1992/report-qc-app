# -*- coding: utf-8 -*-
"""R35–R47 指南/规范类规则（2027-01-02 第二批）回归测试。

覆盖：增强未见强化、结论-所见尺寸不一致、测量单位/小数位混用、标点括号格式、
术后改变未写部位、缺临床资料（默认关）、检查技术描述过简、病灶单径测量（默认关）、
密度/信号缺参照（默认关）、乳腺/前列腺阳性缺 RADS 分级、RADS 分类与处置一致性、
重复句/段落、Fleischner 2017 肺结节随访间隔（默认关）。
"""
import json
import os

from engine import RuleEngine
from engine.config_store import default_rules_config, load_rules_config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(text, meta=None, cfg=None):
    eng = RuleEngine()
    if cfg:
        eng.rules_config.update(cfg)
    return eng.run(text, meta or {})


def _has(findings, rid):
    return any(f.rule_id == rid for f in findings)


def _get(findings, rid):
    for f in findings:
        if f.rule_id == rid:
            return f
    return None


# --------------------------------------------------------------------------- R28（原 R35）
def test_r28_merged_missing_enhancement_description():
    t = "检查所见：增强扫描肝右叶见结节，边界清。\n诊断印象：肝右叶结节。"
    f = _get(_run(t), "R28-ENHANCEMENT")
    assert f is not None and f.severity == "low"
    assert "增强" in f.message and "Sci Rep 2026" in f.basis

    ok = "检查所见：增强扫描肝右叶见结节，呈明显强化。\n诊断印象：肝右叶结节。"
    assert not _has(_run(ok), "R28-ENHANCEMENT")
    # 「建议增强扫描」只是建议，不算本次检查 → 不报
    sug = "检查所见：平扫肝右叶见结节。\n诊断印象：肝右叶结节，建议增强扫描。"
    assert not _has(_run(sug), "R28-ENHANCEMENT")
    # 阴性增强报告豁免
    neg = "检查所见：增强扫描未见明显异常。\n诊断印象：未见异常。"
    assert not _has(_run(neg), "R28-ENHANCEMENT")


# --------------------------------------------------------------------------- R36
def test_r36_size_conflict_between_findings_and_impression():
    bad = ("检查所见：右肺上叶见结节，大小约 3.2×2.0cm。\n"
           "诊断印象：右肺上叶结节，约 5.0cm。")
    f = _get(_run(bad), "R36-SIZE-CONFLICT")
    assert f is not None and f.severity == "low"
    assert "DB11/T 2505" in f.basis

    # 结论写短径（与所见某个径线一致）→ 不报
    ok_short = ("检查所见：右肺上叶见结节，大小约 3.2×2.0cm。\n"
                "诊断印象：右肺上叶结节，约 2.0cm。")
    assert not _has(_run(ok_short), "R36-SIZE-CONFLICT")
    # 单位换算后数值一致（cm/mm）→ 不报
    ok_mm = ("检查所见：右肺上叶见结节，大小约 2.4×1.6cm。\n"
             "诊断印象：右肺上叶结节，约 24mm。")
    assert not _has(_run(ok_mm), "R36-SIZE-CONFLICT")


# --------------------------------------------------------------------------- R4（原 R37）
def test_r4_merged_measure_units_and_decimals():
    bad = ("检查所见：右肺上叶见结节，大小约 2.4×1.6cm；肝右叶见囊肿，大小约 18×12mm。\n"
           "诊断印象：肺结节；肝囊肿。")
    fs = _run(bad)
    hits = [f for f in fs if f.rule_id == "R4-UNIT"]
    assert hits and all(f.severity == "low" for f in hits)
    assert any("cm 与 mm" in f.message for f in hits)

    ok = ("检查所见：右肺上叶见结节，大小约 2.4×1.6cm；肝右叶见囊肿，大小约 1.8×1.2cm。\n"
          "诊断印象：肺结节；肝囊肿。")
    assert not _has(_run(ok), "R4-UNIT")

    # 同单位小数位 0 位与 2 位混排 → 报
    dec = "检查所见：右肺上叶见结节，大小约 3cm；另见结节大小约 1.25cm。\n诊断印象：双肺结节。"
    fs2 = _run(dec)
    assert any(f.rule_id == "R4-UNIT" and "小数位" in f.message for f in fs2)


# --------------------------------------------------------------------------- R38
def test_r38_punctuation_and_brackets():
    bad = "检查所见：右肺上叶见结节。。\n诊断印象：右肺上叶结节（待排。"
    fs = _run(bad)
    assert _has(fs, "R38-FORMAT")
    assert any("重复标点" in f.message for f in fs)
    assert any("括号" in f.message for f in fs)
    assert all(f.severity == "low" for f in fs if f.rule_id == "R38-FORMAT")

    ok = "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节（考虑良性）。"
    assert not _has(_run(ok), "R38-FORMAT")


# --------------------------------------------------------------------------- R39
def test_r39_postop_without_site():
    bad = "检查所见：术后改变，未见复发。\n诊断印象：术后改变。"
    f = _get(_run(bad), "R39-POSTOP-SITE")
    assert f is not None and f.severity == "low"
    assert "Sci Rep 2026" in f.basis

    ok = "检查所见：胆囊切除术后改变，术区未见异常强化。\n诊断印象：胆囊切除术后改变。"
    assert not _has(_run(ok), "R39-POSTOP-SITE")


# --------------------------------------------------------------------------- R40
def test_r40_clinical_info_default_off_and_switchable():
    t = "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(t), "R40-CLINICAL-INFO")
    assert _has(_run(t, cfg={"enable_r40_clinical_info": True}), "R40-CLINICAL-INFO")
    ok = "临床资料：咳嗽 2 周。\n检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(ok, cfg={"enable_r40_clinical_info": True}), "R40-CLINICAL-INFO")


# --------------------------------------------------------------------------- R41
def test_r41_tech_desc_too_short():
    bad = "检查方法：CT\n检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。"
    f = _get(_run(bad), "R41-TECH-DESC")
    assert f is not None and f.severity == "low"

    ok = "检查方法：胸部CT平扫，层厚5mm\n检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(ok), "R41-TECH-DESC")
    # 无检查技术段 → 不报
    no_tech = "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(no_tech), "R41-TECH-DESC")


# --------------------------------------------------------------------------- R22（原 R42）
def test_r22_size_missing_merged_single_diameter():
    t = "检查所见：右肺上叶见结节，大小约 2.1cm。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(t), "R22-SIZE-MISSING")
    f = _get(_run(t, cfg={"enable_r42_single_diameter": True}), "R22-SIZE-MISSING")
    assert f is not None and f.severity == "low"

    two = "检查所见：右肺上叶见结节，大小约 2.1×1.5cm。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(two, cfg={"enable_r42_single_diameter": True}), "R22-SIZE-MISSING")
    diam = "检查所见：右肺上叶见结节，直径约 2.1cm。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(diam, cfg={"enable_r42_single_diameter": True}), "R22-SIZE-MISSING")


# --------------------------------------------------------------------------- R43
def test_r43_density_without_reference_tissue_default_off():
    t = "检查所见：肝右叶见低密度影。\n诊断印象：肝囊肿。"
    assert not _has(_run(t), "R27-DENSITY")
    assert _has(_run(t, cfg={"enable_r43_density_ref": True}), "R27-DENSITY")
    ok = "检查所见：肝右叶见与肌肉等密度影。\n诊断印象：肝囊肿。"
    assert not _has(_run(ok, cfg={"enable_r43_density_ref": True}), "R27-DENSITY")


# --------------------------------------------------------------------------- R44
def test_r44_prostate_and_breast_positive_need_rads():
    pt = ("检查所见：前列腺MRI示外周带见低信号灶。\n"
          "诊断印象：前列腺外周带异常信号，考虑癌可能。")
    f = _get(_run(pt), "R44-RADS")
    assert f is not None and "PI-RADS" in f.message and f.severity == "low"
    pok = ("检查所见：前列腺MRI示外周带见低信号灶。\n"
           "诊断印象：前列腺外周带异常信号，PI-RADS 4分。")
    # 合并为 R44-RADS 后同一 rule_id 也承载「RADS 处置」检查；本例仅断言不再报「缺 PI-RADS」
    assert not any("未给出 PI-RADS" in f.message for f in _run(pok))

    bt = "检查所见：乳腺钼靶示左乳见结节。\n诊断印象：左乳结节。"
    f2 = _get(_run(bt), "R44-RADS")
    assert f2 is not None and "BI-RADS" in f2.message
    bok = ("检查所见：乳腺钼靶示左乳见结节。\n"
           "诊断印象：左乳结节，BI-RADS 4a，建议穿刺活检。")
    assert not _has(_run(bok), "R44-RADS")

    # meta 已登记前列腺/乳腺时由 R3 负责（避免与 R3 重复告警）
    assert not _has(_run(pt, meta={"modality": "前列腺"}), "R44-RADS")
    assert not _has(_run(bt, meta={"modality": "乳腺"}), "R44-RADS")


# --------------------------------------------------------------------------- R45
def test_r45_rads_action_consistency():
    bi4 = "检查所见：左乳见结节。\n诊断印象：左乳结节，BI-RADS 4a。"
    assert _has(_run(bi4), "R44-RADS")
    bi4_ok = ("检查所见：左乳见结节。\n"
              "诊断印象：左乳结节，BI-RADS 4a，建议超声引导下穿刺活检。")
    assert not _has(_run(bi4_ok), "R44-RADS")

    bi3 = "检查所见：左乳见结节。\n诊断印象：左乳结节，BI-RADS 3。"
    assert _has(_run(bi3), "R44-RADS")
    bi3_ok = "检查所见：左乳见结节。\n诊断印象：左乳结节，BI-RADS 3，建议 6 个月复查。"
    assert not _has(_run(bi3_ok), "R44-RADS")

    bi2 = "检查所见：左乳见结节。\n诊断印象：左乳结节，BI-RADS 2，建议穿刺活检。"
    assert _has(_run(bi2), "R44-RADS")

    pi5 = "检查所见：前列腺MRI示低信号灶。\n诊断印象：PI-RADS 5分。"
    assert _has(_run(pi5), "R44-RADS")
    pi5_ok = "检查所见：前列腺MRI示低信号灶。\n诊断印象：PI-RADS 5分，建议前列腺穿刺活检。"
    assert not _has(_run(pi5_ok), "R44-RADS")

    li5 = "检查所见：肝右叶见强化结节。\n诊断印象：LI-RADS 5。"
    assert _has(_run(li5), "R44-RADS")
    li5_ok = "检查所见：肝右叶见强化结节。\n诊断印象：LI-RADS 5，考虑肝细胞癌。"
    assert not _has(_run(li5_ok), "R44-RADS")

    lung3 = "检查所见：右肺上叶见结节。\n诊断印象：Lung-RADS 3。"
    assert _has(_run(lung3), "R44-RADS")
    lung3_ok = ("检查所见：右肺上叶见结节。\n"
                "诊断印象：Lung-RADS 3，建议 6 个月复查低剂量 CT。")
    assert not _has(_run(lung3_ok), "R44-RADS")


def test_r45_contrast_technique_is_not_an_action_phrase():
    # 所见里的「增强扫描」是检查方法，不能当成 BI-RADS 4a 的「进一步处理建议」
    t = "检查所见：增强扫描左乳见结节。\n诊断印象：左乳结节，BI-RADS 4a。"
    assert _has(_run(t), "R44-RADS")


# --------------------------------------------------------------------------- R38（原 R46）
def test_r38_format_merged_duplicate_sentence():
    bad = ("检查所见：右肺上叶见结节，边界清晰，密度均匀。"
           "右肺上叶见结节，边界清晰，密度均匀。\n诊断印象：右肺上叶结节。")
    f = _get(_run(bad), "R38-FORMAT")
    assert f is not None and f.severity == "low"

    ok = "检查所见：右肺上叶见结节，边界清晰，密度均匀。\n诊断印象：右肺上叶结节。"
    assert not _has(_run(ok), "R38-FORMAT")


# --------------------------------------------------------------------------- R47
def test_r47_fleischner_default_off_and_switchable():
    t = ("检查所见：右肺上叶见实性结节，大小约 10mm。\n"
         "诊断印象：右肺上叶结节，建议 12 个月复查。")
    assert not _has(_run(t), "R47-FLEISCHNER")
    f = _get(_run(t, cfg={"enable_r47_fleischner": True}), "R47-FLEISCHNER")
    assert f is not None and f.severity == "low"
    assert "Fleischner" in f.basis

    ok = ("检查所见：右肺上叶见实性结节，大小约 10mm。\n"
          "诊断印象：右肺上叶结节，建议 3 个月复查胸部 CT。")
    assert not _has(_run(ok, cfg={"enable_r47_fleischner": True}), "R47-FLEISCHNER")
    # 磨玻璃/亚实性不属本规则处理范围（Fleischner 另有规则）
    ggo = ("检查所见：右肺上叶见磨玻璃结节，大小约 10mm。\n"
           "诊断印象：右肺上叶结节，建议 12 个月复查。")
    assert not _has(_run(ggo, cfg={"enable_r47_fleischner": True}), "R47-FLEISCHNER")
    # 写「无需随访」且结节 ≥8mm → 报
    nofu = ("检查所见：右肺上叶见实性结节，大小约 10mm。\n"
            "诊断印象：右肺上叶结节，无需随访。")
    assert _has(_run(nofu, cfg={"enable_r47_fleischner": True}), "R47-FLEISCHNER")


def test_r47_scopes_followup_interval_per_sentence():
    """随访间隔必须按结节所在句判断（2027-01-02）。

    此前 `re.search(..., text)` 取全文首个「N 个月」：第一枚结节写 3 个月、
    第二枚写 12 个月时永远只看到 3 个月，第二枚的 12 个月被漏掉。
    """
    t = ("检查所见：右肺上叶见实性结节，大小约 9mm，建议 3 个月复查。"
         "右肺下叶见实性结节，大小约 12mm，建议 12 个月复查。\n"
         "诊断印象：双肺结节。")
    f = _get(_run(t, cfg={"enable_r47_fleischner": True}), "R47-FLEISCHNER")
    assert f is not None, "第二枚结节写 12 个月复查应命中"
    assert "12" in f.message


# ------------------------------------------------------------ 配置 / 依据 / 清单
def test_guide_rule_defaults_are_off_and_present_in_assets():
    d = default_rules_config()
    for k in ("enable_r40_clinical_info", "enable_r42_single_diameter",
              "enable_r43_density_ref", "enable_r47_fleischner"):
        assert d.get(k) is False, f"{k} 应默认关闭"
    path = os.path.join(ROOT, "assets", "rules_config.json")
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    for k in ("enable_r40_clinical_info", "enable_r42_single_diameter",
              "enable_r43_density_ref", "enable_r47_fleischner"):
        assert cfg.get(k) is False


def test_guide_rules_have_basis_and_are_in_catalog():
    from server.routes import route_qc
    rules = route_qc.qc_rules_get()["data"]
    by_id = {r["rule_id"]: r for r in rules}
    for rid in ("R28-ENHANCEMENT", "R36-SIZE-CONFLICT", "R4-UNIT",
                "R38-FORMAT", "R39-POSTOP-SITE", "R40-CLINICAL-INFO",
                "R41-TECH-DESC", "R22-SIZE-MISSING", "R27-DENSITY",
                "R44-RADS", "R47-FLEISCHNER"):
        assert rid in by_id, f"规则清单缺 {rid}"
        assert by_id[rid].get("basis"), f"{rid} 缺依据"


def test_rads_category_letter_is_not_a_bad_unit():
    # BI-RADS 4a 的 "a" 不是计量单位；R4-UNIT 不应因此误报
    t = "检查所见：左乳见结节。\n诊断印象：左乳结节，BI-RADS 4a，建议穿刺活检。"
    assert not any(f.rule_id == "R4-UNIT" for f in _run(t))
    t2 = "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节，Lung-RADS 4A，建议 3 个月复查。"
    assert not any(f.rule_id == "R4-UNIT" for f in _run(t2))


def test_guide_rules_disabled_with_master_switch():
    eng = RuleEngine()
    t = ("检查所见：增强扫描肝右叶见结节，大小约 3.2×2.0cm。。\n"
         "诊断印象：肝右叶结节，约 5.0cm，BI-RADS 4a。")
    before = {f.rule_id for f in eng.run(t, {})}
    assert before & {"R28-ENHANCEMENT", "R36-SIZE-CONFLICT", "R38-FORMAT", "R44-RADS"}
    eng.rules_config["enable_standard_rules"] = False
    after = {f.rule_id for f in eng.run(t, {})}
    assert not after & {"R28-ENHANCEMENT", "R28-ENHANCE-VAGUE", "R36-SIZE-CONFLICT",
                        "R38-FORMAT", "R38-PUNCT-FORMAT", "R39-POSTOP-SITE",
                        "R40-CLINICAL-INFO", "R41-TECH-DESC", "R27-DENSITY",
                        "R27-DEGREE-WORD", "R43-DENSITY-REF", "R44-RADS",
                        "R44-RADS-MISSING", "R45-RADS-ACTION", "R47-FLEISCHNER",
                        "R46-DUP-TEXT"}
    # R4-UNIT 是基础规则（Ner 单位检查）不受 enable_standard_rules 控制；
    # 但合并进来的「单位混用」检查（原 R37）必须随总开关关闭
    assert not any(f.rule_id == "R4-UNIT" and "cm 与 mm" in f.message
                   for f in eng.run(t, {}))


def test_load_rules_config_merges_guide_flags(tmp_path):
    p = tmp_path / "rules_config.json"
    p.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    cfg = load_rules_config(str(p))
    assert cfg["enable_r40_clinical_info"] is False
    assert cfg["enable_r42_single_diameter"] is False
    assert cfg["enable_r43_density_ref"] is False
    assert cfg["enable_r47_fleischner"] is False
    assert cfg["enable_standard_rules"] is True
