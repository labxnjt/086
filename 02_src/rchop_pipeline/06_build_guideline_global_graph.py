from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

try:
    import dspy
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    dspy = None  # type: ignore

try:
    import numpy as np
    from scipy.spatial.distance import cdist
    from sentence_transformers import SentenceTransformer
    from sklearn.cluster import KMeans
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    np = None  # type: ignore
    cdist = None  # type: ignore
    SentenceTransformer = None  # type: ignore
    KMeans = None  # type: ignore

try:
    from semhash import SemHash
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    SemHash = None  # type: ignore

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import (
    RCHOP_AUTO_GLOBAL_GRAPHS_DIR,
    RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON,
    RCHOP_GUIDELINE_SUBGRAPHS_JSON,
    ensure_dir,
)

try:
    from rchop_pipeline.canonical_maps import select_best_concept
    from rchop_pipeline.focus_rules import RCHOP_CANONICAL
    from rchop_pipeline.semhash_compat import load_semhash_static_model
except ModuleNotFoundError:
    from canonical_maps import select_best_concept  # type: ignore
    from focus_rules import RCHOP_CANONICAL  # type: ignore
    from semhash_compat import load_semhash_static_model  # type: ignore


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

INPUT_PATH = RCHOP_GUIDELINE_SUBGRAPHS_JSON
OUTPUT_DIR = ensure_dir(RCHOP_AUTO_GLOBAL_GRAPHS_DIR)
OUTPUT_PATH = RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON

MODEL = os.getenv("DEEPSEEK_MODEL") or "deepseek/deepseek-chat"
API_BASE = os.getenv("DEEPSEEK_API_BASE") or "https://api.deepseek.com"
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MAX_TOKENS = 8192
TEMPERATURE = 0.0

RETRIEVAL_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
SEMHASH_THRESHOLD = 0.95
CLUSTER_SIZE = 64
RETRIEVAL_TOP_K = 12

TREATMENT_PREDICATE = "治疗方案"
ADVERSE_EVENT_PREDICATE = "出现副作用"
VALID_PREDICATES = {TREATMENT_PREDICATE, ADVERSE_EVENT_PREDICATE}
VALID_EVIDENCE_MODES = {
    "exact_rchop",
    "cross_reference_to_dlbcl",
    "rchop_family_variant",
    "comparative_rchop_arm",
}
ENTITY_TYPES = ("regimen", "lymphoma_type", "side_effect")

DASH_TRANSLATION = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\uff0d": "-",
    }
)

SIDE_EFFECT_SYMBOL_REPLACEMENTS = {
    "\u2265": ">=",
    "\u2267": ">=",
    "\u2261": ">=",
    "\u6bcf": "-",
}

LYMPHOMA_ALIAS_MAP = {
    "dlbcl": "diffuse large B-cell lymphoma",
    "diffuse large b-cell lymphoma": "diffuse large B-cell lymphoma",
    "mcl": "mantle cell lymphoma",
    "mantle cell lymphoma": "mantle cell lymphoma",
    "mantle-cell lymphoma": "mantle cell lymphoma",
    "pmbl": "primary mediastinal B-cell lymphoma",
    "primary mediastinal b-cell lymphoma": "primary mediastinal B-cell lymphoma",
    "mzl": "marginal zone lymphoma",
    "marginal zone lymphoma": "marginal zone lymphoma",
    "follicular lymphoma grade 3b": "follicular large B-cell lymphoma",
    "follicular large b-cell lymphoma": "follicular large B-cell lymphoma",
}

SIDE_EFFECT_ALIAS_MAP = {
    "grade 3 or 4 neutropenia": "grade 3-4 neutropenia",
    "grade 3-4 neutropenia": "grade 3-4 neutropenia",
    "grade 3-4 hematologic toxicities": "grade 3-4 hematologic toxicities",
    "grade 1-2 infections": "grade 1-2 infections",
    "grade >=3 adverse events": "grade >=3 adverse events",
}


@dataclass
class EntityDedupResult:
    entity_type: str
    local_nodes: List[str]
    alias_map: Dict[str, str]
    final_concept_ids: Dict[str, str]
    alias_clusters: Dict[str, List[str]]
    stats: Dict[str, object]


_RETRIEVAL_MODEL = None


def _normalize_whitespace(text: str) -> str:
    raw = unicodedata.normalize("NFKC", str(text or ""))
    raw = raw.translate(DASH_TRANSLATION)
    return " ".join(raw.split()).strip()


def _normalize_casefold(text: str) -> str:
    return _normalize_whitespace(text).casefold()


def _slugify(text: str) -> str:
    folded = _normalize_casefold(text)
    folded = folded.replace(">=", "ge")
    folded = re.sub(r"[^a-z0-9]+", "-", folded)
    return folded.strip("-") or "unknown"


def _fallback_concept_id(entity_type: str, canonical_entity: str) -> str:
    return f"{entity_type}:{_slugify(canonical_entity)}"


def _normalize_regimen(text: str) -> str:
    folded = _normalize_casefold(text)
    if re.fullmatch(r"\d*\s*r\s*-?\s*chop(?:-\d+)?", folded) or folded == "rchop":
        return RCHOP_CANONICAL
    return _normalize_whitespace(text)


def _canonicalize_lymphoma_seed(text: str) -> str:
    normalized = _normalize_whitespace(text)
    folded = _normalize_casefold(normalized)
    if folded in LYMPHOMA_ALIAS_MAP:
        return LYMPHOMA_ALIAS_MAP[folded]
    if folded == "r-chop":
        return RCHOP_CANONICAL
    return normalized


def _canonicalize_side_effect_seed(text: str) -> str:
    normalized = _normalize_whitespace(text)
    for raw_symbol, replacement in SIDE_EFFECT_SYMBOL_REPLACEMENTS.items():
        normalized = normalized.replace(raw_symbol, replacement)
    normalized = normalized.lower()
    normalized = re.sub(r"\bgrade\s+(\d+)\s+or\s+(\d+)\b", r"grade \1-\2", normalized)
    normalized = re.sub(r"\bgrade\s+(\d+)\s*-\s*(\d+)\b", r"grade \1-\2", normalized)
    normalized = re.sub(r"\bgrade\s*>\s*=\s*(\d+)\b", r"grade >=\1", normalized)
    normalized = re.sub(r"\bgrade\s*\+\s*(\d+)\b", r"grade >=\1", normalized)
    normalized = _normalize_whitespace(normalized).lower()
    return SIDE_EFFECT_ALIAS_MAP.get(normalized, normalized)


def _canonicalize_entity_seed(text: str, entity_type: str) -> str:
    if entity_type == "regimen":
        return _normalize_regimen(text)
    if entity_type == "lymphoma_type":
        return _canonicalize_lymphoma_seed(text)
    if entity_type == "side_effect":
        return _canonicalize_side_effect_seed(text)
    return _normalize_whitespace(text)


def _guideline_concept_anchor(node: str, entity_type: str) -> Tuple[str, str | None]:
    normalized = _canonicalize_entity_seed(node, entity_type)
    if entity_type == "regimen":
        return RCHOP_CANONICAL, "regimen:r_chop"

    concept = select_best_concept(normalized, concept_type=entity_type, source="guideline")
    if concept:
        label = _normalize_whitespace(str(concept.get("label_en") or concept.get("label_zh") or normalized))
        concept_id = _normalize_whitespace(str(concept.get("concept_id") or ""))
        return label or normalized, concept_id or None
    return normalized, None


def _build_alias_clusters(alias_map: Dict[str, str]) -> Dict[str, List[str]]:
    clusters: Dict[str, set[str]] = defaultdict(set)
    for original, alias in alias_map.items():
        if not original or not alias:
            continue
        clusters[alias].add(original)
    return {
        alias: sorted(members, key=str.casefold)
        for alias, members in sorted(clusters.items(), key=lambda item: item[0].casefold())
    }


class DeduplicateList:
    def __init__(self, threshold: float = SEMHASH_THRESHOLD):
        self.threshold = threshold
        self.original_map: Dict[str, str] = {}
        self.items_map: Dict[str, str] = {}
        self.deduplicated: List[str] = []
        self.total_items = 0
        self.duplicate_items = 0

    @staticmethod
    def normalize(text: str) -> str:
        return unicodedata.normalize("NFKC", str(text or ""))

    def deduplicate(self, items: Iterable[str]) -> None:
        item_list = list(items)
        self.total_items = len(item_list)

        normalized_items = set()
        for item in item_list:
            normalized = self.normalize(item)
            self.original_map[item] = normalized
            self.items_map[normalized] = item
            normalized_items.add(normalized)

        normalized_list = list(normalized_items)
        if len(normalized_list) <= 1:
            self.deduplicated = normalized_list
            return

        if SemHash is None:  # pragma: no cover - dependency fallback
            self.deduplicated = normalized_list
            return

        try:
            semhash = SemHash.from_records(
                records=normalized_list,
                model=load_semhash_static_model(),
            )
            dedup_result = semhash.self_deduplicate(threshold=self.threshold)
        except Exception as exc:  # pragma: no cover - dependency/runtime fallback
            logger.warning("SemHash stage skipped because model loading failed: %s", exc)
            self.deduplicated = normalized_list
            return

        self.duplicate_items = len(dedup_result.filtered)
        for dup_record in dedup_result.filtered:
            original = dup_record.record
            if dup_record.duplicates:
                duplicate_value = dup_record.duplicates[0][0]
                if duplicate_value:
                    mapped_value = self.items_map.get(duplicate_value)
                    self.items_map[original] = mapped_value if mapped_value is not None else duplicate_value

        self.deduplicated = dedup_result.selected

    def get_alias(self, raw_item: str) -> str:
        normalized = self.original_map.get(raw_item)
        if normalized and normalized in self.items_map:
            return self.items_map[normalized]
        return raw_item


def _load_retrieval_model():
    global _RETRIEVAL_MODEL
    if _RETRIEVAL_MODEL is None:
        if SentenceTransformer is None:  # pragma: no cover - dependency fallback
            raise RuntimeError("sentence-transformers is not available")
        _RETRIEVAL_MODEL = SentenceTransformer(RETRIEVAL_MODEL_NAME)
    return _RETRIEVAL_MODEL


def _cluster_items(items: Sequence[str], embeddings) -> List[List[str]]:
    if len(items) <= 1:
        return [list(items)]
    if KMeans is None or np is None or cdist is None:  # pragma: no cover - dependency fallback
        return [list(items)]

    num_clusters = max(1, len(items) // CLUSTER_SIZE)
    if num_clusters == 1:
        return [list(items)]

    kmeans = KMeans(n_clusters=num_clusters, init="random", n_init=1, max_iter=20, tol=0.0)
    kmeans.fit(embeddings.astype(np.float32))
    centroids = kmeans.cluster_centers_

    distances = cdist(embeddings, centroids)
    assignments = np.argsort(distances, axis=1)

    clusters = [[] for _ in range(num_clusters)]
    assigned = np.zeros(len(items), dtype=bool)

    for rank in range(num_clusters):
        for index in range(len(items)):
            if assigned[index]:
                continue
            cluster_id = assignments[index, rank]
            if len(clusters[cluster_id]) < CLUSTER_SIZE:
                clusters[cluster_id].append(items[index])
                assigned[index] = True

    leftovers = [items[index] for index, is_assigned in enumerate(assigned) if not is_assigned]
    if leftovers:
        clusters.append(leftovers)
    return [cluster for cluster in clusters if cluster]


def _bm25_tokens(text: str) -> List[str]:
    return _normalize_casefold(text).split()


def _llm_enabled(llm_mode: str) -> bool:
    if llm_mode == "off":
        return False
    if llm_mode == "on":
        if not DEEPSEEK_API_KEY:
            raise ValueError("LLM dedup is forced on, but DEEPSEEK_API_KEY is missing.")
        return True
    return bool(DEEPSEEK_API_KEY)


def _ensure_lm_configured() -> bool:
    if dspy is None or not DEEPSEEK_API_KEY:
        return False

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
    return True


def _allow_llm_merge(left: str, right: str, entity_type: str) -> bool:
    left_concept = select_best_concept(left, concept_type=entity_type, source="guideline")
    right_concept = select_best_concept(right, concept_type=entity_type, source="guideline")
    if left_concept and right_concept:
        return str(left_concept.get("concept_id")) == str(right_concept.get("concept_id"))
    return True


def _llm_cluster_dedup(
    cluster: Sequence[str],
    entity_type: str,
    retrieval_model,
) -> Tuple[Dict[str, str], Counter]:
    if dspy is None:  # pragma: no cover - optional dependency
        return {item: item for item in cluster}, Counter({"llm_skipped": len(cluster)})

    class DeduplicateGuidelineNodes(dspy.Signature):
        __doc__ = (
            "Decide whether medical entities in the same type are true duplicates.\n"
            "Merge only if they refer to the same clinical concept or a near-synonymous label.\n"
            "Do NOT merge broad and narrow concepts, parent and subtype concepts, transformed vs non-transformed diseases,\n"
            "different anatomical sites, different severity grades, or different adverse event subtypes.\n"
        )

        entity_type: str = dspy.InputField()
        item: str = dspy.InputField()
        candidates: List[str] = dspy.InputField()
        duplicates: List[str] = dspy.OutputField(desc="Items in candidates that mean the same concept as item")
        alias: str = dspy.OutputField(desc="Best single label for the duplicate set")

    predictor = dspy.Predict(DeduplicateGuidelineNodes)
    bm25 = None
    embeddings = None
    if cluster:
        try:
            from rank_bm25 import BM25Okapi

            bm25 = BM25Okapi([_bm25_tokens(item) for item in cluster])
            embeddings = retrieval_model.encode(list(cluster), show_progress_bar=False)
        except Exception as exc:  # pragma: no cover - optional dependency
            logger.warning("Failed to build retrieval state for LLM dedup: %s", exc)

    stats = Counter()
    visited = set()
    mapping: Dict[str, str] = {}

    for index, item in enumerate(cluster):
        if item in visited:
            continue

        candidate_pool = list(cluster)
        if bm25 is not None and embeddings is not None and np is not None:
            query_embedding = retrieval_model.encode([item], show_progress_bar=False)
            embedding_scores = np.dot(query_embedding, embeddings.T).flatten()
            bm25_scores = bm25.get_scores(_bm25_tokens(item))
            combined = 0.5 * embedding_scores + 0.5 * bm25_scores
            top_indices = np.argsort(combined)[::-1][: max(RETRIEVAL_TOP_K, len(cluster))]
            candidate_pool = [cluster[i] for i in top_indices]

        result = predictor(entity_type=entity_type, item=item, candidates=candidate_pool)
        raw_alias = _normalize_whitespace(str(result.alias or item)) or item
        validated_duplicates = []
        for duplicate in result.duplicates:
            dup = _normalize_whitespace(str(duplicate))
            if dup in cluster and dup != item and _allow_llm_merge(item, dup, entity_type):
                validated_duplicates.append(dup)

        alias = raw_alias
        alias_concept = select_best_concept(alias, concept_type=entity_type, source="guideline")
        if alias_concept:
            alias = _normalize_whitespace(str(alias_concept.get("label_en") or alias))

        group = [item] + [dup for dup in validated_duplicates if dup not in visited]
        for member in group:
            mapping[member] = alias
            visited.add(member)

        if len(group) > 1:
            stats["llm_merged_items"] += len(group) - 1
        else:
            stats["llm_kept_items"] += 1
        stats["llm_calls"] += 1
        logger.info(
            "LLM guideline dedup [%s %s/%s]: '%s' -> '%s' (merged=%s)",
            entity_type,
            index + 1,
            len(cluster),
            item,
            alias,
            validated_duplicates,
        )

    for item in cluster:
        mapping.setdefault(item, item)
    return mapping, stats


def deduplicate_entity_nodes(
    nodes: Iterable[str],
    entity_type: str,
    *,
    semantic_dedup: bool = True,
    llm_mode: str = "auto",
    semhash_threshold: float = SEMHASH_THRESHOLD,
) -> EntityDedupResult:
    local_nodes = sorted(
        {
            _canonicalize_entity_seed(node, entity_type)
            for node in nodes
            if _canonicalize_entity_seed(node, entity_type)
        },
        key=str.casefold,
    )

    if entity_type == "regimen":
        alias_map = {node: RCHOP_CANONICAL for node in local_nodes}
        return EntityDedupResult(
            entity_type=entity_type,
            local_nodes=local_nodes,
            alias_map=alias_map,
            final_concept_ids={RCHOP_CANONICAL: "regimen:r_chop"},
            alias_clusters={RCHOP_CANONICAL: local_nodes},
            stats={
                "input_local_nodes": len(local_nodes),
                "concept_anchored_nodes": len(local_nodes),
                "semhash_enabled": False,
                "semantic_dedup_enabled": False,
                "llm_dedup_enabled": False,
                "final_nodes": 1 if local_nodes else 0,
            },
        )

    anchored_alias_map: Dict[str, str] = {}
    final_concept_ids: Dict[str, str] = {}
    unresolved_nodes = []

    for node in local_nodes:
        anchored, concept_id = _guideline_concept_anchor(node, entity_type)
        anchored_alias_map[node] = anchored
        if concept_id:
            final_concept_ids[anchored] = concept_id
        else:
            unresolved_nodes.append(anchored)

    unresolved_nodes = sorted(set(unresolved_nodes), key=str.casefold)
    semhash_alias_map = {node: node for node in unresolved_nodes}
    semhash_selected = unresolved_nodes
    semhash_enabled = bool(unresolved_nodes and SemHash is not None)
    semhash_duplicates = 0

    if len(unresolved_nodes) > 1 and semhash_enabled:
        dedup = DeduplicateList(threshold=semhash_threshold)
        dedup.deduplicate(unresolved_nodes)
        semhash_alias_map = {node: dedup.get_alias(node) for node in unresolved_nodes}
        semhash_selected = sorted({semhash_alias_map[node] for node in unresolved_nodes}, key=str.casefold)
        semhash_duplicates = dedup.duplicate_items

    semantic_alias_map = {node: node for node in semhash_selected}
    semantic_stats = Counter()
    llm_dedup_enabled = _llm_enabled(llm_mode)

    if semantic_dedup and len(semhash_selected) > 1:
        try:
            retrieval_model = _load_retrieval_model()
            embeddings = retrieval_model.encode(semhash_selected, show_progress_bar=False)
            clusters = _cluster_items(semhash_selected, embeddings)
            semantic_stats["clusters"] = len(clusters)
            if llm_dedup_enabled and _ensure_lm_configured():
                combined_map = {}
                for cluster in clusters:
                    cluster_map, cluster_stats = _llm_cluster_dedup(cluster, entity_type, retrieval_model)
                    combined_map.update(cluster_map)
                    semantic_stats.update(cluster_stats)
                semantic_alias_map = {node: combined_map.get(node, node) for node in semhash_selected}
            else:
                semantic_stats["llm_skipped"] += len(semhash_selected)
        except Exception as exc:
            logger.warning("Semantic dedup stage skipped for %s: %s", entity_type, exc)
            semantic_stats["semantic_stage_failed"] += 1

    final_alias_map: Dict[str, str] = {}
    for local_node, anchored in anchored_alias_map.items():
        semhash_alias = semhash_alias_map.get(anchored, anchored)
        semantic_alias = semantic_alias_map.get(semhash_alias, semhash_alias)
        final_alias_map[local_node] = semantic_alias
        final_concept_ids.setdefault(semantic_alias, _fallback_concept_id(entity_type, semantic_alias))

    final_clusters = _build_alias_clusters(final_alias_map)
    return EntityDedupResult(
        entity_type=entity_type,
        local_nodes=local_nodes,
        alias_map=final_alias_map,
        final_concept_ids=final_concept_ids,
        alias_clusters=final_clusters,
        stats={
            "input_local_nodes": len(local_nodes),
            "concept_anchored_nodes": len(local_nodes) - len(unresolved_nodes),
            "unresolved_after_concept_anchor": len(unresolved_nodes),
            "semhash_enabled": semhash_enabled,
            "semhash_duplicate_items": semhash_duplicates,
            "semantic_dedup_enabled": semantic_dedup,
            "llm_dedup_enabled": llm_dedup_enabled,
            **dict(semantic_stats),
            "final_nodes": len(final_clusters),
        },
    )


def _dedupe_dict_list(items: Iterable[Dict], key_fields: Tuple[str, ...]) -> List[Dict]:
    deduped = {}
    for item in items:
        dedup_key = tuple(json.dumps(item.get(field), ensure_ascii=False, sort_keys=True) for field in key_fields)
        deduped[dedup_key] = item
    return list(deduped.values())


def _classify_guideline_confidence(mentions_count: int, distinct_sections_count: int) -> str:
    if mentions_count >= 3 or distinct_sections_count >= 2:
        return "high"
    if mentions_count >= 2:
        return "medium"
    return "low"


def _build_source_chunk_record(chunk: Dict) -> Dict:
    return {
        "chunk_id": chunk.get("chunk_id"),
        "page_numbers": chunk.get("page_numbers", []),
        "section_title": chunk.get("section_title"),
        "candidate_reasons": chunk.get("candidate_reasons", []),
        "source_block_types": chunk.get("source_block_types", []),
        "focus_terms_detected": chunk.get("focus_terms_detected", []),
        "relations_count": len(chunk.get("relations", [])),
        "dropped_relations_count": len(chunk.get("dropped_relations", [])),
    }


def _normalize_local_relation(raw_relation: Dict) -> Dict | None:
    predicate = _normalize_whitespace(raw_relation.get("predicate", ""))
    evidence_mode = _normalize_whitespace(raw_relation.get("evidence_mode", ""))
    if predicate not in VALID_PREDICATES or evidence_mode not in VALID_EVIDENCE_MODES:
        return None

    subject_type = _normalize_whitespace(raw_relation.get("subject_type", "")) or (
        "lymphoma_type" if predicate == TREATMENT_PREDICATE else "regimen"
    )
    object_type = _normalize_whitespace(raw_relation.get("object_type", "")) or (
        "regimen" if predicate == TREATMENT_PREDICATE else "side_effect"
    )

    raw_subject = _normalize_whitespace(raw_relation.get("subject", ""))
    raw_object = _normalize_whitespace(raw_relation.get("object", ""))
    subject = _canonicalize_entity_seed(raw_subject, subject_type)
    obj = _canonicalize_entity_seed(raw_object, object_type)

    if not subject or not obj:
        return None
    if predicate == TREATMENT_PREDICATE and obj != RCHOP_CANONICAL:
        return None
    if predicate == ADVERSE_EVENT_PREDICATE and subject != RCHOP_CANONICAL:
        return None

    return {
        "subject": subject,
        "predicate": predicate,
        "object": obj,
        "raw_subject": raw_subject,
        "raw_predicate": _normalize_whitespace(raw_relation.get("raw_predicate", "")) or predicate,
        "raw_object": raw_object,
        "subject_type": subject_type,
        "object_type": object_type,
        "evidence_mode": evidence_mode,
        "regimen_variant_raw": _normalize_whitespace(raw_relation.get("regimen_variant_raw", "")) or None,
        "source_evidence": dict(raw_relation.get("source_evidence", {})),
    }


def _dedupe_chunk_relations(relations: Iterable[Dict]) -> Tuple[List[Dict], int]:
    deduped = {}
    duplicate_count = 0
    for raw_relation in relations:
        normalized = _normalize_local_relation(raw_relation)
        if normalized is None:
            continue
        key = (
            normalized["subject"],
            normalized["predicate"],
            normalized["object"],
            normalized["evidence_mode"],
            normalized["regimen_variant_raw"] or "",
        )
        if key in deduped:
            duplicate_count += 1
            continue
        deduped[key] = normalized
    return list(deduped.values()), duplicate_count


def _load_subgraphs(input_path: Path) -> Dict:
    with input_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _aggregate_guideline_graph(
    data: Dict,
    source_file: Path,
    *,
    semantic_dedup: bool = True,
    llm_mode: str = "auto",
    semhash_threshold: float = SEMHASH_THRESHOLD,
) -> Dict:
    chunks = data.get("chunks", [])
    if not chunks:
        raise RuntimeError(f"No chunks found in {INPUT_PATH}")

    dropped_reason_counter = Counter()
    source_chunk_records = []
    local_entity_seeds: Dict[str, set[str]] = {entity_type: set() for entity_type in ENTITY_TYPES}
    raw_entity_seed_map: Dict[str, Dict[str, str]] = {entity_type: {} for entity_type in ENTITY_TYPES}
    local_relation_records: List[Dict] = []
    source_relation_mode_counter = Counter()
    local_stats = Counter()

    for chunk in chunks:
        source_chunk_records.append(_build_source_chunk_record(chunk))

        for dropped_relation in chunk.get("dropped_relations", []):
            dropped_reason_counter[str(dropped_relation.get("reason", "unknown"))] += 1

        normalized_relations, duplicate_count = _dedupe_chunk_relations(chunk.get("relations", []))
        local_stats["duplicate_relations_within_chunk"] += duplicate_count
        local_stats["local_normalized_relations"] += len(normalized_relations)

        for relation in normalized_relations:
            subject_type = str(relation["subject_type"])
            object_type = str(relation["object_type"])
            subject = str(relation["subject"])
            obj = str(relation["object"])

            local_entity_seeds[subject_type].add(subject)
            local_entity_seeds[object_type].add(obj)
            raw_entity_seed_map[subject_type][str(relation["raw_subject"])] = subject
            raw_entity_seed_map[object_type][str(relation["raw_object"])] = obj

            local_relation_records.append(relation)
            source_relation_mode_counter[str(relation["evidence_mode"])] += 1

    dedup_results = {
        entity_type: deduplicate_entity_nodes(
            local_entity_seeds[entity_type],
            entity_type,
            semantic_dedup=semantic_dedup if entity_type != "regimen" else False,
            llm_mode=llm_mode,
            semhash_threshold=semhash_threshold,
        )
        for entity_type in ENTITY_TYPES
    }

    canonical_entity_map: Dict[str, Dict[str, Dict[str, str]]] = {
        entity_type: {} for entity_type in ENTITY_TYPES
    }
    alias_clusters: Dict[str, Dict[str, set[str]]] = {
        entity_type: defaultdict(set) for entity_type in ENTITY_TYPES
    }

    for entity_type in ENTITY_TYPES:
        result = dedup_results[entity_type]
        for raw_entity, local_seed in raw_entity_seed_map[entity_type].items():
            final_entity = result.alias_map.get(local_seed, local_seed)
            concept_id = result.final_concept_ids.get(final_entity, _fallback_concept_id(entity_type, final_entity))
            canonical_entity_map[entity_type][raw_entity] = {
                "canonical_entity": final_entity,
                "concept_id": concept_id,
            }
            alias_clusters[entity_type][final_entity].add(raw_entity)

    relation_buckets: Dict[Tuple[str, str, str, str], Dict] = {}
    final_relation_mode_counter = Counter()
    for relation in local_relation_records:
        subject_type = str(relation["subject_type"])
        object_type = str(relation["object_type"])

        subject = dedup_results[subject_type].alias_map.get(str(relation["subject"]), str(relation["subject"]))
        obj = dedup_results[object_type].alias_map.get(str(relation["object"]), str(relation["object"]))
        predicate = str(relation["predicate"])
        evidence_mode = str(relation["evidence_mode"])

        subject_concept_id = dedup_results[subject_type].final_concept_ids.get(subject, _fallback_concept_id(subject_type, subject))
        object_concept_id = dedup_results[object_type].final_concept_ids.get(obj, _fallback_concept_id(object_type, obj))

        key = (subject, predicate, obj, evidence_mode)
        bucket = relation_buckets.setdefault(
            key,
            {
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "subject_type": subject_type,
                "object_type": object_type,
                "subject_concept_id": subject_concept_id,
                "object_concept_id": object_concept_id,
                "evidence_mode": evidence_mode,
                "regimen_variant_raw": set(),
                "source_evidence": [],
                "source_chunk_ids": set(),
                "source_sections": set(),
                "source_pages": set(),
            },
        )

        if relation.get("regimen_variant_raw"):
            bucket["regimen_variant_raw"].add(str(relation["regimen_variant_raw"]))

        source_evidence = dict(relation.get("source_evidence", {}))
        if source_evidence:
            bucket["source_evidence"].append(source_evidence)
            if source_evidence.get("chunk_id"):
                bucket["source_chunk_ids"].add(str(source_evidence["chunk_id"]))
            if source_evidence.get("section_title"):
                bucket["source_sections"].add(str(source_evidence["section_title"]))
            for page in source_evidence.get("page_numbers", []) or []:
                bucket["source_pages"].add(int(page))

    relationships = []
    for bucket in relation_buckets.values():
        source_evidence = _dedupe_dict_list(bucket["source_evidence"], ("chunk_id", "excerpt"))
        mentions_count = len(bucket["source_chunk_ids"]) or len(source_evidence)
        distinct_sections_count = len(bucket["source_sections"])
        final_relation_mode_counter[bucket["evidence_mode"]] += 1
        relationships.append(
            {
                "subject": bucket["subject"],
                "predicate": bucket["predicate"],
                "object": bucket["object"],
                "subject_type": bucket["subject_type"],
                "object_type": bucket["object_type"],
                "subject_concept_id": bucket["subject_concept_id"],
                "object_concept_id": bucket["object_concept_id"],
                "evidence_mode": bucket["evidence_mode"],
                "regimen_variant_raw": sorted(bucket["regimen_variant_raw"]),
                "source_evidence": source_evidence,
                "source_chunk_ids": sorted(bucket["source_chunk_ids"]),
                "source_pages": sorted(bucket["source_pages"]),
                "mentions_count": mentions_count,
                "distinct_sections_count": distinct_sections_count,
                "confidence_level": _classify_guideline_confidence(mentions_count, distinct_sections_count),
            }
        )

    relationships.sort(
        key=lambda item: (
            item["predicate"],
            item["subject"],
            item["object"],
            item["evidence_mode"],
        )
    )

    entity_type_map = {RCHOP_CANONICAL: "regimen"}
    lymphoma_entities = sorted(alias_clusters["lymphoma_type"].keys(), key=str.casefold)
    side_effect_entities = sorted(alias_clusters["side_effect"].keys(), key=str.casefold)
    for entity in lymphoma_entities:
        entity_type_map[entity] = "lymphoma_type"
    for entity in side_effect_entities:
        entity_type_map[entity] = "side_effect"

    entities = sorted(entity_type_map.keys(), key=str.casefold)
    edges_types = sorted({item["predicate"] for item in relationships}, key=str.casefold)

    return {
        "focus_mode": "guideline_rchop",
        "focus_center": RCHOP_CANONICAL,
        "source_file": str(source_file),
        "relationships": relationships,
        "entity_type_map": entity_type_map,
        "canonical_entity_map": {
            entity_type: dict(sorted(values.items(), key=lambda item: item[0].casefold()))
            for entity_type, values in canonical_entity_map.items()
        },
        "entity_alias_clusters": {
            entity_type: {
                canonical: sorted(members, key=str.casefold)
                for canonical, members in sorted(clusters.items(), key=lambda item: item[0].casefold())
            }
            for entity_type, clusters in alias_clusters.items()
        },
        "lymphoma_entities": lymphoma_entities,
        "side_effect_entities": side_effect_entities,
        "entities": entities,
        "edges_types": edges_types,
        "source_chunks": sorted(source_chunk_records, key=lambda item: item["chunk_id"] or ""),
        "dropped_relations_audit": {
            "total_dropped_relations": int(sum(dropped_reason_counter.values())),
            "reason_stats": dict(sorted(dropped_reason_counter.items(), key=lambda item: (-item[1], item[0]))),
        },
        "evidence_mode_stats": dict(sorted(final_relation_mode_counter.items(), key=lambda item: item[0])),
        "source_relation_evidence_mode_stats": dict(sorted(source_relation_mode_counter.items(), key=lambda item: item[0])),
        "entity_dedup_audit": {
            entity_type: dedup_results[entity_type].stats
            for entity_type in ENTITY_TYPES
        },
        "stats": {
            "total_source_chunks": len(chunks),
            "source_chunks_with_relations": sum(1 for chunk in chunks if chunk.get("relations")),
            "total_chunk_relations": local_stats["local_normalized_relations"],
            "local_duplicate_relations_within_chunk": local_stats["duplicate_relations_within_chunk"],
            "final_entities_count": len(entities),
            "final_relationships_count": len(relationships),
            "lymphoma_entities_count": len(lymphoma_entities),
            "side_effect_entities_count": len(side_effect_entities),
            "semantic_dedup_requested": semantic_dedup,
            "llm_dedup_mode": llm_mode,
        },
    }


def build_guideline_global_graph(
    input_path: Path,
    output_path: Path,
    *,
    semantic_dedup: bool = True,
    llm_mode: str = "auto",
    semhash_threshold: float = SEMHASH_THRESHOLD,
) -> Path:
    logger.info("Loading guideline R-CHOP subgraphs from %s", input_path)
    data = _load_subgraphs(input_path)
    graph = _aggregate_guideline_graph(
        data,
        source_file=input_path,
        semantic_dedup=semantic_dedup,
        llm_mode=llm_mode,
        semhash_threshold=semhash_threshold,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(graph, handle, ensure_ascii=False, indent=2)

    logger.info(
        "Wrote guideline global graph: %s (entities=%s, relationships=%s)",
        output_path,
        graph["stats"]["final_entities_count"],
        graph["stats"]["final_relationships_count"],
    )
    return output_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a canonical guideline-side R-CHOP global graph.")
    parser.add_argument("--input", type=Path, default=INPUT_PATH, help="Path to guideline subgraph JSON.")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH, help="Path to write the global graph JSON.")
    parser.add_argument("--skip-semantic-dedup", action="store_true", help="Skip the semantic clustering/dedup stage.")
    parser.add_argument(
        "--llm-dedup",
        choices=("auto", "on", "off"),
        default="auto",
        help="Use LLM semantic dedup inside semantic clusters. 'auto' uses it only when DEEPSEEK_API_KEY is set.",
    )
    parser.add_argument("--semhash-threshold", type=float, default=SEMHASH_THRESHOLD, help="SemHash self-dedup threshold.")
    return parser.parse_args()


def main():
    args = parse_args()
    build_guideline_global_graph(
        args.input,
        args.output,
        semantic_dedup=not args.skip_semantic_dedup,
        llm_mode=args.llm_dedup,
        semhash_threshold=args.semhash_threshold,
    )


if __name__ == "__main__":
    main()
