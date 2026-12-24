# 本体/知识库构建参考

核对日期：2026-12-24。以下元数据来自 GitHub API 与仓库 README 的公开信息；**未安装、未集成、未做性能/安全/许可评审**，仅作为候选方法与实现参考。

| 仓库 | 许可（API/README） | 已见能力 | 适用与边界 |
|---|---|---|---|
| [NVIDIA/auto-ontology](https://github.com/NVIDIA/auto-ontology) | Apache-2.0 | 从数据库 schema/元数据/查询历史起草本体；Concept / Mapping / Relationship / Metric / Lineage / Certification；MCP / CLI / API；Apache Ossie YAML 交换；强调专家修订与认证 | **ERP/企业结构化数据本体的重要参考**；以 text-to-SQL 为首个用例；需要业务专家核业务语义、认证与数据权限；不是无人审核的全自动 |
| [NVIDIA/auto-ontology-eval](https://github.com/NVIDIA/auto-ontology-eval) | Apache-2.0 | Text-to-SQL 评估工具：schema ingestion、retrieval eval、SQL judge/re-scorer | 可借鉴“有无本体时的准确率/成本提升”评估思路；不能替代工程验收或本领域问题集 |
| [Dongbumlee/ontosmith](https://github.com/Dongbumlee/ontosmith) | MIT | 决策模型驱动的 ontology / knowledge-graph builder；按证据门控事实并保留可追溯 | 与“证据/置信度/门控”纪律最接近；需核成熟度、依赖、安全与真实数据表现 |
| [fusion-jena/automatic-KG-creation-with-LLM](https://github.com/fusion-jena/automatic-KG-creation-with-LLM) | Apache-2.0 | 用 LLM 自动构建 ontology 与 knowledge graph | 方法参考；最后 push 约 2025-04，采用前核维护状态与适配性 |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | MIT | 模块化 graph-based RAG，含图谱构建与检索思路 | 可借鉴检索/社区摘要/多跳上下文；不是正式本体认证或 ERP 语义治理工具 |
| [neo4j-labs/llm-graph-builder](https://github.com/neo4j-labs/llm-graph-builder) | Apache-2.0 | 从 PDF/DOC/TXT/网页等非结构化资料用 LLM 构建 Neo4j 知识图谱 | 可参考图存储、schema 约束和可视化；不等于本体工程方法或认证流程 |
| [oeg-upm/llm4oe-slr](https://github.com/oeg-upm/llm4oe-slr) | GitHub API 未声明 SPDX | LLM 参与 ontology engineering 的系统性文献综述；README 说明分析多篇研究并按 pipeline 归纳 | 可作方法/研究现状参考；使用其内容前核原文与许可 |

## 如何评估候选（在采用之前）

1. 选一个非敏感的小型公开样本（例如公开 ERP/示例业务数据库或公开工程数据集），不与真实私有数据混用。
2. 记录比较维度：schema/概念覆盖、字段映射准确性、关系/指标正确性、血缘与认证能力、检索/问答评估、部署与运维复杂度、许可/安全/数据边界、失败与回退。
3. 按 `engineering-research` 至少给出 3 个原理不同的方案（例如：最小自建本体、引入现有本体框架、商业/混合）；用评分与翻盘证据选一个首选，不因流行度或“最新”直接采用。
4. 先做只读/隔离试验；任何安装、联网服务、账号、付费和对外数据访问按授权边界单独确认。
5. 把验证过的 schema、方法、评估集和失败记录写回任务级数据包；只有经过受控评审后才晋升共享知识库。
