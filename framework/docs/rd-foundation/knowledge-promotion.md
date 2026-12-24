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

所有运行数据放在受控数据根，例如 `DATA_ROOT`。不要提交 `.sqlite`、来源快照或项目知识到公共仓库。

```sh
ROOT=/controlled/data/root
DB=/controlled/data/root/knowledge-promotion.sqlite

python3 -IB framework/foundation/knowledge/validate_delta.py \
  "$ROOT/knowledge-delta.json" --root "$ROOT" --out "$ROOT/delta-validation.txt"

python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" init
python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" propose \
  --delta "$ROOT/knowledge-delta.json" --root "$ROOT" \
  --proposed-by "worker-agent" [--ledger "$ROOT/tasks.sqlite"]

python3 -IB framework/foundation/knowledge/promotion.py --db "$DB" review \
  --proposal PR-KD-EXAMPLE-001-R1 --reviewer "independent-reviewer" \
  --role INDEPENDENT_REVIEWER --decision APPROVE --basis "核对来源、适用范围和置信度"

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

`propose --ledger tasks.sqlite` 可额外核对 `source_task` + `source_run` 是否存在于任务账本，防止引用未登记运行。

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
