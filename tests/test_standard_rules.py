# -*- coding: utf-8 -*-
"""R27–R34 标准规范类规则 + 规则依据（basis）+ 规范词表配置 回归测试。

2027-01-02 新增：按 DB11/T 2505—2025《医学放射影像检查结果质量要求》、
2024 年国家放射影像质控指标、RCR 2025 报告标准、Sci Rep 2026（4 类 13 条规则）
落成的自动检查规则。每条规则都要有正例（命中）与反例（不误报）。
"""
import json
import os

from engine import RuleEngine
from engine.config_store import default_rules_config, load_rules_config
from engine.rule_sources import DEFAULT_STANDARD_TERMS, RULE_BASIS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(text, meta=None):
    return RuleEngine().run(text, meta or {})


def _ids(findings):
    return {f.rule_id for f in findings}


def _get(findings, rid):
    for f in findings:
        if f.rule_id == rid:
            return f
    return None


# --------------------------------------------------------------------------- R27
def test_r27_degree_word_flags_nonstandard_terms():
    t = "影像描述：肝右叶见结节，密度略高，边界清。\n诊断印象：肝右叶结节，建议增强扫描。"
    fs = _run(t)
    f = _get(fs, "R27-DENSITY")
    assert f is not None and f.severity == "low"
    assert "略高" in f.message
    assert "DB11/T 2505" in f.basis


def test_r27_degree_word_accepts_standard_grades_and_other_context():
    ok = "影像描述：肝右叶见结节，密度稍高，信号稍低。\n诊断印象：肝右叶结节。"
    assert "R27-DENSITY" not in _ids(_run(ok))
    # 非密度/信号语境里的「偏高」不得误报（如检验数值、年龄）
    other = "影像描述：右肺上叶见结节。\n诊断印象：右肺上叶结节，肿瘤标志物偏高。"
    assert "R27-DENSITY" not in _ids(_run(other))


# --------------------------------------------------------------------------- R28
def test_r28_vague_enhancement():
    t = "影像描述：增强扫描肝右叶病灶未见明显强化。\n诊断印象：肝右叶囊肿可能。"
    f = _get(_run(t), "R28-ENHANCEMENT")
    assert f is not None and f.severity == "low"
    assert "未见明显强化" in f.message
    assert "DB11/T 2505" in f.basis and "7.4.3.3" in f.basis

    ok = "影像描述：增强扫描肝右叶病灶呈轻度强化。\n诊断印象：肝右叶囊肿可能。"
    assert "R28-ENHANCEMENT" not in _ids(_run(ok))


# --------------------------------------------------------------------------- R29
def test_r29_vague_advice():
    t = "影像描述：右肺上叶见结节。\n诊断印象：右肺上叶结节。\n建议结合临床。"
    f = _get(_run(t), "R29-ADVICE-VAGUE")
    assert f is not None and f.severity == "low"
    assert "建议结合临床" in f.message
    assert "RCR 2025" in f.basis

    ok = "影像描述：右肺上叶见结节。\n诊断印象：右肺上叶结节，建议 3 个月后复查胸部 CT。"
    assert "R29-ADVICE-VAGUE" not in _ids(_run(ok))


# --------------------------------------------------------------------------- R30
def test_r30_compare_without_date():
    t = "影像描述：右肺上叶结节较前增大。\n诊断印象：右肺上叶结节。"
    f = _get(_run(t), "R30-COMPARE-DATE")
    assert f is not None and f.severity == "low"
    assert "7.5.6" in f.basis

    dated = "影像描述：右肺上叶结节，与 2026-03-01 前片对比较前增大。\n诊断印象：右肺上叶结节。"
    assert "R30-COMPARE-DATE" not in _ids(_run(dated))
    # 「对比剂」不是「与既往对比」，不得误报
    contrast = "影像描述：增强扫描，对比剂未见外渗。\n诊断印象：肝囊肿可能。"
    assert "R30-COMPARE-DATE" not in _ids(_run(contrast))


# --------------------------------------------------------------------------- R31
def test_r31_impression_order_negative_before_positive():
    bad = ("影像描述：右肺上叶见结节。\n诊断印象：\n"
           "1、双肺未见明显异常。\n2、右肺上叶结节。")
    f = _get(_run(bad), "R31-IMP-ORDER")
    assert f is not None and f.severity == "low"
    assert "7.5.2" in f.basis

    ok = ("影像描述：右肺上叶见结节。\n诊断印象：\n"
          "1、右肺上叶结节。\n2、肝囊肿。\n3、双肾未见明显异常。")
    assert "R31-IMP-ORDER" not in _ids(_run(ok))


def test_r31_ignores_measurement_numbers_as_item_markers():
    # 「3.5cm」不能当编号条目（编号必须从 1 起逐条递增）
    t = ("影像描述：右肺上叶见结节。\n"
         "诊断印象：右肺上叶结节，大小约 3.5cm。")
    assert "R31-IMP-ORDER" not in _ids(_run(t))


# --------------------------------------------------------------------------- R32
def test_r32_too_many_possible_diagnoses():
    t = ("影像描述：右肺上叶见结节。\n"
         "诊断印象：右肺上叶结节，考虑腺癌、鳞癌、结核、炎性假瘤可能。")
    f = _get(_run(t), "R32-OPTION-COUNT")
    assert f is not None and f.severity == "low"
    assert "7.5.4" in f.basis

    ok = ("影像描述：右肺上叶见结节。\n"
          "诊断印象：右肺上叶结节，考虑腺癌、结核可能。")
    assert "R32-OPTION-COUNT" not in _ids(_run(ok))


# --------------------------------------------------------------------------- R33
def test_r33_malignant_tumor_without_staging():
    t = "影像描述：右肺上叶见结节。\n诊断印象：考虑右肺腺癌。"
    f = _get(_run(t), "R33-STAGING")
    assert f is not None and f.severity == "low"
    assert "7.5.5" in f.basis

    staged = "影像描述：右肺上叶见结节。\n诊断印象：考虑右肺腺癌，T2N1M0。"
    assert "R33-STAGING" not in _ids(_run(staged))
    uncertain = "影像描述：右肺上叶见结节。\n诊断印象：不除外肺癌。"
    assert "R33-STAGING" not in _ids(_run(uncertain))


# --------------------------------------------------------------------------- R34
def test_r34_diagnosis_term_in_findings_section():
    t = "检查所见：右肺上叶肺癌。\n诊断印象：右肺上叶占位。"
    f = _get(_run(t), "R34-DIAG-IN-FINDINGS")
    assert f is not None and f.severity == "low"
    assert "肺癌" in f.message
    assert "Sci Rep 2026" in f.basis

    ok = "检查所见：右肺上叶见结节。\n诊断印象：考虑肺癌。"
    assert "R34-DIAG-IN-FINDINGS" not in _ids(_run(ok))
    # 所见段用「考虑…」等不确定句式不报（避免误伤习惯写法）
    hedged = "检查所见：右肺上叶考虑肺癌可能。\n诊断印象：右肺上叶占位。"
    assert "R34-DIAG-IN-FINDINGS" not in _ids(_run(hedged))


# ------------------------------------------------------------ 开关 / 词表热配置
def test_enable_standard_rules_switch_off():
    eng = RuleEngine()
    text = "影像描述：肝右叶见结节，密度略高。\n诊断印象：肝右叶结节。"
    assert any(f.rule_id == "R27-DENSITY" for f in eng.run(text, {}))
    eng.rules_config["enable_standard_rules"] = False
    assert not any(f.rule_id.startswith(("R27", "R28", "R29", "R30", "R31",
                                         "R32", "R33", "R34"))
                   for f in eng.run(text, {}))


def test_standard_terms_override_from_config():
    eng = RuleEngine()
    eng.rules_config["standard_terms"] = dict(DEFAULT_STANDARD_TERMS)
    eng.rules_config["standard_terms"]["enhancement_vague"] = ["隐约强化"]
    text = "影像描述：增强扫描病灶未见明显强化。\n诊断印象：肝囊肿可能。"
    assert not any(f.rule_id == "R28-ENHANCEMENT" for f in eng.run(text, {}))
    text2 = "影像描述：增强扫描病灶隐约强化。\n诊断印象：肝囊肿可能。"
    assert any(f.rule_id == "R28-ENHANCEMENT" for f in eng.run(text2, {}))


# ---------------------------------------------------------------- 依据（basis）
def test_every_finding_gets_basis():
    t = ("影像描述：右肺上叶见结节，密度略高，较前增大。\n"
         "诊断印象：\n1、双肺未见明显异常。\n2、右肺上叶结节，考虑腺癌、鳞癌、结核、炎性假瘤可能。\n"
         "建议结合临床。")
    fs = _run(t)
    assert fs, "样例应至少产出一条发现"
    for f in fs:
        assert f.basis, f"{f.rule_id} 缺少依据(basis)"
    by_id = {f.rule_id: f.basis for f in fs}
    assert "R27-DENSITY" in by_id and "DB11/T 2505" in by_id["R27-DENSITY"]
    assert "R30-COMPARE-DATE" in by_id and "7.5.6" in by_id["R30-COMPARE-DATE"]


def test_rule_basis_covers_catalog():
    """规则维护页清单里的每条规则都必须有依据（不能出现空白依据）。"""
    from server.routes import route_qc
    payload = route_qc.qc_rules_get()
    rules = payload.get("data") or []
    assert rules, "规则元信息列表为空"
    missing = [r["rule_id"] for r in rules if not r.get("basis")]
    assert not missing, f"以下规则缺少依据(basis)：{missing}"
    for rid in ("R27-DENSITY", "R28-ENHANCEMENT", "R29-ADVICE-VAGUE",
                "R30-COMPARE-DATE", "R31-IMP-ORDER", "R32-OPTION-COUNT",
                "R33-STAGING", "R34-DIAG-IN-FINDINGS", "R26-CRITICAL"):
        assert any(r["rule_id"] == rid for r in rules), f"规则清单缺 {rid}"


def test_catalog_reflects_live_switches_and_sub_switches(monkeypatch):
    """规则页启用状态/子开关/副分类必须来自实时配置与合并映射（2027-01-02）。

    此前 enabled/configurable 是写死的静态值：默认关的 R40/R47 显示「内置/启用」，
    合并后的 R27-DENSITY（含原 R43 子开关）与 R22-SIZE-MISSING（两个开关）看不出
    部分关闭；合并规则的副分类（R4/R22/R44）也没有体现。
    """
    from server.routes import route_qc
    base = default_rules_config()

    def _call(cfg):
        monkeypatch.setattr(route_qc.engine, "load_rules_config", lambda: cfg)
        return {r["rule_id"]: r for r in route_qc.qc_rules_get()["data"]}

    by = _call(base)
    # 默认配置：总开关开；R40/R47/R22-SIZE-MISSING 默认关；子开关默认关
    assert by["R27-DENSITY"]["enabled"] is True
    assert by["R27-DENSITY"]["sub_switches"] == [{
        "key": "enable_r43_density_ref",
        "label": "密度/信号缺参照（原 R43）",
        "enabled": False,
    }]
    for rid in ("R40-CLINICAL-INFO", "R47-FLEISCHNER", "R22-SIZE-MISSING"):
        assert by[rid]["enabled"] is False, f"{rid} 默认应关闭"
        assert by[rid]["configurable"] is True
    r22 = by["R22-SIZE-MISSING"]
    assert {s["key"] for s in r22["sub_switches"]} == {
        "require_lesion_size", "enable_r42_single_diameter"}
    assert all(s["enabled"] is False for s in r22["sub_switches"])
    # 副分类：合并进来的旧规则维度
    assert by["R4-UNIT"]["extra_categories"] == ["规范性"]
    assert by["R22-SIZE"]["extra_categories"] == ["准确性"]
    assert by["R44-RADS"]["extra_categories"] == ["准确性"]

    # 总开关关闭 → 全部标准类规则失效，子开关也视为关
    cfg_off = dict(base)
    cfg_off["enable_standard_rules"] = False
    by_off = _call(cfg_off)
    for rid in ("R27-DENSITY", "R28-ENHANCEMENT", "R44-RADS", "R40-CLINICAL-INFO"):
        assert by_off[rid]["enabled"] is False, f"{rid} 应随 enable_standard_rules 关闭"
    assert by_off["R27-DENSITY"]["sub_switches"][0]["enabled"] is False

    # 打开子开关 → 状态随配置变化
    cfg_on = dict(base)
    cfg_on["enable_r43_density_ref"] = True
    cfg_on["enable_r42_single_diameter"] = True
    cfg_on["enable_r40_clinical_info"] = True
    by_on = _call(cfg_on)
    assert by_on["R27-DENSITY"]["sub_switches"][0]["enabled"] is True
    assert by_on["R22-SIZE-MISSING"]["enabled"] is True
    assert by_on["R40-CLINICAL-INFO"]["enabled"] is True


# ---------------------------------------------------------------- 配置与词表
def test_default_and_assets_config_contain_standard_terms():
    d = default_rules_config()
    assert d["enable_standard_rules"] is True
    for k in DEFAULT_STANDARD_TERMS:
        assert k in d["standard_terms"] and d["standard_terms"][k]

    path = os.path.join(ROOT, "assets", "rules_config.json")
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    assert cfg.get("enable_standard_rules") is True
    std = cfg.get("standard_terms") or {}
    for k in ("density_grading", "enhancement_grading", "enhancement_vague",
              "comparison_words", "vague_advice", "diagnosis_terms_in_findings"):
        assert isinstance(std.get(k), list) and std[k], f"{k} 缺失或为空"
    assert "未见明显强化" in std["enhancement_vague"]
    assert "建议结合临床" in std["vague_advice"]


def test_load_rules_config_merges_missing_standard_terms(tmp_path):
    p = tmp_path / "rules_config.json"
    p.write_text(json.dumps({"schema_version": 1,
                             "standard_terms": {"vague_advice": ["我自定义的空话"]}},
                            ensure_ascii=False), encoding="utf-8")
    cfg = load_rules_config(str(p))
    std = cfg["standard_terms"]
    assert std["vague_advice"] == ["我自定义的空话"], "用户已改的词表不得被默认值覆盖"
    assert std["enhancement_vague"], "缺失的词表应自动补默认值"
    assert cfg["enable_standard_rules"] is True


# ------------------------------------------------------------ 导出报告单带「依据」列
def test_qc_report_docx_includes_basis_column(tmp_path):
    import json as _json
    import zipfile
    from sample_export import export_report_docx

    sample = {
        "id": "QC", "ts": "2027-01-02T00:00:00", "patient": "", "gender": "", "age": "",
        "modality": "", "applied_site": "", "laterality": "", "user_id": "",
        "report_text": "检查所见：肝右叶见结节，密度略高。",
        "findings_json": _json.dumps([{
            "rule_id": "R27-DENSITY", "error_type": "程度用词不规范", "severity": "low",
            "message": "密度/信号程度宜用规范分度", "suggestion": "",
            "basis": "DB11/T 2505—2025 7.4.3.2",
        }], ensure_ascii=False),
        "scores_json": _json.dumps({"准确性": {"score": 95}}, ensure_ascii=False),
    }
    out = export_report_docx(sample, out_path=str(tmp_path / "qc_report.docx"))
    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert "依据" in xml
    assert "DB11/T 2505—2025 7.4.3.2" in xml
