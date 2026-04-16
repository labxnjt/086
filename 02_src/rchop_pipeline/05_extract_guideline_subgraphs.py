import argparse
import html
import json
import logging
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, Iterable, List, Literal, Sequence, Set, Tuple, Type

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import dspy
from pydantic import BaseModel, create_model

from shared.project_paths import GUIDELINE_B_CELL_PARSED_JSON, RCHOP_GUIDELINE_SUBGRAPHS_JSON, ensure_parent

try:
    from rchop_pipeline.focus_rules import RCHOP_CANONICAL, unique_preserve_order
except ModuleNotFoundError:
    from focus_rules import RCHOP_CANONICAL, unique_preserve_order  # type: ignore


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
logging.getLogger("dspy").setLevel(logging.WARNING)


MODEL = os.getenv("DEEPSEEK_MODEL") or "deepseek/deepseek-chat"
API_BASE = os.getenv("DEEPSEEK_API_BASE") or "https://api.deepseek.com"
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MAX_TOKENS = 8192
TEMPERATURE = 0.1

DEFAULT_INPUT_PATH = GUIDELINE_B_CELL_PARSED_JSON
DEFAULT_OUTPUT_PATH = ensure_parent(RCHOP_GUIDELINE_SUBGRAPHS_JSON)

MAX_WORKERS = 8
MAX_RETRIES = 3
MAX_LITERAL_ENTITIES = 80
MIN_REQUEST_INTERVAL_SEC = 0.1
NEIGHBOR_RADIUS = 1
MAX_LLM_SOURCE_CHARS = 9000
MAX_SOURCE_EVIDENCE_CHARS = 1800

RELEVANT_BLOCK_TYPES = {"title", "paragraph", "list", "table"}
NOISE_BLOCK_TYPES = {"page_header", "page_footer", "page_number", "page_footnote", "page_aside_text", "image"}
CANONICAL_PREDICATES: Tuple[str, ...] = ("治疗方案", "出现副作用")

EXACT_RCHOP_RE = re.compile(r"(?i)\b\d*\s*r\s*[- ]?\s*chop(?:[- ]?(?:14|21))?\b")
EXACT_RCHOP_ALIAS_PATTERNS: Tuple[re.Pattern[str], ...] = (
    EXACT_RCHOP_RE,
    re.compile(r"(?i)\bchop(?:\s+chemotherapy)?\s*(?:plus|\+)\s*rituximab\b"),
    re.compile(r"(?i)\brituximab\s*(?:plus|\+)\s*chop(?:\s+chemotherapy)?\b"),
    re.compile(r"(?i)\bcombination of rituximab and chop(?:\s+chemotherapy)?\b"),
    re.compile(r"(?i)\brituximab in combination with chop(?:\s+chemotherapy)?\b"),
    re.compile(r"(?i)\bcyclophosphamide,\s*doxorubicin,\s*vincristine,\s*and prednisone with rituximab\b"),
)
FAMILY_VARIANT_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("R-mini-CHOP", re.compile(r"(?i)\br\s*[- ]?mini\s*[- ]?chop\b")),
    ("RCHOPe", re.compile(r"(?i)\br\s*[- ]?chop[e]\b")),
    ("R-CHOP-like", re.compile(r"(?i)\br\s*[- ]?chop\s*[- ]?like\b")),
    ("alternating RCHOP", re.compile(r"(?i)\balternating\s+r\s*[- ]?\s*chop\b")),
)
RCHOP_FAMILY_RE = re.compile(
    r"(?i)\b(?:\d*\s*r\s*[- ]?\s*chop(?:[- ]?(?:14|21))?|r\s*[- ]?mini\s*[- ]?chop|r\s*[- ]?chop[e]|r\s*[- ]?chop\s*[- ]?like|alternating\s+r\s*[- ]?\s*chop)\b"
)
COMPARATIVE_RCHOP_PATTERNS = (
    re.compile(r"(?i)\bversus\b"),
    re.compile(r"(?i)\bvs\.?\b"),
    re.compile(r"(?i)\bcompared with\b"),
    re.compile(r"(?i)\bfor\s+r\s*[- ]?\s*chop\b"),
)
DIRECT_CROSS_REFERENCE_PATTERNS = (
    re.compile(r"(?i)\btreated as dlbcl\b"),
    re.compile(r"(?i)\bmanage(?:d)? as dlbcl\b"),
    re.compile(r"(?i)\bcommonly treated as dlbcl\b"),
    re.compile(r"(?i)\bdiagnosed and treated as a dlbcl\b"),
    re.compile(r"(?i)\btreated with anthracycline-based.*dlbcl\b"),
    re.compile(r"(?i)\bregimens recommended for (?:first-line therapy for )?dlbcl\b"),
)

GENERIC_ENTITY_BLACKLIST = {
    "r-chop family",
    "r-chop regimen",
    "treatment",
    "regimen",
    "regimens",
    "therapy",
    "adverse event",
    "adverse events",
    "side effect",
    "side effects",
    "toxicity",
    "toxicities",
}
GENERIC_SIDE_EFFECT_BLACKLIST = {
    "adverse event",
    "adverse events",
    "side effect",
    "side effects",
    "toxicity",
    "toxicities",
    "toxicity profile",
    "safety profile",
    "clinical benefit",
    "efficacy",
    "response",
    "survival",
    "monitoring",
}
NON_RCHOP_SIDE_EFFECT_PATTERNS = (
    "rituximab-related",
    "methotrexate toxicity",
    "rt toxicity",
    "radiation toxicity",
    "immunotherapy-related",
)
LIKELY_LYMPHOMA_PATTERNS = (
    re.compile(r"(?i)\blymphoma\b"),
    re.compile(r"(?i)\bdlbcl\b"),
    re.compile(r"(?i)\bpmbl\b"),
    re.compile(r"(?i)\bhgbl\b"),
    re.compile(r"(?i)\bmcl\b"),
    re.compile(r"(?i)\bmzl\b"),
    re.compile(r"(?i)\bptld\b"),
    re.compile(r"(?i)\bpel\b"),
    re.compile(r"(?i)\bburkitt\b"),
    re.compile(r"(?i)\bfollicular\b"),
    re.compile(r"(?i)\bplasmablastic\b"),
)
PREDICATE_ALIAS_MAP = {
    "治疗方案": "治疗方案",
    "治疗": "治疗方案",
    "接受治疗": "治疗方案",
    "recommended treatment": "治疗方案",
    "treatment": "治疗方案",
    "recommended regimen": "治疗方案",
    "regimen": "治疗方案",
    "used for": "治疗方案",
    "出现副作用": "出现副作用",
    "副作用": "出现副作用",
    "不良反应": "出现副作用",
    "side effect": "出现副作用",
    "side effects": "出现副作用",
    "adverse event": "出现副作用",
    "adverse events": "出现副作用",
    "toxicity": "出现副作用",
    "toxicities": "出现副作用",
}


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
        raise ValueError("Missing DEEPSEEK_API_KEY. Please set it before running guideline extraction.")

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


class GuidelineEntities(dspy.Signature):
    """Extract only lymphoma entities and adverse events that are explicitly relevant to the R-CHOP question graph.

    Constraints:
    1) Source is an English B-cell lymphoma guideline chunk.
    2) Keep only lymphoma types/subtypes/transformed entities and adverse events/toxicities clearly tied to R-CHOP context.
    3) Do not output generic words such as treatment, regimen, toxicity, adverse events, response, monitoring.
    4) Do not output regimen names; they are handled separately.
    5) When uncertain, return fewer entities rather than guessing.
    """

    focus_context: str = dspy.InputField()
    source_text: str = dspy.InputField()
    entities: List[str] = dspy.OutputField(desc="Only lymphoma entities or adverse events, can be empty")


class Relation(BaseModel):
    subject: str = dspy.InputField(desc="subject entity")
    predicate: str = dspy.InputField(desc="predicate in Chinese")
    object: str = dspy.InputField(desc="object entity")


def _build_extract_signature(relation_model: Type[BaseModel]) -> Type[dspy.Signature]:
    predicate_text = "、".join(CANONICAL_PREDICATES)

    class ExtractGuidelineFocusedRelations(dspy.Signature):
        __doc__ = (
            "Extract factual triples from an English guideline chunk for the R-CHOP question graph.\n"
            "Constraints:\n"
            "1) subject/object must come from the provided entities list;\n"
            "2) only keep explicit facts supported by the text;\n"
            "3) only use these predicates: "
            f"{predicate_text};\n"
            "4) only keep these structures: lymphoma type -> 治疗方案 -> R-CHOP (or R-CHOP-family mention), "
            "and R-CHOP -> 出现副作用 -> adverse event;\n"
            "5) do not extract efficacy, response, risk score, test result, monitoring, general toxicity management, "
            "or non-R-CHOP drug toxicities;\n"
            "6) only treat a lymphoma as eligible for R-CHOP when the text explicitly names R-CHOP/R-CHOP-family, "
            "or explicitly says the lymphoma is treated/managed as DLBCL or by BCEL-1 style cross-reference."
        )

        focus_context: str = dspy.InputField()
        source_text: str = dspy.InputField()
        entities: List[str] = dspy.InputField()
        relations = dspy.OutputField(desc="Focused relation triples, can be empty")

    ExtractGuidelineFocusedRelations.__annotations__["relations"] = List[relation_model]
    return ExtractGuidelineFocusedRelations


class FallbackExtract(dspy.Signature):
    """Fallback focused extraction for the R-CHOP guideline graph."""

    focus_context: str = dspy.InputField()
    source_text: str = dspy.InputField()
    entities: List[str] = dspy.InputField()
    relations: List[Relation] = dspy.OutputField(desc="Focused relation triples, can be empty")


def _normalize_whitespace(text: str) -> str:
    return " ".join(str(text or "").strip().split())


def _normalize_multiline(parts: Sequence[str]) -> str:
    lines = []
    for part in parts:
        for line in str(part or "").splitlines():
            normalized = _normalize_whitespace(line)
            if normalized:
                lines.append(normalized)
    return "\n".join(lines)


def _trim_text(text: str, limit: int) -> str:
    normalized = _normalize_multiline([text])
    if len(normalized) <= limit:
        return normalized
    head = normalized[: limit - 120].rstrip()
    return f"{head}\n...[truncated]"


def _collect_text_fragments(node, fragments: List[str]):
    if node is None:
        return
    if isinstance(node, str):
        normalized = _normalize_whitespace(node)
        if normalized:
            fragments.append(normalized)
        return
    if isinstance(node, list):
        for item in node:
            _collect_text_fragments(item, fragments)
        return
    if isinstance(node, dict):
        if isinstance(node.get("content"), str):
            normalized = _normalize_whitespace(node["content"])
            if normalized:
                fragments.append(normalized)
        for key, value in node.items():
            if key in {"bbox", "image_source", "path", "type", "item_type", "table_type", "table_nest_level", "list_type"}:
                continue
            if key == "content" and isinstance(value, str):
                continue
            _collect_text_fragments(value, fragments)


def _html_to_text(html_text: str) -> str:
    text = str(html_text or "")
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</tr>", "\n", text)
    text = re.sub(r"(?i)</t[dh]>", "\t", text)
    text = re.sub(r"(?i)<li[^>]*>", "\n- ", text)
    text = re.sub(r"(?i)</li>", "\n", text)
    text = re.sub(r"(?i)<[^>]+>", " ", text)
    text = html.unescape(text)
    return _normalize_multiline([text])


def _extract_block_text(block: Dict) -> str:
    block_type = str(block.get("type") or "").strip()
    content = block.get("content", {}) or {}

    if block_type == "table":
        parts: List[str] = []
        caption_fragments: List[str] = []
        _collect_text_fragments(content.get("table_caption", []), caption_fragments)
        if caption_fragments:
            parts.append(_normalize_multiline(caption_fragments))

        html_text = _html_to_text(str(content.get("html", "")))
        if html_text:
            parts.append(html_text)

        footnote_fragments: List[str] = []
        _collect_text_fragments(content.get("table_footnote", []), footnote_fragments)
        if footnote_fragments:
            parts.append(_normalize_multiline(footnote_fragments))
        return _normalize_multiline(parts)

    fragments: List[str] = []
    _collect_text_fragments(content, fragments)
    return _normalize_multiline(fragments)


def _extract_block_html(block: Dict) -> str:
    if str(block.get("type") or "").strip() != "table":
        return ""
    content = block.get("content", {}) or {}
    return str(content.get("html", "")).strip()


def _is_reference_block(raw_block: Dict) -> bool:
    block_type = str(raw_block.get("type") or "").strip()
    content = raw_block.get("content", {}) or {}
    if block_type == "list" and str(content.get("list_type") or "").strip().lower() == "reference_list":
        return True
    title_text = _extract_block_text(raw_block).strip().lower()
    if block_type == "title" and title_text in {"references", "reference"}:
        return True
    return False


def _normalize_section_title_path(title_path: Iterable[str]) -> str:
    return " > ".join([_normalize_whitespace(item) for item in title_path if _normalize_whitespace(item)])


def _load_guideline_blocks(input_path: Path) -> List[Dict]:
    with input_path.open("r", encoding="utf-8") as file_handle:
        pages = json.load(file_handle)

    blocks: List[Dict] = []
    title_stack: List[Dict[str, object]] = []

    for page_number, page_blocks in enumerate(pages, start=1):
        for page_block_index, raw_block in enumerate(page_blocks):
            block_type = str(raw_block.get("type") or "").strip()
            if block_type in NOISE_BLOCK_TYPES or block_type not in RELEVANT_BLOCK_TYPES:
                continue
            if _is_reference_block(raw_block):
                continue

            block_text = _extract_block_text(raw_block)
            block_html = _extract_block_html(raw_block)
            if not block_text and not block_html:
                continue

            title_level = None
            if block_type == "title":
                title_level = int((raw_block.get("content", {}) or {}).get("level") or 1)
                while title_stack and int(title_stack[-1]["level"]) >= title_level:
                    title_stack.pop()
                title_stack.append({"level": title_level, "text": block_text})

            section_title = _normalize_section_title_path(item["text"] for item in title_stack)
            if section_title.strip().lower() in {"references", "reference"}:
                continue
            blocks.append(
                {
                    "flat_index": len(blocks),
                    "page_number": page_number,
                    "page_block_index": page_block_index,
                    "type": block_type,
                    "title_level": title_level,
                    "text": block_text,
                    "html": block_html,
                    "section_title": section_title,
                }
            )

    return blocks


def _iter_candidate_reasons(text: str) -> List[str]:
    haystack = str(text or "")
    reasons: List[str] = []
    if _contains_exact_rchop(haystack):
        reasons.append("exact_rchop_anchor")
    if any(pattern.search(haystack) for _, pattern in FAMILY_VARIANT_PATTERNS):
        reasons.append("rchop_family_anchor")
    if any(pattern.search(haystack) for pattern in DIRECT_CROSS_REFERENCE_PATTERNS):
        reasons.append("cross_reference_anchor")
    if _contains_exact_rchop(haystack) and any(pattern.search(haystack) for pattern in COMPARATIVE_RCHOP_PATTERNS):
        reasons.append("comparative_rchop_anchor")
    return unique_preserve_order(reasons)


def _build_candidate_chunks(blocks: List[Dict], chunk_limit: int | None = None) -> List[Dict]:
    raw_windows: List[Dict] = []
    for index, block in enumerate(blocks):
        block_text = "\n".join(part for part in [block["section_title"], block["text"], block["html"]] if part)
        reasons = _iter_candidate_reasons(block_text)
        if not reasons:
            continue

        indices = set()
        start = max(0, index - NEIGHBOR_RADIUS)
        end = min(len(blocks) - 1, index + NEIGHBOR_RADIUS)
        for neighbor_index in range(start, end + 1):
            if abs(int(blocks[neighbor_index]["page_number"]) - int(block["page_number"])) <= 1:
                indices.add(neighbor_index)

        raw_windows.append({"indices": indices, "candidate_reasons": reasons})

    merged_windows: List[Dict] = []
    for window in sorted(raw_windows, key=lambda item: min(item["indices"])):
        if not merged_windows:
            merged_windows.append(window)
            continue

        prev = merged_windows[-1]
        if min(window["indices"]) <= max(prev["indices"]) + 1:
            prev["indices"].update(window["indices"])
            prev["candidate_reasons"] = unique_preserve_order(prev["candidate_reasons"] + window["candidate_reasons"])
        else:
            merged_windows.append(window)

    chunks: List[Dict] = []
    for idx, window in enumerate(merged_windows, start=1):
        chunk_blocks = [blocks[i] for i in sorted(window["indices"])]
        section_titles = unique_preserve_order(
            [_normalize_whitespace(block["section_title"]) for block in chunk_blocks if _normalize_whitespace(block["section_title"])]
        )
        page_numbers = sorted({int(block["page_number"]) for block in chunk_blocks})
        source_block_types = [str(block["type"]) for block in chunk_blocks]

        text_parts: List[str] = []
        if section_titles:
            text_parts.append(f"Section: {' || '.join(section_titles)}")
        for block in chunk_blocks:
            prefix = block["type"].upper()
            if block["text"]:
                text_parts.append(f"[{prefix}] {block['text']}")

        raw_text = _normalize_multiline(text_parts)
        llm_source_text = _trim_text(raw_text, MAX_LLM_SOURCE_CHARS)
        raw_html = "\n".join(block["html"] for block in chunk_blocks if block["html"])

        chunks.append(
            {
                "chunk_id": f"guideline_chunk_{idx:04d}",
                "focus_mode": "guideline_rchop",
                "candidate_reasons": window["candidate_reasons"],
                "page_numbers": page_numbers,
                "section_title": " || ".join(section_titles),
                "source_block_types": source_block_types,
                "source_blocks": [
                    {
                        "flat_index": int(block["flat_index"]),
                        "page_number": int(block["page_number"]),
                        "type": str(block["type"]),
                        "text": str(block["text"]),
                    }
                    for block in chunk_blocks
                ],
                "raw_text": raw_text,
                "raw_html": raw_html,
                "source_text_for_llm": llm_source_text,
            }
        )

    if chunk_limit is not None:
        chunks = chunks[:chunk_limit]
    return chunks


def _find_regimen_mentions(text: str) -> List[str]:
    haystack = str(text or "")
    mentions: List[str] = []
    for pattern in EXACT_RCHOP_ALIAS_PATTERNS:
        for match in pattern.finditer(haystack):
            mentions.append(_normalize_whitespace(match.group(0)))
    for _, pattern in FAMILY_VARIANT_PATTERNS:
        for match in pattern.finditer(haystack):
            mentions.append(_normalize_whitespace(match.group(0)))
    return unique_preserve_order(mentions)


def _contains_exact_rchop(text: str) -> bool:
    haystack = str(text or "")
    return any(pattern.search(haystack) for pattern in EXACT_RCHOP_ALIAS_PATTERNS)


def _is_exact_rchop_alias(text: str) -> bool:
    raw = _normalize_whitespace(text)
    return bool(raw and any(pattern.fullmatch(raw) for pattern in EXACT_RCHOP_ALIAS_PATTERNS))


def _is_rchop_family_variant(text: str) -> bool:
    raw = _normalize_whitespace(text)
    return any(pattern.fullmatch(raw) for _, pattern in FAMILY_VARIANT_PATTERNS)


def _contains_cross_reference(text: str) -> bool:
    return any(pattern.search(str(text or "")) for pattern in DIRECT_CROSS_REFERENCE_PATTERNS)


def _contains_comparative_rchop(text: str) -> bool:
    haystack = str(text or "")
    return bool(_contains_exact_rchop(haystack) and any(pattern.search(haystack) for pattern in COMPARATIVE_RCHOP_PATTERNS))


def _normalize_guideline_entity(text: str) -> str:
    raw = _normalize_whitespace(text)
    raw = raw.strip(" \t\r\n'\"`()[]{}.,;:")
    if not raw:
        return ""
    if _is_exact_rchop_alias(raw):
        return RCHOP_CANONICAL
    if RCHOP_FAMILY_RE.search(raw):
        return RCHOP_CANONICAL
    return raw


def _normalize_focus_predicate(predicate: str) -> str:
    raw = _normalize_whitespace(predicate)
    if not raw:
        return ""
    lower = raw.lower()
    return PREDICATE_ALIAS_MAP.get(lower, PREDICATE_ALIAS_MAP.get(raw, raw))


def _is_likely_lymphoma_entity(text: str) -> bool:
    candidate = _normalize_guideline_entity(text)
    if not candidate or candidate == RCHOP_CANONICAL:
        return False
    lowered = candidate.lower()
    if lowered in GENERIC_ENTITY_BLACKLIST:
        return False
    return any(pattern.search(candidate) for pattern in LIKELY_LYMPHOMA_PATTERNS)


def _is_valid_guideline_side_effect_entity(text: str) -> bool:
    candidate = _normalize_guideline_entity(text)
    if not candidate or candidate == RCHOP_CANONICAL:
        return False

    lowered = candidate.lower()
    if lowered in GENERIC_SIDE_EFFECT_BLACKLIST:
        return False
    if any(pattern in lowered for pattern in NON_RCHOP_SIDE_EFFECT_PATTERNS):
        return False
    if "lymphoma" in lowered:
        return False
    if lowered in {"dlbcl", "pmbl", "mcl", "mzl", "hgbl", "fl"}:
        return False
    return True


def _build_focus_context(chunk: Dict) -> str:
    reason_text = ", ".join(chunk["candidate_reasons"]) if chunk["candidate_reasons"] else "none"
    section_text = chunk["section_title"] or "unknown"
    page_text = ", ".join(str(page) for page in chunk["page_numbers"])
    return (
        f"Target graph center: {RCHOP_CANONICAL}.\n"
        f"Source: English NCCN B-cell lymphoma guideline chunk.\n"
        f"Section: {section_text}\n"
        f"Pages: {page_text}\n"
        f"Candidate reasons: {reason_text}\n"
        "Extract only two relation types: lymphoma type -> 治疗方案 -> R-CHOP (or R-CHOP-family mention), "
        "and R-CHOP -> 出现副作用 -> adverse event.\n"
        "Use explicit evidence only. Cross-reference statements like 'treated as DLBCL' or 'BCEL-1' count for "
        "lymphoma -> 治疗方案 -> R-CHOP. Do not treat generic toxicity management, rituximab-only toxicity, "
        "methotrexate toxicity, or RT toxicity as R-CHOP adverse events."
    )


def _create_constrained_relation_model(entities: List[str]) -> Type[BaseModel] | None:
    if not entities or len(entities) > MAX_LITERAL_ENTITIES:
        return None
    entity_literal = Literal[tuple(entities)]  # type: ignore
    return create_model(
        "GuidelineConstrainedRelation",
        subject=(entity_literal, ...),
        predicate=(str, ...),
        object=(entity_literal, ...),
    )


def _call_with_retry(predictor_factory, **kwargs):
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            rate_limiter.wait()
            predictor = predictor_factory()
            return predictor(**kwargs)
        except Exception as exc:
            last_error = exc
            if attempt == MAX_RETRIES - 1:
                break
            sleep_sec = (1.8 ** attempt) + 0.2
            logger.warning("LLM call failed, retrying (%s/%s): %s", attempt + 1, MAX_RETRIES, exc)
            time.sleep(sleep_sec)
    if last_error is None:
        raise RuntimeError("LLM call failed without a captured exception")
    raise last_error


def _filter_entity_candidates(entities: Iterable[str]) -> List[str]:
    cleaned: List[str] = []
    for entity in entities:
        candidate = _normalize_guideline_entity(str(entity))
        if not candidate or candidate.lower() in GENERIC_ENTITY_BLACKLIST:
            continue
        cleaned.append(candidate)
    return unique_preserve_order(cleaned)


def get_entities_with_retry(text: str, focus_context: str) -> List[str]:
    try:
        result = _call_with_retry(
            lambda: dspy.Predict(GuidelineEntities),
            focus_context=focus_context,
            source_text=text,
        )
        return _filter_entity_candidates(result.entities)
    except Exception as exc:
        logger.error("Entity extraction failed: %s", exc)
        return []


def _classify_evidence_mode(
    raw_subject: str,
    raw_object: str,
    predicate: str,
    source_text: str,
) -> Tuple[str | None, str | None]:
    subject = _normalize_whitespace(raw_subject)
    obj = _normalize_whitespace(raw_object)
    # For treatment edges, the LLM output object is often the canonical target "R-CHOP"
    # even when the source evidence is an indirect "treated as DLBCL" statement.
    # Evidence mode should therefore be inferred from the guideline text itself rather
    # than from the normalized object literal.
    subject_mentions = _find_regimen_mentions(subject)
    subject_family_mentions = [item for item in subject_mentions if _is_rchop_family_variant(item)]
    subject_exact_mentions = [item for item in subject_mentions if _is_exact_rchop_alias(item)]

    local_mention_pool = "\n".join([subject, obj])
    local_mentions = _find_regimen_mentions(local_mention_pool)
    local_family_mentions = [item for item in local_mentions if _is_rchop_family_variant(item)]
    local_exact_mentions = [item for item in local_mentions if _is_exact_rchop_alias(item)]
    chunk_mentions = _find_regimen_mentions(source_text)
    chunk_family_mentions = [item for item in chunk_mentions if _is_rchop_family_variant(item)]
    chunk_exact_mentions = [item for item in chunk_mentions if _is_exact_rchop_alias(item)]

    if predicate == "治疗方案":
        if subject_family_mentions and not subject_exact_mentions:
            return "rchop_family_variant", subject_family_mentions[0]
        if subject_exact_mentions:
            return "exact_rchop", subject_exact_mentions[0]
        if _contains_cross_reference(source_text) and not chunk_exact_mentions and not chunk_family_mentions:
            return "cross_reference_to_dlbcl", None
        if chunk_family_mentions and not chunk_exact_mentions:
            return "rchop_family_variant", chunk_family_mentions[0]
        if chunk_exact_mentions:
            return "exact_rchop", chunk_exact_mentions[0]
        if _contains_cross_reference(source_text):
            return "cross_reference_to_dlbcl", None
        return None, None

    if predicate == "出现副作用":
        if local_family_mentions and not local_exact_mentions:
            return None, local_family_mentions[0]
        if local_exact_mentions and _contains_comparative_rchop(source_text):
            return "comparative_rchop_arm", local_exact_mentions[0]
        if local_exact_mentions:
            return "exact_rchop", local_exact_mentions[0]
        if _contains_comparative_rchop(source_text):
            return "comparative_rchop_arm", chunk_exact_mentions[0] if chunk_exact_mentions else None
        if chunk_exact_mentions:
            return "exact_rchop", chunk_exact_mentions[0]
        return None, None

    return None, None


def _relation_validation_reason(
    raw_relation: Tuple[str, str, str],
    entity_set: Set[str],
    source_text: str,
) -> Tuple[bool, str, Dict]:
    raw_subject, raw_predicate, raw_object = [str(item).strip() for item in raw_relation]
    predicate = _normalize_focus_predicate(raw_predicate)
    subject = _normalize_guideline_entity(raw_subject)
    obj = _normalize_guideline_entity(raw_object)

    if not subject or not predicate or not obj:
        return False, "empty_field", {}
    if subject not in entity_set or obj not in entity_set:
        return False, "entity_not_in_list", {}
    if predicate not in CANONICAL_PREDICATES:
        return False, "invalid_predicate", {}

    evidence_mode, regimen_variant_raw = _classify_evidence_mode(raw_subject, raw_object, predicate, source_text)
    if predicate == "治疗方案":
        if obj != RCHOP_CANONICAL:
            return False, "treatment_target_not_rchop", {}
        if not _is_likely_lymphoma_entity(subject):
            return False, "invalid_lymphoma_entity", {}
        if evidence_mode is None:
            return False, "unsupported_rchop_context", {}
    elif predicate == "出现副作用":
        if subject != RCHOP_CANONICAL:
            return False, "side_effect_source_not_rchop", {}
        if not _is_valid_guideline_side_effect_entity(obj):
            return False, "invalid_side_effect", {}
        if evidence_mode not in {"exact_rchop", "comparative_rchop_arm"}:
            return False, "side_effect_not_exact_rchop", {}

    return (
        True,
        "ok",
        {
            "subject": subject,
            "predicate": predicate,
            "object": obj,
            "raw_subject": raw_subject,
            "raw_predicate": raw_predicate,
            "raw_object": raw_object,
            "evidence_mode": evidence_mode,
            "regimen_variant_raw": regimen_variant_raw,
        },
    )


def get_relations_with_retry(
    text: str,
    entities: List[str],
    focus_context: str,
) -> Tuple[List[Dict], List[Dict[str, str]]]:
    if not entities:
        return [], []

    constrained_model = _create_constrained_relation_model(entities)
    raw_relations: List[Tuple[str, str, str]] = []
    entity_set = {_normalize_guideline_entity(entity) for entity in entities if _normalize_guideline_entity(entity)}

    try:
        if constrained_model is not None:
            extract_signature = _build_extract_signature(constrained_model)
            result = _call_with_retry(
                lambda: dspy.Predict(extract_signature),
                focus_context=focus_context,
                source_text=text,
                entities=entities,
            )
            raw_relations = [(relation.subject, relation.predicate, relation.object) for relation in result.relations]
        else:
            result = _call_with_retry(
                lambda: dspy.Predict(FallbackExtract),
                focus_context=focus_context,
                source_text=text,
                entities=entities,
            )
            raw_relations = [(relation.subject, relation.predicate, relation.object) for relation in result.relations]
    except Exception:
        try:
            result = _call_with_retry(
                lambda: dspy.Predict(FallbackExtract),
                focus_context=focus_context,
                source_text=text,
                entities=entities,
            )
            raw_relations = [(relation.subject, relation.predicate, relation.object) for relation in result.relations]
        except Exception as exc:
            logger.error("Relation extraction failed: %s", exc)
            return [], []

    factual_relations: List[Dict] = []
    dropped_relations: List[Dict[str, str]] = []
    seen = set()

    for raw_relation in raw_relations:
        valid, reason, normalized = _relation_validation_reason(raw_relation, entity_set, text)
        if not valid:
            dropped_relations.append(
                {
                    "subject": str(raw_relation[0]).strip(),
                    "predicate": _normalize_focus_predicate(str(raw_relation[1]).strip()),
                    "object": str(raw_relation[2]).strip(),
                    "reason": reason,
                }
            )
            continue

        dedup_key = (
            normalized["subject"],
            normalized["predicate"],
            normalized["object"],
            normalized["evidence_mode"],
            normalized["regimen_variant_raw"] or "",
        )
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        factual_relations.append(normalized)

    return factual_relations, dropped_relations


def _build_entities_for_chunk(chunk: Dict, focus_context: str) -> Tuple[List[str], List[str]]:
    source_text = chunk["source_text_for_llm"]
    extracted_entities = get_entities_with_retry(source_text, focus_context)
    regimen_mentions = _find_regimen_mentions(source_text)

    raw_entities = unique_preserve_order(
        extracted_entities + regimen_mentions + ([RCHOP_CANONICAL] if regimen_mentions or _contains_cross_reference(source_text) else [])
    )
    normalized_entities = unique_preserve_order(_normalize_guideline_entity(entity) for entity in raw_entities if _normalize_guideline_entity(entity))
    return raw_entities, normalized_entities


def process_single_chunk(chunk: Dict) -> Dict:
    focus_context = _build_focus_context(chunk)
    raw_entities, normalized_entities = _build_entities_for_chunk(chunk, focus_context)

    relations, dropped_relations = get_relations_with_retry(
        chunk["source_text_for_llm"],
        raw_entities,
        focus_context,
    )

    source_evidence = {
        "chunk_id": chunk["chunk_id"],
        "page_numbers": chunk["page_numbers"],
        "section_title": chunk["section_title"],
        "excerpt": _trim_text(chunk["raw_text"], MAX_SOURCE_EVIDENCE_CHARS),
    }

    enriched_relations = []
    for relation in relations:
        enriched_relations.append(
            {
                "subject": relation["subject"],
                "predicate": relation["predicate"],
                "object": relation["object"],
                "raw_subject": relation["raw_subject"],
                "raw_predicate": relation["raw_predicate"],
                "raw_object": relation["raw_object"],
                "subject_type": "lymphoma_type" if relation["predicate"] == "治疗方案" else "regimen",
                "object_type": "regimen" if relation["predicate"] == "治疗方案" else "side_effect",
                "evidence_mode": relation["evidence_mode"],
                "regimen_variant_raw": relation["regimen_variant_raw"],
                "source_evidence": source_evidence,
            }
        )

    return {
        **chunk,
        "focus_terms_detected": [RCHOP_CANONICAL]
        if _contains_exact_rchop(chunk["source_text_for_llm"]) or RCHOP_FAMILY_RE.search(chunk["source_text_for_llm"]) or _contains_cross_reference(chunk["source_text_for_llm"])
        else [],
        "raw_entities": raw_entities,
        "entities": normalized_entities,
        "relations": enriched_relations,
        "dropped_relations": dropped_relations,
    }


def run_extraction(input_path: Path, output_path: Path, chunk_limit: int | None, max_workers: int):
    _ensure_lm_configured()

    blocks = _load_guideline_blocks(input_path)
    chunks = _build_candidate_chunks(blocks, chunk_limit=chunk_limit)
    if not chunks:
        raise RuntimeError(f"No candidate chunks found in {input_path}")

    logger.info("Loaded %s relevant blocks and built %s candidate chunks.", len(blocks), len(chunks))

    results: List[Dict] = []
    relation_count = 0
    focused_chunk_count = 0
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_chunk = {executor.submit(process_single_chunk, chunk): chunk for chunk in chunks}
        for future in as_completed(future_to_chunk):
            chunk = future_to_chunk[future]
            try:
                result = future.result()
                results.append(result)
                if result["focus_terms_detected"]:
                    focused_chunk_count += 1
                relation_count += len(result["relations"])
            except Exception as exc:
                logger.error("Chunk processing failed for %s: %s", chunk["chunk_id"], exc)

    results.sort(key=lambda item: item["chunk_id"])
    output_path.parent.mkdir(parents=True, exist_ok=True)

    candidate_reason_counter: Dict[str, int] = {}
    evidence_mode_counter: Dict[str, int] = {}
    for result in results:
        for reason in result["candidate_reasons"]:
            candidate_reason_counter[reason] = candidate_reason_counter.get(reason, 0) + 1
        for relation in result["relations"]:
            mode = relation["evidence_mode"]
            evidence_mode_counter[mode] = evidence_mode_counter.get(mode, 0) + 1

    payload = {
        "focus_mode": "guideline_rchop",
        "source_file": str(input_path),
        "output_file": str(output_path),
        "stats": {
            "total_relevant_blocks": len(blocks),
            "total_candidate_chunks": len(chunks),
            "chunks_processed": len(results),
            "focused_chunks": focused_chunk_count,
            "total_relations": relation_count,
            "candidate_reason_stats": dict(sorted(candidate_reason_counter.items())),
            "evidence_mode_stats": dict(sorted(evidence_mode_counter.items())),
            "elapsed_seconds": round(time.time() - start_time, 2),
        },
        "chunks": results,
    }

    with output_path.open("w", encoding="utf-8") as file_handle:
        json.dump(payload, file_handle, ensure_ascii=False, indent=2)

    logger.info("Wrote guideline subgraphs to %s", output_path)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Extract R-CHOP-focused guideline subgraphs from B-cell guideline chunks.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH, help="Path to guidance/b-cell/content_list_v2.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Output JSON path for guideline chunk subgraphs")
    parser.add_argument("--chunk-limit", type=int, default=None, help="Optional limit for candidate chunks, useful for debugging")
    parser.add_argument("--max-workers", type=int, default=MAX_WORKERS, help="Thread pool size for LLM extraction")
    return parser


def main():
    parser = build_arg_parser()
    args = parser.parse_args()
    run_extraction(
        input_path=args.input.resolve(),
        output_path=args.output.resolve(),
        chunk_limit=args.chunk_limit,
        max_workers=args.max_workers,
    )


if __name__ == "__main__":
    main()
