from collections import defaultdict
from typing import Dict, Iterable, List

try:
    from rchop_pipeline.focus_rules import (
        RCHOP_CANONICAL,
        is_rchop_focus_relation,
        is_valid_side_effect_entity,
        normalize_focus_relation,
        unique_preserve_order,
    )
except ModuleNotFoundError:
    from focus_rules import (  # type: ignore
        RCHOP_CANONICAL,
        is_rchop_focus_relation,
        is_valid_side_effect_entity,
        normalize_focus_relation,
        unique_preserve_order,
    )


def filter_focus_relationships(relationships: Iterable[Dict]) -> List[Dict[str, str]]:
    filtered: List[Dict[str, str]] = []
    seen = set()

    for rel in relationships:
        subject = str(rel.get("subject", "")).strip()
        predicate = str(rel.get("predicate", "")).strip()
        obj = str(rel.get("object", "")).strip()
        if not is_rchop_focus_relation(subject, predicate, obj):
            continue

        subject, predicate, obj = normalize_focus_relation(subject, predicate, obj)
        key = (subject, predicate, obj)
        if key in seen:
            continue
        seen.add(key)
        filtered.append({"subject": subject, "predicate": predicate, "object": obj})

    return filtered


def build_focus_entity_groups(relationships: Iterable[Dict]) -> Dict[str, List[str]]:
    lymphoma_entities: List[str] = []
    side_effect_entities: List[str] = []

    for rel in relationships:
        subject = str(rel.get("subject", "")).strip()
        predicate = str(rel.get("predicate", "")).strip()
        obj = str(rel.get("object", "")).strip()

        if predicate == "治疗方案" and obj == RCHOP_CANONICAL and subject:
            lymphoma_entities.append(subject)
        elif predicate == "出现副作用" and subject == RCHOP_CANONICAL and obj and is_valid_side_effect_entity(obj):
            side_effect_entities.append(obj)

    return {
        "lymphoma_entities": sorted(unique_preserve_order(lymphoma_entities)),
        "side_effect_entities": sorted(unique_preserve_order(side_effect_entities)),
    }


def build_entity_type_map(entity_groups: Dict[str, List[str]]) -> Dict[str, str]:
    entity_type_map = {RCHOP_CANONICAL: "regimen"}
    for entity in entity_groups.get("lymphoma_entities", []):
        entity_type_map[entity] = "lymphoma_type"
    for entity in entity_groups.get("side_effect_entities", []):
        entity_type_map[entity] = "side_effect"
    return entity_type_map


def build_focus_export(relationships: Iterable[Dict]) -> Dict:
    merged: Dict[tuple, Dict] = {}
    task_ids_by_key = defaultdict(set)

    for rel in relationships:
        subject = str(rel.get("subject", "")).strip()
        predicate = str(rel.get("predicate", "")).strip()
        obj = str(rel.get("object", "")).strip()
        if not is_rchop_focus_relation(subject, predicate, obj):
            continue

        subject, predicate, obj = normalize_focus_relation(subject, predicate, obj)
        key = (subject, predicate, obj)

        bucket = merged.setdefault(
            key,
            {
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "subject_type": "lymphoma_type" if predicate == "治疗方案" else "regimen",
                "object_type": "regimen" if predicate == "治疗方案" else "side_effect",
                "source_posts": [],
                "mentions_count": 0,
                "distinct_authors_count": 0,
                "confidence_level": rel.get("confidence_level", "low"),
            },
        )

        for post in rel.get("source_posts", []):
            task_id = str(post.get("task_id", "")).strip()
            dedup_key = task_id or repr(sorted(post.items()))
            if dedup_key in task_ids_by_key[key]:
                continue
            task_ids_by_key[key].add(dedup_key)
            bucket["source_posts"].append(post)

        bucket["mentions_count"] = len(bucket["source_posts"]) or int(rel.get("mentions_count", 0) or 0)
        authors = {
            str(post.get("author")).strip()
            for post in bucket["source_posts"]
            if str(post.get("author", "")).strip()
        }
        bucket["distinct_authors_count"] = len(authors) or int(rel.get("distinct_authors_count", 0) or 0)

    filtered_relationships = sorted(
        merged.values(),
        key=lambda item: int(item.get("mentions_count", 0) or 0),
        reverse=True,
    )
    groups = build_focus_entity_groups(filtered_relationships)
    entity_type_map = build_entity_type_map(groups)

    return {
        "focus_center": RCHOP_CANONICAL,
        "relationships": filtered_relationships,
        "entity_type_map": entity_type_map,
        **groups,
    }
