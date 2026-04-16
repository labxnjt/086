from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import RCHOP_COMPARISON_DIR, RCHOP_COMPARISON_JSON

OUTPUT_DIR = RCHOP_COMPARISON_DIR
INPUT_PATH = RCHOP_COMPARISON_JSON

FULL_OUTPUT_PATH = OUTPUT_DIR / "comparison_pure_concepts_full.csv"
REPORT_OUTPUT_PATH = OUTPUT_DIR / "comparison_pure_concepts_report_ready.csv"
UNCERTAIN_OUTPUT_PATH = OUTPUT_DIR / "comparison_uncertain_concepts.csv"

GROUP_SPECS = (
    ("community_only_side_effects", "社群独有副作用", "side_effect"),
    ("guideline_only_side_effects", "指南独有副作用", "side_effect"),
    ("matched_side_effects", "社群与指南重合副作用", "side_effect"),
    ("guideline_supported_lymphoma_types_for_exact_rchop", "指南支持淋巴瘤类型（精确R-CHOP）", "lymphoma_type"),
    ("guideline_supported_lymphoma_types_for_cross_reference_to_dlbcl", "指南支持淋巴瘤类型（按DLBCL交叉引用）", "lymphoma_type"),
    ("guideline_supported_lymphoma_types_for_rchop_family_variant", "指南支持淋巴瘤类型（R-CHOP family）", "lymphoma_type"),
    ("matched_lymphoma_mentions", "社群与指南重合淋巴瘤类型", "lymphoma_type"),
    ("community_only_lymphoma_mentions", "社群独有淋巴瘤类型", "lymphoma_type"),
)

REPORT_GROUP_KEYS = {
    "community_only_side_effects",
    "guideline_supported_lymphoma_types_for_exact_rchop",
    "guideline_supported_lymphoma_types_for_cross_reference_to_dlbcl",
    "community_only_lymphoma_mentions",
}

FULL_HEADERS = ["结果分组", "概念类型", "中文概念", "英文概念"]
UNCERTAIN_HEADERS = ["概念类型", "原始概念", "未决原因"]


def _concept_type_label(concept_type: str) -> str:
    if concept_type == "side_effect":
        return "副作用"
    if concept_type == "lymphoma_type":
        return "淋巴瘤类型"
    return concept_type


def _normalize_text(value: object) -> str:
    return str(value or "").strip()


def _is_raw_like_concept(item: dict) -> bool:
    concept_id = _normalize_text(item.get("concept_id"))
    return ":raw:" in concept_id


def _build_row(group_label: str, concept_type: str, item: dict) -> dict[str, str]:
    return {
        "结果分组": group_label,
        "概念类型": _concept_type_label(concept_type),
        "中文概念": _normalize_text(item.get("label_zh")),
        "英文概念": _normalize_text(item.get("label_en")),
    }


def _dedupe_rows(rows: list[dict[str, str]], headers: list[str]) -> list[dict[str, str]]:
    seen = set()
    deduped: list[dict[str, str]] = []
    for row in rows:
        key = tuple(row[header] for header in headers)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    comparison = json.loads(INPUT_PATH.read_text(encoding="utf-8"))

    full_rows: list[dict[str, str]] = []
    report_rows: list[dict[str, str]] = []

    for group_key, group_label, concept_type in GROUP_SPECS:
        for item in comparison.get(group_key, []):
            row = _build_row(group_label, concept_type, item)
            full_rows.append(row)

            if group_key not in REPORT_GROUP_KEYS:
                continue
            if group_key in {
                "community_only_side_effects",
                "community_only_lymphoma_mentions",
            } and _is_raw_like_concept(item):
                continue
            report_rows.append(row)

    uncertain_rows = [
        {
            "概念类型": _concept_type_label(_normalize_text(item.get("concept_type"))),
            "原始概念": _normalize_text(item.get("raw_text")),
            "未决原因": _normalize_text(item.get("reason")),
        }
        for item in comparison.get("uncertain_alignment_items", [])
        if _normalize_text(item.get("raw_text"))
    ]

    full_rows = _dedupe_rows(full_rows, FULL_HEADERS)
    report_rows = _dedupe_rows(report_rows, FULL_HEADERS)
    uncertain_rows = _dedupe_rows(uncertain_rows, UNCERTAIN_HEADERS)

    _write_csv(FULL_OUTPUT_PATH, FULL_HEADERS, full_rows)
    _write_csv(REPORT_OUTPUT_PATH, FULL_HEADERS, report_rows)
    _write_csv(UNCERTAIN_OUTPUT_PATH, UNCERTAIN_HEADERS, uncertain_rows)

    print(f"Wrote {FULL_OUTPUT_PATH}")
    print(f"Wrote {REPORT_OUTPUT_PATH}")
    print(f"Wrote {UNCERTAIN_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
