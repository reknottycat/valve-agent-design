# 从设计问题追到验收依据

普通 WF-001 设计委托用同一决策号运行 `start`。出现 DESIGN_QUESTIONS 后，原始资料视角只接收当轮允许的资料。先从功能和失效后果倒推问题，再从载荷、工况组合、材料状态、接口两侧、偏差和装配顺序正查。尚无 BOM 和模型时注明建议责任和待证项。原始资料视角与研究首稿物理隔离，预先约定稳定对象号和问题号，不共享答案。隔离做不到时注明自查。封存后发现异名或缺项时保留原判，在同一决策的新版本重新核对。不得拿后给证据改写首稿。

每题只应改变一个可验证的决定。分开强制输入、允许改变项及未决约束。先核合同和受控原图，再查适用标准、计算、试验和制造边界。已有尺寸表或接口图时按各自输入格式用 feature_questions、interface_questions 补查沿途空间和约束，逐题对应装配件、图面、工艺和检验记录。公开资料、补充咨询和反证共用原任务和额度。

## 首稿前

原始资料视角在 `case/design.tsv` 交下列 UTF-8 制表分隔列，第一行写列名，缺项写短横线。原图或委托中的唯一逐字引句放在 anchor。id 和 first、tasks 的 risk/link/check 共享。依赖由 first.needs 给出。topic 可用逗号分隔的 function、duty、environment、interface、stock、failure 或其他查证方向。题目与来源必须逐项人工核实。control 写 FIXED、VARIABLE 或 OPEN。basis 取 STANDARD、DERIVED、INPUT、TEST、PROCESS 或 EXCLUDED。只有 STANDARD 填 norm、edition、clause。方法需交代基准、可证伪条件和如何核读，排除项要有不适用证据。target 只放原始允许的目标，未知不得补填。

```tsv
id	topic	anchor	question	feature	quantity	unit	datum	revision	state	material	control	basis	norm	edition	clause	target	method	deliverable	owner
```

第一次 `record` 后核对 design-first.tsv。MISSING_BRANCH 是原始问题未入首稿。CHECK_INTAKE 仅提示原文线索尚未覆盖，需要确认是否有关。提示有漏报与误报可能。

## 首稿封存后

按独立读取的实际输出填写 `case/design-results.tsv`，不要照抄目标列。无题可归的输出保留独立 id。补充的 UTF-8 原件原样放在运行目录 verification/ 下。source 为单个文件名，line 从 1 起，sha256 为全文件摘要。status 用 HOLD、DOCUMENTED、REUSE 或 EXCLUDED。next 写最少补证与恢复条件。

```tsv
id	feature	quantity	unit	datum	revision	state	material	value	norm	edition	clause	source	sha256	line	status	next
```

标准沿用 ER 的 `case/standards.tsv`，每条引用的 affected 用英文逗号列问题号，locator 与 clause 一致。引用前和交付前分别执行 `engineering_workflow.py standards "$RUN/case" --stage cite` 及 `--stage handoff`。两次 record 和 join 复读原件和问题清单，查 design-impact.tsv 和 design-update.tsv，按原问题号处置，输出错义、错版、缺结果或额外结果只追到涉及的依赖。变更条件时按 WF-001 继续原决策，不重置咨询。

脚本只对规范化字段作精确比较，并核原件摘要、行号和字面值。行中同数异义、遗漏整类未知问题、工况适用性、换算、计算正确性及实际生产资格仍需独立核查。读到 HOLD 即冻结相关用途，FOR_REVIEW 仅供复核。缺清单时给出待核提示，旧案不自动升级。结构检查成功不改变 NO_TRANSFER。
