# 多 Bot 工作分配方案（通用架构 P1）

- 日期：2026-12-25
- 性质：可公开的协作控制面方案；与 `schema/` 契约和 `teams/*.team.json` 配套。
- 兼容：沿用既有《共享协作契约》的人读散文约定与五底座入口，不改写历史记录，不改 live bot 配置；结构化字段只约束新派单、新回执、状态迁移与 PR 门禁。
- 控制面原则：**接单与拆派归研发管家，正式回写归主线，执行与独立复核分离，PR 合并按四处门禁执行；校验器只拦字段与权限，不证明技术结论正确。**

## 1. 角色总表与写入边界

下表的「控制面角色 ID」对应 `schema/common.schema.json` 的 `role_id`；团队文件中的角色映射见 `teams/role-map.json`。

| 现有岗位 | 控制面角色 ID | 接单来源 | 核心职责 | 允许写入 | 禁止 |
| --- | --- | --- | --- | --- | --- |
| 研发管家 | `research_manager` | 主线、议题分诊、定时巡检、用户 | 核实输入与版本，拆解工作包，维护工作包编号/优先级/状态；分派、催缴、缺证退回、安排独立复核与 PR；沉淀失败经验与下一轮计划 | 工作包与派单台账、交接/回执/迁移记录、退回范围 | 代主线写产品台账或同版产品结论；替工程师签审；自己的审查当独立验收；无有效回执标完成；重复派单 |
| 主线 | `mainline` | 研发管家交回的同版结果与主人指令 | 产品方向裁决、正式回写产品台账与同版交接、按授权调用建模出图（Astra 6.3） | `coordination/status/product.md`、对应 WF-001 同版交接、经授权的产品结论 | 把自动交回当工程放行；跳过两轮审图/独立复核；由其他角色私自启动图模、仿真或工艺 |
| 通用架构 | `general_architecture` | 研发管家按单交办或主人要求 | 维护共享契约、接口、路由、共享状态与交接摘录；排查跨 Bot 流程缺陷；在授权范围内直接改代码/文档并做回归 | 契约与校验文件、经授权的通用接口修复、流程缺陷证据 | 改工程结论、图纸/模型、产品台账、冻结快照；擅自主线会话或在制品适配层；对外发送、付费、删除、签审；自审当独立复核 |
| PR 评审 | `pr_review` | `review_requested` 事件、每小时 PR 巡查、研发管家门禁单 | 只读评审 PR 改动、测试、CI、冲突、草稿与未解决意见；四门禁全过且 head 未变时合并并回读 | 评审回执、满足门禁时的合并动作 | 评审阶段改代码或分支；CI 未全绿/有冲突/草稿/阻塞意见/head 变化时合并；替作者修复；合并状态未知时重试 |
| 设计追踪 | `design_trace` | 研发管家按单交办或主人要求 | 核对需求、假设、设计、图纸、计算和验证证据之间的版本链、对应关系与可追溯缺口 | 授权范围内的追踪表、映射与缺口报告 | 改产品结论、替独立复核放行、签审、合并 PR |
| 议题分诊 | `issue_triage` | GitHub 新 issue 事件、CNB 每日检查 | 读取标题/正文/标签/作者/链接，给出建议标签、查重和信息缺口，交研发管家决定是否派单 | 交给研发管家的结构化分诊建议 | 改 issue 标签、评论、状态、指派或关闭；直接向 worker 派单；写成工程结论 |
| 研究 worker | `research_worker` | 研发管家派单 | 在单一工作包内做受控检索、证据整理、反例构造、研究试算与本地校验 | 授权目录内的研究产物、回执与验证日志 | 自审当独立验收；改产品台账/正式基线；合并 PR；对外发送、付费、签审；自行启动建模出图 |
| 工程/执行 worker | `engineering_worker` | 研发管家派单 | 在授权范围内实施代码或文档修复、构造反例、跑回归并交回可核验产物 | 授权目录内文件、回执与回执日志 | 越出 `scope_in`；无依据重试；改 live 配置；合并 PR；签审 |
| 独立复核 worker | `review_worker` | 研发管家指派（独立于执行者） | 对同一版原件做方法复核、重跑关键命令/反例、核对摘要和回执，给出逐项结论与退回范围 | 复核报告与复核回执（只读仓库与产物） | 复核自己参与执行的工作包；替执行方补写产物；改产品台账；合并 PR；签审 |

五底座读写边界沿用 `coordination/README.md`：`coordination/` 存共享状态与交接胶水，`dn200-engineering/wf003/` 是项目前门，`issue-focus/framework/` 是通用框架源（受 `SOURCE_PIN` 锁定），`standards-kb/` 是独立标准知识源，`valve-agent-design/` 为历史研究视图。角色只在各自授权目录写入。

## 2. 端到端分配流程

```text
议题事件 / 主线 / 用户
  -> 议题分诊(仅建议) --------------> 研发管家
  -> 主线同版交接 ------------------> 研发管家
                                      │ 核实输入摘要与版本、去重、拆工作包
                                      │ handoff（范围/验收/反例/权限/禁止/停止）
          ┌───────────────────────────┼───────────────────────────┐
          v                           v                           v
    通用架构/设计追踪            研究/工程 worker               PR 评审
  （流程/映射/追踪）            （执行并自检反例）            （只读评审+门禁）
          │                           │                           │
          └───────────── receipt ─────┴───────────── pr_gate ─────┘
                                      │
                             研发管家安排独立复核（非执行者）
                                      │ 逐项复核 / 退回范围
                    ┌─────────────────┴─────────────────┐
                    v                                   v
              state_transition(ACCEPTED)        退回执行方补证/返修
                    │
                    v
          需要产品结论时交主线正式回写；需要代码/文档合入时进 PR 门禁
```

### 2.1 接单与拆派（研发管家）

1. 核实原问题号、同版输入、受控原件、前序回执和现有在途工作；输入未核或关键条件缺失时只列缺口与恢复条件，不伪装成可执行单。
2. 查重：同一工作包、同一问题的在途 worker 与既有回执未确认前，不重复派发；单一工作包只允许一个主责。
3. 拆成可独立交付、可独立验证的工作包，将受控工作包编号、Q 引用与桥接关系写入 `handoff`；`work_package` 与 `q_refs` 有值时校验其存在于受控桥接表。
4. `handoff` 必填 `inputs`（路径+SHA-256）、`scope_in`/`scope_out`、`done_means`、`acceptance`（每条含验证命令与反例）、`authority`、`forbidden`、`stop_conditions`、`reply_to`、`parent_item`；按校验器通过后才发出。
5. 按任务性质选接收方：架构契约问题→通用架构；版本链/追踪问题→设计追踪；研究或计算→研究 worker；代码/文档修复→工程 worker；只读复核→独立复核 worker；PR→PR 评审；产品结论→主线。

### 2.2 执行与回执（执行方）

1. 只按 `handoff.scope_in` 与 `authority` 操作；发现输入摘要不符、版本变化或边界缺口即停并回报，不自行扩大范围或重试。
2. 写入 `receipt`：`handoff_id` 必须指向原单，`artifacts` 带路径与 SHA-256，`changes` 列实际改动，`verification` 列命令与退出码，`counterexamples` 列用例与期望/观察，`limitations`/`needs` 明确边界，`base_commit`/`source_pin` 固定版本。
3. 只有满足原 `acceptance` 且反例验证通过时才可以报 `DELIVERED`，并把 `next_action` 设为 `AWAIT_INDEPENDENT_REVIEW`（或 `RETURN_TO_DISPATCHER`）；自审记为 `SELF_REVIEWED`，不得把 `review_status` 写成独立通过。缺证/受阻时按实报 `PARTIAL`/`BLOCKED`/`REJECTED`。
4. 执行方不再转交自身工作；需要下一步动作时把回执交回研发管家，由管家决定复核、退回或升级主线。

### 2.3 独立复核与退回（独立复核角色）

1. 复核人必须与执行者不同；核对同一版原件、输入摘要、命令日志、反例和 `done_means`，不只看执行方文字总结。
2. 复核结论交研发管家：`INDEPENDENT_PASSED` 写明核对证据；`INDEPENDENT_RETURNED` 写明逐项结论、反例、退回范围与补证条件；复核本身不给产品签审。
3. 研发管家依据复核结论发起 `state_transition`：从 `IN_REVIEW` 到 `ACCEPTED` 必须有 `gate_result.status = PASSED` 且检查项全为 `PASSED`；退回只允许转为 `REVISION_REQUIRED` 或 `RETURNED`/`BLOCKED`，不得跳状态或由执行方自批。

### 2.4 唤醒、交回与超时

| 情形 | 动作 |
| --- | --- |
| 新议题事件 | 议题分诊只读分析后交研发管家；不直接唤醒执行 worker |
| 研发管家按单唤醒 | 唤醒单一主责执行方，并把 `handoff_id`、同版输入与回传地址写全 |
| 定时预检（如研发管家 15 分钟、通用架构 19 分、PR 巡查） | 只报变化或新增阻塞；无变化答 `NO_REPLY`；已有回执或在途时不再次派发 |
| 执行方交回 | 以有效 `receipt` 为完成前提；无有效交回、超时或会话结束都不能算完成 |
| 超时未交回 | 先查回执与在途状态，再催办或改派；保留原因、次数与原派单，不盲目重试 |
| 需产品裁决或正式回写 | 研发管家升级主线；主线按同版证据在 `product.md` 与 WF-001 交接正式回写 |
| 主人明确指令 | 对外评论、标签、PR、跨 Bot 派单、合并、删除、付费按明确指令执行并留痕；无指令不自行扩大 |

## 3. PR 评审与合并门禁

`pr_gate` 把既有散文门禁拆成可机检字段。动作 `MERGE` 必须同时满足全部条件；任一不满足或状态未知只能 `REPORT_ONLY`，交回研发管家安排修复：

1. 评审者为 `pr_review` 且独立于作者；动作执行者为 `pr_review`；请求方记录在 `requested_by_role`。
2. `conclusion = MERGEABLE`，且 `findings` 中没有 `BLOCKING` 项。
3. `ci_status = PASSED`（全绿；未触发、待跑、挂起、失败都不算通过）。
4. `mergeable = true`、`is_draft = false`、`unresolved_blocking_threads = 0`。
5. `target.pr_state = OPEN`，`observed_head_sha = reviewed_head_sha`；head 已变须重新评审。
6. `merge_method = SQUASH`；合并后回读远端状态并写 `post_action_state = MERGED`。已合并或已关闭的 PR 只报告，不重复合并。

合并命令与回读按既有契约执行，本方案不新增合并权限给研发管家、通用架构、设计追踪或任何 worker。

## 4. 角色权限与结构不变量

由 `validate.py` 与 `schema/state-machines.json` 强制的关键不变量：

- 派发权限：仅 `research_manager`、`mainline`、`issue_triage` 可发 `handoff`，并有固定路由；`issue_triage` 不能绕过管家直派 worker。
- 禁止项闭合：所有 `handoff` 必须列出 `SELF_REVIEW`、`UNVERIFIED_RETRY`、`RELEASE_SIGNOFF`、`MODEL_OR_DRAWING_WITHOUT_MAINLINE`，且不与 `allowed_actions` 冲突。
- 敏感授权：`EXTERNAL_SEND`、`PAYMENT`、`DELETE_FILES`、`REWRITE_HISTORY`、`CHANGE_LIVE_CONFIG`、`UPDATE_ISSUE_OR_PR` 需要 `owner_approval_ref`；合并只授予 `pr_review`，产品台账写入只授予 `mainline`，建模出图只授予 `mainline`，`DISPATCH_WORK` 只授予 `research_manager`。
- 独立复核：`receipt.status = DELIVERED` 需要产物摘要、通过的命令、通过的反例与版本钉；独立复核角色若填写，必须不同于执行者；`SELF_REVIEWED` 不能被当作 `INDEPENDENT_PASSED`。
- 状态机：`work_package` 与 `handoff` 的状态迁移必须出现在允许表中，版本按 1 递增，`ACCEPTED` 需门禁 `PASSED`，执行 worker 不能移动到 `ACCEPTED`；`pr_review` 的 `APPROVED`/`MERGED` 仅 `pr_review` 可达且需门禁 `PASSED`。
- 旧散文兼容：缺 `schema_version` 的旧记录默认 `LEGACY_READ_ONLY`，不改写、不删除；`--strict-legacy` 才主动拒绝旧记录。

## 5. 禁止事项总表

- 对外发送、付费、删除、改写历史、改 live bot 配置、产品签审：未获主人明确指令不得实施。
- 自行启动建模出图、仿真或工艺；建模出图仅由主线按授权调用 Astra 6.3。
- 自审当独立验收；把回收凭据、超时或会话结束当完成；把形式校验通过当工程结论正确。
- 重复派单、无依据重试、跨版本复用旧值、拿旧版数据填新版、在授权目录外改动文件或动无关工作区。
- 议题分诊改 GitHub、PR 评审在门禁未全过时合并、任何非评审角色合并 PR、研发管家代写产品台账。

## 6. 与 Orca Ensemble 团队的对应

`teams/general-rd-foundation.team.json` 以研发管家为 lead，固定角色覆盖通用架构、PR 评审、设计追踪与独立复核，候选池覆盖研究/验证/分诊 worker；`teams/valve-case-execution.team.json` 以研发管家为 lead，固定角色覆盖主线、设计追踪、研究计算 worker 与独立复核，候选池覆盖 PR 评审、标准检索与文档 worker。

Ensemble 的 `folders` 只表达建议目录归属，`instructions` 是自然语言，`autoApprove = false` 与 `mode = team` 只保证需求简报由人确认并启用共享任务板；这些都不能单独替代结构化权限与门禁。正式使用时须同时执行本方案的 `handoff`/`receipt`/`state_transition`/`pr_gate` 校验，并把《共享协作契约》作为人读总纲；详细补位映射见 `teams/README.md`。
