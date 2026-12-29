# valve-agent-design

**面向工业产品自主研发的 Agent 框架。** 工程师给出产品、工况和验收依据，Agent 查找原始资料、比较方案并记录反例。输入换版后，复核人可以沿依赖关系查到哪些计算、图纸和工单需要重查，以及哪些结论有依据沿用。

[第一阶段收口（2026-12-29）](docs/phase-1-closeout.md)交付了工程工作流、协作契约与校验器、变更追踪、知识晋升和审图门禁，以及可离线核对的阀门案例包和公开诊断题集。

**R05Q 仍为 HOLD。** 整阀热分析仅供设计试算，实物证据待补。现有结果不构成工程签审或制造放行依据。验证范围限于阀门和相邻机械样本，通用性尚未证明。

**正式未见题验收 0/10。** 三族盲测、独立保管、独立双评签认和成本结算均未完成。公开诊断的模型成绩待测。

[从这里开始](#从这里开始) · [本地核对](#本地核对) · [当前计划](CURRENT_PLAN.md)

## 从这里开始

| 读者任务 | 入口 |
| --- | --- |
| 追查一项需求变更 | [工业研发架构](framework/docs/industrial-rd.md)以泵的需求流量上调为例，说明为什么要复核扬程余量，以及哪些尺寸可以沿用。 |
| 准备工程任务 | [工程工作流 WF-001](framework/docs/engineering-workflow.md)说明如何登记输入、封存首稿、处理反例和退回复核。 |
| 接入研发团队 | [通用研发底座](foundation/README.md)提供交接、回执、状态转换和团队配置样例。 |
| 核对设计试算 | [阀门案例](cases/README.md)介绍 R05Q 发布包，附密封圈批处理、网格复用和整阀热分析的结果表。 |
| 评估模型交付 | [工程研发评测](benchmark/README.md)区分公开任务表现、交件与改版结果、真实项目已核覆盖率。计分方法见[评测协议](benchmark/protocol.md)。 |

[知识抽取与维护 #44](https://github.com/reknottycat/valve-agent-design/issues/44)仍为 OPEN。[研发方法验证 #48](https://github.com/reknottycat/valve-agent-design/issues/48)已于 2026-12-29 关闭（NOT_PLANNED）。保留原失败证据，旧分不追认。

## 本地核对

在仓库根目录用 Python 3.11+ 运行。以下检查只需标准库，无需模型、联网或工程软件。

```sh
python3 -IB foundation/collaboration/selfcheck.py
python3 -IB cases/r05q-20261225/复核/verify.py
python3 -IB benchmark/valve-scope-v1/tools/check_public.py
python3 -IB benchmark/valve-scope-v1/tools/replay.py
```

第一条检查协作契约的正反例，末行应显示 `failures=0`。第二条核对案例包清单、哈希、脱敏和关键数字。最后两条检查[公开诊断题集](benchmark/valve-scope-v1/README.md)并在临时目录重放知识晋升和变更场景。退出码 0 仅表示相应检查通过。

## 目录结构

- [`foundation/`](foundation/README.md) 收录协作契约和团队模板。[`framework/foundation/`](framework/foundation/README.md) 提供产品对象图、四个只读校验器和合成测试。
- [`framework/docs/`](framework/docs/industrial-rd.md) 说明工程方法。[通用底座架构](framework/docs/rd-foundation/README.md)索引任务账本、环境与 MCP 登记、模型路由和知识管理。
- [`benchmark/`](benchmark/README.md) 收录题集、评测工具和公开结果。[`cases/`](cases/README.md) 收录可公开的案例发布包。
- [`research/`](research/open-vocabulary-review/README.md) 保留方法试验，包括开放词表候选关系和[跨产品变更复核](research/industrial-transfer/cp158.md)。

## 研发底座与研究技能

对陌生行业、材料、标准、工具或机理，按[工程研究技能](.agents/skills/engineering-research/SKILL.md)先核对研究条件，写清任务来源和边界，至少检索两轮，比较至少三条原理不同的路线。证据不足时补查或保留未决项。

### 选择工程计算工具

进入新领域或现有方法无法满足计算要求时，按[工程工具发现与比选](.agents/skills/engineering-tool-discovery/SKILL.md)给出目标、工况和精度，先查可复用证据。计算密集任务优先检索 GPU 实现，按同条件误差和完整任务成本取舍。

### 知识库与本体

建立或补齐知识库时，按[知识库与本体构建技能](.agents/skills/knowledge-base-builder/SKILL.md)组织概念、映射、关系、指标、血缘和认证，保留来源与置信度。

把可复用知识写入任务级 `knowledge-delta.json`，按[知识增量与受控晋升](framework/docs/rd-foundation/knowledge-promotion.md)执行 `validate_delta.py`、`promotion.py propose`、独立复核与授权签认，再用 `apply` 更新版本化共享快照。未核实、HOLD、冲突和未经许可的合成数据默认阻断。

## DN200 研究沿革

首个实际任务是 DN200 止回截止阀的密封研究。密封、升程和流道的复核条件见[当前计划](CURRENT_PLAN.md#首例的工程前置条件)。

### 目标产品

[历史记录与设计输入](docs/dn200-history.md)中的[目标产品表](docs/dn200-history.md#目标产品)列出图号、接口和基础型号与 −02 变型的工况差异。

### 早期原型工具记录（不是当前本阀构建配置）

[原型工具实测](docs/dn200-history.md#早期原型工具记录)列出工具版本和算例结果，注明退役网格的适用范围。

### 结论的证据等级

[E0–E3 分级](docs/dn200-history.md#结论的证据等级)区分工具运行、数值自洽、可比数据验证和样机实测。

### 尚未解决（重要）

[设计输入缺口](docs/dn200-history.md#尚未解决)涉及青铜牌号、设计与试验压力、内部几何和湿域资格。

### 说明

图纸为 ИТШЛ（苏联设计局）资料，请勿另行转发原始图纸。
