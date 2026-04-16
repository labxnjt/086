# Project Map

## 目录分层

- `00_docs`
  作用：研究说明、计划、笔记、汇报材料。
- `01_data`
  作用：原始输入、解析结果、中间数据。
- `02_src`
  作用：可维护源码，按通用模块、社群流程、R-CHOP 专题流程、第三方参考代码分层。
- `03_runs`
  作用：脚本运行产物，分社群流程和 guideline R-CHOP 流程。
- `04_outputs`
  作用：适合直接汇报或导出的图表、表格、最终材料。
- `05_tests`
  作用：测试夹具与回归验证材料。
- `99_archive`
  作用：保留旧布局相关快照、人工实验结果、开发环境目录与缓存。

## 旧路径到新路径

### 根目录文件

- `086.csv` -> `01_data/raw/community/086.csv`
- `副作用标准术语.xlsx` -> `01_data/raw/refs/副作用标准术语.xlsx`
- `report.md` -> `00_docs/report.md`
- `notebook.ipynb` -> `00_docs/notes/notebook.ipynb`
- `01_data_splitter.py` -> `02_src/community_pipeline/01_data_splitter.py`
- `02_extract_subgraphs.py` -> `02_src/community_pipeline/02_extract_subgraphs.py`
- `03_aggregate_global_graph.py` -> `02_src/community_pipeline/03_aggregate_global_graph.py`
- `04_visualize_graph.py` -> `02_src/community_pipeline/04_visualize_graph.py`

### 根目录文件夹

- `data_batches` -> `01_data/interim/community_batches`
- `guideline/*.pdf` -> `01_data/raw/guidelines/pdfs`
- `guideline/<parsed-folder>` -> `01_data/parsed/guidelines/<parsed-folder>`
- `lib` -> `02_src/shared/lib`
- `output_subgraphs` -> `03_runs/community/subgraphs`
- `output_global_graph` -> `03_runs/community/global_graph`
- `kg-gen-main` -> `02_src/vendor/kg-gen-main`
- `.vscode` -> `99_archive/dev_environment/.vscode`
- `__pycache__` -> `99_archive/pycache_snapshots/root__pycache__`

### `rchop` 专题目录

- `rchop/*.py` -> `02_src/rchop_pipeline`
- `rchop/lib` -> `02_src/rchop_pipeline/lib`
- `rchop/tests` -> `02_src/rchop_pipeline/tests`
- `rchop/plan.md` -> `00_docs/plans/rchop_plan.md`
- `rchop/output_subgraphs` -> `03_runs/community_guideline_rchop/auto/subgraphs`
- `rchop/output_global_graph` -> `03_runs/community_guideline_rchop/auto/global_graphs`
- `rchop/output_comparison` -> `03_runs/community_guideline_rchop/comparison`
- `rchop/manual_review_graphs/*.json` -> `03_runs/community_guideline_rchop/manual_review/graphs_json`
- `rchop/manual_review_graphs/*.html` -> `03_runs/community_guideline_rchop/manual_review/visualizations`
- `rchop/force_analyze_by_llm` -> `99_archive/force_analyze_by_llm`
- `rchop/__pycache__` -> `99_archive/pycache_snapshots/rchop__pycache__`

## 当前建议工作入口

- 查看原始 guideline：`01_data/raw/guidelines/pdfs`
- 查看 MinerU 解析结果：`01_data/parsed/guidelines`
- 查看社群流程代码：`02_src/community_pipeline`
- 查看 R-CHOP 专题代码：`02_src/rchop_pipeline`
- 查看自动抽取结果：`03_runs/community_guideline_rchop/auto`
- 查看人工校正结果：`03_runs/community_guideline_rchop/manual_review`
- 查看历史强制 LLM 分析：`99_archive/force_analyze_by_llm`

## 说明

- 原位置内容仍然保留，本文件只描述新增的规范化副本位置。
- 如果后续决定彻底切换到新结构，建议第二阶段再统一脚本默认路径与 README 指令。
