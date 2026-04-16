import json
import logging
import os
import threading
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Literal, Set, Tuple, Type

import dspy
from pydantic import BaseModel, create_model

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import COMMUNITY_BATCHES_DIR, COMMUNITY_SUBGRAPHS_DIR, ensure_dir

# ==================== 配置区 ====================
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
logging.getLogger("dspy").setLevel(logging.WARNING)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MODEL = "deepseek/deepseek-chat"
API_BASE = "https://api.deepseek.com"
MAX_TOKENS = 8192
TEMPERATURE = 0.2

INPUT_DIR = COMMUNITY_BATCHES_DIR
OUTPUT_DIR = ensure_dir(COMMUNITY_SUBGRAPHS_DIR)
MAX_WORKERS = 12
MAX_RETRIES = 3
DEMO_BATCH_LIMIT = 5  # 开发调试时只处理前几个批次，正式运行时可设置为一个较大的数或 None 以处理全部批次
MAX_SEGMENTS_PER_POST = 24
MAX_LITERAL_ENTITIES = 120

# 简单限流：控制全局最小请求间隔，减少并发触发 429 的概率。
MIN_REQUEST_INTERVAL_SEC = 0.1

UNCERTAIN_TOKENS = {
    "可能", "疑似", "不确定", "考虑", "倾向", "尚不明确", "待排", "或许", "怀疑", "疑为",
}
NEGATION_TOKENS = {
    "不是", "并非", "未见", "无", "排除", "否认", "尚未", "不能排除", "不支持",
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

# ---- 初始化 DSPy LM ----
if not DEEPSEEK_API_KEY:
    raise ValueError("未检测到 DEEPSEEK_API_KEY 环境变量，请先配置后再运行。")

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


# ==================== DSPy Signatures ====================
class TextEntities(dspy.Signature):
    """从中文患者帖子中提取实体（用于知识图谱节点）。
    要求：
    1) 只保留与淋巴瘤诊疗语境有明确关系潜力的实体；
    2) 拿不准时宁可不提取；
    3) 保持实体原始医学表达（如 PET-CT, R-CHOP, DLBCL）。"""

    source_text: str = dspy.InputField()
    entities: List[str] = dspy.OutputField(desc="关系潜力明确的实体列表，允许为空")


class Relation(BaseModel):
    subject: str = dspy.InputField(desc="Subject entity")
    predicate: str = dspy.InputField(desc="Predicate in Chinese")
    object: str = dspy.InputField(desc="Object entity")


def _build_extract_signature(relation_model: Type[BaseModel]) -> Type[dspy.Signature]:
    class ExtractFactualRelations(dspy.Signature):
        """从中文患者帖子中抽取事实型主谓宾三元组。
        约束：
        1) subject/object 必须来自 entities 列表；
        2) 只保留文本中明确陈述的事实关系；
        3) 不提取不确定、猜测、提问、建议、否定、待排、假设关系；
        4) 当不存在明确事实关系时，返回空列表；
        5) 谓词必须是中文且简洁（如 诊断为、接受治疗、检查显示、出现症状）。"""

        source_text: str = dspy.InputField()
        entities: List[str] = dspy.InputField()
        relations = dspy.OutputField(desc="事实型三元组列表，允许为空")

    ExtractFactualRelations.__annotations__["relations"] = List[relation_model]

    return ExtractFactualRelations


def _create_constrained_relation_model(entities: List[str]) -> Type[BaseModel] | None:
    """
    为当前实体列表动态创建强约束关系模型。
    subject/object 将被限制为实体枚举值（Literal）。
    """
    if not entities:
        return None

    # Literal 过大时会明显增加解析开销，超过阈值则使用回退路径。
    if len(entities) > MAX_LITERAL_ENTITIES:
        return None

    EntityLiteral = Literal[tuple(entities)]  # type: ignore
    return create_model(
        "ConstrainedRelation",
        subject=(EntityLiteral, ...),
        predicate=(str, ...),
        object=(EntityLiteral, ...),
    )


class FallbackExtract(dspy.Signature):
    """回退关系抽取：同样仅输出事实关系，允许空列表。"""

    source_text: str = dspy.InputField()
    entities: List[str] = dspy.InputField()
    relations: List[Relation] = dspy.OutputField(desc="事实型三元组列表，允许为空")


# ==================== 工具函数 ====================
def _filter_entities(entities: List[str]) -> List[str]:
    seen = set()
    cleaned: List[str] = []
    for entity in entities:
        e = str(entity).strip()
        if not e or '"' in e:
            continue
        if e not in seen:
            seen.add(e)
            cleaned.append(e)
    return cleaned


def _contains_any_token(text: str, tokens: Set[str]) -> bool:
    return any(tok in text for tok in tokens)


def _is_valid_factual_relation(rel: Tuple[str, str, str], entity_set: Set[str]) -> Tuple[bool, str]:
    subject, predicate, obj = [str(x).strip() for x in rel]
    if not subject or not predicate or not obj:
        return False, "empty_field"
    if subject not in entity_set or obj not in entity_set:
        return False, "entity_not_in_list"
    if _contains_any_token(predicate, UNCERTAIN_TOKENS):
        return False, "uncertain_predicate"
    if _contains_any_token(predicate, NEGATION_TOKENS):
        return False, "negation_predicate"
    if "?" in predicate or "？" in predicate:
        return False, "question_predicate"
    return True, "ok"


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
            logger.warning("调用失败，准备重试 (%s/%s): %s", attempt + 1, MAX_RETRIES, exc)
            time.sleep(sleep_sec)
    if last_error is None:
        raise RuntimeError("LLM call failed without a captured exception")
    raise last_error


def get_entities_with_retry(text: str) -> List[str]:
    try:
        result = _call_with_retry(lambda: dspy.Predict(TextEntities), source_text=text)
        return _filter_entities(result.entities)
    except Exception as exc:
        logger.error("实体提取失败: %s", exc)
        return []


def get_relations_with_retry(text: str, entities: List[str]) -> Tuple[List[Tuple[str, str, str]], List[Dict[str, str]]]:
    if not entities:
        return [], []

    factual_relations: List[Tuple[str, str, str]] = []
    dropped_relations: List[Dict[str, str]] = []
    entity_set = set(entities)

    raw_relations: List[Tuple[str, str, str]] = []
    constrained_model = _create_constrained_relation_model(entities)

    try:
        if constrained_model is not None:
            ExtractConstrained = _build_extract_signature(constrained_model)
            result = _call_with_retry(
                lambda: dspy.Predict(ExtractConstrained),
                source_text=text,
                entities=entities,
            )
            raw_relations = [(r.subject, r.predicate, r.object) for r in result.relations]
        else:
            result = _call_with_retry(
                lambda: dspy.Predict(FallbackExtract),
                source_text=text,
                entities=entities,
            )
            raw_relations = [(r.subject, r.predicate, r.object) for r in result.relations]
    except Exception:
        try:
            result = _call_with_retry(
                lambda: dspy.Predict(FallbackExtract),
                source_text=text,
                entities=entities,
            )
            raw_relations = [(r.subject, r.predicate, r.object) for r in result.relations]
        except Exception as exc:
            logger.error("关系提取失败: %s", exc)
            return [], []

    for subject, predicate, obj in raw_relations:
        rel = (subject, predicate, obj)
        valid, reason = _is_valid_factual_relation(rel, entity_set)
        if valid:
            factual_relations.append(rel)
        else:
            dropped_relations.append(
                {
                    "subject": str(subject),
                    "predicate": str(predicate),
                    "object": str(obj),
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


# ==================== 单任务处理 ====================
def process_single_post(post: dict) -> dict:
    segments = _get_post_segments(post)

    all_entities = set()
    factual_relations = set()
    dropped_relations: List[Dict[str, str]] = []

    for seg in segments:
        entities = get_entities_with_retry(seg)
        all_entities.update(entities)

        seg_factual, seg_dropped = get_relations_with_retry(seg, entities)
        factual_relations.update(seg_factual)
        dropped_relations.extend(seg_dropped)

    return {
        "task_id": post.get("task_id"),
        "record_id": post.get("record_id"),
        "metadata": post.get("metadata", {}),
        "entities": sorted(all_entities),
        # 保持与 03 脚本兼容：relations 字段只保留事实边
        "relations": [list(rel) for rel in sorted(factual_relations)],
        # 审计字段：被丢弃的不确定/否定/非法关系
        "dropped_relations": dropped_relations,
    }


# ==================== 批次执行 ====================
def process_batch_file(batch_file: str, output_file: str):
    logger.info("开始处理批次: %s", batch_file)
    with open(batch_file, "r", encoding="utf-8") as f:
        posts = [json.loads(line) for line in f]

    results = []
    success_count = 0
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_post = {executor.submit(process_single_post, post): post for post in posts}

        for future in as_completed(future_to_post):
            try:
                result = future.result()
                results.append(result)
                if result["relations"]:
                    success_count += 1
            except Exception as exc:
                logger.error("Post处理异常: %s", exc)

    # 还原帖子顺序，便于后续对账
    results.sort(key=lambda x: x.get("metadata", {}).get("source_row_idx", -1))

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    elapsed = time.time() - start_time
    logger.info(
        "批次完成: %s | 存在事实关系帖子 %s/%s | 耗时: %.1fs",
        output_file,
        success_count,
        len(posts),
        elapsed,
    )


def main():
    batch_files = sorted(path.name for path in INPUT_DIR.glob("*.jsonl"))
    batch_files = batch_files[:DEMO_BATCH_LIMIT]
    logger.info(
        "找到 %s 个任务批次（DEMO前 %s 个）。开始抽取 (MAX_WORKERS=%s, min_interval=%.2fs)...",
        len(batch_files),
        DEMO_BATCH_LIMIT,
        MAX_WORKERS,
        MIN_REQUEST_INTERVAL_SEC,
    )

    for batch_file in batch_files:
        in_path = INPUT_DIR / batch_file
        out_name = batch_file.replace(".jsonl", ".json").replace("batch_", "subgraph_")
        out_path = OUTPUT_DIR / out_name

        if out_path.exists():
            logger.info("检测到 %s 已存在，跳过该批次。", out_path)
            continue

        process_batch_file(str(in_path), str(out_path))


if __name__ == "__main__":
    main()
