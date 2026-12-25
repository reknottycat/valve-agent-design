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

## 精度依据先于定值

普通设计或图样任务在 start 提示 PRECISION_BASIS。设计者按图面逐项拆分已注、未注、功能配对、几何、表面、毛坯、螺纹和特殊材料。只选涉及的项。每题都要明确被控要素、量的种类与单位、基准、方向、工况与图模版本。在 design.tsv 的 topic 加 precision。原始委托出现精度要求、首稿却完全漏列时，保留 ?precision。先独立封存首稿，再核对查证结果。

1. 检索已有知识库、受控原图、合同、强制要求及变更。查产品标准适用范围、正文、表头、跨页合并格、例外与脚注，追溯有日期及无日期引用，记录新旧版切换日。仅有题录或后续版时继续查原件。合同与强制项有冲突时停用相关值并升级。
2. 分清强制、通常要求、一般推荐、排除与未找到。一般标准分别核材料、工序、基本尺寸区间和等级。专注优先核对，替换须有授权。推荐与选用的通用标准分列。未发现适用项时记录检索范围与独立推导，允许依据功能或试验定候选。
3. 在同一问题号复算两端极限、配对及联合反例。明确直径与单边、装配方向及状态。列量具、测量基准、温度、误差和判定方法。对照同版实物或原生文件的实际读数。读表、设计决定与实测分列。

出现精度项后在 impact 前新增 case/tolerance.tsv。沿用一个问题一行，首稿不接受后给依据。impact 封存后如需改动，按同一决策的后续版本办理，不重写历史。

```tsv
id	revision	control	product	ref	choice	rationale	stack	inspection
```

- id、revision 对应 design.tsv。control 填上位依据的原件定位和核对结果。未知用短横线，未决在原问题 control 写 OPEN。
- product 填 REQUIRED、DEFAULT、RECOMMENDED、EXCLUDED 或 NO_MATCH。ref 指 standards.tsv 的产品条目，NO_MATCH 填短横线并在 rationale 注明已检索来源与排除依据。EXCLUDED 要能核读排除条款。
- choice 填 INPUT、PRODUCT、GENERAL、DERIVED、EXCLUDED 或 OPEN。采用标准时原题 basis 为 STANDARD，norm 指实际取值条款。不同于默认要求时先核专用 INPUT。冲突、建议未采纳或待查写明 rationale 和恢复条件。stack 和 inspection 写校核、量测证据定位，未有填短横线。
- 运行上文两次 standards。cite 缺规范依据、错版或冲突时返回 2。handoff 追加极限组合和量测检查。对应 record 和 join 还核实际输出，未决沿 first.needs 传播。无查表需要的推导可不建 standards.tsv。字段和摘要核验无法鉴别虚构条款或无效量具，须与原件逐条复核。保持 NO_TRANSFER，图纸完成冻结后另行两轮审查。
