# 通用架构 P1：协作契约结构化与多 Bot 分配方案

- 日期：2026-12-25
- 角色：通用架构
- 性质：可公开的契约 schema、零依赖校验器、正反例、自检日志、多 Bot 工作分配方案与 Orca Ensemble 团队模板。
- 边界：只新增本目录产物；不改既有 P0 产物、历史交接记录、工程结论、图纸/模型、产品台账、冻结快照、运行中的 Bot 配置或远端状态；未启动真实 Ensemble 团队。

## 文件清单

| 路径 | 用途 |
| --- | --- |
| `schema/common.schema.json` | 共用标识、SHA-256、时间、角色、证据、动作码、命令结果等基础定义 |
| `schema/handoff.schema.json` | 派单/交接契约：范围、输入摘要、验收点、反例、权限、禁止项、停止条件、回传地址 |
| `schema/receipt.schema.json` | 回执契约：产物、变更、验证命令、反例、限制、缺口、版本钉、独立复核状态 |
| `schema/state-transition.schema.json` | 控制面状态迁移契约：实体、前后状态、角色、证据、门禁结果、版本递增 |
| `schema/state-machines.json` | `work_package`、`handoff`、`pr_review` 的合法状态、迁移表、角色权限和门禁要求 |
| `schema/pr-gate.schema.json` | PR 评审与合并门禁契约：结论、阻塞项、CI、冲突、草稿、讨论、已审 head、动作与回读状态 |
| `schema/team.schema.json` | Orca Ensemble 团队文件的结构化校验（字段与 `.team.json` 格式一致，并收紧可用性要求） |
| `validate.py` | 无第三方依赖的 JSON Schema 子集解释器 + 控制面语义校验器 |
| `examples/valid/` | 各契约正例、旧散文/旧 JSON 兼容样例 |
| `examples/invalid/` | 缺字段、权限冲突、缺证、自审冒充独立、跳状态、越权迁移、错误合并、团队重复角色等反例 |
| `examples/q-map.fixture.tsv` | 可选工作包/Q 映射校验的合成测试表 |
| `selfcheck.py` | 可复现自检入口：逐例校验退出码、错误码与团队结构断言 |
| `多bot工作分配方案.md` | 现有角色职责、接单/拆派/执行/复核/合并/唤醒/交回与禁止事项 |
| `teams/*.team.json` | 2 份可直接放入 Orca 项目 `.agents/teams/` 的 Ensemble 团队定义 |
| `teams/role-map.json` | 团队角色名到控制面角色 ID、当前岗位的机器可读映射 |
| `teams/README.md` | Ensemble 字段隐喻、无法表达约束及通用协定补足方式、公开仓库落点建议 |
| `validation-output.log` | `selfcheck.py` 的实际运行日志（相对路径与固定结果，不含绝对路径） |
| `SHA256SUMS` | 本目录文件的 SHA-256 清单（不包含 `SHA256SUMS` 自身） |
| `examples/registry.json` | 派单去重登记表示例（JSON/JSONL 格式，用于 `--registry` 参数） |
| `examples/registry-dir/` | 目录型登记表示例：`registry.json`（CLOSED 记录）、`active.ndjson`（活动键）、`ignored.txt`（非登记表后缀，必须被忽略） |
| `examples/registry-status-array.json` | 反例：登记表 `status` 为数组，字段类型非法 |
| `examples/registry-status-object.json` | 反例：登记表 `status` 为对象，字段类型非法 |
| `examples/registry-non-utf8.json` | 反例：登记表不是合法 UTF-8 字节流 |
| `examples/registry-empty.json` | 边界例：空登记表（`[]`），保持离线无重复语义 |

## 快速校验

在本目录执行：

```sh
python3 -B selfcheck.py
python3 -B validate.py --kind handoff examples/valid/handoff.valid.json
python3 -B validate.py --kind receipt examples/valid/receipt.valid.json
python3 -B validate.py --kind state_transition examples/valid/state-transition.valid.json
python3 -B validate.py --kind pr_gate examples/valid/pr-gate.valid.merge.json
python3 -B validate.py --kind pr_gate examples/valid/pr-gate.valid.report-only.json
python3 -B validate.py --kind team teams/general-rd-foundation.team.json
python3 -B validate.py --kind team teams/valve-case-execution.team.json
```

自检入口 `python3 -B selfcheck.py` 当前共 64 条用例，逐例核对退出码、错误码与团队结构；末行输出 `SUMMARY checks=64 failures=0`，实际条数以 `validation-output.log` 末行为准。登记表用例另记录命令、stdout 与 stderr 两流，确认无 traceback。

可选工作包/Q 映射检查：

```sh
python3 -B validate.py --kind handoff --q-map examples/q-map.fixture.tsv examples/valid/handoff.valid.json
python3 -B validate.py --kind handoff --q-map examples/q-map.fixture.tsv examples/invalid/handoff.unknown-q.json
```

预期：第一条退出 0，第二条退出 1 并给出 `Q_REF_NOT_MAPPED`。

可选派单去重检查（需要登记表）：

```sh
python3 -B validate.py --kind handoff --registry examples/registry.json examples/valid/handoff.valid.json
```

登记表中存在相同 ID 或活动键（from_role/to_role/work_package/parent_item）时退出 1 并给出 `DUPLICATE_HANDOFF_ID` 或 `DUPLICATE_DISPATCH`。不传 `--registry` 时维持离线校验语义。

目录型登记表只收集 `.json`、`.jsonl`、`.ndjson` 条目，其余后缀忽略；目录枚举使用可传播错误的 `os.scandir`，不吞掉权限错误。

匹配后缀的条目通过 `stat()` 确认普通文件，保留可读符号链接，忽略已确认的子目录。元数据读取失败（包括链接目标缺失）退出 `2`，`ERROR` 诊断包含条目路径。自检覆盖三种后缀链接的可读、暂失、恢复三态及目标目录权限不足，确认子目录与无关后缀仍被忽略。

登记表加载失败（目录不可读、文件不是合法 UTF-8、字段类型非法）按退出码 `2` 处理，`stderr` 以 `ERROR` 开头且不含 traceback：

```sh
python3 -B validate.py --kind handoff --registry examples/registry-status-array.json examples/valid/handoff.valid.json
python3 -B validate.py --kind handoff --registry examples/registry-non-utf8.json examples/valid/handoff.valid.json
```

预期：两条都退出 2，stdout 为空，stderr 形如 `ERROR invalid status in ...: expected string, got list`。

旧散文只读兼容：

```sh
python3 -B validate.py --kind handoff examples/valid/legacy-prose.md
python3 -B validate.py --kind handoff examples/valid/legacy-record.json
python3 -B validate.py --kind handoff --strict-legacy examples/valid/legacy-prose.md
```

前两条默认只提示 `LEGACY_READ_ONLY` 并退出 0，不修改输入；第三条在显式严格模式下退出 1。历史共享协作契约保持原样，不回填、不重写。

## 退出码与兼容策略

| 退出码 | 含义 |
| --- | --- |
| `0` | `OK`，或非严格模式下识别为旧记录而返回 `LEGACY_READ_ONLY` |
| `1` | `INVALID`：结构或控制面语义不满足；严格模式下旧记录也返回 `1` |
| `2` | 用法错误、JSON 解析失败、schema/状态机/登记表文件加载失败等运行错误。登记表加载失败时 `stderr` 以 `ERROR` 开头且不含 traceback |

兼容规则：

- 新记录写入 `schema_version: "1.0"` 与 `contract_type`；旧 Markdown/文本或缺少 `schema_version` 的旧 JSON 默认只读识别，不阻断读取。
- 旧记录不做批量迁移，不补字段、不改历史散文、不修改引用到的旧文件。
- `contract_type` 支持 `pr_gate`（新规范）与 `review_decision`（旧别名）；读入时旧名自动归一化为 `pr_gate`，输出始终为 `pr_gate`。
- 校验器只核对控制面字段、角色权限、迁移图与 PR 合并前置条件；不证明工程计算、图纸、模型或技术结论正确，也不替代独立复核、工程签审或产品放行。
- 校验器核对输入/产物的 SHA-256 字段格式与非空；不自动读取或重算被引用文件本体。需要时由执行方在自检脚本或独立复核中实算摘要。
- `--q-map` 为可选控制面检查：确认 `work_package` 与 `q_refs` 在给定桥接表中存在；不修改桥接表。
- `--registry` 为可选派单去重：读取登记表（JSON/JSONL/NDJSON 或目录），检测 `handoff_id` 重复或活动 dispatch 键碰撞。不传时无跨记录保证。
- 登记表加载失败与业务拒绝分属两类：加载失败（不可读目录、非法 UTF-8、字段类型非法）退出 `2` 并给出 `ERROR` 诊断；已受理数据的业务拒绝仍退出 `1` 并给出错误码，不把两者混为一类。

## 契约要点

### `handoff`

必填：`handoff_id`、`created_at`、`from_role`、`to_role`、`work_package`、`q_refs`、`subject`、`objective`、`inputs`（路径+sha256）、`scope_in`/`scope_out`、`done_means`、`acceptance`（含 `counterexample`）、`authority`、`forbidden`、`stop_conditions`、`reply_to`、`parent_item`。

关键语义：

- 只有研发管家、主线或议题分诊可发出交接；议题分诊只能交研发管家，主线只交回研发管家，研发管家不得指派事件驱动的议题分诊。
- `authority.allowed_actions` 与 `forbidden` 不得矛盾；`SELF_REVIEW`、`UNVERIFIED_RETRY`、`RELEASE_SIGNOFF`、`MODEL_OR_DRAWING_WITHOUT_MAINLINE` 必须始终列为禁止。
- 合并动作只可用于 PR 评审；产品台账写入只可用于主线；建模/出图动作只可授予主线；对外发送、付费、删除、改写历史、改运行配置、改 issue/PR 等需要明确 `owner_approval_ref`。
- 重复 `handoff_id` 或活动 dispatch 键（from_role/to_role/work_package/parent_item）可由 `--registry` 登记表配合拦截；本校验器先校验单条记录，不维护跨文件台账。

### `receipt`

必填：`receipt_id`、`handoff_id`、`from_role`、`to_role`、`status`、`summary`、`artifacts`（路径+sha256）、`changes`、`verification`、`counterexamples`、`limitations`、`needs`、`next_action`、`base_commit`、`source_pin`、`review_status`、`reviewer_role`。

关键语义：`DELIVERED` 必须有至少一个带摘要的产物、至少一次 `PASS` 验证、至少一个通过的反例，并有版本钉；缺证时只能 `PARTIAL`/`BLOCKED`/`REJECTED` 并写明 `needs` 与 `limitations`；`INDEPENDENT_PASSED`/`INDEPENDENT_RETURNED` 的 `reviewer_role` 必须存在且不等于执行者；自审不能命名成独立通过。

### `state_transition`

必填：`entity_type`、`entity_id`、`from_state`、`to_state`、`actor_role`、`reason`、`evidence_refs`、`gate_result`、`prev_version`、`new_version`。

关键语义：状态必须属于 `schema/state-machines.json`；迁移必须在表中；`new_version = prev_version + 1`；角色须符合目标状态权限；达到 `ACCEPTED`/`APPROVED`/`MERGED` 等门禁状态必须 `gate_result.status = PASSED` 且检查项全为 `PASSED`；失败或未知门禁不得前进到非回退状态。

### `pr_gate`

必填：`target`（repo、PR 号、已审 head、观察 head、PR 状态）、`author_role`、`reviewer_role`、`actor_role`、`requested_by_role`、`conclusion`、`findings`、`ci_status`、`mergeable`、`is_draft`、`unresolved_blocking_threads`、`action`、`merge_method`、`post_action_state`、`evidence_refs`、`summary`。

合并（`action = MERGE`）必须同时满足：评审者为 `pr_review` 且独立于作者、动作执行者亦为 `pr_review`、结论 `MERGEABLE`、无阻塞 finding、CI `PASSED`、`mergeable = true`、`is_draft = false`、阻塞讨论数 0、PR 为 `OPEN`、观察 head 等于已审 head、`merge_method = SQUASH`、回读状态 `MERGED`。任一条件失败或未知时只能 `REPORT_ONLY` 且 `merge_method = NONE`。

## 团队文件与映射

- `teams/general-rd-foundation.team.json`：通用研发底座团队。
- `teams/valve-case-execution.team.json`：阀门案例执行团队。
- 两份文件均使用 Orca Ensemble 原生字段，不增加自定义顶层字段；`version = 1`、`autoApprove = false`，角色与候选成员名不重复。
- `teams/role-map.json` 将团队角色名映射到控制面 `role_id` 与现有岗位；`teams/README.md` 说明 Ensemble `folders`/`instructions`/`mode`/`autoApprove`/`maxMembers` 无法独立表达的门禁，以及由 `handoff`、`receipt`、`state_transition`、`pr_gate` 和《多bot工作分配方案》补足的字段。
- 团队文件仅为模板，未复制到任何运行项目的 `.agents/teams/`，未启动会话，未改 live bot 配置。

## 放入公开仓库 `valve-agent-design` 的建议落点

| 本包路径 | 建议公开仓库路径 | 说明 |
| --- | --- | --- |
| `teams/general-rd-foundation.team.json` | `.agents/teams/general-rd-foundation.team.json` | Ensemble 只扫描 `.agents/teams/*.team.json` |
| `teams/valve-case-execution.team.json` | `.agents/teams/valve-case-execution.team.json` | 同上 |
| `README.md` | `foundation/collaboration/README.md` | 人读入口与校验命令 |
| `schema/` | `foundation/collaboration/schema/` | 契约 schema 与状态机表 |
| `validate.py`、`selfcheck.py` | `foundation/collaboration/` | 零依赖校验与自检 |
| `examples/` | `foundation/collaboration/examples/` | 正反例与兼容样例 |
| `teams/README.md`、`teams/role-map.json` | `foundation/collaboration/teams/` | Ensemble 约束补足说明与岗位映射；不要放进 `.agents/teams/` 以免与团队文件混放 |
| `多bot工作分配方案.md` | `foundation/collaboration/多bot工作分配方案.md` | 角色、权限、唤醒与交回总约定 |

建议公开仓库中 `foundation/collaboration/README.md` 指向 `.agents/teams/` 的两个团队文件，团队文件本身只保留 Ensemble 字段，门禁与映射留在 `foundation/collaboration/`。合并前按公开仓库现有 CI 与文档规范再做一次受控迁移和 PR 评审，不在本 P1 中改公开仓库。

## 仍未知与未做

- 未把校验器接入运行中的队列、议题分诊或 PR 评审入口；接入方式、误报率和回退开关属于后续受控实施。
- 未改 P0 的 `workpackage-q-map.tsv` 或实际工程台账；`--q-map` 仅由合成 fixture 验证。
- 未验证各主机上 Ensemble 模型 ID 的可用性；团队文件中的 `model`/`effort` 来自当前可用目录，跨主机可删除 `model`/`effort` 以继承本地默认。
- 未执行任何真实合并、对外发送、付费、删除、产品签审、建模、仿真或工艺启动。
- 未做 P2 去重/锁治理、P3 形式化模型或任何历史记录迁移。
