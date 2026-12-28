# 知识增量与受控晋升

状态：Stage-2 通用工作包。它把任务级 provisional 知识包转成**可审批、可版本化、可回放**的共享知识快照；不自动迁移或覆盖正式产品库，不代表工程批准。

## 1. 目的与边界

每个任务结束时，Agent 可以把本次新得到的事实、方法、适配器经验或失败案例写成一个 `knowledge-delta.json`。增量先留在任务数据根，只有经过：

`校验证据 → 生成晋升提案 → 独立/人工复核 → 应用并版本化`

才进入受控的共享知识库投影。以下内容不会被自动晋升：

- `HOLD`、`CANDIDATE`、`CONFLICT`、`STALE`；
- 置信度低于对应 authority 门槛的条目；
- 来源文件不存在、路径越界或 SHA-256 不匹配的条目；
- 未经独立复核、复核后改过内容或已被其它提案抢先改动的条目；
- 未显式许可的合成测试数据，或企图冒充 `STANDARD`/`CONTRACT` 的合成条目。

## 2. 数据结构

Schema：

- `framework/foundation/schema/knowledge-delta.schema.json`
- `framework/foundation/schema/knowledge-store.schema.json`

0.1 增量配合 ontology-patch/1，保留五种内置关系。0.2 增量配合 ontology-patch/2，用于[登记和引用领域关系](#领域关系登记)。两种格式共用证据、签认和版本流程。

任务增量顶层字段：`schema`、`delta_id`、`project_id`、`iteration_id`、`source_task`、`source_run`、`created_at`、`usage`、`items`，可选 `test_only`。项目/迭代/任务/运行号沿用[任务账本](task-iteration-ledger.md)格式。

每个 item 的核心字段：

| 字段 | 说明 |
|---|---|
| `id` / `canonical_key` | 本次增量内唯一 ID；共享库中的稳定键，如 `family.topic.name` |
| `layer` | `SOURCE` / `FACT` / `METHOD` / `ADAPTER` / `FAILURE`，对应架构五层积累 |
| `claim` / `scope` | 结论及其对象、版本、工况、单位等适用范围 |
| `sources` | 至少一条来源；每条含 `source_type`、`version`、`locator`、`evidence_path`、`sha256`、`retrieved_at` |
| `search_rounds` / `confidence` / `confidence_basis` | 至少两轮；0–100 证据充分性及依据 |
| `evidence_status` / `authority` | 仅 `VERIFIED` 可晋升；`STUDY` / `INTERNAL` / `STANDARD` / `CONTRACT` |
| `recheck_trigger` / `last_checked` / `recheck_after` | 复查条件；到期后晋升被阻断、报告标出 |
| `proposed_action` | `ADD` 新增；`SUPERSEDE` 在已有键上生成新版本 |

`sources[].evidence_path` 必须相对于显式 `--root`，不得是绝对路径或包含 `..`。每个来源保存固定文件快照并用 SHA-256 绑定；目录或网页摘要本身不能冒充正文。

## 3. 晋升策略

策略文件：`framework/foundation/knowledge/promotion_policy.json`。

- `STUDY` ≥ 60，`INTERNAL` ≥ 75，`STANDARD` / `CONTRACT` ≥ 90；
- `search_rounds` ≥ 2，`evidence_status` 必须为 `VERIFIED`；
- `STANDARD` / `CONTRACT` 需要复核角色 `HUMAN_APPROVER`；
- 默认要求独立复核：`reviewer != proposed_by`；
- 合成数据必须显式传 `--allow-synthetic`，且始终带 `test_only=true`；合成数据不能使用 `STANDARD`/`CONTRACT`，也不能混入或覆盖非测试条目；测试库同样不接收非合成条目；
- 具体项目可以提高门槛，不应静默降低门槛；仓库内置策略是不可降低的下限，`--policy` 只能收紧（提高置信度/轮次阈值、增加 `human_approver_authorities` 等），任何放宽（关闭独立复核、清空人工审批角色、降低阈值或轮次、放松证据状态或合成开关）都会以 `POLICY_BELOW_BASELINE` 拒绝；
- 提案事件固定记录生效策略全文与 `policy_sha256`；重放、读取（`status`/`current`/`report`/`verify`）只校验固定策略的结构与哈希，不要求它满足未来收紧后的基线，因此历史账本仍可读；新提案与 `review` / `apply` 的当前策略必须满足当前基线；
- `review` / `apply` 将提案固定策略与当前策略逐项取严（阈值/轮次取 max、人工审批角色取并集、独立复核与合成开关取 OR），再重算资格与角色要求；不满足收紧后基线的历史提案返回 `POLICY_DRIFT_ELIGIBILITY` / `PROPOSAL_STALE_ELIGIBILITY` / `HUMAN_APPROVER_REQUIRED`，满足的仍可通过；
- 同一 delta 不得同时含合成与非合成条目（`MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS`）；`apply` 按当前库状态双向重查隔离不变量：合成数据不能进入生产库，非合成数据也不能进入全测试库。

## 4. 命令与状态机

以下命令以普通独立复核为例。先按下节指定站点身份 `OWNER`、`REVIEWER` 和数据根下的相对目录 `REVIEW_DIR`。所有运行数据放在受控数据根，例如 `DATA_ROOT`。不要提交 `.sqlite`、来源快照或项目知识到公共仓库。

```sh
ROOT=/controlled/data/root
DB=/controlled/data/root/knowledge-promotion.sqlite

python3 -IB framework/foundation/knowledge/validate_delta.py \
  "$ROOT/knowledge-delta.json" --root "$ROOT" --out "$ROOT/delta-validation.txt"

python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" init
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" propose \
  --delta "$ROOT/knowledge-delta.json" --root "$ROOT" \
  --proposed-by "$OWNER" --ledger "$ROOT/tasks.sqlite"

python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" review \
  --proposal PR-KD-EXAMPLE-001-R1 --reviewer "$REVIEWER" --review-ref "$REVIEW_DIR" \
  --role INDEPENDENT_REVIEWER --decision APPROVE --basis "核对来源、适用范围和置信度"

# 非测试提案按下节准备同版任务回执、独立逐条复核及站点授权
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" binding \
  --proposal PR-KD-EXAMPLE-001-R1 --root "$ROOT"
# 签认和登记完成后
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" apply \
  --proposal PR-KD-EXAMPLE-001-R1 --root "$ROOT"

python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" current --out "$ROOT/knowledge-store.json"
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" report --out "$ROOT/knowledge-report.json"
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" verify --root "$ROOT"
```

可选 `--policy <file>` 使用项目收紧后的策略；`--out` 写出的 JSON 是只读快照或报告。合成夹具测试必须显式加 `--allow-synthetic`，且应用后保留 `test_only=true`。

### 状态与冲突

- `propose` 计算每个 item 的 `ADD` / `SUPERSEDE` / `NO_CHANGE` / `CONFLICT` / `BLOCKED`；生成只追加的 `PROPOSAL_CREATED` 事件，**不改变当前共享快照**。存在冲突或阻塞时提案为 `BLOCKED`，不可复核或应用。
- `review` 允许 `PENDING_REVIEW` 或 `HOLD`；`APPROVE → APPROVED`、`HOLD → HOLD`、`REJECT → REJECTED`。`HOLD` 可在补证后再复核；`REJECT` 需新建提案。
- `apply` 要求 `APPROVED`，会重新核对来源 SHA、策略和当前库版本。若复核后证据被改、或当前键已被其它提案改变，返回 `PROPOSAL_STALE`/`APPLY_VALIDATION_FAILED`，不写入。
- `ADD` 首次写入 version 1；`SUPERSEDE` 仅在已有键的 `base_version`/`base_digest` 未变时写入 version n+1，旧版本保留为 `SUPERSEDED`。
- 事件表只追加（SQLite 触发器拒绝对 `events` 的 `UPDATE`/`DELETE`）；`propose` / `review` / `apply` 在同一 `BEGIN IMMEDIATE` 写事务内完成读取-判定-追加，唯一索引保证同一提案至多一个 `PROPOSAL_CREATED`、一个 `PROMOTION_APPLIED`，且 `review_id` 全局唯一；并发竞争返回 `ALREADY_APPLIED` / `PROMOTION_DB_BUSY` / `PROPOSAL_ID_CONFLICT` 等结构化错误，不会写坏账本。当前视图和 `current/export` 均由事件重放得到。
- 非法结构（如 `items`/`sources` 非列表、条目非对象、`evidence_path` 含 NUL）由 `validate_delta.py` 输出 `ERROR ...` / `RESULT FAIL` 并以非 0 退出；证据文件不可读输出 `EVIDENCE_UNREADABLE`，`--out` 写入失败输出 `OUTPUT_ERROR`，均不回显 Python traceback。

### 非测试应用的交接与凭据

`propose --ledger` 仍只检查运行已登记。`PENDING_REVIEW` 和 `APPROVED` 分别代表提案、评审登记。所有非测试 `apply` 还须通过以下检查。旧账本可读，旧评语不能单独支持新发布。合成数据继续只在隔离测试库使用。站点管理员保护数据根、两份账本、运行工具及[签认配置](../../review/execution-evidence.md)，禁止提案人替换、回滚或直接写事件。工具不创建账户或签名。

1. **SCOPE / SOURCES**　调研员按问题、对象和版次冻结一手原件、许可和反例，交原件与来源清单。区分缺页、目录、推断和实证。定量值核对符号、单位、跨页表头和例外。无法确认时保留 HOLD，推断不得标作已核事实。
2. **ONTOLOGY**　知识工程负责人按需调用 KNOWLEDGE_WORKER，核清冲突，形成 delta 及下列任务补丁。每次只提交实际变更的条目。以既有任务号启动 run，将补丁摘要传给 `task_ledger.py --db "$ROOT/tasks.sqlite" finish-run --task "$TASK" --run-id "$RUN" --verdict SUCCESS --receipt-sha "$PATCH_SHA"`。先交 REVIEW，禁止直接写 DONE。
3. **EVAL**　独立复核人先从原件逐项得到读数和范围，保存判据、反证、未通过项，再比对补丁。核准同一 run 后通过任务账本 `set-state --task "$TASK" --state DONE --reason "$BASIS"` 留据。复核未过走 HOLD 或 REJECT。执行上节 review 时 `--review-ref` 指向此次独立目录。人工项用 `--role HUMAN_APPROVER` 和实际批准人 ID，独立复核人仍须另签。新旧任一条目要求人工时均按人工处理。
4. **受控应用**　用上节 binding 得到待签摘要，完成下述逐条签认和登记后才可 apply。核对当前活动迭代、无未决阻断、最近一次同号成功运行、REVIEW 到 DONE、任务事件史、路径、提案、评语、补丁和来源。应用时持有任务及晋升两份账本的写锁。重开、换版或签认变化须重新核验。通过 history 查看原提案、签认摘要、逐项意见和变更，保留原签名文件供追查。只追加知识快照，不写产品或执行工程签审。

#### 任务补丁

`$ROOT/$REVIEW_DIR/ontology-patch.json` 示例仅示字段。摘要均按 `knowledge_schema.sha256_text(knowledge_schema.canonical_json(obj))` 计算，delta 用 `delta_sha256`。每个实体使用稳定的限定 ID，同名不同义须分配不同 ID。逐项确认含义，不能按名称推断同义。

```json
{
  "schema": "ontology-patch/1",
  "delta_sha256": "<delta digest>",
  "researcher": "source-worker",
  "owner": "knowledge-owner",
  "entities": {"sim.port": "Port", "sim.connector": "Connector"},
  "changes": {
    "KN-001": {
      "op": "ADD", "base_digest": null, "subject": "sim.port",
      "predicate": "MAPS_TO", "object": "sim.connector", "scope": "Model A revision 2",
      "citations": [{"source_id":"S1","version":"2","locator":"L1","quote":"Port means connector."}],
      "counterevidence": "Excluded the geographic sense by checking the equipment glossary.",
      "depends_on": {}
    }
  },
  "reopen": []
}
```

- 同一项目一库。changes 按 delta 项 ID 一一对应。每项一条有向关系，v1 可选 IS_A、PART_OF、MAPS_TO、APPLIES_TO、DEPENDS_ON。每项按原顺序逐个引用来源，沿用来源 ID、版本、定位和范围。v1 仅核对 UTF-8 正文行，如 L3 或 L3-L5，逐行原文用 LF 连接。目录、二手引文、原生扫描件和无法核实的 OCR 暂停发布。标准需 OFFICIAL_TEXT 或 LOCAL_ORIGINAL，合同需 LOCAL_ORIGINAL。原始页图等仍须由复核者另行检查。
- ADD 使用空基线。替代和撤回在 delta 中沿用 SUPERSEDE，补丁 op 分别为 SUPERSEDE 和 WITHDRAW，填原条目的 base_digest。撤回保持原关系和范围，提供撤回通知及其依据。相同内容的 NO_CHANGE 不得混入变更包。对已标 STALE 且结论未变的下游，显式用 SUPERSEDE 提交新依赖版本和摘要，经独立复核后生成新版本。
- depends_on 记录全部上游，如 `{"sim.rule":{"version":2,"digest":"<item digest>"}}`。DEPENDS_ON 的 object 也要列入。先应用上游，再按版本及摘要复核下游。reopen 为既有依赖图传递下游的排序键列表，排除本次变更键。复用 validate_change.impact 重算，漏列或多列均阻断。STALE、WITHDRAWN、到期条目及其依赖从 current/export 排除，report 列 unavailable_keys。版本历史保留。未登记的依赖无法自动识别。

#### 领域关系登记

领域关系与其他知识共用同一项目的版本账本。每批选择一种格式。既有 0.1 增量和 v1 补丁仍按原规则校验。需要自定义关系时，增量使用 `rd-foundation-knowledge-delta/0.2`，每个 item 增加 `ontology`，补丁使用 `ontology-patch/2`。其余证据和签认要求沿用上文。v2 的 entities 值表示类型。下面只列新增片段，所有示意值均须核验。

**第一批登记定义。** 取稳定的项目内键，例如 `predicate.has_substrate`，存入 item 的 canonical_key。在 ontology 中写入主客体类型、含义与反例。

```json
{"kind":"definition","subject_type":"Component","object_type":"Material",
 "meaning":"零件的基材","counterexample":"仅用于表面覆层的材料"}
```

对应的补丁关系为 `predicate.has_substrate IS_A ontology.predicate`，两个实体类型依次为 `Predicate`、`Class`。逐条核对定义的方向、原始依据和适用边界，完成独立签认与应用。关系名由项目登记，每次增加关系无需修改程序。不同含义使用独立 ID，禁止借用内置 DEPENDS_ON 绕过版本依赖。

**第二批提交事实。** 从 current 中读取已登记定义的 version 和 digest。以 `fact.seat` 为例，下列占位符必须换成实际 64 位十六进制摘要。

```json
{"kind":"assertion","subject":"unit.seat","subject_type":"Component",
 "predicate":"predicate.has_substrate","object":"material.x","object_type":"Material",
 "definition_ref":{"version":1,"digest":"<definition item digest>"}}
```

补丁主谓宾与该片段一致，entities 声明 `unit.seat` 为 Component，`material.x` 为 Material。depends_on 必须以关系定义键为键，值与 definition_ref 相同，另外逐项补齐其他真实上游。禁止在同批使用新定义。类型、方向、状态、版本和摘要均在原绑定及应用流程内重查。类型冲突时先解决实体身份，关系与反例的实际含义仍由复核人核准。

**修订与导出。** 定义和实例的 ontology 均纳入条目摘要。仅改含义也要 SUPERSEDE，完整列出传递下游 reopen。受影响项从 current 排除，重审后使用新版本重新绑定。撤回须保持原 ontology 和关系范围，按原流程留存撤回依据并清空依赖。已登记条目不能降为无类型的 v1 条目。旧库仍导出 0.1，出现类型化记录后导出 `rd-foundation-knowledge-store/0.2`，可同时包含原有条目。先升级读取端，旧程序无法可靠处理 0.2 账本。

**研究候选接入。** 使用已由研究工具核对的 entities、predicates、claims 三表。为每个候选显式指定正式 ID，先核准同义性。示例在仓库根目录执行。

```sh
python3 -IB framework/foundation/knowledge/draft_relation.py \
  --graph candidate.json --claim material --predicate-key predicate.has_substrate \
  --subject-id unit.seat --object-id material.x --store knowledge-store.json
```

第一次可省略 --store。REVIEW_DEFINITION 表示需要登记或核对定义。REVIEW_ASSERTION 给出待复核的 ontology 和最低定义依赖。原候选的证据、范围与上游保留在 original_claim；原始证据摘要、其他依赖到受控键的映射、身份和范围仍须独立核验。HOLD 时先解决缺口。该命令不写库、不生成签名、不替代研究图校验。合成数据可离线检查结构，禁止借用跳过正式补丁的合成应用路径发布 v2。scope 仍为文本，程序不自动求值、换算或推断因果。

#### 签认和权限

复核人在同一目录写 `kb-review.tsv`，UTF-8、制表符分隔，按 delta 顺序每项一行。表头如下。

```text
id	binding_sha	reviewer	human	verdict	claim	scope	finding	challenge
```

id 为条目 ID，binding_sha 来自 binding，reviewer 为独立复核人，human 为人工批准人或 `-`。只有 ACCEPT 可应用。claim 和 scope 填独立复核后的结论与范围，须与该条目逐字相符。finding 写原文定位、对象、版次、数值和单位等核对结果，challenge 记录否定、例外与反证处置。禁止复制候选代替复核。程序检查覆盖、分歧、签名及引用一致性，不能判定自然语言结论本身正确。

按站点原有 people.tsv 授权，调研员和负责人分别为 engineer，复核者为 reviewer，人工批准者为 approver。身份、姓名和公钥分离。各自核准原件后在各自终端用现有签署能力签同一份 TSV。复核者用命名空间 `wf001-kb-review`，分离签名放 `kb-review.tsv.sig`。人工批准者另用 `wf001-kb-approve`，签名放 `kb-approve.tsv.sig`。管理员独立确认权限、人员与当前任务后在受保护的 active.tsv 保留唯一有效票，kind 为 KB，project 为项目号，subject 为任务号，plan_sha 为签认 TSV 原始字节 SHA-256。撤销时停用该票，新增应用立即阻断。已入库内容另走撤回流程。签认缺失不得用本地表、模型名或口头确认补位。

复现隔离测试用 `python3 -B -m unittest discover -s framework/foundation/tests -p test_ontology_patch.py -v`。模拟成功仅替代站点授权与签名服务，未验证真实签认或独立语义质量。

## 5. 持续积累的循环

1. 新任务复用共享知识库中的已验证条目，并记录引用的 `canonical_key`、版本与来源；
2. 任务产生新事实、方法、反例或失败案例时，写任务级 `knowledge-delta.json`；
3. 校验、提案、独立/人工复核、应用到带版本的共享快照；
4. 来源更新、工况变化或出现反例时，通过 `recheck_trigger` 与 `recheck_after` 重开条目，使用 `SUPERSEDE` 保留历史；
5. `report` 关注新增、采纳、阻塞/冲突、版本数、置信度分布和到期复查，不只统计条目数量。

## 6. 当前未实现

- 后台定时扫描任务目录并自动生成 delta/提案；
- 自动从任意文档抽取 delta（当前由 Agent 或调用方生成，工具负责严格门禁）；
- 跨项目共享 namespace 治理、全文检索/向量检索评估、前端审核界面；
- 正式产品库/标准库的自动同步。晋升结果只是受控快照，接入其它库仍需单独集成与验收。

## 7. 相关文件

- 校验与策略：`framework/foundation/knowledge/knowledge_schema.py`、`validate_delta.py`、`promotion_policy.json`
- 晋升账本：`framework/foundation/knowledge/promotion.py`
- 回归测试：`framework/foundation/tests/test_knowledge_promotion.py`
- 技能入口：`.agents/skills/knowledge-base-builder/SKILL.md`
