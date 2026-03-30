import json
import logging
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pyvis.network import Network

from rchop.focus_rules import RCHOP_CANONICAL

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

INPUT_JSON = BASE_DIR / "output_global_graph" / "rchop_question_graph.json"
FALLBACK_JSON = BASE_DIR / "output_global_graph" / "global_knowledge_graph.json"
OUTPUT_HTML = BASE_DIR / "output_global_graph" / "interactive_graph.html"

MIN_CONFIDENCE_LEVEL = "low"
MAX_RELATIONS_TO_RENDER = 600
RELATION_TYPE_FILTER = {"治疗", "用药", "症状", "疗效"}

CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}
EDGE_COLOR_BY_TYPE = {
    "治疗": "#0B6E4F",
    "用药": "#1D4ED8",
    "症状": "#B42318",
    "疗效": "#C27C0E",
    "其他": "#6B7280",
}


def classify_relation_type(predicate: str) -> str:
    value = str(predicate or "").strip()
    if value == "治疗方案":
        return "治疗"
    if value in {"组成药物", "联合用药"}:
        return "用药"
    if value == "出现副作用":
        return "症状"
    if value in {"疗效结果", "调整原因"}:
        return "疗效"
    return "其他"


def normalize_confidence(rel: Dict) -> str:
    confidence = str(rel.get("confidence_level", "")).lower().strip()
    if confidence in CONFIDENCE_RANK:
        return confidence

    mentions = int(rel.get("mentions_count", 1) or 1)
    if mentions >= 5:
        return "high"
    if mentions >= 2:
        return "medium"
    return "low"


def should_keep_relation(rel: Dict) -> bool:
    confidence = normalize_confidence(rel)
    if CONFIDENCE_RANK.get(confidence, 0) < CONFIDENCE_RANK.get(MIN_CONFIDENCE_LEVEL, 1):
        return False

    relation_type = classify_relation_type(rel.get("predicate", ""))
    return relation_type in RELATION_TYPE_FILTER


def prepare_relationships(relationships: List[Dict]) -> List[Dict]:
    filtered = [rel for rel in relationships if should_keep_relation(rel)]
    filtered.sort(key=lambda item: int(item.get("mentions_count", 1) or 1), reverse=True)
    if len(filtered) > MAX_RELATIONS_TO_RENDER:
        logger.info("Trim filtered relations from %s to top %s", len(filtered), MAX_RELATIONS_TO_RENDER)
        filtered = filtered[:MAX_RELATIONS_TO_RENDER]
    return filtered


def summarize_filtering(all_rels: List[Dict], kept_rels: List[Dict]):
    all_type = defaultdict(int)
    kept_type = defaultdict(int)
    for rel in all_rels:
        all_type[classify_relation_type(rel.get("predicate", ""))] += 1
    for rel in kept_rels:
        kept_type[classify_relation_type(rel.get("predicate", ""))] += 1
    logger.info("Relation filtering: raw=%s kept=%s", len(all_rels), len(kept_rels))
    logger.info("Type distribution (raw): %s", dict(all_type))
    logger.info("Type distribution (kept): %s", dict(kept_type))


def main():
    input_path = INPUT_JSON if INPUT_JSON.exists() else FALLBACK_JSON
    if not input_path.exists():
        logger.error("Missing input graph: %s", input_path)
        return

    logger.info("Loading graph data from %s", input_path)
    with input_path.open("r", encoding="utf-8") as file_handle:
        graph_data = json.load(file_handle)

    relationships = graph_data.get("relationships", [])
    if not relationships:
        logger.warning("No relationships found in graph.")
        return

    kept_relationships = prepare_relationships(relationships)
    summarize_filtering(relationships, kept_relationships)
    if not kept_relationships:
        logger.warning("No relationships left after filtering.")
        return

    node_degree = defaultdict(int)
    node_sources = defaultdict(set)
    max_edge_mentions = 0
    for rel in kept_relationships:
        subject, obj = rel["subject"], rel["object"]
        mentions = int(rel.get("mentions_count", 1) or 1)
        node_degree[subject] += mentions
        node_degree[obj] += mentions
        max_edge_mentions = max(max_edge_mentions, mentions)

        for post in rel.get("source_posts", []):
            url = post.get("url")
            if url:
                node_sources[subject].add(url)
                node_sources[obj].add(url)

    net = Network(height="1000px", width="100%", bgcolor="#ffffff", directed=True)
    net.force_atlas_2based(gravity=-45, central_gravity=0.01, spring_length=150, spring_strength=0.08, damping=0.4)

    for node, degree in node_degree.items():
        size = 16 + min(34, degree * 2)
        urls_preview = list(node_sources[node])[:3]
        urls_html = "<br>".join(f"<a href='{url}' target='_blank'>来源帖子</a>" for url in urls_preview)
        if len(node_sources[node]) > 3:
            urls_html += f"<br>... 以及其余 {len(node_sources[node]) - 3} 个来源"

        title_html = (
            f"<b>{node}</b><br>"
            f"被提及次数: {degree}<br><br>"
            f"<b>来源:</b><br>{urls_html or '无'}"
        )

        if node == RCHOP_CANONICAL:
            color = "#D94F04"
            size = max(size, 38)
        elif degree >= 8:
            color = "#FDE68A"
        else:
            color = "#BFDBFE"

        net.add_node(node, label=node, title=title_html, size=size, color=color)

    for rel in kept_relationships:
        subject, predicate, obj = rel["subject"], rel["predicate"], rel["object"]
        weight = int(rel.get("mentions_count", 1) or 1)
        confidence = normalize_confidence(rel)
        relation_type = classify_relation_type(predicate)
        width = 1 + (weight / max(1, max_edge_mentions)) * 8

        edge_title = (
            f"关系: 【{subject}】 ---[{predicate}]---> 【{obj}】<br>"
            f"关系类型: {relation_type}<br>"
            f"置信等级: {confidence}<br>"
            f"被提及次数: {weight}<br>"
            f"涉及作者数: {rel.get('distinct_authors_count', 'NA')}"
        )

        net.add_edge(
            subject,
            obj,
            label=predicate,
            title=edge_title,
            value=weight,
            width=width,
            color=EDGE_COLOR_BY_TYPE.get(relation_type, "#6B7280"),
            arrowStrikethrough=False,
        )

    OUTPUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Writing HTML to %s", OUTPUT_HTML)
    net.write_html(str(OUTPUT_HTML))
    logger.info("R-CHOP focused visualization written.")


if __name__ == "__main__":
    main()
