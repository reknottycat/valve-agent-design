---
name: knowledge-base-builder
description: 为新领域、企业/ERP 数据或研发任务构建可追溯的知识/本体底座，覆盖来源、概念、字段映射、关系、指标/规则、血缘、认证、置信度和覆盖评估。适用于需要从零或补齐知识库/本体时；不用于简单查值或普通文档排版。
---

# 知识库与本体底座构建

用于新任务缺少领域数据、业务定义、标准依据或检索底座时。先过 `engineering-research` 的研究闸与边界卡，再决定是否建立任务级 provisional 知识包；不要把“先建一个全量大百科”当默认动作。

## 1. 先分清两条轨道

- **技术标准知识库**：公式、数据表、参数、条款、材料证据与适用域。优先复用 `standards-kb-builder` 和已有 `standards-kb`；不要把业务本体与标准条文混成一层。
- **企业/业务本体知识库**：概念、字段映射、关系、指标/规则、血缘、认证；适合 ERP、业务数据库、产品族、跨系统术语对齐。
- 两条轨道共享来源、版本、置信度、证据和评审纪律，但实际数据与权威级别分开。

### 接到陌生产品时先识别资料

- 有经授权的企业数据库、可读表结构和跨表术语或指标问题时，优先参考 [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology) 起草语义映射。已有只读部署先检查可用性，再核定表、列、连接键、粒度、单位、SQL 与认证状态。没有部署或授权时保留待接入项，不自动安装、不外发数据。
- 标准、图纸、曲线和试验原件按原版面定位，保留型号、工况和例外。跨产品试验可开放行业术语，由模型提出类型及关系，先在研究区核对语义和证据。
- 混合资料通过对象编号、版本和适用条件核对。分开记录“来源相同”“字段能连接”“结论依赖”。由最后一类关系决定下游复核，缺证时保留未决。业务术语的认证不授予工程审批权。参见[工业研发架构](../../../framework/docs/industrial-rd.md)。

## 2. 先定决策与范围

- 写清要支持的业务/工程决策、对象/版本、可用来源、时间/权限边界、验收与停止条件。
- 采用冷启动、中途接入或固定基线模式；用户提供的数据也要核版本、单位、工况和一致性。
- 先列“决策问题清单/能力问题”（competency questions），再据此决定实体、关系、指标与来源；不要先堆实体。

## 3. 来源与证据

1. 先本地：已有知识库、schema、元数据、查询历史、标准、受控文档、历史输出。
2. 再受控原件/公开一手来源：官方标准、厂商文档、公开仓库、数据库 schema；区分目录、摘要、正文、示例。
3. 每条来源记录来源类型、路径/URL、版本/commit、日期、定位、适用域、许可与限制；目录不等于正文，模型记忆不是证据。
4. 至少两轮检索：宽搜找来源/方法/工具，深挖核原文、版本、冲突和反例；低置信度继续搜或保留未决。

## 4. 本体六要素

| 要素 | 说明 |
|---|---|
| Concept | 业务/工程术语、定义、同义词、适用范围 |
| Mapping | 概念到表/字段/文件/参数/视图的映射 |
| Relationship | 连接/引用/依赖/从属关系（含 bridge 表或中间对象） |
| Metric / Rule | 可复算的指标、公式、规则及其适用条件 |
| Lineage | 每条概念/指标/数据对应的来源与变换链 |
| Certification | 谁核过、核到什么级别、可信度、复查条件；LLM 草案不是认证 |

输出模板见 `assets/ontology-element.tsv`。每个元素至少带 `sources`、`scope`、`confidence`、`confidence_basis`、`certification`、`status`、`last_checked`、`recheck_trigger`。

## 5. 置信度、认证与版本

- `confidence` 是 0–100 的证据充分性，不是正确率或批准；按 `engineering-research` 的门槛处理（探索 60 / 设计 75 / 安全合规 90+ 且仍有受控原件/实测）。
- 冲突、版本不一致、缺页、无法追溯到原文时降低置信度并标冲突/未决；不要平均出一个高分。
- `certification` 只由独立/授权角色给出；LLM 可生成候选、校验结构和发现冲突，不能自证为认证。
- 每个库/版本保留来源 SHA、生成日期、schema 版本、适用范围和变更记录；旧版本保留供追溯。

## 6. 覆盖与评估

- 建立覆盖图：已知概念、已映射字段、缺失领域、冲突项、待核来源、复查触发。
- 用真实问题集做检索/问答评估：来源能否定位、答案是否被证据支持、是否漏掉关键概念、是否需要多次调用、成本与延迟；不能只看“库条目数”。
- 先在小规模、非敏感样本上验证；失败与不可回答项同样保留，不强行补齐。

## 7. 参考仓库与技能

现成方法和仓库仅作候选，不因“存在”直接采用。详细来源、许可、局限和评估方法见 [本体/知识库构建参考](references/ontology-builders.md)。

优先核对：

- NVIDIA `auto-ontology` / `auto-ontology-eval`：从 schema/元数据/查询历史起草企业本体，强调概念/映射/关系/指标/血缘/认证与专家认证闭环；对 ERP/结构化数据很相关，但不是零配置自动适用所有系统。
- Dongbumlee `ontosmith`：决策模型驱动、事实带证据门控的本体/KG 构建。
- `fusion-jena/automatic-KG-creation-with-LLM`、`microsoft/graphrag`、`neo4j-labs/llm-graph-builder`、`oeg-upm/llm4oe-slr`：方法、图谱检索、图数据库和本体工程文献参考。
- 现有技能：`engineering-research`（研究/三案/置信度）、`standards-kb-builder`（标准/公式/参数/证据）、`engineering-delivery`（交付验收）。

选型前按 `engineering-research` 至少做三轮比较（例如自建最小 schema、借现有本体框架、商业/SaaS），记录适用性、许可、部署/成本、失败风险和翻盘证据；不要直接把外部仓库整套搬入生产。

## 8. 输出与晋升

- 任务级 provisional 数据包放在受控数据根，不直接修改共享正式库。
- 记录：`schema_version`、来源清单、本体元素表、覆盖与缺口、评估结果、搜索/决策记录。
- 将可复用条目写成任务级 `knowledge-delta.json`（结构模板见 `assets/knowledge-delta.example.json`；示例中的 SHA 与来源必须替换为真实值）。
- 经独立/人工或受控评审后，才把验证过的 schema/元素/方法晋升到共享知识库；保留未决与回退路径。
- 不静默重写正式数据库、不跨项目继承未经核验的语义、不把研究结果当产品批准。

### 领域关系的受控扩展

先核实五种内置关系是否足以保留方向、对象角色和适用范围。无法无损表示时，保留原始候选，按[领域关系登记](../../../framework/docs/rd-foundation/knowledge-promotion.md#领域关系登记)办理。使用独立的 0.2 增量和 v2 补丁，先审定义再审实例。已登记的定义按项目内稳定键、版本与摘要引用，改义须复核下游。遇到同名异义、缺类型或范围不明时保留 HOLD。

开放词表三表可用 `framework/foundation/knowledge/draft_relation.py` 准备草稿。逐项核对实体映射、来源、反例、条件和全部依赖。禁止把草稿状态当作来源核验、独立签认或产品放行。

### 可计算属性与适用条件

当输入含单位、区间、枚举、工况组合或标准表不同单位列时，按[公共计算接口](../../../framework/foundation/engineering_semantics/README.md)用 semantic_inputs.py 从当前三表逐版起草标注。先查现有物理量、控制列、声明的上游和证据，按本产品定义轴、条件与反例。未知项保留 null。新增比例单位只能按有来源的局部定义提出。不能新增产品专属比较器、猜单位、把公式比值当换算因子或沿用别的产品的结论。

同一对象改版可用 --reuse 复用指纹未变的候选。逐项核对值、基准、材料集合和规则的依赖，测试区间端点、单位改写、反例和前后路径。固定标注摘要，用 inspect_changes.py --semantics 与 --semantic-pins 比较，分别列出变量变化、条件域差异、当前点翻转及待核项。支持范围外先交反例与缺失证据。标注只供研究，不代替登记、独立签认或正式库晋升。

### 受控晋升命令

非测试应用按[交接与凭据](../../../framework/docs/rd-foundation/knowledge-promotion.md#非测试应用的交接与凭据)办理。调研员交原件和反证，知识工程负责人把 delta 与 ontology-patch.json 绑定到同一成功运行，独立复核者从原件逐项核对并签认，涉及人工权限另签。`--review-ref` 使用数据根下本次相对目录。提案登记和 APPROVED 不能代替独立验收。

在受控数据根执行，不把 `.sqlite`、来源快照或领域数据提交到公共仓库：

```sh
python3 -IB framework/foundation/knowledge/validate_delta.py "$ROOT/knowledge-delta.json" --root "$ROOT"
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" init
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" propose \
  --delta "$ROOT/knowledge-delta.json" --root "$ROOT" --proposed-by <worker> [--ledger "$ROOT/tasks.sqlite"]
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" review \
  --proposal <id> --reviewer <independent-reviewer> --decision APPROVE --basis <text> --review-ref "$REVIEW_DIR"
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" binding --proposal <id> --root "$ROOT"
# 独立逐条复核、签名和站点授权完成后才应用
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" apply --proposal <id> --root "$ROOT"
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" current --out "$ROOT/knowledge-store.json"
```

门禁：仅 `VERIFIED`、达标置信度、至少两轮检索、来源 SHA 可核验且未过复查期的条目可提案；`HOLD/CANDIDATE/CONFLICT/STALE` 与低置信度条目阻断。冲突条目必须显式 `SUPERSEDE` 并经复核；`STANDARD/CONTRACT` 需 `HUMAN_APPROVER`；评审者不得等于提案者；合成测试数据须显式 `--allow-synthetic` 且不得混入或覆盖非测试条目。完整规则见 [知识增量与受控晋升](../../../framework/docs/rd-foundation/knowledge-promotion.md)。
