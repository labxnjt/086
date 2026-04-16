import re
import unicodedata
from typing import Dict, Iterable, List, Literal

ConceptType = Literal["regimen", "lymphoma_type", "side_effect"]


def normalize_lookup_key(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    normalized = normalized.replace("-", " ")
    normalized = normalized.replace("_", " ")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


def _make_concept(
    concept_type: ConceptType,
    slug: str,
    label_zh: str,
    label_en: str,
    aliases_zh: Iterable[str] = (),
    aliases_en: Iterable[str] = (),
    negative_aliases: Iterable[str] = (),
    notes: str = "",
) -> Dict[str, object]:
    concept_id = f"{concept_type}:{slug}"
    return {
        "concept_id": concept_id,
        "concept_type": concept_type,
        "label_zh": label_zh,
        "label_en": label_en,
        "aliases_zh": list(aliases_zh),
        "aliases_en": list(aliases_en),
        "negative_aliases": list(negative_aliases),
        "notes": notes,
    }


REGIMEN_CONCEPTS: Dict[str, Dict[str, object]] = {
    "regimen:r_chop": _make_concept(
        "regimen",
        "r_chop",
        "R-CHOP",
        "R-CHOP",
        aliases_zh=("RCHOP", "R CHOP", "R-CHOP方案", "RCHOP方案"),
        aliases_en=("RCHOP", "R CHOP", "R-CHOP", "RCHOP-21", "R-CHOP-21"),
    )
}

SIDE_EFFECT_CONCEPTS: Dict[str, Dict[str, object]] = {
    "side_effect:myelosuppression": _make_concept(
        "side_effect",
        "myelosuppression",
        "骨髓抑制",
        "myelosuppression / hematologic toxicity",
        aliases_zh=("骨髓抑制", "严重骨髓抑制", "长期骨髓抑制", "骨髓受损", "血细胞减少"),
        aliases_en=("myelosuppression", "hematologic toxicity", "hematologic toxicities"),
    ),
    "side_effect:neutropenia": _make_concept(
        "side_effect",
        "neutropenia",
        "中性粒细胞减少",
        "neutropenia",
        aliases_zh=("中性粒细胞减少", "中性粒细胞低", "中性粒低", "中性粒细胞降低", "中性粒细胞减少症", "白细胞低", "白细胞减少", "白细胞降低", "白细胞下降"),
        aliases_en=("neutropenia",),
    ),
    "side_effect:grade_3_4_neutropenia": _make_concept(
        "side_effect",
        "grade_3_4_neutropenia",
        "3-4级中性粒细胞减少",
        "grade 3-4 neutropenia",
        aliases_zh=("3-4级中性粒细胞减少",),
        aliases_en=("grade 3-4 neutropenia", "grade 3 or 4 neutropenia"),
    ),
    "side_effect:febrile_neutropenia": _make_concept(
        "side_effect",
        "febrile_neutropenia",
        "发热性中性粒细胞减少",
        "febrile neutropenia",
        aliases_zh=("发热性中性粒细胞减少", "粒缺感染"),
        aliases_en=("febrile neutropenia",),
    ),
    "side_effect:thrombocytopenia": _make_concept(
        "side_effect",
        "thrombocytopenia",
        "血小板减少",
        "thrombocytopenia",
        aliases_zh=("血小板减少", "血小板降低", "血小板很低", "血小板极低", "血小板起不来"),
        aliases_en=("thrombocytopenia",),
    ),
    "side_effect:anemia": _make_concept(
        "side_effect",
        "anemia",
        "贫血",
        "anemia",
        aliases_zh=("贫血", "轻微贫血", "中度贫血", "严重贫血"),
        aliases_en=("anemia",),
    ),
    "side_effect:infection": _make_concept(
        "side_effect",
        "infection",
        "感染",
        "infection / infectious complications",
        aliases_zh=("感染", "细菌感染"),
        aliases_en=("infection", "infections", "infectious complications"),
    ),
    "side_effect:sepsis": _make_concept(
        "side_effect",
        "sepsis",
        "脓毒症/败血症",
        "sepsis",
        aliases_zh=("败血症", "脓毒症", "感染性休克"),
        aliases_en=("sepsis", "fatal sepsis"),
    ),
    "side_effect:pulmonary_infection": _make_concept(
        "side_effect",
        "pulmonary_infection",
        "肺部感染/肺炎",
        "pulmonary infection / pneumonia",
        aliases_zh=("肺部感染", "肺炎", "肺炎感染", "严重肺炎", "感染甲流肺炎", "白肺"),
        aliases_en=("pulmonary infection", "pneumonia"),
    ),
    "side_effect:interstitial_pneumonia": _make_concept(
        "side_effect",
        "interstitial_pneumonia",
        "间质性肺炎",
        "interstitial pneumonia",
        aliases_zh=("间质性肺炎", "肺部间质改变", "肺损伤"),
        aliases_en=("interstitial pneumonia",),
    ),
    "side_effect:pcp": _make_concept(
        "side_effect",
        "pcp",
        "卡氏肺孢子虫肺炎",
        "Pneumocystis pneumonia",
        aliases_zh=("卡肺", "肺克"),
        aliases_en=("pneumocystis pneumonia", "pcp"),
    ),
    "side_effect:fungal_infection": _make_concept(
        "side_effect",
        "fungal_infection",
        "真菌感染",
        "fungal infection",
        aliases_zh=("真菌感染", "曲霉菌感染"),
        aliases_en=("fungal infection",),
    ),
    "side_effect:pulmonary_fungal_infection": _make_concept(
        "side_effect",
        "pulmonary_fungal_infection",
        "肺部真菌感染",
        "pulmonary fungal infection",
        aliases_zh=("肺部真菌感染", "肺部真菌严重感染"),
        aliases_en=("pulmonary fungal infection",),
    ),
    "side_effect:bronchitis": _make_concept(
        "side_effect",
        "bronchitis",
        "支气管炎",
        "bronchitis",
        aliases_zh=("支气管炎",),
        aliases_en=("bronchitis",),
    ),
    "side_effect:peripheral_neuropathy": _make_concept(
        "side_effect",
        "peripheral_neuropathy",
        "周围神经病变",
        "peripheral neuropathy",
        aliases_zh=("周围神经病变", "神经毒性", "手麻", "脚麻", "手脚麻", "右半身间断性麻木"),
        aliases_en=("peripheral neuropathy", "neuropathy"),
    ),
    "side_effect:cardiotoxicity": _make_concept(
        "side_effect",
        "cardiotoxicity",
        "心脏毒性",
        "cardiotoxicity",
        aliases_zh=("心脏毒性", "心脏副作用", "心衰", "房颤", "心脏痛", "心脏绞痛", "心源性休克"),
        aliases_en=("cardiotoxicity", "cardiac toxicity", "impaired cardiac functioning"),
    ),
    "side_effect:fatigue": _make_concept(
        "side_effect",
        "fatigue",
        "乏力",
        "fatigue",
        aliases_zh=("乏力", "疲乏", "身体乏力", "浑身没劲", "没力气", "无力", "虚弱"),
        aliases_en=("fatigue",),
    ),
    "side_effect:alopecia": _make_concept(
        "side_effect",
        "alopecia",
        "脱发",
        "alopecia",
        aliases_zh=("脱发", "掉头发", "掉光头发"),
        aliases_en=("alopecia",),
    ),
    "side_effect:anorexia": _make_concept(
        "side_effect",
        "anorexia",
        "食欲不振",
        "loss of appetite",
        aliases_zh=("食欲不振", "食欲减退", "食之无味", "胃口不佳", "胃口变差"),
        aliases_en=("loss of appetite", "appetite loss"),
    ),
    "side_effect:nausea": _make_concept(
        "side_effect",
        "nausea",
        "恶心",
        "nausea",
        aliases_zh=("恶心",),
        aliases_en=("nausea",),
    ),
    "side_effect:vomiting": _make_concept(
        "side_effect",
        "vomiting",
        "呕吐",
        "vomiting",
        aliases_zh=("呕吐",),
        aliases_en=("vomiting",),
    ),
    "side_effect:mucositis": _make_concept(
        "side_effect",
        "mucositis",
        "口腔黏膜炎/口腔溃疡",
        "mucositis",
        aliases_zh=("口腔溃疡", "口腔黏膜炎", "满口溃疡", "溃疡", "口腔红肿", "口腔痛", "喉咙疼", "粘膜破损"),
        aliases_en=("mucositis",),
    ),
    "side_effect:edema": _make_concept(
        "side_effect",
        "edema",
        "水肿",
        "edema",
        aliases_zh=("水肿", "下肢水肿", "脚肿", "全身浮肿", "胸腔积液"),
        aliases_en=("edema",),
    ),
    "side_effect:dyspnea": _make_concept(
        "side_effect",
        "dyspnea",
        "呼吸困难",
        "dyspnea",
        aliases_zh=("呼吸困难", "喘不上气", "气促", "气短", "胸闷"),
        aliases_en=("dyspnea",),
    ),
    "side_effect:tinnitus": _make_concept(
        "side_effect",
        "tinnitus",
        "耳鸣",
        "tinnitus",
        aliases_zh=("耳鸣",),
        aliases_en=("tinnitus",),
    ),
    "side_effect:abdominal_pain": _make_concept(
        "side_effect",
        "abdominal_pain",
        "腹痛",
        "abdominal pain",
        aliases_zh=("腹痛", "肚子疼", "胃疼", "胃部不适", "上腹部偶发疼痛", "腹胀", "隐痛感"),
        aliases_en=("abdominal pain",),
    ),
    "side_effect:diarrhea": _make_concept(
        "side_effect",
        "diarrhea",
        "腹泻",
        "diarrhea",
        aliases_zh=("腹泻", "拉肚子", "拉稀"),
        aliases_en=("diarrhea",),
    ),
    "side_effect:bleeding": _make_concept(
        "side_effect",
        "bleeding",
        "出血",
        "bleeding",
        aliases_zh=("出血", "流鼻血", "胃出血", "肠出血"),
        aliases_en=("bleeding",),
    ),
    "side_effect:myalgia": _make_concept(
        "side_effect",
        "myalgia",
        "肌痛/酸痛",
        "myalgia",
        aliases_zh=("全身酸痛", "身上胀痛", "腿酸疼", "腿疼", "腿痛", "小腿酸胀发紧", "小腿间断性疼", "腿部胀痛"),
        aliases_en=("myalgia", "body ache"),
    ),
    "side_effect:skin_toxicity": _make_concept(
        "side_effect",
        "skin_toxicity",
        "皮肤毒性/皮疹",
        "skin toxicity / rash",
        aliases_zh=("皮疹", "皮肤瘙痒", "大红包"),
        aliases_en=("skin toxicity", "skin toxicities", "erythema", "rash"),
    ),
    "side_effect:allergic_reaction": _make_concept(
        "side_effect",
        "allergic_reaction",
        "过敏反应",
        "allergic reaction",
        aliases_zh=("利妥昔单抗反应", "红药水反应", "身上过敏痒", "药物反应"),
        aliases_en=("allergic reaction", "allergic reactions", "hypersensitivity"),
    ),
    "side_effect:pancreatitis": _make_concept(
        "side_effect",
        "pancreatitis",
        "胰腺炎",
        "pancreatitis",
        aliases_zh=("胰腺炎",),
        aliases_en=("pancreatitis",),
    ),
    "side_effect:kidney_dysfunction": _make_concept(
        "side_effect",
        "kidney_dysfunction",
        "肾功能异常",
        "kidney dysfunction",
        aliases_zh=("肌酐升高", "肌酐高", "肾功能出现问题", "肾功能问题", "肾小球过滤率降低"),
        aliases_en=("kidney dysfunction", "renal dysfunction", "creatinine increase"),
    ),
    "side_effect:hypotension": _make_concept(
        "side_effect",
        "hypotension",
        "低血压",
        "hypotension",
        aliases_zh=("低血压",),
        aliases_en=("hypotension",),
    ),
    "side_effect:fever": _make_concept(
        "side_effect",
        "fever",
        "发热",
        "fever",
        aliases_zh=("发烧", "高烧"),
        aliases_en=("fever",),
    ),
    "side_effect:treatment_related_death": _make_concept(
        "side_effect",
        "treatment_related_death",
        "治疗相关死亡",
        "treatment-related death",
        aliases_zh=("治疗相关死亡",),
        aliases_en=("treatment-related death", "treatment-related deaths"),
    ),
    "side_effect:economic_toxicity": _make_concept(
        "side_effect",
        "economic_toxicity",
        "经济毒性",
        "financial toxicity",
        aliases_zh=("经济毒性",),
        aliases_en=("financial toxicity", "economic toxicity"),
    ),
}

LYMPHOMA_TYPE_CONCEPTS: Dict[str, Dict[str, object]] = {
    "lymphoma_type:dlbcl": _make_concept(
        "lymphoma_type",
        "dlbcl",
        "弥漫大B细胞淋巴瘤",
        "Diffuse large B-cell lymphoma",
        aliases_zh=("弥漫大B细胞淋巴瘤", "弥漫大B淋巴瘤", "弥漫大b淋巴瘤", "弥漫大b细胞淋巴瘤", "弥漫性大B细胞淋巴瘤", "弥漫性大B淋巴瘤", "大B细胞淋巴瘤", "大B淋巴瘤", "弥漫大B细胞性淋巴瘤", "DLBCL"),
        aliases_en=("diffuse large b cell lymphoma", "diffuse large b-cell lymphoma", "dlbcl"),
        negative_aliases=("原发纵隔", "原发纵膈", "乳腺", "睾丸", "胃", "双打击", "三打击", "双表达", "non gcb", "non-gcb", "gcb", "abc", "ebv", "血管内", "皮肤", "leg type", "滤泡", "边缘区转化"),
    ),
    "lymphoma_type:primary_mediastinal_b_cell_lymphoma": _make_concept(
        "lymphoma_type",
        "primary_mediastinal_b_cell_lymphoma",
        "原发纵隔大B细胞淋巴瘤",
        "Primary mediastinal B-cell lymphoma",
        aliases_zh=("原发纵隔大B细胞淋巴瘤", "原发纵膈大B细胞淋巴瘤", "原发纵隔大B", "原发纵膈大B", "原发纵膈弥漫大B淋巴瘤", "原发纵膈弥漫大b细胞淋巴瘤", "原发纵隔弥漫大B淋巴瘤", "原发纵隔弥漫大b", "原发纵膈", "原发纵隔"),
        aliases_en=("primary mediastinal b cell lymphoma", "primary mediastinal b-cell lymphoma", "pmbl", "pmbcl"),
    ),
    "lymphoma_type:mediastinal_gray_zone_lymphoma": _make_concept(
        "lymphoma_type",
        "mediastinal_gray_zone_lymphoma",
        "纵隔灰区淋巴瘤",
        "Mediastinal gray zone lymphoma",
        aliases_zh=("纵隔灰区淋巴瘤", "弥漫大B与霍奇金结节硬化组合型淋巴瘤", "霍奇金结节硬化组合型淋巴瘤", "组合型淋巴瘤"),
        aliases_en=("mediastinal gray zone lymphoma",),
    ),
    "lymphoma_type:follicular_lymphoma": _make_concept(
        "lymphoma_type",
        "follicular_lymphoma",
        "滤泡性淋巴瘤",
        "Follicular lymphoma",
        aliases_zh=("滤泡淋巴瘤", "滤泡性淋巴瘤", "滤泡型淋巴瘤", "滤泡"),
        aliases_en=("follicular lymphoma", "fl"),
        negative_aliases=("3a", "3b", "3 a", "3 b", "高级别", "grade 3"),
    ),
    "lymphoma_type:follicular_lymphoma_grade_3a": _make_concept(
        "lymphoma_type",
        "follicular_lymphoma_grade_3a",
        "滤泡性淋巴瘤3A",
        "Follicular lymphoma grade 3A",
        aliases_zh=("滤泡3A", "滤泡3a", "滤泡性淋巴瘤3A", "滤泡性淋巴瘤3a", "滤泡淋巴瘤3A期", "滤泡淋巴瘤3A级"),
        aliases_en=("follicular lymphoma grade 3a", "grade 3a follicular lymphoma", "fl3a"),
    ),
    "lymphoma_type:follicular_large_b_cell_lymphoma": _make_concept(
        "lymphoma_type",
        "follicular_large_b_cell_lymphoma",
        "滤泡大B细胞淋巴瘤/FL3B",
        "Follicular large B-cell lymphoma",
        aliases_zh=("滤泡3B", "滤泡3b", "滤泡性淋巴瘤3B", "滤泡性淋巴瘤3b", "滤泡性淋巴瘤(3B级)", "滤泡3B级", "滤泡3b期", "滤泡3B四期", "滤泡3B级四期", "滤泡伴大b", "滤泡转大B", "滤泡转弥漫大B"),
        aliases_en=("follicular large b-cell lymphoma", "follicular lymphoma grade 3b", "grade 3b follicular lymphoma", "fl3b"),
    ),
    "lymphoma_type:pediatric_type_follicular_lymphoma": _make_concept(
        "lymphoma_type",
        "pediatric_type_follicular_lymphoma",
        "儿童型滤泡淋巴瘤",
        "Pediatric-type follicular lymphoma",
        aliases_zh=("儿童型滤泡淋巴瘤",),
        aliases_en=("pediatric-type follicular lymphoma",),
    ),
    "lymphoma_type:mantle_cell_lymphoma": _make_concept(
        "lymphoma_type",
        "mantle_cell_lymphoma",
        "套细胞淋巴瘤",
        "Mantle cell lymphoma",
        aliases_zh=("套细胞淋巴瘤", "套淋", "套淋巴瘤", "套性淋巴瘤"),
        aliases_en=("mantle cell lymphoma", "mantle-cell lymphoma", "mcl"),
        negative_aliases=("经典", "tp53"),
    ),
    "lymphoma_type:classical_mcl": _make_concept(
        "lymphoma_type",
        "classical_mcl",
        "经典套细胞淋巴瘤",
        "Classical mantle cell lymphoma",
        aliases_zh=("经典套", "经典套细胞淋巴瘤"),
        aliases_en=("classical mcl", "classical mantle cell lymphoma"),
    ),
    "lymphoma_type:tp53_mutated_classical_mcl": _make_concept(
        "lymphoma_type",
        "tp53_mutated_classical_mcl",
        "TP53突变经典套细胞淋巴瘤",
        "TP53-mutated classical mantle cell lymphoma",
        aliases_zh=("tp53突变经典套", "tp53突变套细胞淋巴瘤"),
        aliases_en=("tp53 mutated classical mcl", "tp53-mutated classical mcl"),
    ),
    "lymphoma_type:marginal_zone_lymphoma": _make_concept(
        "lymphoma_type",
        "marginal_zone_lymphoma",
        "边缘区淋巴瘤",
        "Marginal zone lymphoma",
        aliases_zh=("边缘区淋巴瘤", "边缘区B细胞淋巴瘤", "脾边缘区淋巴瘤"),
        aliases_en=("marginal zone lymphoma", "mzl"),
        negative_aliases=("转化",),
    ),
    "lymphoma_type:malt_lymphoma": _make_concept(
        "lymphoma_type",
        "malt_lymphoma",
        "MALT淋巴瘤",
        "MALT lymphoma",
        aliases_zh=("MALT淋巴瘤", "malt淋巴瘤", "胃malt淋巴瘤", "边缘区B细胞淋巴瘤(MALT型)", "MATL淋巴瘤", "matl淋巴瘤"),
        aliases_en=("malt lymphoma", "mucosa-associated lymphoid tissue lymphoma"),
    ),
    "lymphoma_type:transformed_mzl": _make_concept(
        "lymphoma_type",
        "transformed_mzl",
        "转化性边缘区淋巴瘤",
        "Transformed marginal zone lymphoma",
        aliases_zh=("边缘区转化弥漫大B", "边缘区转化的大B细胞淋巴瘤", "边缘区转化的大b"),
        aliases_en=("transformed mzl", "transformed marginal zone lymphoma"),
    ),
    "lymphoma_type:transformed_lymphoma": _make_concept(
        "lymphoma_type",
        "transformed_lymphoma",
        "转化性淋巴瘤",
        "Transformed lymphoma",
        aliases_zh=("转化型", "惰性转大B", "richter转化"),
        aliases_en=("transformed lymphoma",),
    ),
    "lymphoma_type:indolent_lymphoma": _make_concept(
        "lymphoma_type",
        "indolent_lymphoma",
        "惰性淋巴瘤",
        "Indolent lymphoma",
        aliases_zh=("惰性淋巴瘤", "惰性非霍奇金淋巴瘤", "低级别滤泡淋巴瘤"),
        aliases_en=("indolent lymphoma",),
    ),
    "lymphoma_type:hgbl_nos": _make_concept(
        "lymphoma_type",
        "hgbl_nos",
        "高级别B细胞淋巴瘤非特指型",
        "HGBL-NOS",
        aliases_zh=("高级别B细胞淋巴瘤非特指型", "高级别b nos", "高级别b淋巴瘤", "高级别B细胞淋巴瘤"),
        aliases_en=("hgbl-nos", "high-grade b-cell lymphoma, nos", "high grade b cell lymphoma nos"),
    ),
    "lymphoma_type:hgbl_myc_bcl6": _make_concept(
        "lymphoma_type",
        "hgbl_myc_bcl6",
        "HGBL伴MYC和BCL6重排",
        "HGBL with MYC and BCL6 rearrangements",
        aliases_zh=("myc bcl6重排高级别b", "myc和bcl6重排高级别b"),
        aliases_en=("hgbl with myc and bcl6 rearrangements",),
    ),
    "lymphoma_type:hgbl_myc_bcl2_bcl6": _make_concept(
        "lymphoma_type",
        "hgbl_myc_bcl2_bcl6",
        "双/三打击高级别B细胞淋巴瘤",
        "HGBL with MYC and BCL2 and/or BCL6 rearrangements",
        aliases_zh=("双打击淋巴瘤", "双打击", "双打击弥漫大B", "大b双打击淋巴瘤", "弥漫大b双打击淋巴瘤", "双打击双表达", "三打击淋巴瘤", "三打击", "三打击弥漫大B", "高级别双打击淋巴瘤"),
        aliases_en=("dlbcl/hgbl with myc and bcl2 rearrangements", "hgbl with translocations of myc and bcl2 and/or bcl6", "double-hit lymphoma", "triple-hit lymphoma"),
    ),
    "lymphoma_type:plasmablastic_lymphoma": _make_concept(
        "lymphoma_type",
        "plasmablastic_lymphoma",
        "浆母细胞淋巴瘤",
        "Plasmablastic lymphoma",
        aliases_zh=("浆母细胞淋巴瘤",),
        aliases_en=("plasmablastic lymphoma",),
    ),
    "lymphoma_type:b_cell_ptld": _make_concept(
        "lymphoma_type",
        "b_cell_ptld",
        "B细胞PTLD",
        "B-cell PTLD",
        aliases_zh=("b细胞ptld",),
        aliases_en=("b-cell ptld",),
    ),
    "lymphoma_type:ptld": _make_concept(
        "lymphoma_type",
        "ptld",
        "移植后淋巴增殖性疾病",
        "Post-transplant lymphoproliferative disorder",
        aliases_zh=("ptld", "移植后淋巴增殖性疾病"),
        aliases_en=("ptld", "post-transplant lymphoproliferative disorder"),
        negative_aliases=("high risk", "very high risk", "b-cell"),
    ),
    "lymphoma_type:high_risk_ptld": _make_concept(
        "lymphoma_type",
        "high_risk_ptld",
        "高风险PTLD",
        "High-risk PTLD",
        aliases_zh=("高风险ptld",),
        aliases_en=("high-risk ptld", "high risk ptld"),
    ),
    "lymphoma_type:very_high_risk_ptld": _make_concept(
        "lymphoma_type",
        "very_high_risk_ptld",
        "极高风险PTLD",
        "Very-high-risk PTLD",
        aliases_zh=("极高风险ptld",),
        aliases_en=("very-high-risk ptld", "very high risk ptld"),
    ),
    "lymphoma_type:primary_cutaneous_dlbcl_leg_type": _make_concept(
        "lymphoma_type",
        "primary_cutaneous_dlbcl_leg_type",
        "原发皮肤弥漫大B细胞淋巴瘤腿型",
        "Primary cutaneous DLBCL, leg type",
        aliases_zh=("原发皮肤弥漫大B细胞淋巴瘤腿型",),
        aliases_en=("primary cutaneous dlbcl, leg type", "primary cutaneous dlbcl leg type"),
    ),
    "lymphoma_type:stage_ie_dlbcl_breast": _make_concept(
        "lymphoma_type",
        "stage_ie_dlbcl_breast",
        "乳腺DLBCL IE期",
        "Stage IE DLBCL of the breast",
        aliases_zh=("乳腺dlbcl", "高侵袭乳腺弥漫b细胞淋巴瘤", "高侵袭乳腺淋巴瘤"),
        aliases_en=("stage ie dlbcl of the breast",),
    ),
    "lymphoma_type:primary_testicular_dlbcl": _make_concept(
        "lymphoma_type",
        "primary_testicular_dlbcl",
        "原发睾丸DLBCL",
        "Primary testicular DLBCL",
        aliases_zh=("原发睾丸弥漫大B细胞淋巴瘤", "原发睾丸弥漫大b细胞淋巴瘤", "睾丸弥漫大B", "原发睾丸弥漫型大B淋巴瘤"),
        aliases_en=("primary testicular dlbcl",),
    ),
    "lymphoma_type:ebv_positive_dlbcl": _make_concept(
        "lymphoma_type",
        "ebv_positive_dlbcl",
        "EBV阳性DLBCL",
        "EBV-positive DLBCL",
        aliases_zh=("EBV阳性弥漫大B细胞淋巴瘤", "EBV大B"),
        aliases_en=("ebv+dlbcl", "ebv positive dlbcl", "ebv-positive dlbcl"),
    ),
    "lymphoma_type:irf4_rearranged_large_b_cell_lymphoma": _make_concept(
        "lymphoma_type",
        "irf4_rearranged_large_b_cell_lymphoma",
        "IRF4重排大B细胞淋巴瘤",
        "Large B-cell lymphoma with IRF4 rearrangement",
        aliases_zh=("IRF4重排伴大B细胞淋巴瘤", "IRF4重排伴大b"),
        aliases_en=("large b-cell lymphoma with irf4 rearrangement",),
    ),
    "lymphoma_type:intravascular_large_b_cell_lymphoma": _make_concept(
        "lymphoma_type",
        "intravascular_large_b_cell_lymphoma",
        "血管内大B细胞淋巴瘤",
        "Intravascular large B-cell lymphoma",
        aliases_zh=("血管内大B细胞淋巴瘤", "血管内大B淋巴瘤"),
        aliases_en=("intravascular large b-cell lymphoma",),
    ),
    "lymphoma_type:gcb_dlbcl": _make_concept(
        "lymphoma_type",
        "gcb_dlbcl",
        "GCB型DLBCL",
        "GCB-type DLBCL",
        aliases_zh=("GCB型", "gcb型", "生发中心型", "生发中心", "DLBCL-生发中心亚型", "弥漫大B细胞淋巴瘤GCB型", "弥漫大B生发中心来源"),
        aliases_en=("gcb dlbcl",),
    ),
    "lymphoma_type:non_gcb_dlbcl": _make_concept(
        "lymphoma_type",
        "non_gcb_dlbcl",
        "非GCB型DLBCL",
        "Non-GCB DLBCL",
        aliases_zh=("非生发中心型", "非生发中心", "non-GCB亚型", "non-GCB", "non-gcb", "弥漫大B非生发中心", "弥漫大B非生发中心亚型", "弥漫大B细胞淋巴瘤(Non-GCB)", "非生发中心型弥漫大B", "非生发中心弥漫大B细胞淋巴瘤"),
        aliases_en=("non-gcb dlbcl", "non gcb dlbcl"),
    ),
    "lymphoma_type:abc_dlbcl": _make_concept(
        "lymphoma_type",
        "abc_dlbcl",
        "ABC型DLBCL",
        "ABC-type DLBCL",
        aliases_zh=("ABC型DLBCL",),
        aliases_en=("abc dlbcl",),
    ),
    "lymphoma_type:double_expressor_dlbcl": _make_concept(
        "lymphoma_type",
        "double_expressor_dlbcl",
        "双表达DLBCL",
        "Double-expressor DLBCL",
        aliases_zh=("双表达", "双表达大B", "双表达大B细胞淋巴瘤", "弥漫大B双表达", "弥漫大B细胞淋巴瘤双表达型"),
        aliases_en=("double expressor dlbcl",),
    ),
    "lymphoma_type:aggressive_b_cell_lymphoma": _make_concept(
        "lymphoma_type",
        "aggressive_b_cell_lymphoma",
        "侵袭性B细胞淋巴瘤",
        "Aggressive B-cell lymphoma",
        aliases_zh=("侵袭性B细胞淋巴瘤", "侵袭击性B细胞淋巴瘤", "高级别淋巴瘤", "高级B淋巴瘤"),
        aliases_en=("aggressive b-cell lymphoma",),
    ),
    "lymphoma_type:burkitt_lymphoma": _make_concept(
        "lymphoma_type",
        "burkitt_lymphoma",
        "伯基特淋巴瘤",
        "Burkitt lymphoma",
        aliases_zh=("伯基特", "伯基特淋巴瘤"),
        aliases_en=("burkitt lymphoma",),
    ),
}

CONCEPT_TABLES: Dict[ConceptType, Dict[str, Dict[str, object]]] = {
    "regimen": REGIMEN_CONCEPTS,
    "lymphoma_type": LYMPHOMA_TYPE_CONCEPTS,
    "side_effect": SIDE_EFFECT_CONCEPTS,
}

BROADER_SUPPRESSIONS: Dict[str, set[str]] = {
    "side_effect:infection": {"side_effect:sepsis", "side_effect:pulmonary_infection", "side_effect:interstitial_pneumonia", "side_effect:fungal_infection", "side_effect:pulmonary_fungal_infection", "side_effect:bronchitis", "side_effect:pcp"},
    "side_effect:fungal_infection": {"side_effect:pulmonary_fungal_infection"},
    "side_effect:neutropenia": {"side_effect:grade_3_4_neutropenia", "side_effect:febrile_neutropenia"},
    "side_effect:myelosuppression": {"side_effect:neutropenia", "side_effect:grade_3_4_neutropenia", "side_effect:febrile_neutropenia", "side_effect:thrombocytopenia", "side_effect:anemia"},
    "lymphoma_type:dlbcl": {"lymphoma_type:primary_mediastinal_b_cell_lymphoma", "lymphoma_type:primary_cutaneous_dlbcl_leg_type", "lymphoma_type:stage_ie_dlbcl_breast", "lymphoma_type:primary_testicular_dlbcl", "lymphoma_type:ebv_positive_dlbcl", "lymphoma_type:irf4_rearranged_large_b_cell_lymphoma", "lymphoma_type:intravascular_large_b_cell_lymphoma", "lymphoma_type:gcb_dlbcl", "lymphoma_type:non_gcb_dlbcl", "lymphoma_type:abc_dlbcl", "lymphoma_type:double_expressor_dlbcl", "lymphoma_type:hgbl_myc_bcl2_bcl6"},
    "lymphoma_type:follicular_lymphoma": {"lymphoma_type:follicular_lymphoma_grade_3a", "lymphoma_type:follicular_large_b_cell_lymphoma", "lymphoma_type:pediatric_type_follicular_lymphoma"},
    "lymphoma_type:mantle_cell_lymphoma": {"lymphoma_type:classical_mcl", "lymphoma_type:tp53_mutated_classical_mcl"},
    "lymphoma_type:ptld": {"lymphoma_type:b_cell_ptld", "lymphoma_type:high_risk_ptld", "lymphoma_type:very_high_risk_ptld"},
    "lymphoma_type:marginal_zone_lymphoma": {"lymphoma_type:transformed_mzl"},
}


def _iter_alias_entries(concept: Dict[str, object]) -> Iterable[Dict[str, str]]:
    yield {"alias": str(concept["label_zh"]), "lang": "zh"}
    yield {"alias": str(concept["label_en"]), "lang": "en"}
    for alias in concept.get("aliases_zh", []):
        yield {"alias": str(alias), "lang": "zh"}
    for alias in concept.get("aliases_en", []):
        yield {"alias": str(alias), "lang": "en"}


def _is_short_ascii_token(text: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9 ]{1,6}", text))


def _contains_alias(normalized_text: str, normalized_alias: str) -> bool:
    if not normalized_alias:
        return False
    if _is_short_ascii_token(normalized_alias):
        tokens = normalized_text.split()
        alias_tokens = normalized_alias.split()
        if len(alias_tokens) == 1:
            return normalized_alias in tokens
        for start in range(0, len(tokens) - len(alias_tokens) + 1):
            if tokens[start : start + len(alias_tokens)] == alias_tokens:
                return True
        return False
    return normalized_alias in normalized_text


def _match_score(normalized_text: str, normalized_alias: str, source: str, alias_lang: str) -> int:
    if not normalized_text or not normalized_alias:
        return 0
    source_bonus = 6 if source == "community" and alias_lang == "zh" else 0
    source_bonus += 6 if source == "guideline" and alias_lang == "en" else 0
    if normalized_text == normalized_alias:
        return 1000 + len(normalized_alias) + source_bonus
    if _contains_alias(normalized_text, normalized_alias):
        return 700 + len(normalized_alias) + source_bonus
    return 0


def _has_negative_alias(normalized_text: str, concept: Dict[str, object]) -> bool:
    for negative_alias in concept.get("negative_aliases", []):
        normalized_negative = normalize_lookup_key(str(negative_alias))
        if normalized_negative and _contains_alias(normalized_text, normalized_negative):
            return True
    return False


def _suppress_broad_candidates(candidates: List[Dict[str, object]]) -> List[Dict[str, object]]:
    candidate_ids = {str(item["concept_id"]) for item in candidates}
    suppressed_ids = set()
    for broad_id, specific_ids in BROADER_SUPPRESSIONS.items():
        if broad_id in candidate_ids and candidate_ids.intersection(specific_ids):
            suppressed_ids.add(broad_id)
    return [item for item in candidates if str(item["concept_id"]) not in suppressed_ids]


def get_concept_definition(concept_type: ConceptType, concept_id: str) -> Dict[str, object] | None:
    return CONCEPT_TABLES.get(concept_type, {}).get(concept_id)


def resolve_concept_candidates(text: str, concept_type: ConceptType, source: str = "any") -> List[Dict[str, object]]:
    normalized_text = normalize_lookup_key(text)
    if not normalized_text:
        return []

    candidates: List[Dict[str, object]] = []
    for concept in CONCEPT_TABLES[concept_type].values():
        if _has_negative_alias(normalized_text, concept):
            continue

        best_score = 0
        matched_alias = ""
        matched_lang = ""
        for alias_entry in _iter_alias_entries(concept):
            alias = alias_entry["alias"]
            alias_lang = alias_entry["lang"]
            normalized_alias = normalize_lookup_key(alias)
            score = _match_score(normalized_text, normalized_alias, source, alias_lang)
            if score > best_score:
                best_score = score
                matched_alias = alias
                matched_lang = alias_lang

        if best_score <= 0:
            continue

        candidates.append(
            {
                "concept_id": str(concept["concept_id"]),
                "concept_type": concept_type,
                "label_zh": str(concept["label_zh"]),
                "label_en": str(concept["label_en"]),
                "matched_alias": matched_alias,
                "matched_lang": matched_lang,
                "score": best_score,
                "notes": str(concept.get("notes", "")),
            }
        )

    candidates.sort(key=lambda item: (-int(item["score"]), -len(str(item["matched_alias"])), str(item["concept_id"])))
    return _suppress_broad_candidates(candidates)


def select_best_concept(text: str, concept_type: ConceptType, source: str = "any") -> Dict[str, object] | None:
    candidates = resolve_concept_candidates(text, concept_type=concept_type, source=source)
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    best = candidates[0]
    second = candidates[1]
    if int(best["score"]) >= int(second["score"]) + 120:
        return best
    if str(best["matched_alias"]) == str(text).strip():
        return best
    return None


def format_concept_matches(text: str, concept_type: ConceptType, source: str = "any") -> List[Dict[str, object]]:
    return resolve_concept_candidates(text, concept_type=concept_type, source=source)


def find_community_side_effect_concept(text: str) -> str | None:
    concept = select_best_concept(text, concept_type="side_effect", source="community")
    return str(concept["concept_id"]) if concept else None


def find_guideline_side_effect_matches(text: str) -> List[Dict[str, object]]:
    return format_concept_matches(text, concept_type="side_effect", source="guideline")


def find_lymphoma_type_matches(text: str) -> List[Dict[str, object]]:
    return format_concept_matches(text, concept_type="lymphoma_type", source="any")
