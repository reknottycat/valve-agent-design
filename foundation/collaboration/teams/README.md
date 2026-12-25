# Orca Ensemble 团队定义与通用协定补足

## 1. 文件与格式

| 文件 | 说明 |
| --- | --- |
| `general-rd-foundation.team.json` | 通用研发底座团队；`version=1`、`mode=team`、`autoApprove=false`、`language=zh`、`maxMembers=8` |
| `valve-case-execution.team.json` | 阀门案例执行团队；同上格式 |
| `role-map.json` | 团队角色名 → 控制面 `role_id` → 当前岗位的可机读映射 |

两份团队文件只使用 Orca Ensemble `.agents/teams/*.team.json` 的原生字段：`version`、`name`、`goal`、`mode`、`autoApprove`、`language`、`lead`、`roles`、`candidates`、`maxMembers`。角色含 `name`、`agent`、`model`、`effort`、`folders`、`instructions`；候选含 `name`、`agent`、`model`、`effort`、`notes`。`model` 与 `effort` 可按运行主机可用性删除，以继承本地 agent 默认模型。`roles` 与 `candidates` 的名称互不重复，`autoApprove` 保持关闭，确保团队模式的需求简报与任务计划由人确认后再开工。

## 2. 角色到当前岗位的映射

| 团队 | 团队角色 | 控制面角色 ID | 当前岗位 |
| --- | --- | --- | --- |
| 通用研发底座团队 | lead | `research_manager` | 研发管家 |
| 通用研发底座团队 | `general-architecture` | `general_architecture` | 通用架构 |
| 通用研发底座团队 | `pr-gate-review` | `pr_review` | PR 评审 |
| 通用研发底座团队 | `design-trace` | `design_trace` | 设计追踪 |
| 通用研发底座团队 | `independent-reviewer` | `review_worker` | 独立复核角色 |
| 通用研发底座团队 | `research-worker` | `research_worker` | 研究 worker |
| 通用研发底座团队 | `verification-worker` | `engineering_worker` | 验证/工程 worker |
| 通用研发底座团队 | `issue-triage` | `issue_triage` | 议题分诊 |
| 阀门案例执行团队 | lead | `research_manager` | 研发管家 |
| 阀门案例执行团队 | `mainline` | `mainline` | 主线 |
| 阀门案例执行团队 | `design-trace` | `design_trace` | 设计追踪 |
| 阀门案例执行团队 | `research-calc-worker` | `research_worker` | 研究/计算 worker |
| 阀门案例执行团队 | `independent-reviewer` | `review_worker` | 独立复核角色 |
| 阀门案例执行团队 | `pr-gate-review` | `pr_review` | PR 评审 |
| 阀门案例执行团队 | `standards-lookup` | `research_worker` | 标准/资料研究 worker |
| 阀门案例执行团队 | `documentation-worker` | `worker:documentation` | 文档执行 worker |

研发管家的 `research_manager` 角色是团队 lead；它不是某个固定角色卡片。两套团队都把研发管家作为人确认简报与拆派任务的入口，避免议题分诊或 worker 绕过派发口。

## 3. Ensemble 表达不了的约束与补足方式

Ensemble 提供协作模式、成员目录、自然语言职责、候选描述与成员上限，但不提供可机检的字段级契约、权限矩阵、状态机或 PR 合并前置条件。下表列出不能只靠 `.team.json` 表达的约束、它的通用协定落点及对应映射：

| 约束 | Ensemble 可表达的部分 | 表达不了的部分 | 通用协定补足字段/文件 | 映射规则 |
| --- | --- | --- | --- | --- |
| 派单必填字段与输入版本钉 | `instructions` 提醒 | 缺字段、无摘要、缺验收/反例时 fail-closed | `schema/handoff.schema.json`；`validate.py --kind handoff` | 任务包携带 `handoff_id`；成员只按 `handoff_id` 认领；`inputs[].sha256` 非空 |
| 禁止动作与敏感授权 | `notes` 写「不要交给它」 | 动作码、禁止项闭合、审批引用 | `handoff.authority`、`handoff.forbidden`、`schema/common.schema.json` | `allowed_actions` 与 `forbidden` 不冲突；对外/付费/删除/改 live 配置等须 `owner_approval_ref`；合并/产品回写/建模出图角色限定 |
| 回执证据完整 | 成员在黑板汇报 | 缺产物摘要、缺命令、缺反例仍可报完成 | `schema/receipt.schema.json`；`validate.py --kind receipt` | `DELIVERED` 要求产物+PASS命令+通过反例+版本钉；自审记 `SELF_REVIEWED` |
| 独立复核分离 | 设置 `independent-reviewer` 角色 | 阻止执行者复核自己，或自审冒充独立通过 | `receipt.reviewer_role`、`receipt.review_status`、`schema/state-machines.json` | `reviewer_role` 须存在且不等于执行者；管家才可从 `IN_REVIEW` 转入 `ACCEPTED` |
| 状态迁移与版本顺序 | 任务板状态（To do/In progress/Done） | 合法迁移表、角色权限、版本递增、门禁要求 | `schema/state-transition.schema.json`、`schema/state-machines.json` | `new_version = prev_version + 1`；越权迁移或跳复核被拒绝 |
| PR 合并四处门禁 | `pr-gate-review` 角色说明 | CI 全绿、冲突、草稿、阻塞讨论、head 一致性、回读 | `schema/pr-gate.schema.json`；`validate.py --kind pr_gate` | `action=MERGE` 须全部门禁为真且 `observed_head_sha=reviewed_head_sha`；否则 `REPORT_ONLY` |
| 工作包/Q 编号映射 | `folders` 只是建议目录 | `work_package` 与 `q_refs` 的桥接存在性 | `handoff.work_package`、`handoff.q_refs`；`validate.py --kind handoff --q-map <tsv>` | 派单时核对桥接表，无悬空引用 |
| 唤醒/交回/防重与超时 | 共享任务板与插件通知 | 无有效回执不算完成、重复派单、超时恢复、旧记录兼容 | `多bot工作分配方案.md` §2.4；`LEGACY_READ_ONLY` 策略 | 管家统一按 `handoff_id`/`receipt` 对账；无回执不复派；旧散文保持只读 |
| 历史散文契约兼容 | 无 | 旧消息不回填、不重写、严格模式可选 | `validate.py` 的 `LEGACY_READ_ONLY` 与 `--strict-legacy` | 无 `schema_version` 的记录默认只读识别；严格模式才拒绝 |
| 工程签审与产品结论边界 | `instructions` 文字提醒 | 形式校验通过 ≠ 工程通过 | `schema/` 的校验边界声明；`多bot工作分配方案.md` §1/§5 | 产品台账仅主线正式回写；签审、启动图模/仿真/工艺须主人明确授权 |

简言之：`.team.json` 管「谁在场、在哪儿、按什么模式协作」，通用协定与校验器管「什么能写、什么算完成、什么才能合并」。两者必须同时遵守。

## 4. 放入公开仓库 `valve-agent-design` 的建议落点

Orca Ensemble 只读取项目根目录下的 `.agents/teams/*.team.json`。公开迁移建议：

```text
valve-agent-design/
  .agents/
    teams/
      general-rd-foundation.team.json
      valve-case-execution.team.json
  foundation/
    collaboration/
      README.md
      多bot工作分配方案.md
      validate.py
      selfcheck.py
      schema/
      examples/
      teams/
        README.md
        role-map.json
```

不要把 `teams/README.md` 或 `role-map.json` 放进 `.agents/teams/`，以免混入 Ensemble 的团队文件发现目录；也不要在本任务中复制、修改或推送公开仓库，本包只提供可公开内容与迁移落点建议。
