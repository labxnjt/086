import json
import logging
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

from pyvis.network import Network

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import COMMUNITY_GLOBAL_GRAPH_JSON, COMMUNITY_VIS_HTML, ensure_parent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

INPUT_JSON = COMMUNITY_GLOBAL_GRAPH_JSON
OUTPUT_HTML = COMMUNITY_VIS_HTML

MIN_CONFIDENCE_LEVEL = "medium"  # low / medium / high
MAX_RELATIONS_TO_RENDER = 1000
RELATION_TYPE_FILTER = set()

CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}
EDGE_COLOR_BY_CONFIDENCE = {
    "high": "#D94F04",
    "medium": "#E6A700",
    "low": "#9EA7B3",
}


def classify_relation_type(predicate: str) -> str:
    value = str(predicate or "")
    if any(token in value for token in ["诊断", "分型", "病理"]):
        return "诊断"
    if any(token in value for token in ["治疗", "用药", "方案", "移植", "放疗", "化疗", "CAR-T"]):
        return "治疗"
    if any(token in value for token in ["检查", "显示", "提示", "PET", "CT", "骨穿", "免疫组化"]):
        return "检查"
    if any(token in value for token in ["症状", "发热", "疼痛", "乏力", "盗汗", "肿大"]):
        return "症状"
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

    if RELATION_TYPE_FILTER:
        relation_type = classify_relation_type(rel.get("predicate", ""))
        if relation_type not in RELATION_TYPE_FILTER:
            return False

    return True


def prepare_relationships(relationships: List[Dict]) -> List[Dict]:
    filtered = [rel for rel in relationships if should_keep_relation(rel)]
    filtered.sort(key=lambda item: int(item.get("mentions_count", 1) or 1), reverse=True)
    if len(filtered) > MAX_RELATIONS_TO_RENDER:
        logger.info(
            "Trim filtered relations from %s to top %s for rendering.",
            len(filtered),
            MAX_RELATIONS_TO_RENDER,
        )
        filtered = filtered[:MAX_RELATIONS_TO_RENDER]
    return filtered


def summarize_filtering(all_rels: List[Dict], kept_rels: List[Dict]):
    all_conf = defaultdict(int)
    kept_conf = defaultdict(int)
    all_type = defaultdict(int)
    kept_type = defaultdict(int)

    for rel in all_rels:
        all_conf[normalize_confidence(rel)] += 1
        all_type[classify_relation_type(rel.get("predicate", ""))] += 1

    for rel in kept_rels:
        kept_conf[normalize_confidence(rel)] += 1
        kept_type[classify_relation_type(rel.get("predicate", ""))] += 1

    logger.info("Relation filtering: raw=%s kept=%s", len(all_rels), len(kept_rels))
    logger.info("Confidence distribution (raw): %s", dict(all_conf))
    logger.info("Confidence distribution (kept): %s", dict(kept_conf))
    logger.info("Type distribution (raw): %s", dict(all_type))
    logger.info("Type distribution (kept): %s", dict(kept_type))


def resolve_io_paths():
    input_json = INPUT_JSON
    output_html = OUTPUT_HTML

    if len(sys.argv) >= 2 and sys.argv[1]:
        input_json = Path(sys.argv[1])
    elif os.environ.get("KG_INPUT_JSON"):
        input_json = Path(os.environ["KG_INPUT_JSON"])

    if len(sys.argv) >= 3 and sys.argv[2]:
        output_html = Path(sys.argv[2])
    elif os.environ.get("KG_OUTPUT_HTML"):
        output_html = Path(os.environ["KG_OUTPUT_HTML"])

    return input_json, output_html


def main():
    input_json, output_html = resolve_io_paths()
    if not input_json.exists():
        logger.error("Input graph JSON not found: %s", input_json)
        return

    logger.info("Loading community graph from %s", input_json)
    with open(input_json, "r", encoding="utf-8") as file_handle:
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
            url = str(post.get("url", "")).strip()
            if url:
                node_sources[subject].add(url)
                node_sources[obj].add(url)

    net = Network(height="1000px", width="100%", bgcolor="#ffffff", directed=True)
    net.force_atlas_2based(
        gravity=-50,
        central_gravity=0.01,
        spring_length=150,
        spring_strength=0.08,
        damping=0.4,
    )

    for node, degree in node_degree.items():
        size = 15 + min(30, degree * 2)
        urls_preview = list(node_sources[node])[:3]
        urls_html = "<br>".join([f"<a href='{url}' target='_blank'>Source post</a>" for url in urls_preview])
        if len(node_sources[node]) > 3:
            urls_html += f"<br>... and {len(node_sources[node]) - 3} more"

        title_html = f"<b>{node}</b><br>Weighted degree: {degree}<br><br><b>Sources:</b><br>{urls_html}"
        color = "#97C2FC" if degree < 5 else ("#FF9999" if degree > 20 else "#FFFF99")
        net.add_node(node, label=node, title=title_html, size=size, color=color)

    for rel in kept_relationships:
        subject, predicate, obj = rel["subject"], rel["predicate"], rel["object"]
        weight = int(rel.get("mentions_count", 1) or 1)
        confidence = normalize_confidence(rel)
        relation_type = classify_relation_type(predicate)
        width = 1 + (weight / max(1, max_edge_mentions)) * 8
        edge_title = (
            f"Relation: {subject} ---[{predicate}]---> {obj}<br>"
            f"Type: {relation_type}<br>"
            f"Confidence: {confidence}<br>"
            f"Mentions: {weight}<br>"
            f"Authors: {rel.get('distinct_authors_count', 'NA')}"
        )

        net.add_edge(
            subject,
            obj,
            label=predicate,
            title=edge_title,
            value=weight,
            width=width,
            color=EDGE_COLOR_BY_CONFIDENCE.get(confidence, "#9EA7B3"),
            arrowStrikethrough=False,
        )

    ensure_parent(output_html)
    logger.info(
        "Writing HTML to %s (MIN_CONFIDENCE_LEVEL=%s, RELATION_TYPE_FILTER=%s)",
        output_html,
        MIN_CONFIDENCE_LEVEL,
        sorted(RELATION_TYPE_FILTER) if RELATION_TYPE_FILTER else "ALL",
    )
    net.write_html(str(output_html))
    logger.info("Visualization written: %s", output_html)


if __name__ == "__main__":
    main()
