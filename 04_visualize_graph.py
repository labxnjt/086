import os
import json
import logging
from collections import defaultdict
from typing import Dict, List

from pyvis.network import Network

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

INPUT_JSON = "output_global_graph/global_knowledge_graph.json"
OUTPUT_HTML = "output_global_graph/interactive_graph.html"

# 默认可视化策略：隐藏 low 置信边，优先展示更可靠关系。
MIN_CONFIDENCE_LEVEL = "medium"  # 可选: low / medium / high
MAX_RELATIONS_TO_RENDER = 1000

# 关系类型过滤：为空表示不过滤。
# 例如: {"诊断", "治疗", "检查", "症状"}
RELATION_TYPE_FILTER = set()

CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}
EDGE_COLOR_BY_CONFIDENCE = {
    "high": "#D94F04",
    "medium": "#E6A700",
    "low": "#9EA7B3",
}


def classify_relation_type(predicate: str) -> str:
    p = str(predicate or "")
    if any(k in p for k in ["诊断", "分型", "病理"]):
        return "诊断"
    if any(k in p for k in ["治疗", "用药", "方案", "移植", "放疗", "化疗", "CAR-T"]):
        return "治疗"
    if any(k in p for k in ["检查", "显示", "提示", "PET", "CT", "骨穿", "免疫组化"]):
        return "检查"
    if any(k in p for k in ["症状", "发热", "疼痛", "乏力", "盗汗", "肿大"]):
        return "症状"
    return "其他"


def normalize_confidence(rel: Dict) -> str:
    conf = str(rel.get("confidence_level", "")).lower().strip()
    if conf in CONFIDENCE_RANK:
        return conf

    mentions = int(rel.get("mentions_count", 1) or 1)
    if mentions >= 5:
        return "high"
    if mentions >= 2:
        return "medium"
    return "low"


def should_keep_relation(rel: Dict) -> bool:
    conf = normalize_confidence(rel)
    if CONFIDENCE_RANK.get(conf, 0) < CONFIDENCE_RANK.get(MIN_CONFIDENCE_LEVEL, 1):
        return False

    if RELATION_TYPE_FILTER:
        rel_type = classify_relation_type(rel.get("predicate", ""))
        if rel_type not in RELATION_TYPE_FILTER:
            return False

    return True


def prepare_relationships(relationships: List[Dict]) -> List[Dict]:
    filtered = [rel for rel in relationships if should_keep_relation(rel)]
    filtered.sort(key=lambda x: int(x.get("mentions_count", 1) or 1), reverse=True)

    if len(filtered) > MAX_RELATIONS_TO_RENDER:
        logger.info(
            "过滤后关系数为 %s，截断为前 %s 条以保证浏览器渲染性能。",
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

    logger.info("关系过滤统计: 原始=%s, 保留=%s", len(all_rels), len(kept_rels))
    logger.info("置信度分布(原始): %s", dict(all_conf))
    logger.info("置信度分布(保留): %s", dict(kept_conf))
    logger.info("关系类型分布(原始): %s", dict(all_type))
    logger.info("关系类型分布(保留): %s", dict(kept_type))

def main():
    if not os.path.exists(INPUT_JSON):
        logger.error(f"找不到文件 {INPUT_JSON}，请确认上一步是否成功执行。")
        return

    logger.info("开始加载聚合图谱...")
    with open(INPUT_JSON, "r", encoding="utf-8") as f:
        graph_data = json.load(f)

    relationships = graph_data.get("relationships", [])
    if not relationships:
        logger.warning("图谱中没有找到关系对。")
        return

    dropped_audit = graph_data.get("dropped_relations_audit", {})
    if dropped_audit:
        logger.info("抽取审计: dropped_relations=%s", dropped_audit.get("total_dropped_relations", 0))

    logger.info(f"成功加载，共包含 {len(relationships)} 条关系。准备筛选并生成可视化图...")

    kept_relationships = prepare_relationships(relationships)
    summarize_filtering(relationships, kept_relationships)
    if not kept_relationships:
        logger.warning("过滤后没有可展示关系，请降低 MIN_CONFIDENCE_LEVEL 或调整 RELATION_TYPE_FILTER。")
        return

    # 为了让被引用最多的节点更大，统计节点的度数 (degree) 以及来源频率
    node_degree = defaultdict(int)
    node_sources = defaultdict(set)
    max_edge_mentions = 0
    for rel in kept_relationships:
        s, p, o = rel["subject"], rel["predicate"], rel["object"]
        mentions = rel.get("mentions_count", 1)
        node_degree[s] += mentions
        node_degree[o] += mentions

        if mentions > max_edge_mentions:
            max_edge_mentions = mentions

        # 收集节点的帖子发源地
        for post in rel.get("source_posts", []):
            if "url" in post:
                node_sources[s].add(post["url"])
                node_sources[o].add(post["url"])

    # ====== 初始化 Pyvis 网络 ======
    net = Network(height="1000px", width="100%", bgcolor="#ffffff", directed=True)
    # 使用物理计算引擎（让图看起来自然舒展）
    net.force_atlas_2based(gravity=-50, central_gravity=0.01, spring_length=150, spring_strength=0.08, damping=0.4)

    # 1. 插入节点
    added_nodes = set()
    for s in node_degree.keys():
        degree = node_degree[s]
        # 节点大小基于它的提及频次
        size = 15 + min(30, (degree * 2))

        # 构造悬浮提示窗 (Tooltip)，包含来源帖子
        urls_preview = list(node_sources[s])[:3]  # 最多展示3个链接
        urls_html = "<br>".join([f"<a href='{u}' target='_blank'>来源贴</a>" for u in urls_preview])
        if len(node_sources[s]) > 3:
            urls_html += f"<br>... 及其他 {len(node_sources[s]) - 3} 个出处"

        title_html = f"<b>{s}</b><br>在网中涉及次数: {degree}<br><br><b>溯源:</b><br>{urls_html}"

        # 染色规则：如果带有某些关键字可以高亮（此处简单区分大小）
        color = "#97C2FC" if degree < 5 else ("#FF9999" if degree > 20 else "#FFFF99")

        net.add_node(s, label=s, title=title_html, size=size, color=color)
        added_nodes.add(s)

    # 2. 插入边
    for rel in kept_relationships:
        s, p, o = rel["subject"], rel["predicate"], rel["object"]
        weight = rel.get("mentions_count", 1)
        conf = normalize_confidence(rel)
        rel_type = classify_relation_type(p)

        # 边粗细基于发生频次
        width = 1 + (weight / max(1, max_edge_mentions)) * 8

        # 边提示窗
        edge_title = (
            f"关系: 【{s}】 ---[{p}]---> 【{o}】<br>"
            f"关系类型: {rel_type}<br>"
            f"置信等级: {conf}<br>"
            f"被提及次数: {weight}<br>"
            f"涉及作者数: {rel.get('distinct_authors_count', 'NA')}"
        )

        net.add_edge(
            s,
            o,
            label=p,
            title=edge_title,
            value=weight,
            width=width,
            color=EDGE_COLOR_BY_CONFIDENCE.get(conf, "#9EA7B3"),
            arrowStrikethrough=False,
        )

    # 开启交互配置面板（隐藏掉可以保持界面纯净，打开可以让用户自己在浏览器调物理参数）
    # net.show_buttons(filter_=['physics'])
    
    logger.info(
        "生成 HTML 文件中: %s ... (MIN_CONFIDENCE_LEVEL=%s, RELATION_TYPE_FILTER=%s)",
        OUTPUT_HTML,
        MIN_CONFIDENCE_LEVEL,
        sorted(RELATION_TYPE_FILTER) if RELATION_TYPE_FILTER else "ALL",
    )
    net.write_html(OUTPUT_HTML)
    logger.info("可视化生成完毕！你可以直接在浏览器双击打开 output_global_graph/interactive_graph.html")

if __name__ == "__main__":
    main()
