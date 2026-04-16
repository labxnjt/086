import argparse
import html
import json
import logging
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pyvis.network import Network

from shared.project_paths import (
    RCHOP_AUTO_VIS_DIR,
    RCHOP_COMMUNITY_GLOBAL_GRAPH_JSON,
    RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON,
)

try:
    from rchop_pipeline.focus_rules import RCHOP_CANONICAL
except ModuleNotFoundError:
    from focus_rules import RCHOP_CANONICAL  # type: ignore

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

DEFAULT_INPUT_JSON = RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON
FALLBACK_JSON = RCHOP_COMMUNITY_GLOBAL_GRAPH_JSON
DEFAULT_OUTPUT_HTML = RCHOP_AUTO_VIS_DIR / "interactive_graph.html"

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
NODE_COLOR_BY_ENTITY_TYPE = {
    "regimen": "#D94F04",
    "lymphoma_type": "#FDE68A",
    "side_effect": "#BFDBFE",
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


def _escape(text: object) -> str:
    return html.escape(str(text or ""))


def _render_lines(lines: Iterable[str]) -> str:
    rendered = [line for line in lines if line]
    return "<br>".join(rendered)


def _build_community_source_preview(rel: Dict, limit: int = 3) -> str:
    posts = rel.get("source_posts", []) or []
    if not posts:
        return "无"

    lines = []
    for post in posts[:limit]:
        title = _escape(post.get("title") or "未命名帖子")
        url = str(post.get("url", "")).strip()
        author = _escape(post.get("author") or "未知作者")
        time_value = _escape(post.get("time") or "")
        suffix = f" ({author}{' / ' + time_value if time_value else ''})"
        if url:
            lines.append(f"<a href='{_escape(url)}' target='_blank'>{title}</a>{suffix}")
        else:
            lines.append(f"{title}{suffix}")
    remaining = len(posts) - limit
    if remaining > 0:
        lines.append(f"... 以及其余 {remaining} 条来源")
    return _render_lines(lines) or "无"


def _build_guideline_source_preview(rel: Dict, limit: int = 2) -> str:
    evidence_list = rel.get("source_evidence", []) or []
    if not evidence_list:
        return "无"

    lines = []
    for evidence in evidence_list[:limit]:
        pages = evidence.get("page_numbers") or evidence.get("pages") or []
        pages_text = ",".join(str(page) for page in pages[:6]) if pages else ""
        section_title = _escape(evidence.get("section_title") or "未标注 section")
        chunk_id = _escape(evidence.get("chunk_id") or "")
        excerpt = str(evidence.get("excerpt", "") or "").replace("\n", " ").strip()
        if len(excerpt) > 180:
            excerpt = excerpt[:180] + "..."
        prefix_parts = []
        if pages_text:
            prefix_parts.append(f"页码: {pages_text}")
        if chunk_id:
            prefix_parts.append(f"chunk: {chunk_id}")
        prefix = " | ".join(prefix_parts)
        if prefix:
            lines.append(f"{_escape(prefix)}")
        lines.append(f"section: {section_title}")
        if excerpt:
            lines.append(f"证据: {_escape(excerpt)}")
    remaining = len(evidence_list) - limit
    if remaining > 0:
        lines.append(f"... 以及其余 {remaining} 条证据")
    return _render_lines(lines) or "无"


def _build_node_sources_preview(node: str, relationship_groups: Dict[str, List[Dict]]) -> str:
    rels = relationship_groups.get(node, [])
    community_posts = []
    guideline_evidence = []

    for rel in rels:
        community_posts.extend(rel.get("source_posts", []) or [])
        guideline_evidence.extend(rel.get("source_evidence", []) or [])

    parts = []
    if community_posts:
        deduped_posts = []
        seen_post_keys = set()
        for post in community_posts:
            key = (
                str(post.get("url", "")).strip(),
                str(post.get("title", "")).strip(),
                str(post.get("task_id", "")).strip(),
            )
            if key in seen_post_keys:
                continue
            seen_post_keys.add(key)
            deduped_posts.append(post)

        preview_rel = {"source_posts": deduped_posts}
        parts.append("<b>社区来源</b>")
        parts.append(_build_community_source_preview(preview_rel, limit=3))

    if guideline_evidence:
        deduped_evidence = []
        seen_evidence_keys = set()
        for evidence in guideline_evidence:
            key = (
                str(evidence.get("chunk_id", "")).strip(),
                str(evidence.get("excerpt", "")).strip(),
            )
            if key in seen_evidence_keys:
                continue
            seen_evidence_keys.add(key)
            deduped_evidence.append(evidence)

        preview_rel = {"source_evidence": deduped_evidence}
        parts.append("<b>指南证据</b>")
        parts.append(_build_guideline_source_preview(preview_rel, limit=2))

    return "<br>".join(parts) if parts else "无"


def _build_node_title(node: str, degree: int, entity_type: str, relationship_groups: Dict[str, List[Dict]]) -> str:
    return _render_lines(
        [
            f"<b>{_escape(node)}</b>",
            f"实体类型: {_escape(entity_type or 'unknown')}",
            f"加权连接强度: {degree}",
            "",
            "<b>来源</b>",
            _build_node_sources_preview(node, relationship_groups),
        ]
    )


def _build_edge_title(rel: Dict, relation_type: str, confidence: str, weight: int) -> str:
    lines = [
        f"关系: {_escape(rel.get('subject'))} ---[{_escape(rel.get('predicate'))}]---> {_escape(rel.get('object'))}",
        f"关系类型: {_escape(relation_type)}",
        f"置信等级: {_escape(confidence)}",
        f"提及次数: {weight}",
    ]

    if "distinct_authors_count" in rel:
        lines.append(f"涉及作者数: {int(rel.get('distinct_authors_count', 0) or 0)}")
    if "evidence_mode" in rel and rel.get("evidence_mode"):
        lines.append(f"证据模式: {_escape(rel.get('evidence_mode'))}")
    if "distinct_sections_count" in rel:
        lines.append(f"涉及 section 数: {int(rel.get('distinct_sections_count', 0) or 0)}")
    if rel.get("source_pages"):
        pages = ",".join(str(page) for page in rel.get("source_pages", [])[:10])
        lines.append(f"页码: {_escape(pages)}")

    if rel.get("source_posts"):
        lines.append("")
        lines.append("<b>社区来源</b>")
        lines.append(_build_community_source_preview(rel))

    if rel.get("source_evidence"):
        lines.append("")
        lines.append("<b>指南证据</b>")
        lines.append(_build_guideline_source_preview(rel))

    return _render_lines(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Visualize an R-CHOP focused knowledge graph.")
    parser.add_argument("--input", type=Path, default=None, help="Path to input graph JSON.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_HTML, help="Path to output HTML.")
    return parser.parse_args()


def main():
    args = parse_args()
    input_path = args.input
    if input_path is None:
        input_path = DEFAULT_INPUT_JSON if DEFAULT_INPUT_JSON.exists() else FALLBACK_JSON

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

    entity_type_map = graph_data.get("entity_type_map", {}) or {}
    node_degree = defaultdict(int)
    node_relations = defaultdict(list)
    max_edge_mentions = 0

    for rel in kept_relationships:
        subject, obj = rel["subject"], rel["object"]
        mentions = int(rel.get("mentions_count", 1) or 1)
        node_degree[subject] += mentions
        node_degree[obj] += mentions
        node_relations[subject].append(rel)
        node_relations[obj].append(rel)
        max_edge_mentions = max(max_edge_mentions, mentions)

    net = Network(height="1000px", width="100%", bgcolor="#ffffff", directed=True)
    net.force_atlas_2based(gravity=-45, central_gravity=0.01, spring_length=150, spring_strength=0.08, damping=0.4)

    for node, degree in node_degree.items():
        entity_type = str(entity_type_map.get(node, "unknown"))
        size = 16 + min(34, degree * 2)
        color = NODE_COLOR_BY_ENTITY_TYPE.get(entity_type, "#D1D5DB")

        if node == RCHOP_CANONICAL:
            color = "#D94F04"
            size = max(size, 38)

        net.add_node(
            node,
            label=node,
            title=_build_node_title(node, degree, entity_type, node_relations),
            size=size,
            color=color,
        )

    for rel in kept_relationships:
        subject, predicate, obj = rel["subject"], rel["predicate"], rel["object"]
        weight = int(rel.get("mentions_count", 1) or 1)
        confidence = normalize_confidence(rel)
        relation_type = classify_relation_type(predicate)
        width = 1 + (weight / max(1, max_edge_mentions)) * 8

        net.add_edge(
            subject,
            obj,
            label=predicate,
            title=_build_edge_title(rel, relation_type, confidence, weight),
            value=weight,
            width=width,
            color=EDGE_COLOR_BY_TYPE.get(relation_type, "#6B7280"),
            arrowStrikethrough=False,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Writing HTML to %s", args.output)
    net.write_html(str(args.output))
    logger.info("R-CHOP focused visualization written.")


if __name__ == "__main__":
    main()
