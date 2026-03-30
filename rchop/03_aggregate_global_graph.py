import json
import logging
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from typing import Dict, List

try:
    from rchop.focus_graph import build_focus_export
    from rchop.focus_rules import (
        RCHOP_CANONICAL,
        is_rchop_focus_relation,
        normalize_focus_relation,
    )
except ModuleNotFoundError:
    from focus_graph import build_focus_export  # type: ignore
    from focus_rules import (  # type: ignore
        RCHOP_CANONICAL,
        is_rchop_focus_relation,
        normalize_focus_relation,
    )


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "output_subgraphs"
OUTPUT_DIR = BASE_DIR / "output_global_graph"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def classify_evidence_level(mentions_count: int, distinct_authors_count: int) -> str:
    if mentions_count >= 5 and distinct_authors_count >= 3:
        return "high"
    if mentions_count >= 2 and distinct_authors_count >= 2:
        return "medium"
    return "low"


def main():
    logger.info("Loading R-CHOP question subgraphs from %s", INPUT_DIR)
    files = sorted(INPUT_DIR.glob("*.json"))
    if not files:
        logger.warning("No subgraph JSON files found. Please run rchop/02_extract_subgraphs.py first.")
        return

    relation_tracker = defaultdict(list)
    dropped_reason_counter = defaultdict(int)
    total_dropped_relations = 0
    total_posts_loaded = 0

    for file_path in files:
        with file_path.open("r", encoding="utf-8") as file_handle:
            data = json.load(file_handle)

        total_posts_loaded += len(data)
        for post in data:
            if post.get("focus_mode") != "rchop_question":
                continue

            metadata = deepcopy(post.get("metadata", {}))
            metadata["task_id"] = post.get("task_id", "")
            metadata["record_id"] = post.get("record_id", "")
            metadata["focus_terms_detected"] = post.get("focus_terms_detected", [])

            for relation in post.get("relations", []):
                if len(relation) != 3:
                    continue

                subject, predicate, obj = normalize_focus_relation(*relation)
                if not subject or not predicate or not obj:
                    dropped_reason_counter["empty_field"] += 1
                    total_dropped_relations += 1
                    continue

                if not is_rchop_focus_relation(subject, predicate, obj):
                    dropped_reason_counter["outside_rchop_focus"] += 1
                    total_dropped_relations += 1
                    continue

                relation_tracker[(subject, predicate, obj)].append(metadata)

            for dropped in post.get("dropped_relations", []):
                reason = str(dropped.get("reason", "unknown"))
                dropped_reason_counter[reason] += 1
                total_dropped_relations += 1

    logger.info("Focused aggregation complete. Raw relation pairs=%s", len(relation_tracker))

    final_relations_list: List[Dict] = []
    for (subject, predicate, obj), metas in relation_tracker.items():
        dedup_meta_by_task = {meta.get("task_id", ""): meta for meta in metas if meta.get("task_id")}
        unique_metas = list(dedup_meta_by_task.values()) if dedup_meta_by_task else metas

        mentions_count = len(unique_metas)
        authors = {
            str(meta.get("author")).strip()
            for meta in unique_metas
            if str(meta.get("author", "")).strip()
        }
        distinct_authors_count = len(authors)
        confidence_level = classify_evidence_level(mentions_count, distinct_authors_count)

        times = [str(meta.get("time")).strip() for meta in unique_metas if str(meta.get("time", "")).strip()]
        first_seen_time = min(times) if times else None
        last_seen_time = max(times) if times else None

        final_relations_list.append(
            {
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "source_posts": unique_metas,
                "mentions_count": mentions_count,
                "distinct_authors_count": distinct_authors_count,
                "confidence_level": confidence_level,
                "first_seen_time": first_seen_time,
                "last_seen_time": last_seen_time,
            }
        )

    final_relations_list.sort(key=lambda item: item["mentions_count"], reverse=True)

    question_graph = build_focus_export(final_relations_list)
    question_graph["focus_mode"] = "rchop_question"
    question_graph["focus_center"] = RCHOP_CANONICAL
    question_graph["entities"] = sorted(question_graph["entity_type_map"].keys())
    question_graph["edges_types"] = sorted({item["predicate"] for item in question_graph["relationships"]})
    question_graph["dropped_relations_audit"] = {
        "total_dropped_relations": total_dropped_relations,
        "reason_stats": dict(sorted(dropped_reason_counter.items(), key=lambda item: item[1], reverse=True)),
    }
    question_graph["stats"] = {
        "total_posts_processed": total_posts_loaded,
        "final_entities_count": len(question_graph["entities"]),
        "final_relationships_count": len(question_graph["relationships"]),
        "lymphoma_entities_count": len(question_graph["lymphoma_entities"]),
        "side_effect_entities_count": len(question_graph["side_effect_entities"]),
        "factual_only": True,
    }

    output_path = OUTPUT_DIR / "rchop_question_graph.json"
    with output_path.open("w", encoding="utf-8") as file_handle:
        json.dump(question_graph, file_handle, ensure_ascii=False, indent=2)

    logger.info("Wrote focused question graph: %s", output_path)


if __name__ == "__main__":
    main()
