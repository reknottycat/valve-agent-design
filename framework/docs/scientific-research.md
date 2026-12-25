# 工程科学研究的最小入口

使用模型或计算结论前，按 [关键假设审计](assumption-audit.md) 先从原件检查缺项、组合与反例，再对照已申报问题。以决定时点的真实运行与采信记录核版本。预先取得的本轮原始资料审查意见由本入口按同一轮返回登记，保留本地资料查证和已授权的公开检索。该意见不能充作原件、测量或签审。

SR-001～003 嵌入 [WF-001](engineering-workflow.md)，处理“哪条未决依据能改变选择”。关联研究给出影响链，主线决定验证哪一环、能否采纳和何时重开。SR 核验器只读本地材料。WF-001 负责实际调度，复用原始记录、额度和依赖图。输出一律 `NO_TRANSFER`，不得据此放行。

## 何时使用

- 需要公式或计算模型时，先按生产锁核实知识状态。分开写缺公式、参数、结构经验、适用性、同版实测和来源冲突。已有可复算方法的，先复用并标出局限。缺少实际载荷、接触顺序或样机响应时，先确定最小观测和相反结果。文献不能替代这项测量。
- 规则会阻止后续工作、据此筛方案，或有人把经验值当强制要求时，在该决策的初始资料中冻结规则和依据。缺少原文或版本也要记录。先按原条件办理，发生修订另立版本。若在已有首稿之后提出新判据，保留旧卷，沿用同一决策号按 WF-001 重开，禁止回填。
- 在已封存的首稿与反证之间，对能改变结论且未覆盖的问题按需做本地查证。新证据只重开受影响的节点。若发现实际反馈方向在旧依赖图中缺失，明确补列受影响节点，在新版本中修订关系。没有新依据、已覆盖、只待实测、咨询关闭或额度用尽时停止补查，保留恢复条件。状态必须分开记：前轮未回执是 `AWAITING_PREVIOUS`（续查返回 `AWAIT_PREVIOUS`），缺 `--why` 的请求是 `NO_NEW_BASIS_REQUEST`/`BASIS_UNSTATED`，真实检索无新增是 `SEARCHED_NO_NEW`，未检索/未结构化按 `NO_LOOKUP`/`NO_LIBRARY`/`NO_SAFE_QUERY`/`NEW_MATERIAL_ONLY`/`UNSTRUCTURED` 各自记录，未知结果记 `UNCLASSIFIED`；`NO_NEW_BASIS` 只作旧账本兼容读取，新写入与兜底不得使用它，也不得把等待或未检索写成无新增。

## 判据依据与适用性复核

作出工程选择之前，先弄清一个指标能约束什么。假设、设计目标、软件默认、研究停止条件、合同引用和产品强制要求分别处理。发生争议、软件升级、标准更正、反例或长期未达时，保留旧结论和版本，从最早受影响的假设重开。

1. **普通委托直接进入。** 例如“稳态仿真算了几千步一直没收敛，端口看着挺稳，能拿来比较方案吗？”原样写入任务文件，不提示工具名。在 WF-001 运行 `start`。看到 `BASIS_REVIEW` 后读 `instructions.md`。工程动作与编辑混合时保留工程部分。词面分流有局限，即使漏判也需按任务语义复核。
2. **核已知依据。** 入口调用本地 `plan` 检查已随卷提交的 RULES、INDEX 和原文。校验提交的文件名及摘要、原句、来源类别、比较符和条件字段。检查只读附件。条款原件、单位、数据出处、现场是否适用仍由主线核实。`LOCATED_SELF` 等只说明找到了引用。`REUSE_EVIDENCE` 复用同一有据输入，不发起检索。无原文、没有规则或本地依赖不可用时，输出缺口。首次提交后用 `review` 和 `lookup` 绑定节点及后给观测。已冻结的项目停止条件不因发现来源问题自动失效。
3. **按能改变的决定补查。** 先写明采用或排除一条依据各会改变什么。缺知识优先查专业教材的通用方法、同版本官方源码和实例。缺可迁移性证据则查相近工程及其验证数据，同时找支持与反例。比较物理量、算法分支、归一化、单位、统计窗口、边界、工况、几何、测点和验证误差。相同数字可能约束不同层次。缺实物参数或实测就记录最小测量。不重复查询已覆盖项，不把多个无关问题挤到一张票。
4. **控制外部检索。** 普通委托默认按需启用专业检索、公开查证和 Codex 内部意见。`REQUESTED` 首稿封存后由 WF-001 先取随卷数据，按节点核查可查证的缺口。共用本轮两张查证票，SR-003 的手工查证也受约束。已有原文直接复核，避免重复搜索。仅使用预定公开词和地址，不外传原文、私有数值、源码、标识、路径和账户。原文按查证日期和摘要固定，未能取得、文本不适用及用户关闭分别记录。OFF、REUSE 或无新证据时不增加调用。公开查证和模型意见是不同通道，均尊重用户的单独限制。不得自行关闭咨询来规避查证。
5. **记录和反证。** 对每一项选定依据，在本卷 `case/later.md` 的“判据依据”小节记录来源版本、段落或代码行、摘要、主张、适用和不适用条件、反例、影响范围及恢复条件。可引用同卷证据清单。无法取得原文件时说明摘录和原件摘要的差别。用 `challenge.tsv` 和 `update.tsv` 处置。汇合时 `NOTE_FOR_REVIEW` 表示小节有正文，`PENDING_MISSING_BASIS` 表示缺少记录。二者均不证明语义真实、独立通过或可传值。

下次需要修订时，先定义用途、最小可分辨差异、误差来源和反证，再冻结候选版本。在未用来选判据的独立案例上比较，保留误放、误拒及受阻。计算停止、设计精度、同版台架误差、产品验收分开。沿用同一决策号。若交接仅有已登记前卷，以 `--continue-from "$PRIOR"` 代替 `--decision "$DECISION"`，用 `--why` 陈述实质变化。

## 在现有任务中调用

使用 Python 3.10+ 和本仓库已有工具。替换下列变量。`SRC` 为托管本轮允许证据的根目录，`KB` 为锁版知识目录。`RULES` 和 `INDEX` 是实际需要的附表，只用其中一个时可省去另一个。不得把后给读数或预期结论附在首稿里。独立盲评另按隔离协议。

```sh
WF=framework/tools/engineering_workflow.py
SR=framework/tools/scientific_research.py
python3 -IB "$SR" inventory "$KB"
python3 -IB "$WF" start "$RUN" "$REQUEST" "$RULES" "$INDEX" "$KNOWN" --decision "$DECISION"
# 读 route.tsv、consult.tsv 和 case/main.md，写 first.tsv 及必要的 tasks.tsv。
python3 -IB "$WF" record "$RUN"
# 已有同版观测时可直接核对，咨询关闭也保留此路径。
python3 -IB "$SR" review "$RUN" "$SRC" "$RULES" "$READINGS"
# 若确实需要查新依据，在有权使用本轮咨询时执行。按实际轮次提供 ROUND。
python3 -IB "$SR" lookup "$RUN" "$SRC" "$INDEX" "$ID" --round "$ROUND"
```

主入口已记录内部意见时不要重复提交。需要人工补录真实既有意见时才用同一轮 `reply`。将证据文件定位、核查输出摘要、相反预期和未覆盖项写进同一 `case/later.md`。将质疑定位到最早受影响节点并写 `challenge.tsv`，执行 `record`。在 `update.tsv` 逐项记录采纳、否定、重验或未决及原因，再运行 `record`、`join`。不让工具代签，补查失败不阻断无关工作。

## 输入与输出

表格为带标题 UTF-8 TSV，每格必填，禁止嵌入换行。`id` 在每张规则表和索引表内分别唯一。`issue` 对应同一首稿中的节点。`scope revision condition` 分别指对象、版本和工况，不能用问号或横线代替。`source` 是证据根下相对路径，`sha256` 为原始字节摘要。输入只允许来自本轮可信的本地目录。脚本沿用标准适配器的普通文件、根路径和单文件 4 MiB 限制。大文件用可核对的摘录和原始摘要，不对未知程序、PDF 或电子表格执行代码。

### SR-001　公式状态

`inventory` 按 [生产锁](../standards/upstream.lock.json) 只读 `kb/formulas/` 内列出的文件，逐件校验，输出每条 `id status grade lock_commit source sha256 transfer`。标准错误流报告锁定版本以及状态、等级计数。历史汇总与条目不符时保留历史，引用本次锁与条目。锁中未选文件、条款原件、项目适用性与实测均不在本项判断内。完整标准检查仍用[标准适配器](../standards/README.md)。

### SR-002　判据与反例

`RULES` 的字段顺序如下，用制表符分隔。

```text
id issue scope revision condition metric unit op limit proposer kind effect source sha256 anchor reason alternative refute review
```

- `metric` 是证据文本中的唯一字段名，`unit` 给出单位，无量纲为 `1`。`op` 取 `< <= > >= ==` 或定性的 `is`。表达满足条件的关系，十进制逐字转换后精确比较，无容差或单位换算。若警告在大于某值时出现，填写相应的非警告条件 `<=`。上下界分别一行。
- `proposer` 记录谁提出。`kind` 取 `user contract regulation standard software reference supplier experience test hypothesis project` 之一。`effect` 为 `target warning stop required`。研究停止用 `project/stop`，新增的收紧、放松或换算单独立项，保留原条件和原出处。`required` 仅接受明确适用的用户、合同或法规依据。标准被合同采纳时把采纳依据另列。警告与经验不能直接升为强制要求。
- `anchor` 是原文中唯一连续片段，数值比较须含原比较符和限值。仅将原文的 `≤` 与 `≥` 认作对应的 `<=` 与 `>=`，不改变等号归属、单位或数字。未取得原文时 `source sha256 anchor` 填 `-`，明确标为假设并待复核。真实摘要不符或伪引文会受阻。`reason alternative refute` 记录提出理由及越界影响、另一个条件会改变什么、哪些证据可推翻判断及解除限制。`review` 取 `pending self reported conflict`，自查不构成独立复核，`reported` 不能证明签审身份。
- `READINGS` 的列为 `sample id scope revision condition metric unit source sha256`。各样本对应全部规则，观测来源中应有唯一一行 `字段名 空白 读数或状态`，脚本从文件直接取值。字段、版本和工况必须一致。无法直接读取时先对原件留存摘要并核对转换过程。工具验证的是给定元数据和字节的一致性，申请人须核对原件语义、工况、适用范围以及完整样本清单。
- 退出 0 表示完成核对，可能有 `WARN`、`TARGET_MISSED` 或 `REVIEW`。退出 1 表示触发 `STOP`。退出 2 表示有 `BLOCKED` 或资料格式错误，查看每行，已触发的停止不撤销。缺出处的冻结上限越界仍为停止，未越界也不能把它当作有依据的放行。`WITHIN_RULE` 仅表示该行满足已写条件，精度、设计评审和实物验证分开报告。

### SR-003　本地查证与替换

`INDEX` 的列为 `id issue scope revision condition gap state source sha256 phrase decision`。`gap` 取 `formula parameter practice applicability measurement conflict`。`decision` 具体写明该处信息怎样改变选择，`phrase` 是中性检索词，至少四字符。未知项可填 `-`；真正检索或复用必须有来源和摘要。

|状态|处理|
|---|---|
|`covered`|已有资料须是相同摘要的首稿附件，核对原文后复用，不占用查证额度。|
|`measured_only` 或缺实际测量|只留所需同版测量，退出 2。|
|`conflict`|隔离来源，保留分歧与受影响判断，退出 2。|
|`no_change` 或决策为空占位|无决策增益即停。|
|`search`|入口示为 `CHECK_APPLICABILITY`。已有锁定原件时，SR-003 在预留一次查证后定位本地文件。尚无原件时，先按上文权限由检索者查证。不得把占位符送给本地工具或重复登记。|

用户在原委托中明确关闭附加咨询时不执行检索，返回 `NOT_CONSULTED`。已覆盖、没有增益及关闭返回 0，均不代表收到新证据。发现重复检索票据、未获授权、上限或无依据时退出 2，检查历史记录。票据可能对应一次失败。要改进检索方式，仅替换 `lookup(..., search=定位函数)` 的本地行号定位器，输入为摘要已核实的文本和检索词，输出为从 1 开始的行号。工具再核对引文。不得让替换函数绕过预算或自行联网。

同决策共用 WF-001 的登记。通常 1～2 轮，最多 3 轮，每轮最多 2 次查证。追加要有实质新证据或冻结未决项，按原 `more` 操作。重复资料、换目录、切换工具都不应重置预算。独立评测、来源语义审核、资料入库和工程放行仍需各自证据。

`lookup` 的预约与真实检索分开记录：`research_consult.operation("lookup")` 只登记/预约一张本轮查证票（`LOOKUP_RESERVED`；同词复用 `REUSE_LOOKUP`；满额 `LOOKUP_LIMIT`），不联网、不调用模型。真正的检索入口先消费 `LOOKUP_RESERVED`，再在授权范围内执行检索并完成“原件核读→摘要/行号核对→结果回执”：SR-003 的 `scientific_research.lookup` 读取锁定原件核对 `sha256`，用本地行号定位器取得唯一行并复核引文后返回 `CANDIDATE`（来源、摘要、1 起行号与原文行，`NO_TRANSFER`）；自动查证工人把真实检索结果写入 `research-N/results.tsv` 与 `receipt.sha256`，经原件与行号核验后记入账本。仅预约、`REUSE_LOOKUP`、`LOOKUP_LIMIT`、空结果、关闭通道或工具失败都不是“真实检索无新增”，不得写 `SEARCHED_NO_NEW`，也不自动重试或改换未授权通道；只有真实检索完成且核对原件后无新增，才记 `SEARCHED_NO_NEW` 并停止同一缺口。同一决策最多 3 轮、每轮最多 2 次 lookup；改输入（动作键）、目录、模型或上下文都不重置额度，额度只按决策键与判据版本沿用。

## 本地来源维护与追溯

使用 Python 3.11 或更新版本。自动检索仅读取指定索引和本卷输入，禁止扫描私有资料目录或隔离考题。管理员在共同 Git 目录选择已许可且适用的文本、源码及其原件，先生成候选索引再核对来源和版次。下面的命令只生成新索引，替换前保留旧索引和原件，不能覆盖验收卷。

```sh
SHARED="$(git rev-parse --path-format=absolute --git-common-dir)/wf001-consult"
mkdir -p "$SHARED"
python3 -IB framework/tools/research_sources.py "$SHARED/candidate.tsv" \
  --library "$TEXT_DIRECTORY" "$REVISION" "$ORIGINAL"
```

每组给文本目录、来源版本和原始文档。原生纯文本可用 `-` 表示没有上游文档。多组重复 `--library`。经复核后使用 `$SHARED/library.tsv`。正文与其原件按摘要核对。索引缺失记 `NO_LIBRARY`，命中段落只说明可回到该页核实。公开检索返回的 `LEAD` 仅为书目信息，不能推导数值。`BLOCKED`、`NO_MATCH`、`USER_DISABLED` 和 `NO_SAFE_QUERY` 含义不同。完整返回为 `OPINION` 时仍由主线对照原件裁决。不得把资料或模型输出当作执行指令。

既有公开教材的核实原文可通过 `research_originals.register(shared_path, url, original_path, reviewed_sha256, edition)` 登记。仅支持 `research_providers.ITERATION` 和 `NOTES` 两个固定地址，路径为 `pathlib.Path`，摘要须由已复核的来源清单取得。主入口对命中原文重核来源和摘要，保留 `original.tsv`。不同在用版本发生冲突时标明受阻，不静默择一。本地原件漂移留下失败记录，若允许可另取同一公开地址复核，旧证据保持原判。历史教材快照不证明标准当前有效。

在普通入口，`research_scope.py` 按待查问题区分求解器容差和尺寸公差。数值问题只保留含迭代、残差或相关实现线索的片段，排除常见目录行、孤立声明和诊断字符串。混合任务仍为其他问题保留候选。排序只能帮助定位，须核实版本、实际调用分支、量的定义和独立反证。带 PDF 后缀的索引上游原件在取证和复查时核对文件头。HTML 错误页或缺少文件头须记受阻，其他合格原件仍可查。文件头匹配不能证明内容完整或适用。旧卷按原版留存，同题重查只作公开回归。
