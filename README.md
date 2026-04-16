# 086 Project Workspace

本目录现在同时保留两套视图：

- `旧布局`：原有脚本、原有输出、原有专题目录，全部保留，未删除。
- `新布局`：按工程项目习惯重新组织后的目录结构，便于人工浏览和 agent 自动处理。

推荐优先使用的新目录：

- `00_docs`
- `01_data`
- `02_src`
- `03_runs`
- `04_outputs`
- `05_tests`
- `99_archive`

快速导航：

- 项目结构说明：`00_docs/PROJECT_MAP.md`
- 研究汇报文档：`00_docs/report.md`
- R-CHOP 规划文档：`00_docs/plans/rchop_plan.md`
- 社群原始数据：`01_data/raw/community/086.csv`
- guideline 原始 PDF：`01_data/raw/guidelines/pdfs`
- guideline 解析结果：`01_data/parsed/guidelines`
- 社群流程源码：`02_src/community_pipeline`
- R-CHOP 专题源码：`02_src/rchop_pipeline`
- 社群运行产物：`03_runs/community`
- guideline R-CHOP 运行产物：`03_runs/community_guideline_rchop`

说明：

- 本轮整理遵循“只新增规范化结构，不删除原文件”的原则。
- 如果后续确认新结构稳定，再考虑是否逐步切换脚本默认输入输出路径。
