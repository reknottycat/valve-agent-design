# 案例记录与运行

在仓库根目录执行。通常从 `framework/tools/engineering_workflow.py` 开始。以 `framework/docs/research-records.md` 与 `framework/docs/engineering-workflow.md` 为字段及退出码依据。所有表格为 UTF-8 TSV，字段内无换行、制表符。`main.md` 是当轮可见资料的准确摘录/索引，记录原件路径或 URL、版本、摘要、可见范围；人工转录须标明。锚点须是可见原文中唯一的连续原句；此检查不能验证语义。研究者负责保护引用完整性、模型行为和最终结论。

| 文件 | 有序字段 |
|---|---|
| `first.tsv` | `id kind needs anchor claim` |
| `tasks.tsv` | `id priority condition observation expected opposite decision` |
| `challenge.tsv` | `arm id anchor objection` |
| `update.tsv` | `id action anchor reason` |

若普通入口启动[关键假设审计](../../../../framework/docs/assumption-audit.md)，一并封存首稿阶段的 `assumptions.sha256` 与 `conditions.tsv`，以及质疑阶段的 `assessment.tsv` 与适用的 `usage.tsv`。先隔离审查后汇合。节点缺失时指向仍受影响的已有决定，复开范围与质疑、同版观察合并。不修改首稿或增加质疑条数。未启用审计的旧卷不回填。

比较不同验证路线时由研究者在首稿前写可选的 `trials.tsv`，结果进入质疑阶段的 `readings.tsv`。机构和材料的主张仍在原表中。字段和版本检查见 [WF-001 验证选择](../../../../framework/docs/engineering-workflow.md#如何选择下一项验证)。能推翻前提的同版观察也会重开依赖，即使另一项质疑针对别处。已接触的结果只能做回顾分析。

首稿须有且仅有一个 base 和 pick，至少一个 risk、link、check、两个 option；行的依赖须先出现，pick 覆盖两个 option。每个 risk/link/check 在 tasks 中恰好一行；优先级为 P0/P1/P2，预期必须可由具体方法区分，未知写清缺口，不能因必填字段而杜撰。独立评审不由工具代办。未挑战的独立节点同样列出保留依据。需要选证时遵循 `framework/docs/study-route.md`；多方向约束看 `framework/docs/interface-questions.md`。

```sh
python3 -IB framework/tools/research_preflight.py --source "$CASE/main.md" --draft "$CASE/first.tsv" --format first
python3 -IB .agents/skills/engineering-association-research/scripts/seal_stage.py --case "$CASE" --stage first
# 保存上条输出的 SHA-256，来自独立可信保管者时才可用于独立审查。
python3 -IB framework/tools/association_study.py --folder "$CASE" --stage first --arm "$ARM" --manifest "$CASE/first.sha256" --manifest-sha256 "$FIRST_PIN"
# 后给资料可用时；不得在首稿封存前接收或阅读。若已接触如实披露。
python3 -IB .agents/skills/engineering-association-research/scripts/seal_stage.py --case "$CASE" --stage impact --prior-sha256 "$FIRST_PIN"
python3 -IB framework/tools/association_study.py --folder "$CASE" --stage impact --arm "$ARM" --manifest "$CASE/impact.sha256" --manifest-sha256 "$IMPACT_PIN"
python3 -IB .agents/skills/engineering-association-research/scripts/seal_stage.py --case "$CASE" --stage update --prior-sha256 "$IMPACT_PIN"
python3 -IB framework/tools/association_study.py --folder "$CASE" --stage update --arm "$ARM" --manifest "$CASE/update.sha256" --manifest-sha256 "$UPDATE_PIN"
```

工具退出 0 为形式检查完成，1 为 `STALE_KEEP`，2 为缺项、摘要或输入错误。`seal_stage.py` 独占创建清单并核查上一阶段内容；它不能证明由谁保管、运行的真实顺序、是否看过答案或资料的物理适用性。不同状态分别研究，不以静态接触证实时序、真实分载或实际泄漏。数值交付必须遵循已有独立校核，不从这些 TSV 自动传出。
