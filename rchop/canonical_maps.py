import re
import unicodedata
from typing import Dict, Iterable, List


def normalize_lookup_key(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    normalized = normalized.replace("-", " ")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


SIDE_EFFECT_CONCEPTS: Dict[str, Dict[str, str]] = {
    "alopecia": {"label_zh": "脱发", "label_en": "alopecia"},
    "fatigue": {"label_zh": "乏力", "label_en": "fatigue"},
    "peripheral_neuropathy": {"label_zh": "周围神经病变", "label_en": "peripheral neuropathy"},
    "abdominal_pain": {"label_zh": "腹痛", "label_en": "abdominal pain"},
    "nausea": {"label_zh": "恶心", "label_en": "nausea"},
    "vomiting": {"label_zh": "呕吐", "label_en": "vomiting"},
    "anorexia": {"label_zh": "食欲不振", "label_en": "loss of appetite"},
    "mucositis": {"label_zh": "口腔黏膜炎", "label_en": "mucositis"},
    "edema": {"label_zh": "水肿", "label_en": "edema"},
    "dyspnea": {"label_zh": "呼吸困难", "label_en": "dyspnea"},
    "tinnitus": {"label_zh": "耳鸣", "label_en": "tinnitus"},
    "bleeding": {"label_zh": "出血", "label_en": "bleeding"},
    "myelosuppression": {"label_zh": "骨髓抑制", "label_en": "myelosuppression"},
    "neutropenia": {"label_zh": "中性粒细胞减少", "label_en": "neutropenia"},
    "thrombocytopenia": {"label_zh": "血小板减少", "label_en": "thrombocytopenia"},
    "anemia": {"label_zh": "贫血", "label_en": "anemia"},
    "blood_count_abnormality": {"label_zh": "血象异常", "label_en": "blood count abnormality"},
    "infection": {"label_zh": "感染", "label_en": "infection"},
    "fungal_infection": {"label_zh": "真菌感染", "label_en": "fungal infection"},
    "bronchitis": {"label_zh": "支气管炎", "label_en": "bronchitis"},
    "cardiotoxicity": {"label_zh": "心脏毒性", "label_en": "cardiotoxicity"},
    "myalgia": {"label_zh": "肌痛", "label_en": "myalgia"},
    "skin_toxicity": {"label_zh": "皮肤毒性", "label_en": "skin toxicity"},
    "allergic_reaction": {"label_zh": "过敏反应", "label_en": "allergic reaction"},
}

_COMMUNITY_SIDE_EFFECT_PATTERNS = [
    ("fungal_infection", ("肺部真菌感染", "真菌感染")),
    ("peripheral_neuropathy", ("周围神经病变", "神经毒性", "麻木", "手脚麻")),
    ("cardiotoxicity", ("心脏毒性", "心功能减退", "心功能下降", "主瓣功能减退", "室间隔膜部瘤形成")),
    ("myelosuppression", ("骨髓抑制",)),
    ("neutropenia", ("中性粒细胞减少", "中性粒低", "白细胞低")),
    ("thrombocytopenia", ("血小板减少",)),
    ("anemia", ("贫血",)),
    ("blood_count_abnormality", ("白细胞计数异常", "血象异常", "实验室检查指标异常")),
    ("bleeding", ("胃出血", "流鼻血", "出血")),
    ("abdominal_pain", ("上腹部疼痛", "肚子疼", "胃疼", "腹痛")),
    ("dyspnea", ("呼吸困难", "气短", "气促", "胸闷")),
    ("tinnitus", ("耳鸣",)),
    ("edema", ("浮肿", "下肢水肿", "水肿")),
    ("mucositis", ("口腔溃疡", "口腔黏膜炎")),
    ("anorexia", ("食欲不振", "食之无味")),
    ("vomiting", ("呕吐",)),
    ("nausea", ("恶心",)),
    ("myalgia", ("全身酸痛", "身上胀痛", "肌痛")),
    ("bronchitis", ("支气管炎",)),
    ("infection", ("细菌感染", "感染")),
    ("fatigue", ("没力气", "乏力", "虚弱", "无力")),
    ("alopecia", ("掉头发", "脱发")),
    ("skin_toxicity", ("皮疹", "皮肤毒性")),
]

_GUIDELINE_SIDE_EFFECT_PATTERNS = [
    ("fungal_infection", ("fungal infection",)),
    ("peripheral_neuropathy", ("peripheral neuropathy", "neuropathy")),
    ("cardiotoxicity", ("cardiac toxicity", "cardiotoxicity", "cardiac monitoring", "impaired cardiac functioning")),
    ("myelosuppression", ("myelosuppression", "hematologic toxicities", "hematologic toxicity")),
    ("neutropenia", ("neutropenia",)),
    ("thrombocytopenia", ("thrombocytopenia",)),
    ("anemia", ("anemia",)),
    ("blood_count_abnormality", ("blood count",)),
    ("bleeding", ("bleeding",)),
    ("abdominal_pain", ("abdominal pain",)),
    ("dyspnea", ("dyspnea",)),
    ("tinnitus", ("tinnitus",)),
    ("edema", ("edema",)),
    ("mucositis", ("mucositis",)),
    ("anorexia", ("loss of appetite", "appetite loss")),
    ("vomiting", ("vomiting",)),
    ("nausea", ("nausea",)),
    ("myalgia", ("myalgia", "body ache")),
    ("bronchitis", ("bronchitis",)),
    ("infection", ("infectious complications", "infection", "infections", "opportunistic infections", "sepsis")),
    ("fatigue", ("fatigue",)),
    ("alopecia", ("alopecia",)),
    ("skin_toxicity", ("skin toxicities", "skin toxicity", "erythema")),
    ("allergic_reaction", ("allergic reactions", "allergic reaction", "hypersensitivity")),
]

LYMPHOMA_TYPE_CONCEPTS: Dict[str, Dict[str, str]] = {
    "dlbcl": {"label_zh": "弥漫大B细胞淋巴瘤", "label_en": "Diffuse large B-cell lymphoma"},
    "pmbcl": {"label_zh": "原发纵隔大B细胞淋巴瘤", "label_en": "Primary mediastinal large B-cell lymphoma"},
    "hgbl": {"label_zh": "高级别B细胞淋巴瘤", "label_en": "High-grade B-cell lymphoma"},
    "follicular_lymphoma": {"label_zh": "滤泡性淋巴瘤", "label_en": "Follicular lymphoma"},
    "fl_grade_3a": {"label_zh": "滤泡性淋巴瘤3A级", "label_en": "Follicular lymphoma grade 3A"},
    "fl_grade_3b": {"label_zh": "滤泡性淋巴瘤3B级", "label_en": "Follicular lymphoma grade 3B"},
    "mzl": {"label_zh": "边缘区淋巴瘤", "label_en": "Marginal zone lymphoma"},
    "malt": {"label_zh": "MALT淋巴瘤", "label_en": "MALT lymphoma"},
    "transformed_mzl_dlbcl": {"label_zh": "边缘区转化弥漫大B", "label_en": "Transformed marginal zone lymphoma to DLBCL"},
    "transformed_malt_dlbcl": {"label_zh": "MALT转化弥漫大B", "label_en": "Transformed MALT lymphoma to DLBCL"},
    "mcl": {"label_zh": "套细胞淋巴瘤", "label_en": "Mantle cell lymphoma"},
    "nlphl": {"label_zh": "结节性淋巴细胞为主霍奇金淋巴瘤", "label_en": "Nodular lymphocyte-predominant Hodgkin lymphoma"},
}

_LYMPHOMA_TYPE_PATTERNS = [
    ("transformed_mzl_dlbcl", ("边缘区转化弥漫大b", "边缘区转大b")),
    ("transformed_malt_dlbcl", ("malt局灶性转大b", "malt转化弥漫大b", "malt转大b")),
    ("fl_grade_3b", ("follicular lymphoma grade 3b", "grade 3b follicular lymphoma", "滤泡性淋巴瘤3b", "滤泡性淋巴瘤3b级", "滤泡性淋巴瘤3B级", "3b滤泡")),
    ("fl_grade_3a", ("follicular lymphoma grade 3a", "grade 3a follicular lymphoma", "滤泡性淋巴瘤3a", "滤泡性淋巴瘤3A级", "3a滤泡")),
    ("pmbcl", ("primary mediastinal large b cell lymphoma", "primary mediastinal large b-cell lymphoma", "pmbcl", "原发纵隔大b细胞淋巴瘤", "原发纵膈大b细胞淋巴瘤", "原发纵膈弥漫大b", "原发纵隔弥漫大b")),
    ("hgbl", ("high grade b cell lymphoma", "high-grade b-cell lymphoma", "hgbl", "高级别b细胞淋巴瘤")),
    ("nlphl", ("nodular lymphocyte predominant hodgkin lymphoma", "nlphl", "结节性淋巴细胞为主霍奇金淋巴瘤")),
    ("mcl", ("mantle cell lymphoma", "mcl", "套细胞淋巴瘤", "套淋")),
    ("malt", ("mucosa associated lymphoid tissue lymphoma", "mucosa-associated lymphoid tissue lymphoma", "malt lymphoma", "malt淋巴瘤")),
    ("mzl", ("marginal zone lymphoma", "mzl", "边缘区淋巴瘤", "边缘区b细胞淋巴瘤")),
    ("follicular_lymphoma", ("follicular lymphoma", "滤泡性淋巴瘤")),
    ("dlbcl", ("diffuse large b cell lymphoma", "diffuse large b-cell lymphoma", "dlbcl", "弥漫大b细胞淋巴瘤", "弥漫大b")),
]


def _find_matches(text: str, pattern_groups: Iterable[tuple[str, Iterable[str]]]) -> Dict[str, str]:
    normalized = normalize_lookup_key(text)
    matches: Dict[str, str] = {}
    for concept_id, patterns in pattern_groups:
        for pattern in patterns:
            normalized_pattern = normalize_lookup_key(pattern)
            if normalized_pattern and normalized_pattern in normalized:
                matches.setdefault(concept_id, pattern)
                break
    return matches


def _suppress_broad_side_effect_matches(matches: Dict[str, str]) -> Dict[str, str]:
    suppressed = dict(matches)
    if "fungal_infection" in suppressed:
        suppressed.pop("infection", None)
    if any(key in suppressed for key in ("neutropenia", "thrombocytopenia", "anemia", "myelosuppression")):
        suppressed.pop("blood_count_abnormality", None)
    return suppressed


def _suppress_broad_lymphoma_matches(matches: Dict[str, str]) -> Dict[str, str]:
    suppressed = dict(matches)
    if "transformed_mzl_dlbcl" in suppressed:
        suppressed.pop("mzl", None)
        suppressed.pop("dlbcl", None)
    if "transformed_malt_dlbcl" in suppressed:
        suppressed.pop("malt", None)
        suppressed.pop("dlbcl", None)
    if "fl_grade_3a" in suppressed or "fl_grade_3b" in suppressed:
        suppressed.pop("follicular_lymphoma", None)
    return suppressed


def find_community_side_effect_concept(text: str) -> str | None:
    matches = _suppress_broad_side_effect_matches(_find_matches(text, _COMMUNITY_SIDE_EFFECT_PATTERNS))
    return next(iter(matches), None)


def find_guideline_side_effect_matches(text: str) -> List[Dict[str, str]]:
    matches = _suppress_broad_side_effect_matches(_find_matches(text, _GUIDELINE_SIDE_EFFECT_PATTERNS))
    return [
        {
            "concept_id": concept_id,
            "matched_text": matched_text,
            "label_zh": SIDE_EFFECT_CONCEPTS[concept_id]["label_zh"],
            "label_en": SIDE_EFFECT_CONCEPTS[concept_id]["label_en"],
        }
        for concept_id, matched_text in matches.items()
    ]


def find_lymphoma_type_matches(text: str) -> List[Dict[str, str]]:
    matches = _suppress_broad_lymphoma_matches(_find_matches(text, _LYMPHOMA_TYPE_PATTERNS))
    return [
        {
            "concept_id": concept_id,
            "matched_text": matched_text,
            "label_zh": LYMPHOMA_TYPE_CONCEPTS[concept_id]["label_zh"],
            "label_en": LYMPHOMA_TYPE_CONCEPTS[concept_id]["label_en"],
        }
        for concept_id, matched_text in matches.items()
    ]
