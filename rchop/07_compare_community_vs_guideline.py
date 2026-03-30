import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

try:
    from rchop.canonical_maps import LYMPHOMA_TYPE_CONCEPTS, SIDE_EFFECT_CONCEPTS, find_lymphoma_type_matches
except ModuleNotFoundError:
    from canonical_maps import LYMPHOMA_TYPE_CONCEPTS, SIDE_EFFECT_CONCEPTS, find_lymphoma_type_matches  # type: ignore


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output_global_graph"


def _write_csv(path: Path, rows: List[Dict], fieldnames: List[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file_handle:
        writer = csv.DictWriter(file_handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _dedupe_posts(posts: List[Dict]) -> List[Dict]:
    deduped = {}
    for post in posts:
        task_id = str(post.get("task_id", "")).strip()
        key = task_id or repr(sorted(post.items()))
        deduped[key] = post
    return list(deduped.values())


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_side_effect_report() -> List[Dict]:
    community_side_effects = load_json(OUTPUT_DIR / "community_side_effects_normalized.json")
    guideline_side_effects = load_json(OUTPUT_DIR / "guideline_rchop_side_effects_raw.json")

    community_by_id: Dict[str, Dict] = {}
    unresolved_community_rows: List[Dict] = []
    for item in community_side_effects:
        concept_id = item.get("canonical_event_id")
        if not concept_id:
            unresolved_community_rows.append(
                {
                    "canonical_event_id": "",
                    "canonical_label_zh": item.get("canonical_label_zh", ""),
                    "canonical_label_en": item.get("canonical_label_en", ""),
                    "community_terms": " / ".join(item.get("raw_terms", [])),
                    "guideline_terms": "",
                    "community_mentions_count": item.get("mentions_count", 0),
                    "community_authors_count": item.get("distinct_authors_count", 0),
                    "guideline_evidence_count": 0,
                    "guideline_docs": "",
                    "status": "manual_review",
                    "manual_review_needed": True,
                }
            )
            continue
        bucket = community_by_id.setdefault(
            concept_id,
            {
                "raw_terms": set(),
                "mentions_count": 0,
                "distinct_authors_count": 0,
                "source_posts": [],
            },
        )
        bucket["raw_terms"].update(item.get("raw_terms", []))
        bucket["source_posts"].extend(item.get("source_posts", []))
        bucket["source_posts"] = _dedupe_posts(bucket["source_posts"])
        bucket["mentions_count"] = len(bucket["source_posts"])
        bucket["distinct_authors_count"] = len(
            {
                str(post.get("author", "")).strip()
                for post in bucket["source_posts"]
                if str(post.get("author", "")).strip()
            }
        )

    guideline_by_id: Dict[str, Dict] = {}
    for item in guideline_side_effects:
        concept_id = item.get("canonical_event_id")
        if not concept_id:
            continue
        bucket = guideline_by_id.setdefault(
            concept_id,
            {"terms": set(), "docs": set(), "evidence_count": 0},
        )
        bucket["terms"].add(item.get("term_raw", ""))
        bucket["docs"].add(item.get("doc_id", ""))
        bucket["evidence_count"] += 1

    all_ids = sorted(set(community_by_id) | set(guideline_by_id))
    rows: List[Dict] = []
    for concept_id in all_ids:
        concept_meta = SIDE_EFFECT_CONCEPTS.get(concept_id, {})
        community_item = community_by_id.get(concept_id, {})
        guideline_item = guideline_by_id.get(concept_id, {})

        if concept_id in community_by_id and concept_id in guideline_by_id:
            status = "shared"
        elif concept_id in community_by_id:
            status = "community_only"
        else:
            status = "guideline_only"

        manual_review_needed = False
        if status == "community_only":
            manual_review_needed = (
                int(community_item.get("mentions_count", 0) or 0) < 2
                or int(community_item.get("distinct_authors_count", 0) or 0) < 2
            )

        rows.append(
            {
                "canonical_event_id": concept_id,
                "canonical_label_zh": concept_meta.get("label_zh", ""),
                "canonical_label_en": concept_meta.get("label_en", ""),
                "community_terms": " / ".join(sorted(community_item.get("raw_terms", []))),
                "guideline_terms": " / ".join(sorted(guideline_item.get("terms", []))),
                "community_mentions_count": community_item.get("mentions_count", 0),
                "community_authors_count": community_item.get("distinct_authors_count", 0),
                "guideline_evidence_count": guideline_item.get("evidence_count", 0),
                "guideline_docs": " / ".join(sorted(guideline_item.get("docs", []))),
                "status": status,
                "manual_review_needed": manual_review_needed,
            }
        )

    rows.extend(unresolved_community_rows)
    rows.sort(key=lambda item: (item["status"], -int(item.get("community_mentions_count", 0) or 0), item["canonical_label_zh"]))
    return rows


def build_lymphoma_type_report() -> List[Dict]:
    normalized_graph = load_json(OUTPUT_DIR / "rchop_question_graph_normalized.json")
    guideline_types = load_json(OUTPUT_DIR / "guideline_rchop_lymphoma_types_raw.json")

    community_type_rows: List[Dict] = []
    unresolved_rows: List[Dict] = []
    for rel in normalized_graph.get("relationships", []):
        if rel.get("predicate") != "治疗方案":
            continue
        subject = str(rel.get("subject", "")).strip()
        matches = find_lymphoma_type_matches(subject)
        if not matches:
            unresolved_rows.append(
                {
                    "canonical_type_id": "",
                    "canonical_label_zh": subject,
                    "canonical_label_en": "",
                    "community_terms": subject,
                    "community_mentions_count": rel.get("mentions_count", 0),
                    "guideline_terms": "",
                    "guideline_docs": "",
                    "status": "manual_review",
                    "manual_review_needed": True,
                }
            )
            continue
        for match in matches:
            community_type_rows.append(
                {
                    "canonical_type_id": match["concept_id"],
                    "raw_term": subject,
                    "mentions_count": rel.get("mentions_count", 0),
                }
            )

    community_by_id: Dict[str, Dict] = {}
    for row in community_type_rows:
        concept_id = row.get("canonical_type_id")
        if not concept_id:
            continue
        bucket = community_by_id.setdefault(
            concept_id,
            {"terms": set(), "mentions_count": 0},
        )
        bucket["terms"].add(row.get("raw_term", ""))
        bucket["mentions_count"] += int(row.get("mentions_count", 0) or 0)

    guideline_by_id: Dict[str, Dict] = {}
    for item in guideline_types:
        concept_id = item.get("canonical_type_id")
        if not concept_id:
            continue
        bucket = guideline_by_id.setdefault(
            concept_id,
            {"terms": set(), "docs": set()},
        )
        bucket["terms"].add(item.get("term_raw", ""))
        bucket["docs"].add(item.get("doc_id", ""))

    all_ids = sorted(set(community_by_id) | set(guideline_by_id))
    rows: List[Dict] = []
    for concept_id in all_ids:
        concept_meta = LYMPHOMA_TYPE_CONCEPTS.get(concept_id, {})
        if concept_id in community_by_id and concept_id in guideline_by_id:
            status = "both"
        elif concept_id in community_by_id:
            status = "community_supported"
        else:
            status = "guideline_supported"

        rows.append(
            {
                "canonical_type_id": concept_id,
                "canonical_label_zh": concept_meta.get("label_zh", ""),
                "canonical_label_en": concept_meta.get("label_en", ""),
                "community_terms": " / ".join(sorted(community_by_id.get(concept_id, {}).get("terms", []))),
                "community_mentions_count": community_by_id.get(concept_id, {}).get("mentions_count", 0),
                "guideline_terms": " / ".join(sorted(guideline_by_id.get(concept_id, {}).get("terms", []))),
                "guideline_docs": " / ".join(sorted(guideline_by_id.get(concept_id, {}).get("docs", []))),
                "status": status,
                "manual_review_needed": False,
            }
        )

    rows.extend(unresolved_rows)
    rows.sort(key=lambda item: (item["status"], item["canonical_label_zh"], item.get("community_terms", "")))
    return rows


def main():
    side_effect_rows = build_side_effect_report()
    lymphoma_type_rows = build_lymphoma_type_report()

    side_effect_json = OUTPUT_DIR / "rchop_side_effect_gap_report.json"
    side_effect_csv = OUTPUT_DIR / "rchop_side_effect_gap_report.csv"
    lymphoma_json = OUTPUT_DIR / "rchop_lymphoma_type_summary.json"
    lymphoma_csv = OUTPUT_DIR / "rchop_lymphoma_type_summary.csv"

    side_effect_json.write_text(json.dumps(side_effect_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    lymphoma_json.write_text(json.dumps(lymphoma_type_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    _write_csv(
        side_effect_csv,
        side_effect_rows,
        [
            "canonical_event_id",
            "canonical_label_zh",
            "canonical_label_en",
            "community_terms",
            "guideline_terms",
            "community_mentions_count",
            "community_authors_count",
            "guideline_evidence_count",
            "guideline_docs",
            "status",
            "manual_review_needed",
        ],
    )
    _write_csv(
        lymphoma_csv,
        lymphoma_type_rows,
        [
            "canonical_type_id",
            "canonical_label_zh",
            "canonical_label_en",
            "community_terms",
            "community_mentions_count",
            "guideline_terms",
            "guideline_docs",
            "status",
            "manual_review_needed",
        ],
    )


if __name__ == "__main__":
    main()
