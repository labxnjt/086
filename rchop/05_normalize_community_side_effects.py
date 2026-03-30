import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

try:
    from rchop.canonical_maps import SIDE_EFFECT_CONCEPTS, find_community_side_effect_concept
    from rchop.focus_rules import RCHOP_CANONICAL, is_valid_side_effect_entity, normalize_focus_entity
except ModuleNotFoundError:
    from canonical_maps import SIDE_EFFECT_CONCEPTS, find_community_side_effect_concept  # type: ignore
    from focus_rules import RCHOP_CANONICAL, is_valid_side_effect_entity, normalize_focus_entity  # type: ignore


BASE_DIR = Path(__file__).resolve().parent
INPUT_PATH = BASE_DIR / "output_global_graph" / "rchop_question_graph.json"
OUTPUT_DIR = BASE_DIR / "output_global_graph"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _dedupe_posts(posts: List[Dict]) -> List[Dict]:
    deduped = {}
    for post in posts:
        task_id = str(post.get("task_id", "")).strip()
        key = task_id or repr(sorted(post.items()))
        deduped[key] = post
    return list(deduped.values())


def _author_count(posts: List[Dict]) -> int:
    authors = {
        str(post.get("author", "")).strip()
        for post in posts
        if str(post.get("author", "")).strip()
    }
    return len(authors)


def main():
    data = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    relationships = data.get("relationships", [])

    normalized_relationships: List[Dict] = []
    normalized_side_effects: Dict[str, Dict] = {}
    alias_map: Dict[str, str] = {}
    dropped_relations: List[Dict] = []

    for rel in relationships:
        predicate = str(rel.get("predicate", "")).strip()
        if predicate != "出现副作用":
            normalized_relationships.append(rel)
            continue

        raw_object = normalize_focus_entity(rel.get("object", ""))
        if not is_valid_side_effect_entity(raw_object):
            dropped_relations.append(
                {
                    "subject": rel.get("subject", ""),
                    "predicate": predicate,
                    "object": rel.get("object", ""),
                    "reason": "invalid_side_effect_after_aggregation",
                }
            )
            continue

        concept_id = find_community_side_effect_concept(raw_object)
        manual_review_needed = concept_id is None
        canonical_label_zh = SIDE_EFFECT_CONCEPTS[concept_id]["label_zh"] if concept_id else raw_object
        canonical_label_en = SIDE_EFFECT_CONCEPTS[concept_id]["label_en"] if concept_id else ""

        relation_key = f"{rel.get('subject')}|{predicate}|{canonical_label_zh}"
        bucket = normalized_side_effects.setdefault(
            relation_key,
            {
                "subject": RCHOP_CANONICAL,
                "predicate": predicate,
                "object": canonical_label_zh,
                "subject_type": "regimen",
                "object_type": "side_effect",
                "canonical_event_id": concept_id,
                "canonical_label_zh": canonical_label_zh,
                "canonical_label_en": canonical_label_en,
                "raw_terms": set(),
                "source_posts": [],
                "mentions_count": 0,
                "distinct_authors_count": 0,
                "confidence_level": rel.get("confidence_level", "low"),
                "manual_review_needed": manual_review_needed,
            },
        )

        bucket["raw_terms"].add(raw_object)
        bucket["source_posts"].extend(rel.get("source_posts", []))
        bucket["source_posts"] = _dedupe_posts(bucket["source_posts"])
        bucket["mentions_count"] = len(bucket["source_posts"])
        bucket["distinct_authors_count"] = _author_count(bucket["source_posts"])
        bucket["manual_review_needed"] = bucket["manual_review_needed"] or manual_review_needed

        alias_map[raw_object] = canonical_label_zh

    for bucket in normalized_side_effects.values():
        bucket["raw_terms"] = sorted(bucket["raw_terms"])
        normalized_relationships.append(bucket)

    normalized_relationships.sort(key=lambda item: int(item.get("mentions_count", 0) or 0), reverse=True)

    entity_type_map = {RCHOP_CANONICAL: "regimen"}
    lymphoma_entities = sorted(data.get("lymphoma_entities", []))
    side_effect_entities = []

    for entity in lymphoma_entities:
        entity_type_map[entity] = "lymphoma_type"

    community_side_effects_output = []
    for rel in normalized_relationships:
        if rel.get("predicate") != "出现副作用":
            continue
        side_effect_entities.append(rel["object"])
        entity_type_map[rel["object"]] = "side_effect"
        community_side_effects_output.append(
            {
                "canonical_event_id": rel.get("canonical_event_id"),
                "canonical_label_zh": rel.get("canonical_label_zh", rel.get("object")),
                "canonical_label_en": rel.get("canonical_label_en", ""),
                "raw_terms": rel.get("raw_terms", []),
                "mentions_count": rel.get("mentions_count", 0),
                "distinct_authors_count": rel.get("distinct_authors_count", 0),
                "manual_review_needed": rel.get("manual_review_needed", False),
                "source_posts": rel.get("source_posts", []),
            }
        )

    normalized_graph = {
        **data,
        "relationships": normalized_relationships,
        "entity_type_map": entity_type_map,
        "entities": sorted(entity_type_map.keys()),
        "lymphoma_entities": lymphoma_entities,
        "side_effect_entities": sorted(set(side_effect_entities)),
        "side_effect_alias_map": dict(sorted(alias_map.items(), key=lambda item: item[0])),
        "normalization_audit": {
            "dropped_relations": dropped_relations,
            "resolved_side_effect_relations": sum(1 for item in community_side_effects_output if item["canonical_event_id"]),
            "unresolved_side_effect_relations": sum(1 for item in community_side_effects_output if not item["canonical_event_id"]),
            "dropped_side_effect_relations": len(dropped_relations),
        },
    }

    normalized_graph["stats"] = {
        **data.get("stats", {}),
        "normalized_side_effect_entities_count": len(normalized_graph["side_effect_entities"]),
    }

    normalized_graph_path = OUTPUT_DIR / "rchop_question_graph_normalized.json"
    normalized_side_effects_path = OUTPUT_DIR / "community_side_effects_normalized.json"
    normalized_graph_path.write_text(json.dumps(normalized_graph, ensure_ascii=False, indent=2), encoding="utf-8")
    normalized_side_effects_path.write_text(
        json.dumps(community_side_effects_output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
