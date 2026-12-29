# 第一阶段收口 · 2026-12-29

第一阶段从 DN200 止回截止阀案例出发，把研发中反复遇到的问题写成可复核的流程、协作契约、门禁和评测方法。例如，输入换版后，复核人需要知道哪项条件变了、哪些结论依赖它、哪些工单必须重查。通用研发底座记录这些关系，产品案例保留各自的工况、证据和工程判断。

**R05Q 相关设计与验证仍处于 HOLD，未签审，不构成制造放行。**

## 已交付内容

### 阀门案例与通用研发底座

- [R05Q 案例包](../cases/r05q-20261225/README.md)记录密封圈批处理、网格复用和整阀热分析的条件与结果。读者可以沿结果表核对来源摘要，使用随包脚本离线检查文件清单、哈希和关键数字。整阀热分析属于设计试算，实物验证仍待补证。
- [通用研发底座](../foundation/README.md)提供统一入口。[工程工作流](../framework/docs/engineering-workflow.md)规定如何记录输入、反例、复核和退回。[协作契约](../foundation/collaboration/README.md)提供 schema、校验器及正反例，支持核对工作包与 Q 编号的桥接关系。编号映射目前用合成样例验证。
- 合并门禁核对已审提交与当前提交、独立评审、CI 和阻塞讨论。[审图与发布门禁](../framework/docs/review-release-gate.md)检查两轮审图及未决问题，自动判定止于待人工签审。
- [标准研究入口](../framework/standards/README.md)按锁定版本只读核查资料。[知识晋升流程](../framework/docs/rd-foundation/knowledge-promotion.md)要求候选知识经过证据校验、提案、独立复核和授权签认后才可受控应用。

### 知识晋升与工业研发

| 合并 PR | 交付内容 |
| --- | --- |
| [#51](https://github.com/reknottycat/valve-agent-design/pull/51) | 知识准入检查核对任务运行结果、独立逐项签认和站点凭据。 |
| [#52](https://github.com/reknottycat/valve-agent-design/pull/52) | [经验候选](../framework/docs/rd-foundation/method-trial.md)接入预登记、单批次对照和独立复核。每批只考察一项机制。 |
| [#53](https://github.com/reknottycat/valve-agent-design/pull/53) | 发布[阀门标准适用性与知识抽取公开诊断 v1.1](../benchmark/valve-scope-v1/README.md)。 |
| [#54](https://github.com/reknottycat/valve-agent-design/pull/54) | 提供开放词表候选关系复核工具，保留 [v0.1.0-alpha.1](https://github.com/reknottycat/valve-agent-design/tree/v0.1.0-alpha.1/research/open-vocabulary-review) 基线。 |
| [#55](https://github.com/reknottycat/valve-agent-design/pull/55) | 整理[工业研发架构](../framework/docs/industrial-rd.md)，在[离心泵模拟询价](../research/industrial-transfer/cp158.md)中筛查需求变更后需要复核的项目。 |
| [#56](https://github.com/reknottycat/valve-agent-design/pull/56) | 按属性传播变更，复核[离心泵归因与减速机原始 PDF 首投](../research/open-vocabulary-review/gp42c.md)。例如，压力变化时单独追踪压力对工单的影响。 |
| [#57](https://github.com/reknottycat/valve-agent-design/pull/57) | 支持版本化领域关系、候选图接入和变更复核，兼容五种内置关系。 |

### 评测与题集

- 公开题集 [benchmark/valve-scope-v1](../benchmark/valve-scope-v1/README.md)包含 58 道冷启动题、5 道维护题和 3 道稳定性对照。离线检查可核对题包并重放知识晋升场景，模型成绩待测。
- **正式未见题验收 0/10**。三族盲测、独立保管和双评签认均未完成。

## 已知限制与第二阶段待办

- **产品验证**。R05Q 仍为 HOLD，工程签审和制造放行均未完成。相关设计与验证仍需实物和试验证据。
- **适用范围**。现有验证只覆盖有限的阀门和相邻机械样本。通用性仍待验证，现有证据不足以认定框架已成品化或优于现成方案。
- **独立验收**。[#44 知识抽取与维护](https://github.com/reknottycat/valve-agent-design/issues/44)仍为 OPEN。[#48 研发方法验证](https://github.com/reknottycat/valve-agent-design/issues/48#issuecomment-8169609088)已于 2026-12-29 关闭（not planned）。原公开函数题与研发工程任务不同，无法代表从查阅资料和仓库到提交可复审成果的完整研发过程。已合并的方法机制（#52）、公开诊断（#53）及留档的失败证据均保留，旧分不追认。后续如开展真实题集建设与三族盲测，另立新 issue。真实站点签认、正式未见题、三族盲测、独立保管、独立双评签认与成本结算均待完成。
- **后续工作**。[当前研究计划](../CURRENT_PLAN.md)继续暂停全量手册提取和批量接入。部分后续工作转入第二阶段。

## 版本记录

- 阶段一基线为 [`61c91aa3`](https://github.com/reknottycat/valve-agent-design/commit/61c91aa35f7973e62a9c61ca6fdb93199bc0d250)，即 `consolidated-main` 合并 PR #57 后的提交。
- 既有标签 `v0.1.0-alpha.1` 指向 [`20e50c4`](https://github.com/reknottycat/valve-agent-design/commit/20e50c4cd484a7c17707992d49254ba84825de43)。阶段标签 `phase-1-closeout-20261229` 由协调岗在本说明合并后创建。
- 关键合并 PR 包括上表 #51–#57，以及下列工作。

| 合并 PR | 内容 |
| --- | --- |
| [#33](https://github.com/reknottycat/valve-agent-design/pull/33) | 汇集现行工作流、R05Q 案例、通用底座入口和团队模板。 |
| [#34](https://github.com/reknottycat/valve-agent-design/pull/34)、[#35](https://github.com/reknottycat/valve-agent-design/pull/35)、[#36](https://github.com/reknottycat/valve-agent-design/pull/36)、[#37](https://github.com/reknottycat/valve-agent-design/pull/37) | 核验协作包完整性，收敛回执兼容、登记去重、团队校验与非法输入拒绝规则。 |
| [#38](https://github.com/reknottycat/valve-agent-design/pull/38) | 将阻断清单限定为当前配置图中的阻断或失效节点。 |
| [#39](https://github.com/reknottycat/valve-agent-design/pull/39)、[#40](https://github.com/reknottycat/valve-agent-design/pull/40)、[#42](https://github.com/reknottycat/valve-agent-design/pull/42) | 统一 CAD、网格和求解暂停条件的公开表述。 |
| [#41](https://github.com/reknottycat/valve-agent-design/pull/41) | 补充阀门案例与通用底座的证据核对方法。 |
| [#43](https://github.com/reknottycat/valve-agent-design/pull/43) | 修复研究任务重复领取和过期探查重复派发。 |
| [#49](https://github.com/reknottycat/valve-agent-design/pull/49) | 归档早期错误阀型与未通过的网格，保留失败证据和恢复索引。 |
| [#50](https://github.com/reknottycat/valve-agent-design/pull/50) | 在隔离合成试验中检查多项技能的批内复用与工具生命周期。图形运行时使用替身，现有工程入口保留。 |

## 参考入口

[仓库首页](../README.md) · [当前研究计划](../CURRENT_PLAN.md) · [工业研发架构](../framework/docs/industrial-rd.md) · [工程研发评测](../benchmark/README.md) · [开放词表候选关系复核](../research/open-vocabulary-review/README.md)
