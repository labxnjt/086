import os
import json
import logging
import unicodedata
import sys
from copy import deepcopy
from collections import defaultdict
from pathlib import Path
from typing import List, Tuple, Set, Dict

import numpy as np
from scipy.spatial.distance import cdist
from sklearn.cluster import KMeans
from sentence_transformers import SentenceTransformer
from rank_bm25 import BM25Okapi
import dspy
from semhash import SemHash

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import COMMUNITY_GLOBAL_GRAPH_JSON, COMMUNITY_SUBGRAPHS_DIR, ensure_dir

# ==================== 配置区 ====================
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
logging.getLogger("dspy").setLevel(logging.WARNING)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
MODEL = "deepseek/deepseek-chat"
API_BASE = "https://api.deepseek.com"
MAX_TOKENS = 8192
TEMPERATURE = 0.0

INPUT_DIR = COMMUNITY_SUBGRAPHS_DIR
OUTPUT_DIR = ensure_dir(COMMUNITY_GLOBAL_GRAPH_JSON.parent)

RETRIEVAL_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
SEMHASH_THRESHOLD = 0.95
CLUSTER_SIZE = 128
RETRIEVAL_TOP_K = 16

PREDICATE_ALIAS_MAP = {
    "病理提示": "检查显示",
    "提示": "检查显示",
    "显示": "检查显示",
    "提示为": "检查显示",
    "诊断": "诊断为",
    "确诊": "诊断为",
    "确诊为": "诊断为",
    "使用": "使用药物",
    "用药": "使用药物",
    "采用治疗": "接受治疗",
    "治疗": "接受治疗",
    "表现为": "出现症状",
    "伴有": "出现症状",
}

UNCERTAIN_TOKENS = {
    "可能", "疑似", "不确定", "考虑", "倾向", "尚不明确", "待排", "或许", "怀疑", "疑为",
}

NEGATION_TOKENS = {
    "不是", "并非", "未见", "无", "排除", "否认", "尚未", "不能排除", "不支持",
}

# 初始化 DSPy
if not DEEPSEEK_API_KEY:
    raise ValueError("未检测到 DEEPSEEK_API_KEY 环境变量，请先配置后再运行。")

lm = dspy.LM(
    model=MODEL, api_key=DEEPSEEK_API_KEY, api_base=API_BASE,
    temperature=TEMPERATURE, max_tokens=MAX_TOKENS, model_type="chat", cache=False
)
dspy.configure(lm=lm)


# ==================== 论文核心算法: 去重类 ====================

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
        return unicodedata.normalize("NFKC", text)

    def deduplicate(self, items):
        items = list(items)
        self.total_items = len(items)

        normalized_items = set()
        for item in items:
            normalized = self.normalize(item)
            self.original_map[item] = normalized
            self.items_map[normalized] = item
            normalized_items.add(normalized)

        normalized_list = list(normalized_items)
        if len(normalized_list) <= 1:
            self.deduplicated = normalized_list
            return

        semhash = SemHash.from_records(records=normalized_list)
        dedup_result = semhash.self_deduplicate(threshold=self.threshold)

        self.duplicate_items = len(dedup_result.filtered)
        for dup_record in dedup_result.filtered:
            original = dup_record.record
            if dup_record.duplicates and len(dup_record.duplicates) > 0:
                duplicate_value = dup_record.duplicates[0][0]
                if duplicate_value:
                    mapped_value = self.items_map.get(duplicate_value)
                    self.items_map[original] = mapped_value if mapped_value is not None else duplicate_value

        self.deduplicated = dedup_result.selected

    def get_alias(self, raw_item: str) -> str:
        if raw_item in self.original_map:
            norm = self.original_map[raw_item]
            if norm in self.items_map:
                return self.items_map[norm]
        return raw_item


def normalize_text_token(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).strip()
    text = " ".join(text.split())
    return text


def normalize_predicate(predicate: str) -> str:
    p = normalize_text_token(predicate)
    if not p:
        return p
    return PREDICATE_ALIAS_MAP.get(p, p)


def is_uncertain_or_negated(predicate: str) -> bool:
    return any(tok in predicate for tok in UNCERTAIN_TOKENS | NEGATION_TOKENS)


def classify_evidence_level(mentions_count: int, distinct_authors_count: int) -> str:
    if mentions_count >= 5 and distinct_authors_count >= 3:
        return "high"
    if mentions_count >= 2 and distinct_authors_count >= 2:
        return "medium"
    return "low"


def build_alias_clusters(alias_map: Dict[str, str]) -> Dict[str, List[str]]:
    clusters = defaultdict(set)
    for original, alias in alias_map.items():
        if not original or not alias:
            continue
        clusters[alias].add(original)

    out = {}
    for alias, members in clusters.items():
        out[alias] = sorted(members)
    return out


class LLMDeduplicator:
    def __init__(self, retrieval_model: SentenceTransformer, lm: dspy.LM, nodes: List[str], edges: List[str]):
        self.nodes = list(nodes)
        self.edges = list(edges)
        self.retrieval_model = retrieval_model
        self.lm = lm

        logger.info(f"编码实体嵌入 ({len(self.nodes)} 个)...")
        self.node_embeddings = retrieval_model.encode(self.nodes, show_progress_bar=False) if self.nodes else np.array([])
        self.node_bm25 = BM25Okapi([text.lower().split() for text in self.nodes]) if self.nodes else None

        logger.info(f"编码Edge嵌入 ({len(self.edges)} 个)...")
        self.edge_embeddings = retrieval_model.encode(self.edges, show_progress_bar=False) if self.edges else np.array([])
        self.edge_bm25 = BM25Okapi([text.lower().split() for text in self.edges]) if self.edges else None

        self.node_clusters, self.edge_clusters = [], []

    def _cluster_items(self, embeddings, items_list):
        n_samples = len(items_list)
        if n_samples == 0: return []
        num_clusters = max(1, n_samples // CLUSTER_SIZE)
        
        kmeans = KMeans(n_clusters=num_clusters, init="random", n_init=1, max_iter=20, tol=0.0)
        kmeans.fit(embeddings.astype(np.float32))
        centroids = kmeans.cluster_centers_

        distances = cdist(embeddings, centroids)
        assignments = np.argsort(distances, axis=1)

        clusters = [[] for _ in range(num_clusters)]
        assigned = np.zeros(n_samples, dtype=bool)

        for rank in range(num_clusters):
            for i in range(n_samples):
                if assigned[i]: continue
                cluster_id = assignments[i, rank]
                if len(clusters[cluster_id]) < CLUSTER_SIZE:
                    clusters[cluster_id].append(i)
                    assigned[i] = True

        unassigned = np.where(~assigned)[0]
        if len(unassigned) > 0: clusters.append(unassigned.tolist())
        return [[items_list[idx] for idx in cluster] for cluster in clusters]

    def cluster(self):
        logger.info("进行 KMeans 聚类...")
        self.node_clusters = self._cluster_items(self.node_embeddings, self.nodes)
        self.edge_clusters = self._cluster_items(self.edge_embeddings, self.edges)

    def _get_relevant(self, query: str, bm25, embeddings, items, top_k):
        if bm25 is None or len(items) == 0: return []
        bm25_scores = bm25.get_scores(query.lower().split())
        query_emb = self.retrieval_model.encode([query], show_progress_bar=False)
        embedding_scores = np.dot(query_emb, embeddings.T).flatten()
        combined_scores = 0.5 * bm25_scores + 0.5 * embedding_scores
        top_indices = np.argsort(combined_scores)[::-1][:top_k]
        return [items[i] for i in top_indices]

    def _dedup_cluster(self, cluster: List[str], item_type: str) -> Tuple[set, dict]:
        items, item_mapping = set(), {}
        bm25 = self.node_bm25 if item_type == "node" else self.edge_bm25
        embeddings = self.node_embeddings if item_type == "node" else self.edge_embeddings
        all_items = self.nodes if item_type == "node" else self.edges
        p_type = "entities" if item_type == "node" else "edges"

        class Deduplicate(dspy.Signature):
            __doc__ = f"Find duplicate {p_type} for the item and an alias. Duplicates are those that are the same in meaning."
            item: str = dspy.InputField()
            set: list[str] = dspy.InputField()
            duplicates: list[str] = dspy.OutputField(description=f"Exact matches to items in {p_type} set")
            alias: str = dspy.OutputField(description="Best single name to represent the duplicates")

        def process_item(item):
            relevant = self._get_relevant(item, bm25, embeddings, all_items, RETRIEVAL_TOP_K)
            try:
                dedup_req = dspy.Predict(Deduplicate)
                res = dedup_req(item=item, set=relevant)
                return item, res.alias, res.duplicates
            except Exception as e:
                return item, item, []

        from concurrent.futures import ThreadPoolExecutor, as_completed
        
        visited = set()
        logger.info(f"开始并发处理该 {item_type} 聚类 (共 {len(cluster)} 项)...")
        # 并发执行，大幅消除 O(N) 的串行阻塞时间
        with ThreadPoolExecutor(max_workers=15) as executor:
            futures = [executor.submit(process_item, item) for item in cluster]
            count = 0
            for future in as_completed(futures):
                count += 1
                try:
                    item, alias, dups = future.result()
                    if item in visited:
                        continue
                    
                    items.add(alias)
                    item_mapping[item] = alias
                    visited.add(item)
                    
                    valid_dups = [d for d in dups if d in cluster and d not in visited]
                    for d in valid_dups:
                        item_mapping[d] = alias
                        visited.add(d)
                        
                    if valid_dups:
                        logger.info(f"  [{item_type} {count}/{len(cluster)}] '{item}' -> alias '{alias}' (合并了 {valid_dups})")
                    elif count % 20 == 0 or count == len(cluster):
                        logger.info(f"  [{item_type} {count}/{len(cluster)}] 并发去重进度...")
                except Exception as e:
                    logger.error(f"  LLM去重项异常: {e}")
                    
        return items, item_mapping

    def deduplicate(self):
        final_entities, final_edges = set(), set()
        node_map, edge_map = {}, {} # old_item -> alias

        logger.info(f"LLM聚类去重 (Entities: {len(self.node_clusters)} clusters)")
        for c in self.node_clusters:
            items, mapping = self._dedup_cluster(c, "node")
            final_entities.update(items)
            node_map.update(mapping)

        logger.info(f"LLM聚类去重 (Edges: {len(self.edge_clusters)} clusters)")
        for c in self.edge_clusters:
            items, mapping = self._dedup_cluster(c, "edge")
            final_edges.update(items)
            edge_map.update(mapping)

        return final_entities, final_edges, node_map, edge_map


# ==================== 主流程 ====================

def main():
    print("=" * 60)
    print(" [Step 3] 多图聚合、全局去重与溯源关联 ")
    print("=" * 60)

    # 1. 挂载所有子图
    files = [path.name for path in INPUT_DIR.glob("subgraph_*.json")]
    if not files:
        logger.warning(f"目录 {INPUT_DIR} 中没有找到任何 json 文件！请先运行 02 步骤。")
        return
        
    logger.info(f"找到 {len(files)} 个子图局部文件，开始加载聚合...")
    
    global_entities = set()
    global_edges = set()
    # 溯源追踪字典： relation_tuple -> list(metadata)
    # 用于记录这条关系是在哪些帖子中被提到的
    relation_metadata_tracker = defaultdict(list)
    dropped_reason_counter = defaultdict(int)
    total_dropped_relations = 0

    total_posts_loaded = 0
    for file in files:
        with open(INPUT_DIR / file, "r", encoding="utf-8") as f:
            data = json.load(f)
            total_posts_loaded += len(data)
            for post in data:
                meta = deepcopy(post.get("metadata", {}))
                meta["task_id"] = post.get("task_id", "")
                meta["record_id"] = post.get("record_id", "")
                
                # 收录实体
                for e in post.get("entities", []):
                    global_entities.add(e)
                    
                # 收录关系并挂载源数据
                for rel in post.get("relations", []):
                    if len(rel) == 3:
                        s, p, o = rel
                        s = normalize_text_token(s)
                        p = normalize_predicate(p)
                        o = normalize_text_token(o)

                        # 保险过滤：再次确保不确定/否定关系不进入主图。
                        if is_uncertain_or_negated(p):
                            dropped_reason_counter["uncertain_or_negated_in_relations"] += 1
                            total_dropped_relations += 1
                            continue

                        global_entities.add(s)
                        global_entities.add(o)
                        global_edges.add(p)
                        # 一条关系可能在多个帖子被提到，所以是 append
                        relation_metadata_tracker[(s, p, o)].append(meta)

                for dropped in post.get("dropped_relations", []):
                    reason = str(dropped.get("reason", "unknown"))
                    dropped_reason_counter[reason] += 1
                    total_dropped_relations += 1

    logger.info(f"多图粗聚合完成！")
    logger.info(f"总计读取帖子数: {total_posts_loaded}")
    logger.info(f"总计原始实体: {len(global_entities)}")
    logger.info(f"总计原始关系类: {len(global_edges)}")
    logger.info(f"总计原始关系对: {len(relation_metadata_tracker)}")
    logger.info(f"总计审计丢弃关系: {total_dropped_relations}")

    # 2. SemHash 去重
    print("\n" + "=" * 60)
    print(" [Step 3.1] SemHash 语法去重 ")
    print("=" * 60)

    ent_dedup = DeduplicateList(SEMHASH_THRESHOLD)
    ent_dedup.deduplicate(global_entities)
    
    edge_dedup = DeduplicateList(SEMHASH_THRESHOLD)
    edge_dedup.deduplicate(global_edges)

    # 映射 SemHash 结果到 Tracker
    sh_tracker = defaultdict(list)
    for (s, p, o), metas in relation_metadata_tracker.items():
        s_new = ent_dedup.get_alias(s)
        p_new = edge_dedup.get_alias(p)
        o_new = ent_dedup.get_alias(o)
        sh_tracker[(s_new, p_new, o_new)].extend(metas)
        
    sh_entities = set(ent_dedup.get_alias(e) for e in global_entities)
    sh_edges = set(edge_dedup.get_alias(e) for e in global_edges)
    
    logger.info(f"SemHash 后实体: {len(sh_entities)} | Edge: {len(sh_edges)} | 关系对: {len(sh_tracker)}")

    # 3. LLM 去重
    print("\n" + "=" * 60)
    print(" [Step 3.2] LLM 语义去重 (KMeans + DeepSeek)")
    print("=" * 60)

    retrieval_model = SentenceTransformer(RETRIEVAL_MODEL_NAME)
    llm_dedup = LLMDeduplicator(retrieval_model, lm, list(sh_entities), list(sh_edges))
    llm_dedup.cluster()
    
    final_entities, final_edges, node_map, edge_map = llm_dedup.deduplicate()

    # 记录完整映射：原始词 -> 最终代表词（SemHash + LLM 两阶段映射）
    final_entity_alias_map = {}
    for raw_entity in global_entities:
        semhash_alias = ent_dedup.get_alias(raw_entity)
        final_alias = node_map.get(semhash_alias, semhash_alias)
        final_entity_alias_map[str(raw_entity)] = str(final_alias)

    final_edge_alias_map = {}
    for raw_edge in global_edges:
        semhash_alias = edge_dedup.get_alias(raw_edge)
        final_alias = edge_map.get(semhash_alias, semhash_alias)
        final_edge_alias_map[str(raw_edge)] = str(final_alias)

    # 代表词簇：代表词 -> 被合并词列表
    entity_alias_clusters = build_alias_clusters(final_entity_alias_map)
    edge_alias_clusters = build_alias_clusters(final_edge_alias_map)

    # 再次映射 LLM 结果到 Tracker
    final_tracker = defaultdict(list)
    for (s, p, o), metas in sh_tracker.items():
        s_final = node_map.get(s, s)
        p_final = edge_map.get(p, p)
        o_final = node_map.get(o, o)
        
        # 为了防止一个帖子合并后产生完全重复的元数据，做一个简单的按 task_id 的去重
        dedup_metas = {m["task_id"]: m for m in metas}.values()
        final_tracker[(s_final, p_final, o_final)].extend(dedup_metas)

    logger.info(f"最终实体: {len(final_entities)} | Edge: {len(final_edges)} | 关系对: {len(final_tracker)}")

    # 4. 组装为可视化和 Neo4j 支持的图谱 JSON，保存
    print("\n" + "=" * 60)
    print(" [Step 3.3] 导出带溯源的全局图谱数据")
    print("=" * 60)

    final_relations_list = []
    for (s, p, o), metas in final_tracker.items():
        # 按 task_id 去重，避免同帖重复计数
        dedup_meta_by_task = {m.get("task_id", ""): m for m in metas if m.get("task_id")}
        unique_metas = list(dedup_meta_by_task.values()) if dedup_meta_by_task else metas

        mentions_count = len(unique_metas)
        authors = {
            str(m.get("author")) for m in unique_metas
            if m.get("author") not in (None, "", "None")
        }
        distinct_authors_count = len(authors)
        confidence_level = classify_evidence_level(mentions_count, distinct_authors_count)

        times = [str(m.get("time")) for m in unique_metas if m.get("time") not in (None, "", "None")]
        first_seen_time = min(times) if times else None
        last_seen_time = max(times) if times else None

        final_relations_list.append({
            "subject": s,
            "predicate": p,
            "object": o,
            "source_posts": unique_metas,
            "mentions_count": mentions_count,
            "distinct_authors_count": distinct_authors_count,
            "confidence_level": confidence_level,
            "first_seen_time": first_seen_time,
            "last_seen_time": last_seen_time,
        })

    # 按被提及次数排序关系，提及越多的关系越重要
    final_relations_list.sort(key=lambda x: x["mentions_count"], reverse=True)

    global_graph = {
        "entities": list(final_entities),
        "edges_types": list(final_edges),
        "relationships": final_relations_list,
        "entity_alias_map": dict(sorted(final_entity_alias_map.items(), key=lambda kv: kv[0])),
        "edge_alias_map": dict(sorted(final_edge_alias_map.items(), key=lambda kv: kv[0])),
        "entity_alias_clusters": dict(sorted(entity_alias_clusters.items(), key=lambda kv: kv[0])),
        "edge_alias_clusters": dict(sorted(edge_alias_clusters.items(), key=lambda kv: kv[0])),
        "predicate_alias_map": PREDICATE_ALIAS_MAP,
        "dropped_relations_audit": {
            "total_dropped_relations": total_dropped_relations,
            "reason_stats": dict(sorted(dropped_reason_counter.items(), key=lambda kv: kv[1], reverse=True)),
        },
        "stats": {
            "total_posts_processed": total_posts_loaded,
            "final_entities_count": len(final_entities),
            "final_relationships_count": len(final_relations_list),
            "factual_only": True,
        }
    }

    out_file = COMMUNITY_GLOBAL_GRAPH_JSON
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(global_graph, f, ensure_ascii=False, indent=2)

    logger.info(f"全局多图聚合完成。已存入: {out_file}")

if __name__ == "__main__":
    main()
