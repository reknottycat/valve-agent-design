# WF-001 工程复审和整改

供研发负责人、设计者及复核人共用。项目输入和审查结果留在项目，通用入口不带预期答案。台账只记录状态和证据引用，复用首稿、反证、处置及原有验证记录。工具不调用机床、仿真、网络或签审服务。

影响结论的估算、模型、跨版与反例按 [ASM-01](../docs/assumption-audit.md) 做原件优先的条件复查。在同一问题上关联 `assumption-audits.tsv`，工作台只读已核对摘要的汇合记录。新证据与历史关单冲突时保留原件并按同号重开。

## 普通工程任务

1. 在 [WF-001](../docs/engineering-workflow.md) 用真实委托执行 `start`。发现图样、选材、精度或制造交付问题时，入口把[执行单](engineering-review.md)附在 `instructions.md`，写出 `review-scope.tsv` 和实现摘要。核对[专业清单](engineering-checks.tsv)及[方法来源](engineering-sources.tsv)。优先项之外仍要判断适用性。触发只表示要查，复核人须留下实读、复算或工具结果。纯编辑可跳过。缺依赖会报告受影响的范围。保留原项目的咨询模式、隔离要求和额度。
2. 先读原始资料，锁定构型、工况、条款和接收要求。按 SR 查缺口，按 AR 查影响。能通过反算、读回、专用工具或对照验证的实际执行。把发现、被否决的方案、反证、更新和最小补证落在原决策内。只有当次明确授权的工作可以执行。
3. 对开放研发，引用前、移交前各查一次官方状态与适用性。审核员将核对的版本、定位及适用范围登记到 `standards.tsv`。目录不能证明正文要求。旧版合同需按约定另行核准。工具按东八区日期、实施与替代界点筛查登记项，无法自动证实合约或外部网站。
4. `join` 仍裁决记录可复查性。输出 `SCOPE_ONLY` 仅代表有清单，不能代替任何核查。汇合后用 `review` 读已有证据，检查问题历史并更新本地工作台。旧批次仍在原版本或其只读归档上重放。不能改写旧摘要让新工具接受旧记录。

```sh
python3 -IB framework/tools/engineering_workflow.py standards "$records" --stage cite
python3 -IB framework/tools/engineering_workflow.py standards "$records" --stage handoff
python3 -IB framework/tools/engineering_workflow.py review "$records" --workspace "$workspace" --output "$workspace/outputs/研发工作台/index.html"
```

已有派工视图时，在上面的 `review` 命令后加 `--work "$work"`。先用 `next` 核对当前问题及派工快照，工作台只读指定目录的视图，刷新不会发起新派工。缺少工作目录时不显示执行记录，不能据此认定从未派工。页面按实际任务号排列，保留既有八节点布局。其余项目直接展示任务卡和依赖号。

标准检查退出 2 表示仍有缺口或登记错误。只挡关联规范的采用。工作台退出 0 表示成功生成且来源检查无警示，仍需读 `OPEN_ISSUES`、`CANDIDATES_PENDING`、冻结项及每项原判。退出 2 要看警示。可定位的来源变更会禁用相应链接并展示待核状态。结构或历史冲突时不替换旧页。不要把旧页当成最新记录。只读快照无法主动观察外部文件，资料变化时重新汇合或刷新。页面脚本内嵌数据结构见 [workbench.schema.json](workbench.schema.json)。

## 交接记录

同一批次保持一个目录。表均为 UTF-8 TSV，列顺序固定，列表用英文逗号，明确无值才用 `-`。编号唯一，时间含时区。由主线在汇合时记录一次工作流转，后续只追加事件和更新对应任务现状，不重抄设计结论。不对隔离评测暴露交接或案例资料。

| 文件 | 列名 | 核实方法 |
| --- | --- | --- |
| overview.tsv | id product revision title headline next warning focus links history control workflow | 单行。history、control 和 workflow 分别为项目台账、原冻结表以及汇合回执的来源号。台账含批次号和构型号。 |
| sources.tsv | id label path sha256 | 工作区相对路径及原件摘要，校验内容后登记。历史原件保留旧路径与摘要。资料变更另建版本号。更新可变台账摘要前先比对差异、留旧版。 |
| tasks.tsv | id title owner status work inputs outputs blocker next recipient accept updated depends links | 按依赖顺序，工作台版式使用 IN、D、A/B/C、J、H、R，表示输入、设计、三条并行分工、汇合、人审和后续批准。各项目自定义名称、职责和依赖。 |
| task-history.tsv | id task when actor revision status evidence summary | 依时间追加，末项与现状时间及状态一致。已派、已接、在做、待审、退回、已改待复审、受阻、通过分别记录。 |
| task-proof.tsv | task event revision input execution artifact review executor reviewer verdict basis summary | 任务申报“通过”时必需，逐任务一行。`event` 必须是该任务最新的 `task-history.tsv` 事件，`revision` 必须与该事件一致。五个证据号均来自 `sources.tsv`，其中 input 和 basis 还须已登记在该任务现有 `links`。末次历史事件须引用这五项并由复核者登记。`executor` 对应 engineer，`reviewer` 对应 reviewer 或 approver，人员不同。verdict 固定为 PASS。summary 须逐字等于任务现有 accept，且原始 basis 文件含该条件。工作台按 overview 项目 ID、项目 revision、task ID、title、work、inputs、outputs、accept、depends 的固定顺序计算 `TASK_REQUIREMENTS_SHA`。执行和复核原件都须绑定该摘要、项目上下文、任务版次、输入及其摘要和结果及其摘要。复核原件还必须精确绑定最新事件号、执行原件及摘要、依据及摘要、复核人和验收条件。每个记录键只能出现一次，值须唯一完整，不能有矛盾、缺字段或额外字段。项目 revision 与任务事件 revision 分开核对，不要求两者相同。缺表、缺项、旧版、占位、角色冲突或回执不符时，页面显示“待审”，说明“原记录申报通过，尚未核验”。未申报通过的旧卷不变，缺新证明的旧通过申报降为待审。该检查验证证据关联与独立角色声明，不证明结果真实，也不构成产品放行。 |
| people.tsv | id name role | 职责为 lead、engineer、reviewer 或 approver。实名和授权须在受控原件另核，不从名字推定。 |
| issues.tsv | id title level task returnTo owner cause impact before blocker next accept | P0、P1 或 P2。发现环节、退回环节、影响、原值、最小缺证与复查条件分列。 |
| events.tsv | id issue when action actor revision impact evidence summary | 同号串起修改、影响复查、退回和重开。证据引用 sources 的编号，时间按问题递增。 |
| standards.tsv | id code edition source locator checked effective until currency text use application binding affected decision | 状态 CURRENT、SUPERSEDED、FUTURE、UNKNOWN。正文 READ、EXCERPT、OFFICIAL_LIST、UNAVAILABLE。用途 CONTEXT、CANDIDATE、CONTRACT。适用性 IN_SCOPE、EXCLUDED、OPEN。记录采用依据，禁止为消除警示直接改核对日期。 |
| next-actions.tsv | issue source_event decision node input_sha scope action owner depends budget_key expected falsifier accept_ref resume_if | 下一动作的可重建视图，由普通入口 `next` 写在新工作目录。同根因同责任人合并为一项，保留每个原问题号。无责任人、输入版本冲突和过期回执必须可见；未指定责任人或缺可核依据时不直接派工。 |
| next-actions-state.tsv | key issue state dispatch flags owner | 与上表同源的状态视图。dispatch 为 NO 的项不产生派工，只等独立复核或外部证据。 |
| candidates.tsv | issue revision candidate_id stage counterexample affected path sha256 released_at | 可选。改版人另存的候选与交给复核者的材料顺序，stage 取 RAW_MATERIAL 或 DESIGN_RATIONALE。两表均无的旧卷正常重放。已指定硬门而缺候选表时阻断。 |
| gates.tsv | id gate | 可选。点名本目录硬性执行的闸门；只有 candidates.tsv 而没有这张表时，闸门只作提示出现在标记里。 |
| revision-inputs.tsv | issue node change earliest_premise counterexample affected unchanged_keep_reason action why criteria_version | 改版输入的可重建视图，由 `revision-plan` 写在新工作目录。给出改哪一件、为何改、无关件为何保留；最早被推翻的前提只取一个，问题号对不上的节点写 `-`。 |
| proposed-events.tsv | issue action actor_role earliest_premise counterexample evidence_required summary note | 拟议复审事件，只作提案。版本号、影响范围与证据号必须由主线用受控原件补齐后登记到 events.tsv，工具不写台账、不虚构事件。 |
| consult-budget.tsv | decision_key criteria round lookup_used state excerpt_sha summary_sha subject reason decision_impact when history | 咨询额度与回执账表，写在咨询账本目录，与 `r{i}.tsv` 同级。六种回执状态分别记录：无原文、摘要漂移、尚在等待、无新增、用户关闭、工具不可用，另有有效返回。额度键只由决策键与判据版本决定，换目录、改文件时间、换模型或换新版动作键都不增加额度。 |
| lesson-candidates.tsv | fingerprint node problem possible_cause confidence trigger method opposite boundary evidence affected disposition state | 复审链上失败（退回、被否、重开）提成候选，状态一律 CANDIDATE_ONLY。候选指纹绑定原问题号、事件、版本和证据摘要。换版需重新验证。候选仅供复核，不能据此关闭问题。 |
| lesson-shareability.tsv | candidate fingerprint state prior_regression unseen_product unrelated_control effect_check problems decision | 复跑旧例、异产品和无关对照。无有效输入时保持 UNKNOWN。沿用 unseen_product 列名，异产品复跑不能证明独立盲测。通过后仍须另行审查。 |
| lesson-examples.tsv | fingerprint kind product expected method order segments | 人工登记，每个候选各给 prior、transfer 和 negative。三行同用已支持的方法 axial-envelope-v1 或 window-sensitivity-v1。order 和 segments 为工作区内委托和原始数据的相对路径，无附件时用 `-`。expected 为旧例和迁移例预期的实际方法输出状态，负例填 SKIP。仅填预期不能算复跑。 |
| archive-index.tsv | issue category ref path sha256 when note | 从问题号直达它自己的沟通、模型、差异与失败记录。证据行由源记录自动生成；四类归档条目由人登记在 `archive-map.tsv`，每份引用均按工作区边界和原件摘要核验。COMMUNICATION 使用消息编号和单条导出正文摘要，核对来源会话、回合、原消息和原文。沟通 path 为工作区内原文路径，也可填 `-` 从授权归档索引定位。其余类别 MODEL、DIFF、FAILURE 均须提供原件路径与文件摘要。 |
| action-receipts.tsv | key attempt owner dispatch receipt input_sha artifact artifact_sha measure exit_code state reason when | 派工与回执台账，与视图同放在新工作目录。`claim` 登记领取，`dispatch` 需要派工与接收凭据，`return` 需要磁盘上读得到的产物和先前的派工记录。失败与重发保留动作键，尝试号递增。键的前半段是原问题号。登记前先重建当前计划：不在计划里的动作键、以及等待独立复审的项都登记不了；计划重建不出来时一律拒绝。 |
| action-history.tsv | 与 action-receipts.tsv 相同 | 工作目录中的历史视图。工作台按动作号和尝试号汇总每次尝试的末态，旧回执仅作历史。当前事件、输入、责任人和交回文件及两份凭据核对相符后才能标注已核对交回文件。这不表示事件已通过或处置完成。 |

## 同号复查

申报通过的任务与 ER 的接受、关闭必须核对[执行来源与独立签认](execution-evidence.md)。下列文字和摘要只用于一致性检查。站点身份和原始执行无法确认时保留待审或受阻，旧台账不自动补签。

`task-proof.tsv` 执行原件格式示例。每行单独一行，值须与本批次来源号和摘要一致，不可从任务状态生成。

```text
TASK_PROOF_EXECUTION PASS
TASK T1
PROJECT PRJ
PROJECT_REVISION P07
TASK_REQUIREMENTS_SHA <overview 与指定任务字段的摘要>
REVISION D04
INPUT S_INPUT
INPUT_SHA <输入原件 SHA-256>
ARTIFACT S_RESULT
ARTIFACT_SHA <结果原件 SHA-256>
EXECUTOR P_ENGINEER
```

复核原件使用同一组项目与任务要求字段，并另含 `EVENT <最新 task-history 事件号>`、执行来源号和摘要、原始依据来源号和摘要、`REVIEWER <人员号>`，以及 `CRITERIA <与 tasks.tsv accept 完全相同的原始验收条件>`。字段名逐项唯一且只允许规范字段，值须完整匹配。出现 FAIL、矛盾或重复字段、缺项、额外字段、同内容复用或摘要不符均不能显示通过。末次任务历史证据引用输入、执行、结果、复核和依据来源号。项目 revision 和任务版次按各自语义分别比较。

- `FOUND → RETURN → CHANGE → SUBMIT`。新修改须新版本及新内容。送审同时引用改件和新的影响范围复查记录。覆盖所有受影响项，说明保留哪些无关项及理由。
- `SUBMIT → REJECT → CHANGE` 保留失败，继续复查。`SUBMIT → ACCEPT → CLOSE` 依次需独立报告和另一个有权批准人的新处置依据。出现反证后 `CLOSE → REOPEN → CHANGE`。设计者不能复核或关闭自己的修改。缺失或变更的历史证据会使该问题受阻。名称、角色和文件摘要只提供过程校验，没有电子签名效力。
- 指定内部工程师先审原件和空表。首审原话、签名、时间及版本落档后，AI 再逐项核证。技术部另作裁决。即使问题记录已关闭，试制和生产仍取决于另行授权、实测和批准。
- 下一动作由重放结果推出，不另建台账。已改版待复审的只等独立复核，不把设计者派回；退回、被否或重开的回到原责任人和原问题号。缺证据、缺复查条件或没有责任人时保持可见，刷新多少次都不跳过。同一问题多次刷新只产生同一组动作，派工事实按同一决策共享的尝试历史和凭据核对。`action-receipts.tsv` 只展示最新状态，二次失败后的处置见[复核循环](../docs/engineering-workflow.md#退回复核和再次失败)。
- 隔离测试用 `python3 -IB -m unittest discover -s framework/tests -p 'test_review_cycle.py'`。已知例与合成例只能验证过程。未见题按项目隔离规则另测，分列漏报、误报和人工介入。
