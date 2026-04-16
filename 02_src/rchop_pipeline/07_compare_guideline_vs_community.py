import argparse
import json
import logging
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import dspy

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import (
    RCHOP_COMPARISON_JSON,
    RCHOP_COMMUNITY_GLOBAL_GRAPH_JSON,
    RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON,
)

try:
    from rchop_pipeline.canonical_maps import (
        ConceptType,
        get_concept_definition,
        normalize_lookup_key,
        resolve_concept_candidates,
        select_best_concept,
    )
except ModuleNotFoundError:
    from canonical_maps import (  # type: ignore
        ConceptType,
        get_concept_definition,
        normalize_lookup_key,
        resolve_concept_candidates,
        select_best_concept,
    )


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
logging.getLogger("dspy").setLevel(logging.WARNING)

GUIDELINE_GRAPH_PATH = RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON
COMMUNITY_GRAPH_PATH = RCHOP_COMMUNITY_GLOBAL_GRAPH_JSON
OUTPUT_PATH = RCHOP_COMPARISON_JSON

MODEL = os.getenv("DEEPSEEK_MODEL") or "deepseek/deepseek-chat"
API_BASE = os.getenv("DEEPSEEK_API_BASE") or "https://api.deepseek.com"
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MAX_TOKENS = 8192
TEMPERATURE = 0.0
MAX_LLM_REVIEW_WORKERS = 4
MIN_REQUEST_INTERVAL_SEC = 0.2

RCHOP_CANONICAL = "R-CHOP"
TREATMENT_PREDICATE = "治疗方案"
SIDE_EFFECT_PREDICATE = "出现副作用"
MAX_SOURCE_POSTS_PER_ITEM = 40

GENERIC_SIDE_EFFECT_TOKENS = (
    "副作用",
    "毒性",
    "不耐受",
    "反应",
    "问题",
    "药物反应",
)
SIDE_EFFECT_RECOVERY_TOKENS = ("恢复", "好转", "上升", "达标", "正常")

GENERIC_LYMPHOMA_INVALID = {
    "",
    "r chop",
    "r-chop",
    "复发",
    "三期",
    "四期",
    "一期",
    "二期",
}
GENERIC_LYMPHOMA_TOKENS = (
    "亚型",
    "tp53",
    "mcd",
    "bn2",
    "st2",
    "n1",
)
LYMPHOMA_VALID_HINTS = (
    "淋巴瘤",
    "dlbcl",
    "pmbl",
    "pmbcl",
    "mcl",
    "ptld",
    "malt",
    "mzl",
    "hgbl",
    "滤泡",
    "套",
    "伯基特",
    "大b",
)


class RateLimiter:
    def __init__(self, min_interval_sec: float):
        self.min_interval_sec = min_interval_sec
        self.lock = threading.Lock()
        self.last_ts = 0.0

    def wait(self):
        with self.lock:
            now = time.time()
            wait_sec = self.min_interval_sec - (now - self.last_ts)
            if wait_sec > 0:
                time.sleep(wait_sec)
            self.last_ts = time.time()


rate_limiter = RateLimiter(MIN_REQUEST_INTERVAL_SEC)


def _ensure_lm_configured():
    if not DEEPSEEK_API_KEY:
        raise ValueError("Missing DEEPSEEK_API_KEY. Please set it before running LLM review.")

    lm = dspy.LM(
        model=MODEL,
        api_key=DEEPSEEK_API_KEY,
        api_base=API_BASE,
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        model_type="chat",
        cache=False,
    )
    dspy.configure(lm=lm)


class ConceptAlignmentReview(dspy.Signature):
    """Review whether a community-side item matches any guideline-side canonical concept.

    Rules:
    1) Output same_concept only if the community item and the guideline concept refer to essentially the same clinical concept.
    2) Do not merge broad and narrow concepts just because they are related; pneumonia is not the same as generic infection, FL is not the same as FL3B.
    3) Colloquial Chinese and English medical terminology can still be the same concept.
    4) If no guideline concept is clearly the same, output different_concept.
    5) If evidence is insufficient or multiple concepts remain plausible, output uncertain.
    6) matched_concept_id must be one of the provided guideline concept ids, otherwise leave it empty.
    """

    concept_type: str = dspy.InputField()
    community_item: str = dspy.InputField()
    guideline_candidates: str = dspy.InputField()
    verdict: str = dspy.OutputField(desc="same_concept, different_concept, or uncertain")
    matched_concept_id: str = dspy.OutputField(desc="Guideline concept id when verdict is same_concept, else empty")
    rationale: str = dspy.OutputField(desc="One short sentence explaining the judgment")


def _slugify(text: str) -> str:
    key = normalize_lookup_key(text)
    key = key.replace(">=", "ge")
    key = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", key)
    return key.strip("-") or "unknown"


def _dedupe_source_posts(posts: Iterable[Dict]) -> List[Dict]:
    deduped = {}
    for post in posts:
        key = (
            str(post.get("task_id", "")).strip(),
            str(post.get("record_id", "")).strip(),
            str(post.get("url", "")).strip(),
        )
        deduped[key] = post
    return list(deduped.values())[:MAX_SOURCE_POSTS_PER_ITEM]


def _dedupe_guideline_evidence(evidence_list: Iterable[Dict]) -> List[Dict]:
    deduped = {}
    for evidence in evidence_list:
        key = (
            str(evidence.get("chunk_id", "")).strip(),
            str(evidence.get("excerpt", "")).strip(),
        )
        deduped[key] = evidence
    return list(deduped.values())


def _raw_concept_record(concept_type: ConceptType, raw_text: str) -> Dict[str, str]:
    concept_id = f"{concept_type}:raw:{_slugify(raw_text)}"
    return {
        "concept_id": concept_id,
        "label_zh": raw_text,
        "label_en": raw_text,
        "matched_alias": raw_text,
    }


def _resolve_entity(raw_text: str, concept_type: ConceptType, source: str) -> Dict:
    best = select_best_concept(raw_text, concept_type=concept_type, source=source)
    candidates = resolve_concept_candidates(raw_text, concept_type=concept_type, source=source)
    if best:
        return {"status": "resolved", "best": best, "candidates": candidates}
    if candidates:
        return {"status": "ambiguous", "best": None, "candidates": candidates}
    return {"status": "unmapped", "best": None, "candidates": []}


def _classify_unknown_side_effect(raw_text: str) -> str:
    key = normalize_lookup_key(raw_text)
    if not key or key == "r chop":
        return "drop_invalid"
    if any(token in key for token in SIDE_EFFECT_RECOVERY_TOKENS):
        return "drop_recovery_or_non_event"
    if any(token in key for token in GENERIC_SIDE_EFFECT_TOKENS):
        return "uncertain_generic_side_effect"
    return "specific_unmapped_side_effect"


def _classify_unknown_lymphoma(raw_text: str) -> str:
    key = normalize_lookup_key(raw_text)
    if key in GENERIC_LYMPHOMA_INVALID:
        return "drop_invalid"
    if any(token in key for token in LYMPHOMA_VALID_HINTS):
        return "specific_unmapped_lymphoma"
    if any(token in key for token in GENERIC_LYMPHOMA_TOKENS):
        return "uncertain_generic_lymphoma"
    return "uncertain_generic_lymphoma"


def _make_bucket(concept: Dict[str, str], concept_type: ConceptType) -> Dict:
    return {
        "concept_id": concept["concept_id"],
        "concept_type": concept_type,
        "label_zh": concept["label_zh"],
        "label_en": concept["label_en"],
        "raw_terms": set(),
        "community_mentions_count": 0,
        "community_distinct_authors": set(),
        "community_source_posts": [],
        "community_relations": [],
        "guideline_relations": [],
        "guideline_evidence_modes": set(),
    }


def _finalize_bucket(bucket: Dict) -> Dict:
    return {
        "concept_id": bucket["concept_id"],
        "concept_type": bucket["concept_type"],
        "label_zh": bucket["label_zh"],
        "label_en": bucket["label_en"],
        "raw_terms": sorted(bucket["raw_terms"]),
        "community_mentions_count": bucket["community_mentions_count"],
        "community_distinct_authors_count": len(bucket["community_distinct_authors"]),
        "community_source_posts": _dedupe_source_posts(bucket["community_source_posts"]),
        "community_relations": bucket["community_relations"],
        "guideline_relations": bucket["guideline_relations"],
        "guideline_evidence_modes": sorted(bucket["guideline_evidence_modes"]),
    }


def _bucket_add_community_relation(bucket: Dict, rel: Dict, raw_term: str):
    bucket["raw_terms"].add(raw_term)
    bucket["community_mentions_count"] += int(rel.get("mentions_count", 0) or 0)
    bucket["community_relations"].append(
        {
            "subject": rel.get("subject"),
            "predicate": rel.get("predicate"),
            "object": rel.get("object"),
            "mentions_count": rel.get("mentions_count", 0),
            "distinct_authors_count": rel.get("distinct_authors_count", 0),
        }
    )
    source_posts = rel.get("source_posts", [])
    bucket["community_source_posts"].extend(source_posts)
    for post in source_posts:
        author = str(post.get("author", "")).strip()
        if author:
            bucket["community_distinct_authors"].add(author)


def _bucket_add_guideline_relation(bucket: Dict, rel: Dict, raw_term: str):
    bucket["raw_terms"].add(raw_term)
    bucket["guideline_relations"].append(
        {
            "subject": rel.get("subject"),
            "predicate": rel.get("predicate"),
            "object": rel.get("object"),
            "evidence_mode": rel.get("evidence_mode"),
            "mentions_count": rel.get("mentions_count", 0),
            "source_pages": rel.get("source_pages", []),
            "source_evidence": _dedupe_guideline_evidence(rel.get("source_evidence", [])),
        }
    )
    if rel.get("evidence_mode"):
        bucket["guideline_evidence_modes"].add(str(rel["evidence_mode"]))


def _load_json(path: Path) -> Dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _build_guideline_indexes(guideline_graph: Dict) -> Dict[str, Dict[str, Dict]]:
    side_effects_by_concept: Dict[str, Dict] = {}
    lymphoma_by_concept: Dict[str, Dict] = {}
    lymphoma_by_mode: Dict[str, Dict[str, Dict]] = defaultdict(dict)
    unresolved = []

    for rel in guideline_graph.get("relationships", []):
        predicate = str(rel.get("predicate", "")).strip()
        if predicate == SIDE_EFFECT_PREDICATE and rel.get("subject") == RCHOP_CANONICAL:
            raw_term = str(rel.get("object", "")).strip()
            resolved = _resolve_entity(raw_term, concept_type="side_effect", source="guideline")
            if resolved["status"] != "resolved":
                unresolved.append({"concept_type": "side_effect", "raw_text": raw_term, "reason": resolved["status"], "candidates": resolved["candidates"]})
                concept = _raw_concept_record("side_effect", raw_term)
            else:
                concept = resolved["best"]
            bucket = side_effects_by_concept.setdefault(concept["concept_id"], _make_bucket(concept, "side_effect"))
            _bucket_add_guideline_relation(bucket, rel, raw_term)
        elif predicate == TREATMENT_PREDICATE and rel.get("object") == RCHOP_CANONICAL:
            raw_term = str(rel.get("subject", "")).strip()
            resolved = _resolve_entity(raw_term, concept_type="lymphoma_type", source="guideline")
            if resolved["status"] != "resolved":
                unresolved.append({"concept_type": "lymphoma_type", "raw_text": raw_term, "reason": resolved["status"], "candidates": resolved["candidates"]})
                concept = _raw_concept_record("lymphoma_type", raw_term)
            else:
                concept = resolved["best"]
            bucket = lymphoma_by_concept.setdefault(concept["concept_id"], _make_bucket(concept, "lymphoma_type"))
            _bucket_add_guideline_relation(bucket, rel, raw_term)
            mode = str(rel.get("evidence_mode", "")).strip() or "unknown"
            mode_bucket = lymphoma_by_mode[mode].setdefault(concept["concept_id"], _make_bucket(concept, "lymphoma_type"))
            _bucket_add_guideline_relation(mode_bucket, rel, raw_term)

    return {
        "side_effects_by_concept": side_effects_by_concept,
        "lymphoma_by_concept": lymphoma_by_concept,
        "lymphoma_by_mode": lymphoma_by_mode,
        "unresolved": unresolved,
    }


def _compare_entities(
    community_graph: Dict,
    guideline_buckets: Dict[str, Dict],
    concept_type: ConceptType,
    audit: Counter,
) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    matched: Dict[str, Dict] = {}
    community_only: Dict[str, Dict] = {}
    uncertain: List[Dict] = []

    for rel in community_graph.get("relationships", []):
        if concept_type == "side_effect":
            if rel.get("subject") != RCHOP_CANONICAL:
                continue
            raw_text = str(rel.get("object", "")).strip()
        else:
            if rel.get("object") != RCHOP_CANONICAL:
                continue
            raw_text = str(rel.get("subject", "")).strip()

        resolved = _resolve_entity(raw_text, concept_type=concept_type, source="community")
        if resolved["status"] == "resolved":
            concept = resolved["best"]
            target = matched if concept["concept_id"] in guideline_buckets else community_only
            bucket = target.setdefault(concept["concept_id"], _make_bucket(concept, concept_type))
            _bucket_add_community_relation(bucket, rel, raw_text)
            audit[f"{concept_type}_resolved"] += 1
            continue

        if resolved["status"] == "ambiguous":
            uncertain.append(
                {
                    "concept_type": concept_type,
                    "raw_text": raw_text,
                    "reason": "multiple_candidate_concepts",
                    "candidates": resolved["candidates"],
                    "community_relation": {
                        "subject": rel.get("subject"),
                        "predicate": rel.get("predicate"),
                        "object": rel.get("object"),
                        "mentions_count": rel.get("mentions_count", 0),
                        "distinct_authors_count": rel.get("distinct_authors_count", 0),
                    },
                    "source_posts": _dedupe_source_posts(rel.get("source_posts", [])),
                }
            )
            audit[f"{concept_type}_ambiguous"] += 1
            continue

        if concept_type == "side_effect":
            unknown_reason = _classify_unknown_side_effect(raw_text)
        else:
            unknown_reason = _classify_unknown_lymphoma(raw_text)

        if unknown_reason.startswith("drop_"):
            audit[f"{concept_type}_{unknown_reason}"] += 1
            continue

        if unknown_reason.startswith("uncertain_"):
            uncertain.append(
                {
                    "concept_type": concept_type,
                    "raw_text": raw_text,
                    "reason": unknown_reason,
                    "candidates": [],
                    "community_relation": {
                        "subject": rel.get("subject"),
                        "predicate": rel.get("predicate"),
                        "object": rel.get("object"),
                        "mentions_count": rel.get("mentions_count", 0),
                        "distinct_authors_count": rel.get("distinct_authors_count", 0),
                    },
                    "source_posts": _dedupe_source_posts(rel.get("source_posts", [])),
                }
            )
            audit[f"{concept_type}_{unknown_reason}"] += 1
            continue

        concept = _raw_concept_record(concept_type, raw_text)
        bucket = community_only.setdefault(concept["concept_id"], _make_bucket(concept, concept_type))
        _bucket_add_community_relation(bucket, rel, raw_text)
        audit[f"{concept_type}_specific_unmapped"] += 1

    return (
        sorted((_finalize_bucket(bucket) for bucket in matched.values()), key=lambda item: (-item["community_mentions_count"], item["concept_id"])),
        sorted((_finalize_bucket(bucket) for bucket in community_only.values()), key=lambda item: (-item["community_mentions_count"], item["concept_id"])),
        uncertain,
    )


def _finalize_guideline_mode_buckets(buckets_by_mode: Dict[str, Dict[str, Dict]]) -> Dict[str, List[Dict]]:
    return {
        mode: sorted((_finalize_bucket(bucket) for bucket in buckets.values()), key=lambda item: (item["concept_id"]))
        for mode, buckets in buckets_by_mode.items()
    }


def _attach_guideline_support(community_items: List[Dict], guideline_buckets: Dict[str, Dict]) -> List[Dict]:
    enriched = []
    for item in community_items:
        guideline_bucket = guideline_buckets.get(item["concept_id"])
        if guideline_bucket:
            finalized_guideline = _finalize_bucket(guideline_bucket)
            item = {
                **item,
                "guideline_relations": finalized_guideline["guideline_relations"],
                "guideline_evidence_modes": finalized_guideline["guideline_evidence_modes"],
            }
        enriched.append(item)
    return enriched


def _build_guideline_candidate_lines(guideline_buckets: Dict[str, Dict]) -> str:
    lines = []
    for concept_id in sorted(guideline_buckets.keys()):
        bucket = _finalize_bucket(guideline_buckets[concept_id])
        evidence_hint = ""
        if bucket["guideline_relations"]:
            first_relation = bucket["guideline_relations"][0]
            first_evidence = first_relation.get("source_evidence", [])
            if first_evidence:
                excerpt = str(first_evidence[0].get("excerpt", "")).replace("\n", " ")
                if len(excerpt) > 180:
                    excerpt = excerpt[:180] + "..."
                evidence_hint = excerpt
        lines.append(
            " | ".join(
                [
                    concept_id,
                    str(bucket["label_zh"]),
                    str(bucket["label_en"]),
                    f"raw_terms={', '.join(bucket['raw_terms'][:6])}",
                    f"evidence_modes={', '.join(bucket['guideline_evidence_modes']) or 'none'}",
                    f"evidence_hint={evidence_hint or 'none'}",
                ]
            )
        )
    return "\n".join(lines)


def _build_community_item_context(item: Dict, concept_type: ConceptType) -> str:
    if "community_relations" in item:
        titles = []
        for post in item.get("community_source_posts", [])[:4]:
            title = str(post.get("title", "")).strip()
            if title:
                titles.append(title)
        return (
            f"Community concept type: {concept_type}\n"
            f"Community label: {item.get('label_zh') or item.get('label_en')}\n"
            f"Raw terms: {', '.join(item.get('raw_terms', [])[:8])}\n"
            f"Mentions count: {item.get('community_mentions_count', 0)}\n"
            f"Distinct authors: {item.get('community_distinct_authors_count', 0)}\n"
            f"Source post titles: {' || '.join(titles) if titles else 'none'}"
        )

    relation = item.get("community_relation", {})
    titles = []
    for post in item.get("source_posts", [])[:4]:
        title = str(post.get("title", "")).strip()
        if title:
            titles.append(title)
    return (
        f"Community concept type: {concept_type}\n"
        f"Community raw text: {item.get('raw_text')}\n"
        f"Uncertain reason: {item.get('reason')}\n"
        f"Relation: {relation.get('subject')} -> {relation.get('predicate')} -> {relation.get('object')}\n"
        f"Mentions count: {relation.get('mentions_count', 0)}\n"
        f"Distinct authors: {relation.get('distinct_authors_count', 0)}\n"
        f"Source post titles: {' || '.join(titles) if titles else 'none'}"
    )


def _call_with_retry(predictor_factory, **kwargs):
    last_error = None
    for attempt in range(3):
        try:
            rate_limiter.wait()
            predictor = predictor_factory()
            return predictor(**kwargs)
        except Exception as exc:
            last_error = exc
            if attempt == 2:
                break
            time.sleep((1.8 ** attempt) + 0.2)
    if last_error is None:
        raise RuntimeError("LLM call failed without exception")
    raise last_error


def _llm_review_alignment(item: Dict, concept_type: ConceptType, guideline_buckets: Dict[str, Dict], candidate_text: str) -> Dict:
    community_context = _build_community_item_context(item, concept_type=concept_type)
    result = _call_with_retry(
        lambda: dspy.Predict(ConceptAlignmentReview),
        concept_type=concept_type,
        community_item=community_context,
        guideline_candidates=candidate_text,
    )
    verdict = str(getattr(result, "verdict", "") or "").strip().lower()
    matched_concept_id = str(getattr(result, "matched_concept_id", "") or "").strip()
    rationale = str(getattr(result, "rationale", "") or "").strip()
    if verdict not in {"same_concept", "different_concept", "uncertain"}:
        verdict = "uncertain"
    if verdict != "same_concept":
        matched_concept_id = ""
    if matched_concept_id and matched_concept_id not in guideline_buckets:
        verdict = "uncertain"
        matched_concept_id = ""
    return {
        "concept_type": concept_type,
        "raw_text": item.get("raw_text") or ",".join(item.get("raw_terms", [])[:3]),
        "verdict": verdict,
        "matched_concept_id": matched_concept_id,
        "rationale": rationale,
    }


def _validate_llm_review(review: Dict, item: Dict, concept_type: ConceptType) -> Dict:
    if review.get("verdict") != "same_concept" or not review.get("matched_concept_id"):
        return review

    matched_concept_id = str(review["matched_concept_id"])
    item_concept_id = str(item.get("concept_id", "")).strip()
    raw_text = normalize_lookup_key(str(item.get("raw_text") or ",".join(item.get("raw_terms", []))))

    if concept_type == "side_effect":
        if item_concept_id and not item_concept_id.startswith("side_effect:raw:") and item_concept_id != matched_concept_id:
            return {
                **review,
                "verdict": "uncertain",
                "matched_concept_id": "",
                "rationale": "Downgraded because the community side already resolves to a different side-effect canonical concept.",
            }
        return review

    if concept_type == "lymphoma_type":
        if "高级别滤泡" in raw_text and "3b" not in raw_text and matched_concept_id == "lymphoma_type:follicular_large_b_cell_lymphoma":
            return {
                **review,
                "verdict": "uncertain",
                "matched_concept_id": "",
                "rationale": "Downgraded because high-grade follicular lymphoma without explicit 3B should not be auto-merged into FL3B.",
            }
        if ("3a" in raw_text or "grade 3a" in raw_text) and matched_concept_id == "lymphoma_type:follicular_large_b_cell_lymphoma":
            return {
                **review,
                "verdict": "uncertain",
                "matched_concept_id": "",
                "rationale": "Downgraded because FL3A and FL3B should not be merged.",
            }
        if ("3b" in raw_text or "grade 3b" in raw_text) and matched_concept_id == "lymphoma_type:follicular_lymphoma":
            return {
                **review,
                "verdict": "uncertain",
                "matched_concept_id": "",
                "rationale": "Downgraded because FL3B should not be merged into generic follicular lymphoma.",
            }
    return review


def _should_llm_review_finalized_item(item: Dict, concept_type: ConceptType) -> bool:
    if int(item.get("community_mentions_count", 0) or 0) < 2:
        return False
    return True


def _should_llm_review_uncertain_item(item: Dict) -> bool:
    reason = str(item.get("reason", ""))
    if reason.startswith("uncertain_generic_"):
        return False
    return True


def _make_finalized_item_from_uncertain(item: Dict, concept_type: ConceptType, concept_id: str | None = None) -> Dict:
    if concept_id:
        concept = get_concept_definition(concept_type, concept_id)
        label_zh = str(concept["label_zh"]) if concept else str(item.get("raw_text"))
        label_en = str(concept["label_en"]) if concept else str(item.get("raw_text"))
    else:
        concept_id = f"{concept_type}:raw:{_slugify(str(item.get('raw_text', '')))}"
        label_zh = str(item.get("raw_text"))
        label_en = str(item.get("raw_text"))
    source_posts = _dedupe_source_posts(item.get("source_posts", []))
    authors = {str(post.get("author", "")).strip() for post in source_posts if str(post.get("author", "")).strip()}
    return {
        "concept_id": concept_id,
        "concept_type": concept_type,
        "label_zh": label_zh,
        "label_en": label_en,
        "raw_terms": [str(item.get("raw_text"))],
        "community_mentions_count": int(item.get("community_relation", {}).get("mentions_count", 0) or 0),
        "community_distinct_authors_count": len(authors) or int(item.get("community_relation", {}).get("distinct_authors_count", 0) or 0),
        "community_source_posts": source_posts,
        "community_relations": [item.get("community_relation", {})],
        "guideline_relations": [],
        "guideline_evidence_modes": [],
    }


def _merge_finalized_items(target: Dict, source: Dict) -> Dict:
    target["raw_terms"] = sorted(set(target.get("raw_terms", [])) | set(source.get("raw_terms", [])))
    target["community_mentions_count"] = int(target.get("community_mentions_count", 0) or 0) + int(source.get("community_mentions_count", 0) or 0)
    target["community_source_posts"] = _dedupe_source_posts(list(target.get("community_source_posts", [])) + list(source.get("community_source_posts", [])))
    authors = {
        str(post.get("author", "")).strip()
        for post in target["community_source_posts"]
        if str(post.get("author", "")).strip()
    }
    if authors:
        target["community_distinct_authors_count"] = len(authors)
    else:
        target["community_distinct_authors_count"] = int(target.get("community_distinct_authors_count", 0) or 0) + int(source.get("community_distinct_authors_count", 0) or 0)
    target["community_relations"] = list(target.get("community_relations", [])) + list(source.get("community_relations", []))
    target["guideline_relations"] = list(target.get("guideline_relations", [])) + list(source.get("guideline_relations", []))
    target["guideline_evidence_modes"] = sorted(set(target.get("guideline_evidence_modes", [])) | set(source.get("guideline_evidence_modes", [])))
    return target


def _apply_llm_review(
    matched_items: List[Dict],
    community_only_items: List[Dict],
    uncertain_items: List[Dict],
    concept_type: ConceptType,
    guideline_buckets: Dict[str, Dict],
) -> Tuple[List[Dict], List[Dict], List[Dict], List[Dict], Counter]:
    candidate_text = _build_guideline_candidate_lines(guideline_buckets)
    matched_by_id = {item["concept_id"]: item for item in matched_items}
    community_only_by_id = {item["concept_id"]: item for item in community_only_items}
    remaining_uncertain: List[Dict] = []
    review_logs: List[Dict] = []
    review_stats = Counter()

    review_jobs: List[Tuple[str, Dict]] = []
    for item in community_only_items:
        if _should_llm_review_finalized_item(item, concept_type):
            review_jobs.append(("community_only", item))
    for item in uncertain_items:
        if item.get("concept_type") == concept_type and _should_llm_review_uncertain_item(item):
            review_jobs.append(("uncertain", item))
        else:
            remaining_uncertain.append(item)

    if not review_jobs:
        return matched_items, community_only_items, remaining_uncertain, review_logs, review_stats

    with ThreadPoolExecutor(max_workers=MAX_LLM_REVIEW_WORKERS) as executor:
        futures = {
            executor.submit(_llm_review_alignment, item, concept_type, guideline_buckets, candidate_text): (source_kind, item)
            for source_kind, item in review_jobs
        }
        for future in as_completed(futures):
            source_kind, item = futures[future]
            try:
                review = future.result()
            except Exception as exc:
                review = {
                    "concept_type": concept_type,
                    "raw_text": item.get("raw_text") or ",".join(item.get("raw_terms", [])[:3]),
                    "verdict": "uncertain",
                    "matched_concept_id": "",
                    "rationale": f"LLM review failed: {exc}",
                }

            review = _validate_llm_review(review, item, concept_type)
            review["source_kind"] = source_kind
            review_logs.append(review)
            review_stats[f"{concept_type}_{review['verdict']}"] += 1

            if review["verdict"] == "same_concept" and review["matched_concept_id"] in guideline_buckets:
                target = matched_by_id.get(review["matched_concept_id"])
                if target is None:
                    concept = get_concept_definition(concept_type, review["matched_concept_id"])
                    if concept:
                        target = _finalize_bucket(_make_bucket(concept, concept_type))
                    else:
                        target = _make_finalized_item_from_uncertain(item, concept_type, review["matched_concept_id"])
                    matched_by_id[review["matched_concept_id"]] = target
                source_item = item if source_kind == "community_only" else _make_finalized_item_from_uncertain(item, concept_type, review["matched_concept_id"])
                _merge_finalized_items(target, source_item)
                if source_kind == "community_only":
                    community_only_by_id.pop(item["concept_id"], None)
                continue

            if source_kind == "uncertain":
                if review["verdict"] == "different_concept":
                    raw_item = _make_finalized_item_from_uncertain(item, concept_type, None)
                    existing = community_only_by_id.get(raw_item["concept_id"])
                    if existing:
                        _merge_finalized_items(existing, raw_item)
                    else:
                        community_only_by_id[raw_item["concept_id"]] = raw_item
                else:
                    remaining_uncertain.append(item)

    matched_final = sorted(matched_by_id.values(), key=lambda item: (-int(item.get("community_mentions_count", 0) or 0), item["concept_id"]))
    community_only_final = sorted(community_only_by_id.values(), key=lambda item: (-int(item.get("community_mentions_count", 0) or 0), item["concept_id"]))
    return matched_final, community_only_final, remaining_uncertain, review_logs, review_stats


def run_compare(guideline_path: Path, community_path: Path, output_path: Path, llm_review: bool = False) -> Path:
    guideline_graph = _load_json(guideline_path)
    community_graph = _load_json(community_path)
    guideline_indexes = _build_guideline_indexes(guideline_graph)
    audit = Counter()
    llm_review_logs: List[Dict] = []
    llm_review_stats = Counter()

    matched_side_effects, community_only_side_effects, uncertain_side_effects = _compare_entities(
        community_graph,
        guideline_indexes["side_effects_by_concept"],
        concept_type="side_effect",
        audit=audit,
    )
    matched_lymphoma, community_only_lymphoma, uncertain_lymphoma = _compare_entities(
        community_graph,
        guideline_indexes["lymphoma_by_concept"],
        concept_type="lymphoma_type",
        audit=audit,
    )

    if llm_review:
        logger.info("LLM review enabled; configuring DSPy LM for comparison adjudication.")
        _ensure_lm_configured()
        matched_side_effects, community_only_side_effects, uncertain_side_effects, side_logs, side_stats = _apply_llm_review(
            matched_side_effects,
            community_only_side_effects,
            uncertain_side_effects,
            concept_type="side_effect",
            guideline_buckets=guideline_indexes["side_effects_by_concept"],
        )
        matched_lymphoma, community_only_lymphoma, uncertain_lymphoma, lymphoma_logs, lymphoma_stats = _apply_llm_review(
            matched_lymphoma,
            community_only_lymphoma,
            uncertain_lymphoma,
            concept_type="lymphoma_type",
            guideline_buckets=guideline_indexes["lymphoma_by_concept"],
        )
        llm_review_logs = side_logs + lymphoma_logs
        llm_review_stats.update(side_stats)
        llm_review_stats.update(lymphoma_stats)

    matched_side_effects = _attach_guideline_support(matched_side_effects, guideline_indexes["side_effects_by_concept"])
    matched_lymphoma = _attach_guideline_support(matched_lymphoma, guideline_indexes["lymphoma_by_concept"])

    guideline_only_side_effects = []
    matched_side_effect_ids = {item["concept_id"] for item in matched_side_effects}
    for concept_id, bucket in guideline_indexes["side_effects_by_concept"].items():
        if concept_id in matched_side_effect_ids:
            continue
        guideline_only_side_effects.append(_finalize_bucket(bucket))
    guideline_only_side_effects.sort(key=lambda item: item["concept_id"])

    uncertain_alignment_items = guideline_indexes["unresolved"] + uncertain_side_effects + uncertain_lymphoma

    result = {
        "focus_center": RCHOP_CANONICAL,
        "guideline_graph_path": str(guideline_path),
        "community_graph_path": str(community_path),
        "community_only_side_effects": community_only_side_effects,
        "guideline_only_side_effects": guideline_only_side_effects,
        "matched_side_effects": matched_side_effects,
        "guideline_supported_lymphoma_types_for_exact_rchop": _finalize_guideline_mode_buckets(guideline_indexes["lymphoma_by_mode"]).get("exact_rchop", []),
        "guideline_supported_lymphoma_types_for_cross_reference_to_dlbcl": _finalize_guideline_mode_buckets(guideline_indexes["lymphoma_by_mode"]).get("cross_reference_to_dlbcl", []),
        "guideline_supported_lymphoma_types_for_rchop_family_variant": _finalize_guideline_mode_buckets(guideline_indexes["lymphoma_by_mode"]).get("rchop_family_variant", []),
        "matched_lymphoma_mentions": matched_lymphoma,
        "community_only_lymphoma_mentions": community_only_lymphoma,
        "uncertain_alignment_items": uncertain_alignment_items,
        "llm_review_log": llm_review_logs,
        "comparison_audit": {
            "llm_review_enabled": llm_review,
            "llm_reviewed_items": len(llm_review_logs),
            "llm_review_stats": dict(sorted(llm_review_stats.items(), key=lambda item: item[0])),
            "guideline_side_effect_concepts_count": len(guideline_indexes["side_effects_by_concept"]),
            "guideline_lymphoma_concepts_count": len(guideline_indexes["lymphoma_by_concept"]),
            "community_only_side_effects_count": len(community_only_side_effects),
            "community_only_lymphoma_mentions_count": len(community_only_lymphoma),
            "uncertain_alignment_items_count": len(uncertain_alignment_items),
            "match_stats": dict(sorted(audit.items(), key=lambda item: item[0])),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)

    logger.info(
        "Wrote comparison result: %s (community_only_side_effects=%s, community_only_lymphoma=%s, uncertain=%s)",
        output_path,
        len(community_only_side_effects),
        len(community_only_lymphoma),
        len(uncertain_alignment_items),
    )
    return output_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare guideline and community R-CHOP graphs.")
    parser.add_argument("--guideline", type=Path, default=GUIDELINE_GRAPH_PATH, help="Path to guideline global graph JSON.")
    parser.add_argument("--community", type=Path, default=COMMUNITY_GRAPH_PATH, help="Path to community global graph JSON.")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH, help="Path to write comparison JSON.")
    parser.add_argument("--llm-review", action="store_true", help="Use LLM adjudication for unresolved or unmatched cross-lingual comparisons.")
    return parser.parse_args()


def main():
    args = parse_args()
    run_compare(args.guideline, args.community, args.output, llm_review=args.llm_review)


if __name__ == "__main__":
    main()
