# R-CHOP 指南侧图谱与社群差异分析实施计划

## 审查结论

整体思路可行，但有 4 个关键点需要收紧，否则后续实现容易出现口径漂移或误归因：

1. 指南侧不能按“整页”直接做 LLM 提取，必须按语义 chunk 提取，再合并成全局图。
2. 指南侧可以做 `kg-gen` 风格的高强度去重，但高强度去重应主要作用于节点概念；谓词集合固定为两类，不需要再做语义去重。
3. `canonical_maps.py` 不应只服务指南侧，也不应继续只承担 R-CHOP 别名归一；应直接重写为“两侧比较前的统一概念对齐层”。
4. 必须区分“精确 R-CHOP”和“R-CHOP family 变体”。
   - 病种-方案关系可以保留 family 证据。
   - 副作用关系只接受精确 R-CHOP 或明确以 R-CHOP 为对照/研究臂的证据，不能把 `R-mini-CHOP`、`RCHOPe`、`alternating RCHOP + ...` 的毒性直接并入纯 `R-CHOP`。

## 摘要

- 指南侧采用“`kg-gen` 风格的专化版流程”：LLM 抽实体、LLM 抽关系、全局聚合、高强度节点归一，但关系范围严格限制为：
  - `淋巴瘤类型 -> 治疗方案 -> R-CHOP`
  - `R-CHOP -> 出现副作用 -> 副作用`
- 社群侧保持现有轻去重图谱，不重跑、不强化去重。
- 最终比较采用非对称方案：
  - 指南侧先构造成规范、稳定、细粒度保留的 canonical 图。
  - 社群侧保留口语化原始节点。
  - 比较时先用 `canonical_maps.py` 做中英概念映射，再用 LLM 处理未稳定对齐项。
- 指南侧高强度去重只合并真正同义或近义表达，不做父概念上卷。
  - `FL` 与 `FL3B` 不合并。
  - `infection` 与 `fungal infection` 不合并。
  - `neutropenia` 与 `febrile neutropenia` 不合并。

## 实施方案

### 1. 指南输入整理

- 只处理 `guidence/b-cell/content_list_v2.json`，`full.md` 仅用于 spot check。
- 先将页面块展平成统一记录，剔除 `page_header`、`page_footer`、`page_number` 等噪声块。
- 以语义 chunk 而不是整页作为抽取单元。
  - 组装规则：`title + 同 section 的 paragraph/list/table + 必要的邻近块`
  - 每个 chunk 保留：
    - `chunk_id`
    - `page_numbers`
    - `section_title`
    - `raw_text`
    - `raw_html`
    - `source_block_types`
- 表格块优先保留 HTML 与文本双份证据，避免只保留纯文本后丢失列结构。

### 2. 指南侧专化版 LLM 提取

- 新增 `05_extract_guideline_subgraphs.py`。
- 抽取流程沿用 `02_extract_subgraphs.py` 的两步结构，但改成英文指南 prompt，并加上 R-CHOP 关系范围约束。

#### 2.1 实体提取

- 只允许抽 3 类实体：
  - 淋巴瘤病种/亚型/转化型
  - `R-CHOP` 或 R-CHOP family 变体
  - 与 R-CHOP 明确相关的不良反应
- 不抽：
  - 疗效
  - 检查
  - 评分
  - 风险模型
  - 单药相关毒性管理
  - 非 R-CHOP 主体的一般毒性提示

#### 2.2 关系提取

- 谓词只允许两类 canonical 值：
  - `治疗方案`
  - `出现副作用`
- 关系只允许两类结构：
  - `病种 -> 治疗方案 -> R-CHOP`
  - `R-CHOP -> 出现副作用 -> 副作用`
- 抽取后立刻补充证据模式：
  - `exact_rchop`
  - `cross_reference_to_dlbcl`
  - `rchop_family_variant`
  - `comparative_rchop_arm`

#### 2.3 关键抽取边界

- `treated as DLBCL`、`manage as DLBCL`、`BCEL-1`、`regimens recommended for DLBCL` 这类交叉引用，允许生成病种到 `R-CHOP` 的关系，但必须标记 `cross_reference_to_dlbcl`。
- `R-mini-CHOP`、`RCHOPe`、`alternating RCHOP + ...`、`R-CHOP-like`：
  - 允许作为病种会“用到 R-CHOP family”的证据保留。
  - 不自动生成纯 `R-CHOP -> 出现副作用 -> 副作用` 边。
- 只有以下两种情况允许生成副作用边：
  - 文本明确在描述精确 `R-CHOP` 的不良反应。
  - 文本明确在比较试验中给出 `R-CHOP` 对照臂的不良反应。
- 以下内容默认不计入 `R-CHOP` 副作用图：
  - `rituximab-related neutropenia`
  - `methotrexate toxicity`
  - `RT toxicity`
  - 一般性 `hepatotoxicity`
  - 未明确主体的一般 `toxicity`

### 3. 指南子图到全局图的聚合与高强度归一

- 新增 `06_build_guideline_global_graph.py`。
- 聚合顺序固定为：
  1. 合并所有 chunk 子图
  2. 先做局部规范化
  3. 再做全局高强度节点去重
  4. 最后重新汇总关系与证据

#### 3.1 局部规范化

- 统一 R-CHOP 及其精确别名。
- 统一固定谓词到两类 canonical 值。
- 对同 chunk 内完全重复的三元组做去重。

#### 3.2 高强度归一

- 参考 外层目录中的`03_aggregate_global_graph.py`，保留两段式思路：
  - SemHash 近重复归一
  - 语义嵌入聚类，LLM 语义去重
- 但实现上做两个限制：
  - 只对节点概念做高强度去重。
  - 谓词不做 SemHash/LLM 语义去重，直接映射到固定 canonical 值。
- 节点去重分开处理：
  - 淋巴瘤节点单独聚类和合并
  - 副作用节点单独聚类和合并
  - 绝不跨类型合并
- LLM 去重 prompt 必须显式禁止合并父子概念、不同临床概念、不同严重度概念。

#### 3.3 全局图输出

- 输出 `guideline_rchop_graph.json`，至少包含：
  - `relationships`
  - `entity_type_map`
  - `canonical_entity_map`
  - `entity_alias_clusters`
  - `evidence_mode_stats`
  - `source_chunks`
- 每条关系保留：
  - `subject`
  - `predicate`
  - `object`
  - `subject_type`
  - `object_type`
  - `subject_concept_id`
  - `object_concept_id`
  - `evidence_mode`
  - `regimen_variant_raw`
  - `source_evidence`

### 4. 重写 canonical_maps.py

- 直接重写 `canonical_maps.py`，不继承旧版本结构。
- 新版本职责只有一个：为“社群图 vs 指南图”比较提供统一的 concept 对齐。

#### 4.1 概念结构

- 至少维护 3 套 concept 表：
  - `regimen`
  - `lymphoma_type`
  - `side_effect`
- 每个 concept 至少包含：
  - `concept_id`
  - `label_zh`
  - `label_en`
  - `aliases_zh`
  - `aliases_en`
  - `negative_aliases`
  - `notes`

#### 4.2 使用方式

- 社群侧比较前也走 `canonical_maps.py`，但只是生成候选 concept，不回写原始社群图。
- 指南侧全局图在导出时同步写入 concept_id。
- 比较阶段优先使用：
  1. 明确匹配的 concept
  2. alias cluster 候选
  3. LLM 最终裁决

### 5. 非对称图谱比较

- 新增 `07_compare_guideline_vs_community.py`。
- 比较流程固定为三段：

#### 5.1 规则候选召回

- 社群节点先跑 `canonical_maps.py`，召回 0 个、1 个或多个候选 concept。
- 单一高置信候选可直接对齐。

#### 5.2 LLM 跨语种裁决

- 对多候选、零候选、低置信候选项，交给 LLM 判断。
- LLM 输入必须同时包含：
  - 社群原始节点名
  - 社群证据句或帖子标题/片段
  - 指南 canonical 名称
  - 指南 alias clusters
  - 指南证据句
- LLM 输出只允许：
  - `same_concept`
  - `different_concept`
  - `uncertain`

#### 5.3 差异结果生成

- 输出至少 4 类结果：
  - `community_only_side_effects`
  - `guideline_supported_lymphoma_types_for_exact_rchop`
  - `guideline_supported_lymphoma_types_for_rchop_family`
  - `uncertain_alignment_items`
- 最终回答两个问题时采用以下口径：
  - “社群提到但指南没提到的副作用”：只看 `community_only_side_effects`
  - “哪些淋巴瘤患者会用到 R-CHOP”：分开列出 `exact_rchop`、`cross_reference_to_dlbcl`、`rchop_family_variant`

## 测试与验收

### 抽取测试

- DLBCL 一线治疗表能抽出直接 `病种 -> R-CHOP` 关系。
- `FL3B is commonly treated as DLBCL` 能抽出间接 `病种 -> R-CHOP` 关系，并标记 `cross_reference_to_dlbcl`。
- PMBL、MCL、转化性 FL/MZL、HGBL-NOS、PTLD 中的 R-CHOP 相关 chunk 能正确入图。

### 去重测试

- `RCHOP`、`R-CHOP`、`RCHOP-21` 可按规则收束到统一核心概念。
- `FL` 与 `FL3B` 不合并。
- `infection` 与 `fungal infection` 不合并。
- `neutropenia` 与 `febrile neutropenia` 不合并。
- 指南侧 alias cluster 能追溯原始表述。

### 比较测试

- 社群 `白细胞低`、`中性粒低` 能对齐到 guideline `neutropenia`。
- 社群 `手脚麻` 能对齐到 `peripheral neuropathy`。
- 社群 `副作用太大`、`化疗毒性` 这类泛化表达不能被硬映射到具体指南副作用。
- 未稳定匹配项进入 `uncertain_alignment_items`，不能被强行归并。

### 最终答案验收

- “社群提到但指南没提到的副作用”中，每一项都要保留：
  - 社群原词
  - 社群证据
  - canonical 判断结果
- “哪些淋巴瘤会用到 R-CHOP”中，每一项都要说明证据模式：
  - `exact_rchop`
  - `cross_reference_to_dlbcl`
  - `rchop_family_variant`

## 默认假设

- 只处理 `guidence/b-cell`，其余指南不纳入本轮。
- 社群侧继续使用当前前 34 个任务包的 R-CHOP 图谱作为比较基线。
- 指南侧 canonical 图是比较时的规范锚点，但社群侧未命中 canonical 的项仍允许保留为潜在新增答案。
- 指南侧高强度去重仅用于形成稳定 canonical 图，不用于压缩掉分析上有意义的证据模式。
