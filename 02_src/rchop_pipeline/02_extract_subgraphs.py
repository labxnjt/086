import json
import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Literal, Set, Tuple, Type

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import dspy
from pydantic import BaseModel, create_model

from shared.project_paths import COMMUNITY_BATCHES_DIR, RCHOP_AUTO_SUBGRAPHS_DIR, ensure_dir

try:
    from rchop_pipeline.focus_rules import (
        CANONICAL_PREDICATES,
        RCHOP_CANONICAL,
        build_focus_context,
        contains_rchop_alias,
        detect_focus_terms,
        is_rchop_focus_relation,
        is_valid_side_effect_entity,
        normalize_focus_entity,
        normalize_focus_predicate,
        normalize_focus_relation,
        select_focus_segments,
        unique_preserve_order,
    )
except ModuleNotFoundError:
    from focus_rules import (  # type: ignore
        CANONICAL_PREDICATES,
        RCHOP_CANONICAL,
        build_focus_context,
        contains_rchop_alias,
        detect_focus_terms,
        is_rchop_focus_relation,
        is_valid_side_effect_entity,
        normalize_focus_entity,
        normalize_focus_predicate,
        normalize_focus_relation,
        select_focus_segments,
        unique_preserve_order,
    )

# ==================== Configuration ====================
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
logging.getLogger("dspy").setLevel(logging.WARNING)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MODEL = "deepseek/deepseek-chat"
API_BASE = "https://api.deepseek.com"
MAX_TOKENS = 8192
TEMPERATURE = 0.1

INPUT_DIR = COMMUNITY_BATCHES_DIR
OUTPUT_DIR = ensure_dir(RCHOP_AUTO_SUBGRAPHS_DIR)

MAX_WORKERS = 12
MAX_RETRIES = 3
MAX_SEGMENTS_PER_POST = 24
MAX_LITERAL_ENTITIES = 80
MIN_REQUEST_INTERVAL_SEC = 0.1
BATCH_LIMIT = 34

UNCERTAIN_TOKENS = {
    "可能",
    "疑似",
    "不确定",
    "考虑",
    "倾向",
    "尚不明确",
    "待排",
    "或许",
    "怀疑",
    "疑为",
}
NEGATION_TOKENS = {
    "不是",
    "并非",
    "未见",
    "无",
    "排除",
    "否认",
    "尚未",
    "不能排除",
    "不支持",
}
GENERIC_ENTITY_BLACKLIST = {
    "方案",
    "治疗",
    "化疗",
    "副作用",
    "不良反应",
    "症状",
    "结果",
    "药物",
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

if not DEEPSEEK_API_KEY:
    raise ValueError("Missing DEEPSEEK_API_KEY.")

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


class TextEntities(dspy.Signature):
    """从中文患者帖子中提取 R-CHOP 问题图谱实体。

    只保留两类实体：
    1) 与 R-CHOP 明确相关的淋巴瘤疾病名称、分型、转化类型；
    2) 与 R-CHOP 明确相关的副作用、不良反应、毒性表现。
    不要提取疗效、评分、基因、检查结果、药物组成、方案调整或泛化词。
    若拿不准，宁可不提取。
    """

    focus_context: str = dspy.InputField(desc="R-CHOP 问题图谱上下文")
    source_text: str = dspy.InputField(desc="患者帖子片段")
    entities: List[str] = dspy.OutputField(desc="仅包含病种/分型或副作用的实体列表，允许为空")


class Relation(BaseModel):
    subject: str = dspy.InputField(desc="subject entity")
    predicate: str = dspy.InputField(desc="predicate in Chinese")
    object: str = dspy.InputField(desc="object entity")


def _build_extract_signature(relation_model: Type[BaseModel]) -> Type[dspy.Signature]:
    predicate_text = "、".join(CANONICAL_PREDICATES)

    class ExtractFocusedRelations(dspy.Signature):
        __doc__ = (
            "从中文患者帖子中抽取 R-CHOP 问题图谱事实关系三元组。\n"
            "约束：\n"
            "1) subject/object 必须来自 entities 列表；\n"
            "2) 只保留文本中明确陈述的事实关系；\n"
            "3) 只允许使用这些谓词："
            f"{predicate_text}；\n"
            "4) 只允许两种结构：病种/分型 -> 治疗方案 -> R-CHOP，或 R-CHOP -> 出现副作用 -> 副作用；\n"
            "5) 不提取疗效、评分、检查、基因、用药组成、调整原因、提问、建议、假设、否定、待排和弱关联内容。"
        )

        focus_context: str = dspy.InputField()
        source_text: str = dspy.InputField()
        entities: List[str] = dspy.InputField()
        relations = dspy.OutputField(desc="R-CHOP 问题图谱关系列表，允许为空")

    ExtractFocusedRelations.__annotations__["relations"] = List[relation_model]
    return ExtractFocusedRelations


def _create_constrained_relation_model(entities: List[str]) -> Type[BaseModel] | None:
    if not entities or len(entities) > MAX_LITERAL_ENTITIES:
        return None

    entity_literal = Literal[tuple(entities)]  # type: ignore
    return create_model(
        "ConstrainedRelation",
        subject=(entity_literal, ...),
        predicate=(str, ...),
        object=(entity_literal, ...),
    )


class FallbackExtract(dspy.Signature):
    """回退关系抽取，仅返回 R-CHOP 问题图谱事实关系。"""

    focus_context: str = dspy.InputField()
    source_text: str = dspy.InputField()
    entities: List[str] = dspy.InputField()
    relations: List[Relation] = dspy.OutputField(desc="R-CHOP 问题图谱关系列表，允许为空")


def _filter_entities(entities: List[str]) -> List[str]:
    cleaned: List[str] = []
    for entity in entities:
        candidate = normalize_focus_entity(str(entity).strip())
        if not candidate or candidate in GENERIC_ENTITY_BLACKLIST or '"' in candidate:
            continue
        cleaned.append(candidate)
    return unique_preserve_order(cleaned)


def _normalize_and_reorient_relation(subject: str, predicate: str, obj: str) -> Tuple[str, str, str]:
    subject, predicate, obj = normalize_focus_relation(subject, predicate, obj)
    if predicate == "治疗方案" and subject == RCHOP_CANONICAL and obj and obj != RCHOP_CANONICAL:
        return obj, predicate, subject
    return subject, predicate, obj


def _contains_any_token(text: str, tokens: Set[str]) -> bool:
    return any(tok in text for tok in tokens)


def _relation_validation_reason(
    relation: Tuple[str, str, str],
    entity_set: Set[str],
) -> Tuple[bool, str, Tuple[str, str, str]]:
    subject, predicate, obj = _normalize_and_reorient_relation(*relation)
    if not subject or not predicate or not obj:
        return False, "empty_field", (subject, predicate, obj)
    if subject not in entity_set or obj not in entity_set:
        return False, "entity_not_in_list", (subject, predicate, obj)
    if _contains_any_token(predicate, UNCERTAIN_TOKENS):
        return False, "uncertain_predicate", (subject, predicate, obj)
    if _contains_any_token(predicate, NEGATION_TOKENS):
        return False, "negation_predicate", (subject, predicate, obj)
    if "?" in predicate:
        return False, "question_predicate", (subject, predicate, obj)
    if predicate == "出现副作用" and not is_valid_side_effect_entity(obj):
        return False, "invalid_side_effect", (subject, predicate, obj)
    if not is_rchop_focus_relation(subject, predicate, obj):
        return False, "outside_rchop_focus", (subject, predicate, obj)
    return True, "ok", (subject, predicate, obj)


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


def get_entities_with_retry(text: str, focus_context: str) -> List[str]:
    try:
        result = _call_with_retry(
            lambda: dspy.Predict(TextEntities),
            focus_context=focus_context,
            source_text=text,
        )
        return _filter_entities(result.entities)
    except Exception as exc:
        logger.error("Entity extraction failed: %s", exc)
        return []


def get_relations_with_retry(
    text: str,
    entities: List[str],
    focus_context: str,
) -> Tuple[List[Tuple[str, str, str]], List[Dict[str, str]]]:
    if not entities:
        return [], []

    factual_relations: List[Tuple[str, str, str]] = []
    dropped_relations: List[Dict[str, str]] = []
    entity_set = set(entities)

    constrained_model = _create_constrained_relation_model(entities)
    raw_relations: List[Tuple[str, str, str]] = []

    try:
        if constrained_model is not None:
            extract_signature = _build_extract_signature(constrained_model)
            result = _call_with_retry(
                lambda: dspy.Predict(extract_signature),
                focus_context=focus_context,
                source_text=text,
                entities=entities,
            )
            raw_relations = [(r.subject, r.predicate, r.object) for r in result.relations]
        else:
            result = _call_with_retry(
                lambda: dspy.Predict(FallbackExtract),
                focus_context=focus_context,
                source_text=text,
                entities=entities,
            )
            raw_relations = [(r.subject, r.predicate, r.object) for r in result.relations]
    except Exception:
        try:
            result = _call_with_retry(
                lambda: dspy.Predict(FallbackExtract),
                focus_context=focus_context,
                source_text=text,
                entities=entities,
            )
            raw_relations = [(r.subject, r.predicate, r.object) for r in result.relations]
        except Exception as exc:
            logger.error("Relation extraction failed: %s", exc)
            return [], []

    seen = set()
    for raw_relation in raw_relations:
        valid, reason, normalized = _relation_validation_reason(raw_relation, entity_set)
        if valid:
            if normalized not in seen:
                seen.add(normalized)
                factual_relations.append(normalized)
        else:
            dropped_relations.append(
                {
                    "subject": str(raw_relation[0]).strip(),
                    "predicate": normalize_focus_predicate(str(raw_relation[1]).strip()),
                    "object": str(raw_relation[2]).strip(),
                    "reason": reason,
                }
            )

    return factual_relations, dropped_relations


def _get_post_segments(post: dict) -> List[str]:
    segments = post.get("text_segments") or []
    if not isinstance(segments, list):
        segments = []

    segments = [str(seg).strip() for seg in segments if str(seg).strip()]
    if not segments:
        text = str(post.get("text", "")).strip()
        segments = [text] if text else []

    if len(segments) > MAX_SEGMENTS_PER_POST:
        segments = segments[:MAX_SEGMENTS_PER_POST]
    return segments


def _build_candidate_segments(title: str, text: str, segments: List[str]) -> List[str]:
    selected = select_focus_segments(segments)
    if selected:
        return selected
    if contains_rchop_alias(title):
        return segments[: min(3, len(segments))] or ([title] if title else [])
    return [text] if text else segments


def _decorate_segment(title: str, segment: str) -> str:
    if not title:
        return segment
    return f"帖子标题：{title}\n帖子片段：{segment}"


def process_single_post(post: dict) -> dict:
    metadata = dict(post.get("metadata", {}) or {})
    title = str(metadata.get("title") or "").strip()
    text = str(post.get("text") or "").strip()
    segments = _get_post_segments(post)
    focus_terms = detect_focus_terms(title=title, text=text)

    if not focus_terms:
        return {
            "task_id": post.get("task_id"),
            "record_id": post.get("record_id"),
            "metadata": metadata,
            "focus_mode": "rchop_question",
            "focus_terms_detected": [],
            "entities": [],
            "relations": [],
            "dropped_relations": [],
        }

    focus_context = build_focus_context(title=title, text=text)
    candidate_segments = _build_candidate_segments(title, text, segments)
    all_entities = set(focus_terms)
    factual_relations = set()
    dropped_relations: List[Dict[str, str]] = []

    for segment in candidate_segments:
        segment_text = _decorate_segment(title, segment)
        segment_entities = get_entities_with_retry(segment_text, focus_context)
        segment_entities = _filter_entities(list(focus_terms) + segment_entities)

        segment_relations, segment_dropped = get_relations_with_retry(
            segment_text,
            segment_entities,
            focus_context,
        )
        for subject, _, obj in segment_relations:
            all_entities.add(subject)
            all_entities.add(obj)
        factual_relations.update(segment_relations)
        dropped_relations.extend(segment_dropped)

    return {
        "task_id": post.get("task_id"),
        "record_id": post.get("record_id"),
        "metadata": metadata,
        "focus_mode": "rchop_question",
        "focus_terms_detected": focus_terms,
        "entities": sorted(all_entities),
        "relations": [list(rel) for rel in sorted(factual_relations)],
        "dropped_relations": dropped_relations,
    }


def process_batch_file(batch_file: Path, output_file: Path):
    logger.info("Processing batch: %s", batch_file)
    with batch_file.open("r", encoding="utf-8") as file_handle:
        posts = [json.loads(line) for line in file_handle]

    results = []
    success_count = 0
    focus_post_count = 0
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_post = {executor.submit(process_single_post, post): post for post in posts}

        for future in as_completed(future_to_post):
            try:
                result = future.result()
                results.append(result)
                if result["focus_terms_detected"]:
                    focus_post_count += 1
                if result["relations"]:
                    success_count += 1
            except Exception as exc:
                logger.error("Post processing failed: %s", exc)

    results.sort(key=lambda item: item.get("metadata", {}).get("source_row_idx", -1))
    with output_file.open("w", encoding="utf-8") as file_handle:
        json.dump(results, file_handle, ensure_ascii=False, indent=2)

    elapsed = time.time() - start_time
    logger.info(
        "Batch done: %s | focus posts %s/%s | posts with relations %s/%s | %.1fs",
        output_file,
        focus_post_count,
        len(posts),
        success_count,
        len(posts),
        elapsed,
    )


def main():
    batch_files = sorted(INPUT_DIR.glob("*.jsonl"))
    if BATCH_LIMIT is not None:
        batch_files = batch_files[:BATCH_LIMIT]

    logger.info(
        "Found %s batch files in %s. Starting R-CHOP question-graph extraction...",
        len(batch_files),
        INPUT_DIR,
    )

    for batch_file in batch_files:
        output_name = batch_file.name.replace(".jsonl", ".json").replace("batch_", "subgraph_")
        output_path = OUTPUT_DIR / output_name
        process_batch_file(batch_file, output_path)


if __name__ == "__main__":
    main()
