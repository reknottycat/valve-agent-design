# 任务、迭代与动态流向账本

通用执行层账本，为后续前端看板/任务流图提供稳定数据契约。实现位于
`framework/foundation/workflow/task_ledger.py`，任务模板位于
`framework/foundation/workflow/workflow_templates.json`。

## 1. 编号规则

`B1–B5` 这类编号只适用于一次性的合并前阻断项，不应作为长期任务号。请分对象编号：

| 对象 | 格式 | 例子 |
|---|---|---|
| 项目 | `[A-Z][A-Z0-9]{1,7}` | `VA` |
| 迭代 | `IT-<PRJ>-<YYYYMMDD>-<NN>` | `IT-VA-20261224-01` |
| 任务 | `<PRJ>-E<0-3>-<WORKSTREAM>-<NNN>` | `VA-E1-ENV-001`、`VA-E2-CAD-012` |
| 运行/尝试 | `<TASK>#R<n>` | `VA-E2-CAD-012#R2` |
| 阻断/问题 | `BLK-<PRJ>-<NNN>` | `BLK-VA-001`（旧 B1–B5 仅作历史别名） |
| 决策 / 产物 / 证据 | `DEC-...` / `ART-...` / `EVD-...` | 由上层记录引用 |

任务层级用 `parent_id`、依赖用 `depends_on`，不靠任务号嵌套。工作流前缀：

- `E1`: `ENV`（环境/软件/MCP/脚本）、`KB`（知识/本体底座）
- `E2`: `REQ`（需求/标准/基准）、`DES`（方案/参数/规则）、`CAD`（2D/3D 建模与出图）、`CAE`、`BOM`、`VER`（验证/复核）、`DEL`（交付）

## 2. 事件存储与状态机

数据库只追加事件（SQLite 触发器拒绝对 `events` 的 UPDATE/DELETE）；当前状态是投影，不是手改字段：

- `PROJECT_CREATED`、`ITERATION_CREATED`、`ITERATION_ACTIVATED`、`ITERATION_CLOSED`、`ITERATION_SUPERSEDED`
- `TASK_CREATED`、`TASK_STATE_CHANGED`、`RUN_STARTED`、`RUN_FINISHED`、`ARTIFACT_LINKED`
- `BLOCKER_OPENED`、`BLOCKER_CLOSED`

任务状态：

`BACKLOG → READY → RUNNING → (BLOCKED | WAITING_HUMAN | REVIEW) → DONE | CANCELLED | SUPERSEDED`

`FINISH` 的默认映射：`SUCCESS → REVIEW`；`FAIL/INTERRUPTED → READY`；`BLOCKED → BLOCKED`。任务被改版/重开时保留旧 run 与旧证据，不删除历史。一个项目同一时刻只有一个 `ACTIVE` 迭代；激活新迭代时旧 active 标 `SUPERSEDED`。

### 规划重入与可执行性

- `plan` 以（迭代、工作流、模板 slug）识别已创建的任务，只补齐未创建项，返回本次新增 ID（完全重入返回空列表）。整批写入在一个 SQLite 写事务内完成；并发重复规划不会产生重复任务。历史重复或缺失原有依赖会明确报错，不修改历史。
- 工作流内部依赖前序模板。跨工作流只有模板明确声明的可选 `depends_on: ["ENV:PROBE"]` 等引用才会生效；引用必须是本次计划或同迭代已存在的模板任务。未声明时，各工作流可以独立开展，不隐式强制全流程。循环或缺失引用回滚整批计划。跨迭代的指定任务 ID 可以通过 `add-task --depends` 明确引用。
- 将任务置为 READY/RUNNING 或创建该状态任务，以及真正 `start-run` 时，必须是当前 ACTIVE 迭代、直接依赖均 DONE、无针对该任务的开放阻碍。启动时再次校验（READY 后依赖可能重开或出现阻碍）。已经 DONE 的旧迭代任务允许明确复用；历史已启动 run 仍可登记结果，不能因为后续迭代切换而丢失证据。READY 投影不是永久启动授权，失败/中断后仍须重新校验。
- 无未经验证的行业跨阶段默认边；各行业/任务选择明确依赖。该层不证明工程产物有效性，仍由对应验收/证据机制决定。

## 3. CLI

运行数据（`tasks.sqlite`）应放在受控工作区或数据根，不提交到公共仓库。

```sh
DB=/controlled/path/tasks.sqlite
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" init
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" add-project --id VA --name "Example product"
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" add-iteration \
  --project VA --id IT-VA-20261224-01 --name "Iteration 1"
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" activate-iteration --id IT-VA-20261224-01
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" plan \
  --project VA --iteration IT-VA-20261224-01 --workstreams ENV,KB,REQ,DES,CAD,CAE,BOM,VER,DEL
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" project --project VA --out /tmp/project.json
python3 -IB framework/foundation/workflow/task_ledger.py --db "$DB" flow --project VA --out /tmp/flow.json
```

单任务操作：`add-task`、`set-state`、`start-run --task ... --role ENV_WORKER --model ...`、`finish-run --verdict SUCCESS|FAIL|BLOCKED|INTERRUPTED`、`open-blocker`、`close-blocker`、`history`。

## 4. 前端数据契约

`project --out` 输出：

- `projects[]`: `project_id`、`name`、`current_iteration`
- `iterations[]`: `iteration_id`、`status`、`current`、`created_at`
- `tasks[]`: `task_id`、`title`、`state`、`phase`、`workstream`、`iteration_id`、`is_current_iteration`、`parent_id`、`depends_on`、`priority`、`acceptance`、`runs[]`、`artifacts[]`、`blockers_open[]`
- `blockers[]`: `blocker_id`、`status`、`affected_tasks[]`、`severity`
- `flow`: `nodes[]`（任务状态/阶段/是否当前迭代/最近 run 的 role/model）与 `edges[]`（`depends_on`）

前端只读这些投影和事件历史，不直接解析聊天或手工 TSV；任务当前/历史状态、动态流程图、看板都由同一事件账本派生。

已关闭/已替代的迭代不能通过重新规划补充新模板任务；允许保留并引用历史已完成证据，而非重新创建或启动旧任务。
