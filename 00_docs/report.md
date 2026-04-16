# 患者社群数据中 R-CHOP 治疗方案副作用发现

## 1. 本项目在做什么

这套工程的目标，是把患者社群帖子和指南文本都转成围绕 `R-CHOP` 的小型知识图谱，再回答两个核心问题：

1. 患者社群里，R-CHOP 被提到会带来哪些副作用？
2. 哪些淋巴瘤类型患者会使用 R-CHOP？

然后再把“患者社群抽到的副作用/淋巴瘤类型”与 `guidence/b-cell` 中抽到的结果进行比对，找出社群中独有、指南中未覆盖或未明确表达的那一部分。

当前这轮工作不是在跑完整个 `086.csv`，而是在外层通用流程基础上，搭建了一个 `rchop/` 专题流程，对一部分社群数据做聚焦抽取、指南抽取和图谱比较。

## 2. 项目目录如何理解

- `086.csv`：患者社群原始帖子数据。
- `01_data_splitter.py` ~ `04_visualize_graph.py`：外层通用流程，参考 `kg-gen-main` 思路，把社群文本抽成通用淋巴瘤知识图谱。
- `data_batches/`：由 `086.csv` 切分出的批处理 JSONL。
- `output_subgraphs/`、`output_global_graph/`：外层通用图谱的中间结果和总图。
- `kg-gen-main/`：参考代码库，说明这个项目整体借鉴了 KGGen 的“抽取子图 -> 聚合总图 -> 去重/可视化”的思路。
- `guidence/b-cell/`：B 细胞淋巴瘤指南的结构化文本来源，核心输入是 `content_list_v2.json`，`full.md` 主要用于人工 spot check。
- `rchop/`：本研究真正用于“R-CHOP 问题图谱”的专题代码和结果。
- `rchop/output_subgraphs/`：R-CHOP 社群子图和指南子图。
- `rchop/output_global_graph/`：R-CHOP 社群总图与指南总图。
- `rchop/output_comparison/`：社群与指南的比对结果。

## 3. 当前这轮实验的真实处理范围

| 指标 | 数值 | 含义 |
| --- | ---: | --- |
| `086.csv` 总行数 | 132,378 | 原始社群帖子总量 |
| 有效记录数 | 131,633 | 过滤空文本和极短文本后保留 |
| 外层 `data_batches/` 总批次数 | 439 | 全量切批结果 |
| `rchop/02_extract_subgraphs.py` 实际处理批次 | 34 | 由 `BATCH_LIMIT=34` 控制 |
| 当前 R-CHOP 专题实际处理帖子数 | 10,200 | 约等于前 34 个 batch |
| 检测到明确 R-CHOP 焦点的帖子数 | 652 | 标题或正文中命中 R-CHOP 别名 |
| 最终抽到关系的帖子数 | 540 | 真正产出 R-CHOP 关系的帖子 |

这意味着：当前结果是“专题试运行/阶段性进展”，不是对全部 13 万余条帖子做完后的最终结论。

## 4. 整体技术路线

1. 先把 `086.csv` 清洗、分段、切成批处理 JSONL。
2. 外层通用流程把帖子抽成通用淋巴瘤知识图谱，作为整体参考框架。
3. `rchop/` 专题流程在社群侧只保留两类关系：
   `淋巴瘤类型 -> 治疗方案 -> R-CHOP`
   `R-CHOP -> 出现副作用 -> 副作用`
4. 指南侧只处理 `guidence/b-cell/content_list_v2.json`，并严格区分：
   `exact_rchop`
   `cross_reference_to_dlbcl`
   `rchop_family_variant`
   `comparative_rchop_arm`
5. 社群图和指南图统一映射到 `canonical_maps.py` 的概念层。
6. 最后输出社群独有副作用、指南支持的 R-CHOP 适用淋巴瘤类型，以及未决概念。

## 5. 外层参考流水线

外层脚本的作用，是提供一个“小样本社群知识图谱”的通用基线。`rchop/` 专题流程并不是完全另起炉灶，而是在这个基线之上做了更严格的聚焦和比较。

### 5.1 `01_data_splitter.py`

- 功能：把 `086.csv` 清洗成适合后续 LLM 抽取的 JSONL 批任务。
- 核心逻辑：
  清理换行、重复标点、URL 等噪声。
  把长文本切成 `text_segments`，为后续按片段抽取做准备。
  为每条帖子生成 `task_id`、`record_id`、`metadata`。
  按“帖子条数 + 字符数上限”双阈值切分 batch。
- 输入：`086.csv`
- 输出：
  `data_batches/batch_*.jsonl`
  `data_batches/batch_manifest.json`

### 5.2 `02_extract_subgraphs.py`

- 功能：从每个 batch 中抽取通用的事实型实体和三元组子图。
- 核心逻辑：
  先让 LLM 提实体，再在实体约束下提关系。
  只保留事实型、非否定、非猜测、非提问关系。
  若实体太多，则从“强约束 Literal 模型”回退到普通抽取模式。
  每个 batch 输出一个子图 JSON。
- 输入：`data_batches/batch_*.jsonl`
- 输出：`output_subgraphs/subgraph_*.json`

### 5.3 `03_aggregate_global_graph.py`

- 功能：把通用子图聚合成一个全局图谱。
- 核心逻辑：
  合并不同帖子抽出的重复三元组。
  统计 `mentions_count`、`distinct_authors_count`。
  基于 SemHash + LLM 做实体/关系去重和别名归并。
  输出统一的实体别名表、关系别名表和总图。
- 输入：`output_subgraphs/subgraph_*.json`
- 输出：`output_global_graph/global_knowledge_graph.json`

### 5.4 `04_visualize_graph.py`

- 功能：把通用总图转成 HTML 交互图。
- 核心逻辑：
  按置信度和关系类型筛边。
  用节点度数调大小、用边提及次数调粗细。
  tooltip 中显示帖子来源，方便人工核查。
- 输入：`output_global_graph/global_knowledge_graph.json`
- 输出：`output_global_graph/interactive_graph.html`

## 6. `rchop/` 专题流水线

`rchop/` 目录是真正回答本研究问题的核心部分。它沿用了“子图抽取 -> 全局聚合 -> 比较”的大框架，但把问题严格限定在 R-CHOP 相关关系上。

### 6.1 支撑模块：`focus_rules.py`

- 功能：定义“什么算 R-CHOP 焦点内容”的规则。
- 核心逻辑：
  统一 R-CHOP 别名，如 `RCHOP`、`R-CHOP-21`。
  统一谓词别名，只保留 `治疗方案` 和 `出现副作用`。
  过滤过泛或明显不是副作用的实体。
  只接受两类合法关系：
  `淋巴瘤类型 -> 治疗方案 -> R-CHOP`
  `R-CHOP -> 出现副作用 -> 副作用`
- 输入：帖子标题、帖子片段、候选实体/关系文本。
- 输出：规范化后的焦点实体、焦点关系、候选片段选择规则。

### 6.2 支撑模块：`focus_graph.py`

- 功能：把聚焦后的关系整理成专题图谱导出结构。
- 核心逻辑：
  过滤掉不属于 R-CHOP 焦点的问题关系。
  生成 `lymphoma_entities`、`side_effect_entities`、`entity_type_map`。
  合并重复关系，并保留来源帖子列表。
- 输入：关系列表。
- 输出：供 `rchop/03_aggregate_global_graph.py` 写出的专题图谱结构。

### 6.3 支撑模块：`canonical_maps.py`

- 功能：提供“概念层对齐字典”，解决社群口语和指南术语不一致的问题。
- 核心逻辑：
  内置三类概念：`regimen`、`lymphoma_type`、`side_effect`。
  每个概念维护中文/英文标准名、别名、排除别名。
  通过 `resolve_concept_candidates()` 和 `select_best_concept()` 做概念匹配。
  明确禁止把宽泛概念和细分概念硬合并，例如：
  `infection` 不等于 `fungal infection`
  `FL` 不等于 `FL3B`
  `neutropenia` 不等于 `febrile neutropenia`
- 输入：社群或指南中的原始概念字符串。
- 输出：标准概念 ID、中文标签、英文标签及候选匹配列表。

### 6.4 `rchop/02_extract_subgraphs.py`

- 功能：从社群帖子中抽取 R-CHOP 专题子图。
- 核心逻辑：
  先用 `detect_focus_terms()` 识别帖子标题或正文中是否出现 R-CHOP 别名。
  如果命中，就优先抽取 R-CHOP 所在片段及其相邻片段，而不是整篇帖子全量抽取。
  只让 LLM 提取两类实体：
  与 R-CHOP 明确相关的淋巴瘤类型/分型。
  与 R-CHOP 明确相关的副作用/不良反应。
  关系抽取后再用规则二次过滤，去掉不在焦点范围内的关系。
- 输入：`../data_batches/batch_*.jsonl`
- 输出：`rchop/output_subgraphs/subgraph_*.json`

### 6.5 `rchop/03_aggregate_global_graph.py`

- 功能：把社群 R-CHOP 子图聚合成专题总图。
- 核心逻辑：
  读取所有 `subgraph_*.json`。
  对同一三元组合并来源帖子。
  统计 `mentions_count`、`distinct_authors_count`、`first_seen_time`、`last_seen_time`。
  按提及次数和作者数给出 `low / medium / high` 证据等级。
  只保留通过 `focus_rules.py` 校验的 R-CHOP 关系。
- 输入：`rchop/output_subgraphs/subgraph_*.json`
- 输出：`rchop/output_global_graph/rchop_question_graph.json`

#### 6.5.1 `rchop/03` 中是否去重

会去重，但这里的去重属于“规则规范化 + 精确去重”，不是外层通用流程里那种 SemHash/LLM 语义去重。

具体分为 4 步：

1. 关系标准化  
   先用 `normalize_focus_relation()` 对 `subject / predicate / object` 做规则归一，比如统一 R-CHOP 写法、统一谓词别名；若出现 `R-CHOP -> 治疗方案 -> 某病种` 这种方向，还会重排成 `某病种 -> 治疗方案 -> R-CHOP`。

2. 非焦点关系过滤  
   只有满足下面两种结构的关系才会继续进入聚合：
   `淋巴瘤类型 -> 治疗方案 -> R-CHOP`
   `R-CHOP -> 出现副作用 -> 副作用`

3. 边级去重  
   聚合时以 `(subject, predicate, object)` 作为 key 建 `relation_tracker`。  
   这意味着只要三元组完全相同，就会被视为同一条边，多个帖子只会并到这一条边上，不会重复保留。

4. 来源帖子去重  
   对同一条边的来源帖子，再通过 `_dedupe_metas()` 按 `task_id` 去重，避免同一个帖子元信息重复累计。  
   最终 `mentions_count` 是去重后来源帖子数，不是原始重复条目数。

对节点来说，`rchop/03` 没有单独做“语义节点聚类”；节点集合是从最终保留的边里反推出来的，因此节点去重本质上依赖于前面的关系标准化结果。  
也就是说：

- `RCHOP`、`R-CHOP` 这种规则内可统一的写法，会被合成同一个节点。
- 但像“肺炎”和“肺部感染”这类医学概念，不会在 `rchop/03` 里自动语义合并；它们是否视为同一概念，是后面 `canonical_maps.py` 比较阶段再处理的。

### 6.6 `rchop/04_visualize_graph.py`

- 功能：可视化 R-CHOP 社群图或指南图。
- 核心逻辑：
  默认优先读取 `rchop_question_graph.json`，也支持手动传入指南图。
  节点按实体类型上色：R-CHOP、淋巴瘤类型、副作用三类颜色不同。
  tooltip 里会展示帖子来源或指南证据。
- 输入：`rchop/output_global_graph/*.json`
- 输出：`rchop/output_global_graph/interactive_graph_community.html` 或其它 HTML

### 6.7 `rchop/05_extract_guideline_subgraphs.py`

- 功能：从 `guidence/b-cell/content_list_v2.json` 中抽取 R-CHOP 指南子图。
- 核心逻辑：
  先把 `content_list_v2.json` 展平为 block 列表，去掉页眉页脚、页码、图片、参考文献等噪声块。
  只保留 `title / paragraph / list / table` 四类有效块。
  按 R-CHOP 锚点构建候选 chunk，并把相邻 block 合并，避免“整页过长”和“上下文断裂”。
  对每个 chunk 先提实体，再提关系。
  对每条关系进一步判定证据模式：
  `exact_rchop`：文本直接出现精确 R-CHOP。
  `cross_reference_to_dlbcl`：文本通过“treated as DLBCL / manage as DLBCL”这类交叉引用间接支持。
  `rchop_family_variant`：文本提到的是 `R-mini-CHOP` 等家族变体。
  `comparative_rchop_arm`：文本是在比较试验里提到 R-CHOP 对照臂。
  对副作用边非常严格：只接受 `exact_rchop` 或 `comparative_rchop_arm`，不把 family variant 的毒性直接并入纯 R-CHOP。
- 输入：`guidence/b-cell/content_list_v2.json`
- 输出：`rchop/output_subgraphs/guideline_b_cell_rchop_subgraphs.json`

### 6.8 `rchop/06_build_guideline_global_graph.py`

- 功能：把指南子图聚合成指南侧的 R-CHOP 全局图。
- 核心逻辑：
  先对每个 chunk 内的关系做局部规范化和精确去重。
  再把节点分成 `regimen / lymphoma_type / side_effect` 三类分别处理，避免跨类型误合并。
  节点去重采用两段式思路：
  先做规则归一和 concept anchor，再对未收束节点做 SemHash 近重复归一，最后保留语义聚类 + 可选 LLM 去重接口。
  关系聚合时把 `subject + predicate + object + evidence_mode` 作为 key，因此同一概念在不同证据模式下会分开保留。
  为每条关系保留 `source_evidence`、`source_chunk_ids`、`source_pages`，并输出 `canonical_entity_map` 与 `entity_alias_clusters` 方便回溯。
- 输入：`rchop/output_subgraphs/guideline_b_cell_rchop_subgraphs.json`
- 输出：`03_runs/community_guideline_rchop/auto/global_graphs/guideline_rchop_graph.json`

#### 6.8.1 `rchop/06` 中是否去重

会去重，而且现在已经按 `plan.md` 改成“局部规范化 + 高强度节点去重 + 关系重汇总”的结构。

具体步骤如下：

1. 局部规范化  
   先对每条指南关系做规则化处理：
   `regimen`：把 `RCHOP`、`R-CHOP-21` 等统一到 `R-CHOP`
   `lymphoma_type`：按 `LYMPHOMA_ALIAS_MAP` 统一常见缩写和拼写
   `side_effect`：按 `SIDE_EFFECT_ALIAS_MAP` 和 grade 相关正则统一术语  
   同时，在每个 chunk 内先对完全重复的 `(subject, predicate, object, evidence_mode, regimen_variant_raw)` 关系做一次精确去重。

2. 类型内节点去重  
   把节点分成 `lymphoma_type` 和 `side_effect` 两组分别处理，绝不跨类型合并。

3. concept anchor  
   先用 `canonical_maps.py` 的 concept 表，对能稳定命中的英文指南术语直接收束到标准概念标签；  
   这一步会天然避免把 `FL` 和 `FL3B`、`infection` 和 `fungal infection`、`neutropenia` 和 `febrile neutropenia` 误合并。

4. SemHash 近重复归一  
   对 concept anchor 之后仍未收束的节点，再做 SemHash 近重复归一，处理拼写近似、格式近似一类问题。

5. 语义聚类与可选 LLM 去重  
   对 SemHash 后剩余节点，保留“语义嵌入聚类 + LLM 语义去重”的第二阶段接口。  
   其中 LLM prompt 显式要求不能合并父子概念、不同亚型、不同严重度和不同临床概念。  
   如果没有配置 `DEEPSEEK_API_KEY`，则这一层会保留为可选阶段，不会阻塞脚本运行。

6. 关系重汇总  
   节点最终映射完成后，再把关系按 `(subject, predicate, object, evidence_mode)` 重新聚合。  
   这里特意保留 `evidence_mode`，所以同一病种与 R-CHOP 的关系若分别来自 `exact_rchop` 和 `cross_reference_to_dlbcl`，会被保留为两条不同边。

7. 证据去重  
   同一关系桶里的 `source_evidence` 最后按 `(chunk_id, excerpt)` 去重；  
   `source_chunk_ids`、`source_sections`、`source_pages`、`regimen_variant_raw` 也都先用集合累计、最后再转列表。

因此，`rchop/06` 的去重可以理解成：

- 节点层：做规则归一 + concept anchor + SemHash + 可选语义去重
- 边层：按“标准化三元组 + 证据模式”去重
- 证据层：按 chunk/excerpt 去重

当前脚本已经实现了比旧版更强的节点去重，但是否真正执行到 LLM 语义去重，还取决于运行时是否提供 `DEEPSEEK_API_KEY`。  
在未配置 LLM 的情况下，脚本仍会完成前面的规则归一、concept anchor、SemHash 和关系/证据去重。

### 6.9 `rchop/07_compare_guideline_vs_community.py`

- 功能：完成社群图与指南图的概念级比较。
- 核心逻辑：
  先把指南图中的副作用和淋巴瘤类型建成 concept bucket。
  再把社群图中的实体逐个映射到 `canonical_maps.py`。
  若社群概念可直接对齐到指南概念，则进入 `matched`。
  若社群概念明确存在、但指南 bucket 中没有对应概念，则进入 `community_only`。
  若概念过于宽泛、候选过多或无法稳定判断，则进入 `uncertain_alignment_items`。
  对跨语言或不稳定匹配，额外启用 LLM adjudication。当前结果中 `llm_review_enabled=true`，共复核了 56 个条目。
- 输入：
  `03_runs/community_guideline_rchop/auto/global_graphs/guideline_rchop_graph.json`
  `rchop/output_global_graph/rchop_question_graph.json`
- 输出：`rchop/output_comparison/community_vs_guideline_comparison.json`

### 6.10 `rchop/08_export_report_tables.py`

- 功能：把比对 JSON 整理成适合汇报和后续表格分析的纯概念 CSV。
- 核心逻辑：
    导出“完整版概念表”，保留所有最终结果组。
    再导出“汇报版概念表”，只保留最适合汇报的核心组别，并剔除社群侧 `:raw:` 概念。
    单独导出“未决概念表”，用于后续人工复核。

- 输入：`rchop/output_comparison/community_vs_guideline_comparison.json`
- 输出：
  `rchop/output_comparison/comparison_pure_concepts_full.csv`
  `rchop/output_comparison/comparison_pure_concepts_report_ready.csv`
  `rchop/output_comparison/comparison_uncertain_concepts.csv`

## 7. 当前结果统计

### 7.1 社群侧 R-CHOP 图谱

| 指标 | 数值 |
| --- | ---: |
| 实际处理帖子数 | 10,200 |
| 命中 R-CHOP 焦点帖子数 | 652 |
| 产出关系帖子数 | 540 |
| 最终实体数 | 390 |
| 最终关系数 | 390 |
| 其中“淋巴瘤类型 -> R-CHOP”关系数 | 225 |
| 其中“R-CHOP -> 副作用”关系数 | 165 |
| 聚合时丢弃关系数 | 36 |

社群图谱目前的优势，是能保留大量患者真实口语表达；缺点是口语化、缩写化、混合症状/并发症/检验结果的情况较多，因此后面必须依赖 `canonical_maps.py` 和人工复核做二次清洗。

### 7.2 指南侧 R-CHOP 图谱

| 指标 | 数值 |
| --- | ---: |
| 有效 guideline blocks | 2,630 |
| R-CHOP 候选 chunks | 68 |
| chunk 级关系数 | 87 |
| chunk 内重复关系去重数 | 7 |
| 最终实体数 | 36 |
| 最终关系数 | 37 |
| 其中治疗关系数 | 25 |
| 其中副作用关系数 | 12 |

指南侧关系的证据模式分布如下：

- `exact_rchop`：21 条最终关系
- `cross_reference_to_dlbcl`：4 条最终关系
- `comparative_rchop_arm`：12 条最终关系
- `rchop_family_variant`：当前最终聚合结果中为 0 条

这说明：当前 `guidence/b-cell` 里，R-CHOP 的副作用证据主要来自比较试验语境，而不是大量“直接列出 R-CHOP 毒性”的章节。

### 7.3 社群 vs 指南比较结果

以下比较结果已经基于新版 `guideline_rchop_graph.json` 重新运行 `rchop/07_compare_guideline_vs_community.py` 并完成 LLM 复核更新。

| 结果组 | 条目数 | 说明 |
| --- | ---: | --- |
| 社群独有副作用 | 61 | 其中 27 项可直接汇报，34 项仍偏原词级 |
| 指南独有副作用 | 4 | 多为比较试验语境中的术语 |
| 社群与指南重合副作用 | 8 | 已稳定对齐 |
| 指南支持淋巴瘤类型（精确 R-CHOP） | 21 | 指南明确提到 R-CHOP |
| 指南支持淋巴瘤类型（按 DLBCL 交叉引用） | 4 | 通过 treated as/manage as DLBCL 推出 |
| 社群与指南重合淋巴瘤类型 | 14 | 已稳定对齐 |
| 社群独有淋巴瘤类型提法 | 39 | 其中 8 项可直接汇报，31 项仍偏原词级 |
| 未决概念 | 26 | 需要人工或后续规则继续处理 |

本轮 `07` 的 LLM 复核共处理 56 个条目：

- 淋巴瘤类型：`same_concept` 15 项，`different_concept` 11 项，`uncertain` 4 项
- 副作用：`different_concept` 25 项，`uncertain` 1 项

### 7.4 可直接用于汇报的社群独有副作用

当前“汇报版”中，社群独有副作用共有 27 项：

口腔黏膜炎/口腔溃疡、肺部感染/肺炎、心脏毒性、肌痛/酸痛、腹痛、食欲不振、水肿、脱发、出血、腹泻、间质性肺炎、肾功能异常、过敏反应、呼吸困难、乏力、皮肤毒性/皮疹、发热、卡氏肺孢子虫肺炎、肺部真菌感染、支气管炎、经济毒性、真菌感染、恶心、胰腺炎、呕吐、低血压、耳鸣。

这些概念已经满足两个条件：

1. 它们在当前结果里属于 `community_only_side_effects`。
2. 它们不是 `:raw:` 原词概念，说明至少已经进入较稳定的医学概念层。

### 7.5 指南支持会使用 R-CHOP 的淋巴瘤类型

当前从 `guidence/b-cell` 中抽到的“精确 R-CHOP 支持”淋巴瘤类型共有 21 项：

B细胞 PTLD、经典套细胞淋巴瘤、弥漫大 B 细胞淋巴瘤、滤泡性淋巴瘤、双/三打击高级别 B 细胞淋巴瘤、HGBL 伴 MYC 和 BCL6 重排、高级别 B 细胞淋巴瘤非特指型、高风险 PTLD、惰性淋巴瘤、套细胞淋巴瘤、边缘区淋巴瘤、纵隔灰区淋巴瘤、儿童型滤泡淋巴瘤、浆母细胞淋巴瘤、原发皮肤弥漫大 B 细胞淋巴瘤腿型、原发纵隔大 B 细胞淋巴瘤、移植后淋巴增殖性疾病、乳腺 DLBCL IE 期、TP53 突变经典套细胞淋巴瘤、转化性淋巴瘤、极高风险 PTLD。

此外，按 “treated/manages as DLBCL” 交叉引用推到 R-CHOP 的淋巴瘤类型共有 4 项：

弥漫大 B 细胞淋巴瘤、滤泡大 B 细胞淋巴瘤/FL3B、HGBL 伴 MYC 和 BCL6 重排、转化性边缘区淋巴瘤。

### 7.6 社群中额外出现、但当前指南对齐不到的淋巴瘤类型

当前“汇报版”中，社群独有淋巴瘤类型共有 8 项：

双表达 DLBCL、非 GCB 型 DLBCL、滤泡性淋巴瘤 3A、原发睾丸 DLBCL、伯基特淋巴瘤、血管内大 B 细胞淋巴瘤、IRF4 重排大 B 细胞淋巴瘤、ABC 型 DLBCL。

这些条目更像是社群讨论中的“分子分型/特殊部位/特殊亚型”表达，说明社群语境里对病种的表达粒度，往往比当前用于比对的指南切片更细。

## 8. 新增表格文件说明

为便于汇报和后续继续分析，当前新增了 3 份 CSV：

- `rchop/output_comparison/comparison_pure_concepts_full.csv`
  作用：完整版纯概念表。
  内容：包含所有最终结果组，只保留“结果分组 + 概念类型 + 中英概念”。

- `rchop/output_comparison/comparison_pure_concepts_report_ready.csv`
  作用：汇报版纯概念表。
  内容：只保留最适合直接汇报的核心组别，并剔除社群侧 `:raw:` 概念。

- `rchop/output_comparison/comparison_uncertain_concepts.csv`
  作用：未决概念清单。
  内容：保留还不能稳定对齐的概念，便于后续人工复核或继续补规则。

我认为这种“三层输出”比只给一张 CSV 更适合当前研究阶段：

1. `full` 适合保留研究全貌。
2. `report_ready` 适合直接向导师汇报。
3. `uncertain` 适合下一轮方法迭代。

## 9. 目前最应该强调的结论

### 9.1 已经完成的部分

- 已经把“社群数据 -> R-CHOP 专题图谱 -> 指南图谱 -> 概念比较”这条链路完整跑通。
- 已经能稳定输出“社群独有副作用”和“指南支持的 R-CHOP 适用淋巴瘤类型”。
- 已经完成概念层对齐和 LLM 复核，不再只是原始字符串比较。

### 9.2 当前阶段最有价值的发现

- 社群侧已经发现 27 个可直接汇报的“R-CHOP 社群独有副作用概念”。
- 指南侧已经整理出 21 个“精确 R-CHOP 支持”的淋巴瘤类型和 4 个“按 DLBCL 交叉引用支持”的淋巴瘤类型。
- 社群中还有 8 个较稳定、但当前对齐不到指南 bucket 的淋巴瘤类型概念，提示患者语境中有更细的亚型/特殊场景表达。

### 9.3 必须同步说明的局限

- 当前专题只处理了 10,200 条帖子，不是全量 13 万余条帖子。
- 指南侧目前只处理了 `guidence/b-cell`，还没有把 `t-cell`、`hodgkins` 纳入本轮比较。
- 社群独有结果中仍有不少 `:raw:` 概念，说明概念库覆盖和噪声过滤还可以继续加强。
- 一部分“副作用”原词可能实际混入了并发症、检验异常、基础疾病或疾病表现，需要结合人工复核进一步提纯。

## 10. 建议的下一步

1. 把 `rchop/02_extract_subgraphs.py` 的 `BATCH_LIMIT` 放开，扩大社群样本规模。
2. 继续扩充 `canonical_maps.py`，优先补齐当前 `raw:` 和 `uncertain` 中高频条目。
3. 针对“副作用 vs 并发症/疾病表现”再加一层规则过滤。
4. 视汇报需要，把 `comparison_pure_concepts_report_ready.csv` 再整理成 Excel 透视表或汇报页中的分组表格。

---

如果本阶段的汇报口径需要一句话总结，可以表述为：

“当前我们已经完成了基于患者社群与 B-cell 指南的 R-CHOP 专题知识图谱构建与概念比对，初步得到 27 项社群独有且较稳定的副作用概念，并系统整理出指南支持使用 R-CHOP 的淋巴瘤类型谱；但当前结果仍属于阶段性进展，样本范围和概念清洗还会继续扩展。”  
