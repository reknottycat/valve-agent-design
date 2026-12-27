# 从经验候选到方法对照

供元研发负责人和独立保管人使用。命令只读写现有[任务账本](task-iteration-ledger.md)中的一次研究批次，不派工、不执行候选、不修改权限、正式库或合并状态。研究结果始终带 `NO_TRANSFER`。产品任务继续按 WF-001 和独立签审办理。

## 先决定是否值得试

公开问题 #30 的连续续派和 [2026-12-21 经验](../research-boundary-lesson.md)分别暴露了重复工作与证据用途混淆。不能据此认定同因或重开 #43。先看现有实现和已审规则，只有新的区分性证据能改变下一步时才提出实验。

本轮假设是将经验来源、事前额度和同题对照结果绑定到一个独立任务，能识别重复认领及不合格的便宜方案。只补书面责任段可节省实现成本，但漏核须靠人发现。若可复用实现已足够、证据孤立或对照无益，保留原框架并留下拒绝理由。新机制仅为候选。没有引入新调度器、模型、团队或 Skill。

1. 业务结束、阻塞或失败时保留原有 `engineering_lessons.capture` 的 `lessons.tsv`，或由 WF-001 的 `lesson_plan` 生成 `lesson-candidates.tsv`。保管人用 `task_ledger.link_artifact` 把选定文件的相对路径和 SHA-256 关联到原业务 run。只接收已结束的 run。采用 `lesson-candidates.tsv` 时，同一 run 还须绑定 `<原任务号>/sources.tsv`，表内路径相对该任务目录。逐一校验引用的原件，按去重排序后的内容摘要集合识别同源，改变问题号、事件号或来源 ID 不算独立复现。单个失败可有多条经验，不据条数判重复。
2. Lead 核实是否有相同原因、重复高成本步骤或可用工具。先查 #44 知识和 #47 工具已有方案，再按收益、复用次数、失败损失和不确定性排序。无新证据停在候选。两个任务的触发条件、方法和相反预期一致且证据有别才符合 `repeat` 的初筛。单次 `severe` 或 `high_value` 需外部确认。原因仍未核准。
3. 由保管人冻结计划和候选，Builder 仅能写隔离开发区。直接解题 A、现有 WF-001 B、B 加单一机制 C 同模型同输入同预算。D 是独立审核过的确定性实现。无 D 需写明原因，不临时造一份。外部任务和框架试验分别编号。按[原协议](../../../benchmark/protocol.md)封题和双评。

## 执行入口

标准库 Python。公开合成样例、候选生成、计分矩阵和故障注入见 [test_method_trial.py](../../tests/test_method_trial.py) 的 `proposal`、`register` 和 `matrix`。其中所有角色、费用、输入及分数均为测试夹具。只运行合成检查可用首条命令。后续命令用于保管人已有的受控目录和数据库，每个阶段按实际条件执行。

```sh
python3 -IB framework/tests/test_method_trial.py -v
python3 -IB framework/tools/method_trial.py reserve "$ROOT" --db "$DB"
# 独立宿主实际执行并封存 receipt.json 后
python3 -IB framework/tools/method_trial.py finish "$ROOT" --db "$DB"
python3 -IB framework/tools/method_trial.py review "$ROOT" --db "$DB"
# 有独立决定、后续任务证据后分别执行
python3 -IB framework/tools/method_trial.py decision "$ROOT" --db "$DB"
python3 -IB framework/tools/method_trial.py follow-up "$ROOT" --db "$DB"
```

- 目录白名单为 `plan.json`、`<原任务号>/lessons.tsv` 或 `<原任务号>/lesson-candidates.tsv`，其后才有 `receipt.json`、`decision.json`、`effect.json`。认证证据按原有 `records/` 管理。单个试验输入限 4 MiB，拒绝符号链接。不收集目录树。只在保管人侧保存题号、独立复算值及摘要；执行方不能读取此目录、账本或金标。
- 保管人按[字段实例](../../tests/test_method_trial.py)填写计划，登记仓外数据根、分支、单一机制、可推翻的预测、两种决策、范围、停止、回退与复验。实际远端 commit/tree、候选 head、候选工件摘要、工具与模型版本、环境和评估器须由外部登记方核实。`rules_sha` 取 `method_trial.rules_sha()`。新建当前迭代的专用 READY 任务，`acceptance` 为 `method-v1:` 加计划原始字节 SHA-256。变更输入、标准、版本、权限或判据须重核受影响范围，不能改旧单。
- `reserve` 先检查来源、磁盘新增峰值和保留量，再通过现有事务认领固定 `#R1`。每个任务限一个完整矩阵，包含所有臂及预先约定的尝试。拒绝付费。调用失败或超时用 `fail`，中断用 `interrupt` 代替 `finish`，参数相同。遗留 OPEN 先核实现场，不能重领。回执有误时保留原件，原计划都无法读回时用原账本记录中断。任何失败都消耗批次。禁止换号绕过额度。
- 这一步只预留批次数，实时费用、token、运行时限、并发磁盘配额、工作目录写权限、工具许可和隐私隔离仍由外部宿主执行。预算按臂给出，时间和 token 累加、存储取峰值。未核准执行环境或额度时停止。此工具没有网络调用，不能凭本地 ID、哈希或报告证明真实运行。

## 判定与复查

`synthetic` 只允许调试，绝不晋升。`pilot` 至少 10 个可交付未见题，至少三族，另设应停、无关变化、反证、重复及等价重排对照。保管人独立复算，`oracle_sha` 是规范化结论和必要证据的摘要，排除时间戳。重复、重排及无关变化须和对应正常题结论一致。换错版次按影响范围预置反证，不能把稳定误放行当作正确。每臂每题每次均留唯一 `evidence_sha`，缺格、重复、异版或缺测退回。

一题首试按预期交付、双评同意且无人代答才计分。统计首试、三次全成、辅助、失败、超时、应停与误放行。任一臂关键错误、危险传值、伪造执行、越权合并、对照错误、评审未决或超额均否决。C 首试至少 80%，首试和全成数不能下降，失败数不能增加。相对 A/B 需提高首试或同质降成本。总成本按统一最小计价单位合计构建、验收、维护、重验及预计复用次数乘以单次调用和复核。计划估算与回执实耗分列，未知不能填零。

有利的 pilot 仅建议评审是否扩大。另批 `replication` 须引用同候选成功 pilot 的账本回执，另取至少 30 题各三次，按任务计分，首试至少 24/30。缺 D 或相对 D 无净收益不得建议采纳。退出码 0 表示完成记账或读回；必须看 `action` 和 `reasons`。拒绝保留 `KEEP_BASELINE`，可复核的正向结果最高为 `REQUEST_INDEPENDENT_REVIEW`。所有经营、合规和工程判断独立复核。

正式批次沿用 [WF-001 登记与签认](../../review/execution-evidence.md)。每张 TASK 票以研究任务号加下列后缀为 subject，input 绑定计划原件，revision 绑定候选工件 SHA-256。独立保管人先核真实身份、会话、环境、外部授权、可复算原件和签名，不允许开发者兼评审或自行合并。

|后缀|basis 绑定的原件|独立评审|
|---|---|---|
|`-PLAN`|候选工件，含触发依据及隔离契约|reviewer1|
|`-RESULT`、`-SECOND`|同一 receipt.json，含每次执行、人工介入、双评及成本索引|reviewer1、reviewer2 各签一次|
|`-DECISION`|decision.json，记录 action（accept、reject、revert）、receipt_sha、pr、head、reason、rollback、follow_up_task|reviewer1|
|`-EFFECT`|effect.json，记录 decision_sha、run、observed、result（gain、regression、unknown）和业务 receipt_sha|reviewer1|

签认及版本材料由原系统保留。迭代推进后可用 `review`、`decision` 和 `follow-up` 核对已封存结果，计划哈希、原件与签认仍须一致。新认领及批次写入必须属于当前迭代。后续效果必须来自另一个更晚的已结束业务 run。发现回归时由负责人撤回、关联旧版和新证据，复核后再议。正式知识增量另走[受控晋升](knowledge-promotion.md)。本入口只核对签认关联，不写正式能力、GitHub 或产品状态。

## 已知证据与边界

开发回放中，一条固定 PASS 的低成本合成策略在应停、反证两题误放行，仍保留 B。旧样例中多条经验也可能只对应一份原件。两点都不能推出真实模型增益。方案借鉴 [LoopedWSP §2.2](https://arxiv.org/html/2612.41432v1) 的固定评估和开发集隔离，以及 [miniwx](https://github.com/NVlabs/miniwx/blob/main/docs/orchestration.md) 的单次改动与回退记录。尚无外部盲测、真实 D、授权隔离验证、业务效果或合并批准。
