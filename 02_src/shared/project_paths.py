from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DOCS_DIR = PROJECT_ROOT / "00_docs"
DATA_DIR = PROJECT_ROOT / "01_data"
RAW_DIR = DATA_DIR / "raw"
PARSED_DIR = DATA_DIR / "parsed"
INTERIM_DIR = DATA_DIR / "interim"
RUNS_DIR = PROJECT_ROOT / "03_runs"
OUTPUTS_DIR = PROJECT_ROOT / "04_outputs"
TESTS_DIR = PROJECT_ROOT / "05_tests"
ARCHIVE_DIR = PROJECT_ROOT / "99_archive"

COMMUNITY_RAW_DIR = RAW_DIR / "community"
COMMUNITY_CSV_PATH = COMMUNITY_RAW_DIR / "086.csv"
COMMUNITY_BATCHES_DIR = INTERIM_DIR / "community_batches"

GUIDELINE_RAW_DIR = RAW_DIR / "guidelines"
GUIDELINE_PDFS_DIR = GUIDELINE_RAW_DIR / "pdfs"
GUIDELINE_PARSED_DIR = PARSED_DIR / "guidelines"
GUIDELINE_B_CELL_PARSED_JSON = GUIDELINE_PARSED_DIR / "b-cell" / "content_list_v2.json"

COMMUNITY_RUNS_DIR = RUNS_DIR / "community"
COMMUNITY_SUBGRAPHS_DIR = COMMUNITY_RUNS_DIR / "subgraphs"
COMMUNITY_GLOBAL_GRAPH_DIR = COMMUNITY_RUNS_DIR / "global_graph"
COMMUNITY_GLOBAL_GRAPH_JSON = COMMUNITY_GLOBAL_GRAPH_DIR / "global_knowledge_graph.json"
COMMUNITY_VIS_DIR = COMMUNITY_RUNS_DIR / "visualizations"
COMMUNITY_VIS_HTML = COMMUNITY_VIS_DIR / "interactive_graph.html"

COMMUNITY_GUIDELINE_RCHOP_DIR = RUNS_DIR / "community_guideline_rchop"
RCHOP_AUTO_DIR = COMMUNITY_GUIDELINE_RCHOP_DIR / "auto"
RCHOP_AUTO_SUBGRAPHS_DIR = RCHOP_AUTO_DIR / "subgraphs"
RCHOP_AUTO_GLOBAL_GRAPHS_DIR = RCHOP_AUTO_DIR / "global_graphs"
RCHOP_AUTO_VIS_DIR = RCHOP_AUTO_DIR / "visualizations"
RCHOP_COMPARISON_DIR = COMMUNITY_GUIDELINE_RCHOP_DIR / "comparison"
RCHOP_MANUAL_REVIEW_DIR = COMMUNITY_GUIDELINE_RCHOP_DIR / "manual_review"
RCHOP_MANUAL_REVIEW_GRAPHS_DIR = RCHOP_MANUAL_REVIEW_DIR / "graphs_json"
RCHOP_MANUAL_REVIEW_VIS_DIR = RCHOP_MANUAL_REVIEW_DIR / "visualizations"

RCHOP_COMMUNITY_GLOBAL_GRAPH_JSON = RCHOP_AUTO_GLOBAL_GRAPHS_DIR / "rchop_question_graph.json"
RCHOP_GUIDELINE_SUBGRAPHS_JSON = RCHOP_AUTO_SUBGRAPHS_DIR / "guideline_b_cell_rchop_subgraphs.json"
RCHOP_GUIDELINE_GLOBAL_GRAPH_JSON = RCHOP_AUTO_GLOBAL_GRAPHS_DIR / "guideline_rchop_graph.json"
RCHOP_COMPARISON_JSON = RCHOP_COMPARISON_DIR / "community_vs_guideline_comparison.json"


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
