import json
import re
from pathlib import Path
from typing import Dict, List

try:
    from rchop.canonical_maps import find_guideline_side_effect_matches, find_lymphoma_type_matches
except ModuleNotFoundError:
    from canonical_maps import find_guideline_side_effect_matches, find_lymphoma_type_matches  # type: ignore


BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
GUIDELINE_DIR = ROOT_DIR / "guidence"
OUTPUT_DIR = BASE_DIR / "output_global_graph"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

RCHOP_RE = re.compile(r"(?i)\b\d*\s*r\s*[- ]?\s*chop(?:-\d+)?\b")
HEADING_RE = re.compile(r"^(#+)\s+(.*)$")
REFERENCE_START_RE = re.compile(r"^\d+[\.\)]\s")


def _flush_paragraph(paragraphs: List[Dict], paragraph_lines: List[str], headings: List[str], paragraph_index: int) -> int:
    if not paragraph_lines:
        return paragraph_index

    text = " ".join(line.strip() for line in paragraph_lines if line.strip())
    text = re.sub(r"\s+", " ", text).strip()
    if text:
        paragraphs.append(
            {
                "paragraph_index": paragraph_index,
                "heading_path": " > ".join(headings),
                "text": text,
            }
        )
        return paragraph_index + 1
    return paragraph_index


def parse_markdown_paragraphs(text: str) -> List[Dict]:
    paragraphs: List[Dict] = []
    headings: List[str] = []
    paragraph_lines: List[str] = []
    paragraph_index = 0

    for raw_line in text.splitlines() + [""]:
        line = raw_line.strip()
        heading_match = HEADING_RE.match(line)
        if heading_match:
            paragraph_index = _flush_paragraph(paragraphs, paragraph_lines, headings, paragraph_index)
            paragraph_lines = []

            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()
            headings = headings[: level - 1]
            headings.append(heading_text)
            continue

        if line:
            paragraph_lines.append(line)
        else:
            paragraph_index = _flush_paragraph(paragraphs, paragraph_lines, headings, paragraph_index)
            paragraph_lines = []

    return paragraphs


def is_reference_paragraph(text: str) -> bool:
    lowered = text.lower()
    if "available at:" in lowered:
        return True
    if REFERENCE_START_RE.match(text):
        return True
    if " et al." in lowered and any(
        token in lowered
        for token in (
            "j clin oncol",
            "blood",
            "lancet",
            "n engl j med",
            "haematologica",
            "leuk lymphoma",
            "blood adv",
            "ann hematol",
        )
    ):
        return True
    return False


def extract_guideline_facts(doc_id: str, path: Path) -> List[Dict]:
    paragraphs = parse_markdown_paragraphs(path.read_text(encoding="utf-8", errors="ignore"))
    facts: List[Dict] = []

    for paragraph in paragraphs:
        text = paragraph["text"]
        if not RCHOP_RE.search(text):
            continue
        if is_reference_paragraph(text):
            continue

        heading_path = paragraph["heading_path"]
        disease_matches = find_lymphoma_type_matches(f"{heading_path} {text}")
        side_effect_matches = find_guideline_side_effect_matches(text)

        for match in disease_matches:
            facts.append(
                {
                    "doc_id": doc_id,
                    "paragraph_index": paragraph["paragraph_index"],
                    "heading_path": heading_path,
                    "fact_type": "lymphoma_type",
                    "term_raw": match["matched_text"],
                    "canonical_type_id": match["concept_id"],
                    "canonical_label_zh": match["label_zh"],
                    "canonical_label_en": match["label_en"],
                    "evidence_text": text,
                }
            )

        for match in side_effect_matches:
            facts.append(
                {
                    "doc_id": doc_id,
                    "paragraph_index": paragraph["paragraph_index"],
                    "heading_path": heading_path,
                    "fact_type": "side_effect",
                    "term_raw": match["matched_text"],
                    "canonical_event_id": match["concept_id"],
                    "canonical_label_zh": match["label_zh"],
                    "canonical_label_en": match["label_en"],
                    "evidence_text": text,
                }
            )

    return facts


def _dedupe_facts(facts: List[Dict], key_fields: List[str]) -> List[Dict]:
    deduped: Dict[str, Dict] = {}
    for fact in facts:
        key = "|".join(str(fact.get(field, "")) for field in key_fields)
        deduped[key] = fact
    return list(deduped.values())


def main():
    docs = {
        "b-cell": GUIDELINE_DIR / "b-cell" / "full.md",
        "hodgkins": GUIDELINE_DIR / "hodgkins" / "full.md",
        "t-cell": GUIDELINE_DIR / "t-cell" / "full.md",
    }

    facts: List[Dict] = []
    for doc_id, path in docs.items():
        if path.exists():
            facts.extend(extract_guideline_facts(doc_id, path))

    facts = _dedupe_facts(facts, ["doc_id", "paragraph_index", "fact_type", "term_raw"])
    side_effects = [fact for fact in facts if fact["fact_type"] == "side_effect"]
    lymphoma_types = [fact for fact in facts if fact["fact_type"] == "lymphoma_type"]

    (OUTPUT_DIR / "guideline_rchop_facts.json").write_text(
        json.dumps(facts, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (OUTPUT_DIR / "guideline_rchop_side_effects_raw.json").write_text(
        json.dumps(side_effects, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (OUTPUT_DIR / "guideline_rchop_lymphoma_types_raw.json").write_text(
        json.dumps(lymphoma_types, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
