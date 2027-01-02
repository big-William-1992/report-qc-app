# -*- coding: utf-8 -*-
"""规则依据（basis）与规范词表（standard_terms）的唯一来源。

2027-01-02：按用户要求把「质控规则」与「标准/文献依据」绑定——
  · RULE_BASIS：rule_id → 依据条款（质控结果里显示「依据：…」，给医院汇报/评审时可直接引用）；
  · DEFAULT_STANDARD_TERMS：DB11/T 2505—2025、RCR 2025、Sci Rep 2026 等标准里的
    可配置词表（密度/信号分度、强化分度、对比用语、空泛建议、所见段诊断术语）。
    用户可在 assets/rules_config.json 的 standard_terms 中增删（load_rules_config
    按 key 合并默认值，不会覆盖用户已有列表）。

依据来源（详见 docs/质控规则来源与证据.md）：
  · 国家卫健委《放射影像专业医疗质量控制指标（2024 年版）》（指标三：报告书写规范率）
  · 北京市地方标准 DB11/T 2505—2025《医学放射影像检查结果质量要求》（第 5/7 章）
  · The Royal College of Radiologists (RCR) 2025, Standards for interpretation
    and reporting of imaging investigations (3rd ed.)
  · European Society of Radiology (ESR) 2011, Good practice for radiological reporting
  · ACR Practice Parameter for Communication of Diagnostic Imaging Findings (rev. 2025)
  · RSNA RadReport 模板库 / RadLex
  · Sci Rep 2026, Jiang et al.（中文放射报告 4 大类 13 条规则）
  · RadQC-LLM 多中心研究（PMC13877140，6 类 11 亚型错误）
  · Vosshenrich 2021 Eur Radiol（78,625 份报告词级修改挖掘）
  · Yang 2016 QRS 量表（804 份报告）
"""

# ---------------------------------------------------------------------------
# 规范词表默认值（可在 assets/rules_config.json → standard_terms 覆盖/增删）
# ---------------------------------------------------------------------------
DEFAULT_STANDARD_TERMS = {
    # DB11/T 2505-2025 7.4.3.2：密度及信号高低程度分度（五档）
    "density_grading": ["明显低", "稍低", "等", "稍高", "明显高"],
    # DB11/T 2505-2025 7.4.3.2：不在五档内的不规范程度词（需紧跟 密度/信号 语境）
    "density_degree_nonstandard": ["略高", "略低", "偏高", "偏低"],
    # DB11/T 2505-2025 7.4.3.3：强化程度分度（四档）
    "enhancement_grading": ["无强化", "轻度强化", "中度强化", "明显强化"],
    # DB11/T 2505-2025 7.4.3.3：不宜使用的模糊强化描述
    "enhancement_vague": [
        "未见明显强化", "强化不明显", "强化程度不明显",
        "强化程度不明", "强化不详", "隐约强化",
    ],
    # DB11/T 2505-2025 7.5.6：提及与既往对比时（应写明具体时间）
    "comparison_words": [
        "较前", "较前片", "较前次", "与前片", "与旧片",
        "与既往", "较既往", "较旧片", "对比前片",
    ],
    # RCR 2025：结论避免 blanket「clinical correlation advised」式空泛建议
    "vague_advice": [
        "建议结合临床", "请结合临床", "结合临床进一步",
        "建议临床进一步", "建议结合临床进一步检查",
    ],
    # Sci Rep 2026 规则 12：影像所见段不得使用疾病诊断术语（可在配置里增删）
    "diagnosis_terms_in_findings": [
        "肺癌", "肺腺癌", "肺鳞癌", "小细胞肺癌", "肝癌", "肝细胞癌", "胆管癌",
        "胃癌", "结直肠癌", "结肠癌", "直肠癌", "食管癌", "胰腺癌", "乳腺癌",
        "甲状腺癌", "宫颈癌", "卵巢癌", "子宫内膜癌", "前列腺癌", "肾癌",
        "膀胱癌", "鼻咽癌", "脑胶质瘤", "胶质母细胞瘤", "脑膜瘤", "淋巴瘤",
        "骨髓瘤", "转移瘤", "血管瘤",
        "胆囊结石", "肾结石", "输尿管结石", "膀胱结石", "胆管结石",
        "肺炎", "肺结核", "阑尾炎", "骨折",
    ],
}

# ---------------------------------------------------------------------------
# rule_id → 依据条款（一句话；含标准编号/条款号，便于医院评审时逐条引用）
# ---------------------------------------------------------------------------
_NHC_2024 = "国家卫健委《放射影像专业医疗质量控制指标（2024年版）》"
_DB11 = "DB11/T 2505—2025"
_RCR = "RCR 2025 Standards for interpretation and reporting of imaging investigations (3rd ed.)"
_SCI = "Sci Rep 2026 Jiang et al.（中文放射报告 4 大类 13 条规则）"
_RADQC = "RadQC-LLM 多中心研究（PMC13877140，6 类 11 亚型）"

RULE_BASIS = {
    # ---- 既有规则（R1–R26）----
    "R1-GENDER": f"{_NHC_2024} 指标三（患者信息与实际不符）；{_DB11} 7.2.3",
    "R2-LATERALITY": f"{_NHC_2024} 指标三（方位错误）；{_DB11} 7.4.3；Vosshenrich 2021 Eur Radiol（最常见报告错误为左右混淆）",
    "R3-SCORE": f"{_NHC_2024} 指标六/七（PI-RADS 分类率、BI-RADS 分类率）",
    "R4-UNIT": f"{_NHC_2024} 指标三（单位错误）；{_DB11} 7.4.3.5（测量单位与小数位统一；含单位混用/疑似误写）",
    "R5-CONSISTENCY": f"{_NHC_2024} 指标三②（结论与影像描述内容相符）",
    "R6-SITE": f"{_DB11} 7.3（检查部位与技术描述规范）",
    "R8-TYPO": f"{_NHC_2024} 指标三③（无明显错误）；{_SCI} 规则 12（文本与格式规范）",
    "R9-CONFLICT": f"{_NHC_2024} 指标三②；{_SCI} 规则 1（所见内部无矛盾）",
    "R10-TEMPLATE": f"{_NHC_2024} 指标三③（未删除有歧义的模板文字）；{_DB11} 7.1.1",
    "R12-SENTENCE": f"{_SCI} 规则 1（所见内部无矛盾）；{_RADQC} 第 5 类（描述内部矛盾）",
    "R14-NATURE": f"{_SCI} 规则 1（所见内部无矛盾）",
    "R14-COUNT": f"{_SCI} 规则 1（所见内部无矛盾）",
    "R15-NORMAL": f"{_NHC_2024} 指标三③（所查脏器缺如但报告为正常）",
    "R15-PRESENCE": f"{_NHC_2024} 指标三②（描述前后矛盾）",
    "R16-FOLLOWUP": f"{_DB11} 7.5.4(e)（需随访的病变宜给出具体随访时间）",
    "R17-PERREGION": f"{_NHC_2024} 指标三②；{_SCI} 规则 2（所见与结论无解剖/矛盾）",
    "R18-COVERAGE": f"{_DB11} 7.4.1（应重点描述临床拟诊疾病器官）；ACR Practice Parameter（报告完整性）",
    "R19-HOMOPHONE": f"{_NHC_2024} 指标三③；{_RADQC} 第 4 类（错别字）",
    "R21-GENDER-SITE": f"{_SCI} 规则 13（性别-解剖特征冲突）；{_RADQC} 第 6 类",
    "R22-SIZE": f"{_DB11} 7.4.3.6（病灶大小应与术语/定性描述一致）；{_SCI} 规则 9（可测量病灶须标注大小）",
    "R22-SIZE-MISSING": f"{_DB11} 7.4.3.6（病灶应测最长径与垂直短径）；{_SCI} 规则 9（可测量病灶须标注大小）",
    "R23-TRADITIONAL": f"{_DB11} 7.4.3.4（格式准确）；文本规范",
    "R24-ADVICE": f"{_RCR}（结论建议应具体、恰当）；{_DB11} 7.5.4",
    "R25-TEMPORAL": f"{_DB11} 7.5.6（既往对比应逐诊断比较并注明时间）",
    "R26-CRITICAL": f"{_NHC_2024} 指标四（危急值 10 分钟内通报完成率）；{_DB11} 5.4",
    # ---- 新增规范类规则（R27–R34，2027-01-02）----
    "R27-DENSITY": f"{_DB11} 7.4.3.1（密度/信号应指定参照组织）、7.4.3.2（密度/信号程度按明显低、稍低、等、稍高、明显高分度）",
    "R28-ENHANCEMENT": f"{_DB11} 7.4.3.3（强化程度按无/轻度/中度/明显强化分度，不宜用「未见明显强化」等模糊描述）；{_SCI} 规则 4（增强 CT/MR 病灶须描述强化方式）",
    "R29-ADVICE-VAGUE": f"{_RCR}（避免 blanket「clinical correlation advised」式空泛建议，应给出具体建议）",
    "R30-COMPARE-DATE": f"{_DB11} 7.5.6（既往有相同或类似检查时应注明对比的具体时间）",
    "R31-IMP-ORDER": f"{_DB11} 7.5.2（多个诊断结论按疾病严重程度降序排列）；{_SCI} 规则 13",
    "R32-OPTION-COUNT": f"{_DB11} 7.5.4(c)（同一病灶可能性诊断不宜超过三个）",
    "R33-STAGING": f"{_DB11} 7.5.5（恶性肿瘤宜给出影像学分期）",
    "R34-DIAG-IN-FINDINGS": f"{_SCI} 规则 12（影像所见段不得使用疾病诊断术语）",
    # ---- 指南/规范类规则（R35–R47，2027-01-02 第二批；已合并到 R28/R4/R38/R22 的旧号不再单列）----
    "R36-SIZE-CONFLICT": f"{_DB11} 7.4.3.6（同一病灶大小测量应一致）；{_RCR}（proofreading）",
    "R38-FORMAT": f"{_SCI} 规则 12（文本与格式规范：不使用重复标点等）；{_DB11} 7.4.3.4（格式准确）；Vosshenrich 2021 Eur Radiol（复制粘贴残留）",
    "R39-POSTOP-SITE": f"{_SCI} 规则 6（仅说明术后复查时须补充解剖部位）；{_DB11} 7.4.1（手术史）",
    "R40-CLINICAL-INFO": "ESR 2011 Good practice for radiological reporting（报告五段：临床资料）；DB11/T 2505—2025 7.2.1（临床诊断/检查目的）",
    "R41-TECH-DESC": f"{_DB11} 7.3（检查技术参数描述）；ESR 2011（技术段应含对比剂与辐射剂量）",
    "R44-RADS": f"{_SCI} 规则 7/8（前列腺 MRI 阳性须 PI-RADS 分级、乳腺阳性须 BI-RADS 分级）；{_NHC_2024} 指标六/七；ACR RADS 词典（BI-RADS 5th / PI-RADS v2.1 / TI-RADS / LI-RADS / Lung-RADS v2022）管理建议",
    "R47-FLEISCHNER": "Fleischner Society 2017（Radiology 2017;284:228-243）肺结节随访指南",
}
