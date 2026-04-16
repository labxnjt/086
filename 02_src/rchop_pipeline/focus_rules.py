import re
import unicodedata
from typing import Iterable, List, Tuple

RCHOP_CANONICAL = "R-CHOP"

CANONICAL_PREDICATES: Tuple[str, ...] = (
    "治疗方案",
    "出现副作用",
)

_RCHOP_ALIAS_RE = re.compile(r"(?i)\b\d*\s*r\s*[- ]?\s*chop(?:-\d+)?\b")
_RCHOP_ALIAS_SUBSTR_RE = re.compile(r"(?i)\d*\s*r\s*[- ]?\s*chop(?:-\d+)?")

_ENTITY_ALIAS_MAP = {
    "美罗华": "利妥昔单抗",
    "利妥昔": "利妥昔单抗",
    "阿霉素": "多柔比星",
    "羟基柔红霉素": "多柔比星",
    "长春花碱": "长春新碱",
    "长春地辛": "长春新碱",
    "强的松": "泼尼松",
    "弥漫大b": "弥漫大B细胞淋巴瘤",
    "弥漫大B": "弥漫大B细胞淋巴瘤",
    "大b": "大B细胞淋巴瘤",
}

_PREDICATE_ALIAS_MAP = {
    "治疗": "治疗方案",
    "接受治疗": "治疗方案",
    "使用方案": "治疗方案",
    "初治方式": "治疗方案",
    "初始方案": "治疗方案",
    "方案": "治疗方案",
    "副作用": "出现副作用",
    "不良反应": "出现副作用",
    "毒性反应": "出现副作用",
    "毒副作用": "出现副作用",
}

GENERIC_ENTITY_BLACKLIST = {
    "方案",
    "治疗",
    "化疗",
    "副作用",
    "不良反应",
    "症状",
    "结果",
    "疗效",
    "药物",
}

SIDE_EFFECT_ENTITY_BLACKLIST = {
    RCHOP_CANONICAL,
    "治疗效果不佳",
    "疗效结果: 治疗效果不佳",
    "完全代谢缓解",
    "中枢神经系统预防",
    "大量挂水",
    "蓝药水",
    "CD34",
    "TP53变异",
}

_NON_SIDE_EFFECT_PATTERNS = (
    "淋巴瘤",
    "评分",
    "分期",
    "方案",
    "治疗",
    "疗效",
    "PFS",
    "OS",
    "CR",
    "PR",
    "SUV",
    "TP53",
    "CD34",
    "预防",
    "移植",
    "放疗",
    "复发",
    "进展",
    "基因",
    "病理",
    "检查",
)


def _fold_text(text: str) -> str:
    folded = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    return " ".join(folded.split())


def _strip_regimen_suffix(text: str) -> str:
    stripped = unicodedata.normalize("NFKC", str(text or "")).strip()
    stripped = re.sub(r"(方案|治疗|化疗|疗程)$", "", stripped, flags=re.IGNORECASE)
    return stripped.strip()


def contains_rchop_alias(text: str) -> bool:
    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return False
    return bool(_RCHOP_ALIAS_SUBSTR_RE.search(raw))


def detect_focus_terms(title: str = "", text: str = "") -> List[str]:
    haystack = "\n".join(part for part in (title, text) if part)
    return [RCHOP_CANONICAL] if contains_rchop_alias(haystack) else []


def normalize_focus_entity(text: str) -> str:
    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return raw

    base = _strip_regimen_suffix(raw)
    if contains_rchop_alias(base):
        cleaned = re.sub(r"(?i)^\d+\s*", "", base)
        if _RCHOP_ALIAS_RE.search(cleaned):
            return RCHOP_CANONICAL

    return _ENTITY_ALIAS_MAP.get(raw, raw)


def normalize_focus_predicate(predicate: str) -> str:
    raw = unicodedata.normalize("NFKC", str(predicate or "")).strip()
    if not raw:
        return raw
    return _PREDICATE_ALIAS_MAP.get(raw, raw)


def _is_rchop_anchor(entity: str) -> bool:
    normalized = normalize_focus_entity(entity)
    return normalized == RCHOP_CANONICAL or contains_rchop_alias(entity)


def is_valid_side_effect_entity(entity: str) -> bool:
    candidate = normalize_focus_entity(entity)
    if not candidate or candidate in GENERIC_ENTITY_BLACKLIST or candidate in SIDE_EFFECT_ENTITY_BLACKLIST:
        return False
    if _is_rchop_anchor(candidate):
        return False

    folded = _fold_text(candidate)
    return not any(pattern.lower() in folded for pattern in _NON_SIDE_EFFECT_PATTERNS)


def is_rchop_focus_relation(subject: str, predicate: str, obj: str) -> bool:
    canonical_predicate = normalize_focus_predicate(predicate)
    if canonical_predicate not in CANONICAL_PREDICATES:
        return False

    if canonical_predicate == "治疗方案":
        return _is_rchop_anchor(obj)

    if canonical_predicate == "出现副作用":
        return _is_rchop_anchor(subject) and is_valid_side_effect_entity(obj)

    return False


def normalize_focus_relation(subject: str, predicate: str, obj: str) -> Tuple[str, str, str]:
    return (
        normalize_focus_entity(subject),
        normalize_focus_predicate(predicate),
        normalize_focus_entity(obj),
    )


def build_focus_context(title: str = "", text: str = "") -> str:
    focus_terms = detect_focus_terms(title=title, text=text)
    if not focus_terms:
        return ""

    predicates = "、".join(CANONICAL_PREDICATES)
    title_line = f"帖子标题：{title}" if title else "帖子标题：无"
    return (
        f"专题中心：{focus_terms[0]}。\n"
        f"{title_line}\n"
        "请仅抽取与 R-CHOP 明确关联的淋巴瘤类型/分型，以及由 R-CHOP 引出的副作用或不良反应。\n"
        f"仅允许使用这些关系谓词：{predicates}。\n"
        "只保留明确陈述的事实，不要提取疗效、评分、检查、用药组成、调整原因或假设性表达。"
    )


def select_focus_segments(segments: Iterable[str]) -> List[str]:
    segment_list = [str(segment).strip() for segment in segments if str(segment).strip()]
    if not segment_list:
        return []

    anchor_indices = [index for index, segment in enumerate(segment_list) if contains_rchop_alias(segment)]
    if not anchor_indices:
        return []

    selected: List[str] = []
    selected_indices = set()
    for index in anchor_indices:
        for candidate_index in (index - 1, index, index + 1):
            if 0 <= candidate_index < len(segment_list) and candidate_index not in selected_indices:
                selected_indices.add(candidate_index)
                selected.append(segment_list[candidate_index])
    return selected


def unique_preserve_order(items: Iterable[str]) -> List[str]:
    seen = set()
    output: List[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            output.append(item)
    return output
