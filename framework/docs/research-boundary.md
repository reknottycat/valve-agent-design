# 在 WF-001 内限定本轮工作

使用当前任务的原委托、已确认范围、交付目标和授权。确认用途和受影响结论后，先拟一页边界，再拆题。续办时先读原卷和主线状态。只让人决定变更范围、成本或风险接受的事项。已有授权内的查证和对照继续。后加的说明标明时点，不能补作事前确认。

从仓库根目录读取已有的 WF 目录。用实际资料替换变量，输出留在卷外。该命令仅核入口版本与咨询台账，既不占用额度，也不重新运行任务。

```sh
python3 -IB framework/tools/research_boundary.py "$RUN" --depth L2 \
  --purpose "$PURPOSE" --fixed "$LOCKED" --change "$ALLOWED" \
  --required "$REQUIRED" --conditional "$IF_NEEDED" --exclude "$EXCLUDED" \
  --resources "$BUDGET" --stop "$EXIT" --escalate "$ESCALATE"
```

- L1 复用成熟设计，L2 复核局部适配，L3 比较新原理，L4 对指定的高可靠性问题专项验证。由研究者建议，沿用已确认的上级边界。项目选择不等于安全等级或标准条款。
- 发现异常、追加研究、换版及交付前，对每个受影响结论复核。给上面命令追加 `--basis A|B|C|D --observation failure|overlap|met|unknown --evidence 原文文件 --anchor 原文片段`，各选一值。使用已授权的内部文本。A 是已核适用要求，B 是同版物理约束或真实工况，C 是工程类比，D 是假设。不要把强制位姿下的交叠填为实物故障。要求来源和结果依据分开，引用强标也不能把模拟改成试验。
- 另行查过适用域才加 `--applicable`，存在安全或必要证据缺口加 `--critical`，额外工作可改变本项决定才加 `--gain`。已证实在正常使用时失效，退回整改。仅极端假设异常，先查可达性。已达到本阶段目标且只有收紧要求的动机，停止本项优化。必要安全证据不齐，保留相关限制。
- 记录后果、出现条件、同类正常做法、竞争解释、最小区分试验、成本和重开点，复用原任务号及 first / challenge / update。优先级独立于研究深度。不得将身份未明、数值可疑或依据冲突的内容用于放行。由研发方先给推荐，不让人补查可自行取得的技术资料。判据核验、试验、审核、实物验证各自独立。

程序校验本地文件摘要、原文片段及输入版本，不核语义和授权。缺项保留待补，结论只作建议。正式签审、生产授权、测试预算和验收规则均不受影响。

## 设计试算和实物证据分开核

接到仿真任务，先按决策和构型列分支。研发方查标准、原图与材料数据，推导候选值和有界反例。测量只约束必须有实测才能回答的结论。真实参数无依据时，另列物理上有意义的范围或反算翻转边界，重新冻结依据；不能把原未知行改名后直接送算。

在委托旁准备两个 UTF-8 TSV（不改现有表头与列），并在伴生清单中按受影响结论声明覆盖。先独立列需求，再按来源填证据。求解前输入分两类，求解后检查单列；三者不得混写：

| 类别 | plan 的 `required_for` | inputs 的 `kind` | 用途与边界 |
| --- | --- | --- | --- |
| design 候选/假设 | `design` | `REQUIREMENT`、`DESIGN`、`RANGE` | 需求、设计候选或有依据的区间；可作设计比较，不能冒充实测或验收值。 |
| physical 实证 | `physical` | `MEASURED` | 同案实测；`DESIGN`/`RANGE` 仍报 `MEASUREMENT_REQUIRED`，不得用设计候选替代。 |
| post-solve 检查 | 不作为求解前置 | 单独清单或待结果 | `solid_nodes_Q`、能量闭合/守恒检查（`energy_balance`、`energy_closure`、`energy_residual`、`heat_balance`、`heat_closure`）等求解后量；内置名单只兼容 `required_for=physical` 的旧卷行，不是求解前置，不阻断设计试算。 |

- simulation-plan.tsv　`branch revision condition parameter unit required_for`。同分支只用同版同工况。每个求解前必需输入占一行，只填 `design` 或 `physical`。design 与 physical 同名不可复用，须用不同参数名（例如 `all_k_design` 与 `all_k`）；同一键重复会被拒绝。旧卷若把 `solid_nodes_Q` 等已知 post-solve 名称列为 `required_for=physical`，按内置名单后置兼容读取，不再计入前置 `gaps`/`deferred`；新卷应移出 plan 并在伴生清单声明 `role=post_solve`，且不得把仍在 plan 中的参数再写入清单 `role=post_solve`。`required_for=design` 行命中内置 post-solve 名单时 fail-closed（`POST_SOLVE_NAME_RENAME_OR_DECLARE`），须改名，或在伴生清单显式声明 `role=design` 后按普通 design 行核 values，不得静默跳过。
- simulation-inputs.tsv　`branch revision condition parameter unit kind lower upper source sha256 anchor rationale`。REQUIREMENT 原始条件、DESIGN 设计候选、MEASURED 实测用相等上下限，RANGE 假设区间下限严格小于上限。UNKNOWN 或缺行不赋值。source 是证据根下相对路径，原文用小型文本或可回查的受控摘录，anchor 是文件中连续片段，rationale 写来源适用性、反例和停止条件。不能以目标值代替观测。

### 设计输入覆盖清单（向后兼容）

S05 单胞等温占位（例如只有 `water`、`thermal_conductivity`、`film` 三行）只说明该单胞的参照，不能冒充整阀输入清单。整阀设计试算还须按受影响结论列出 k(T)、分区 h/环境/T0、装态接触热阻等设计候选/假设。**整阀分支必须附伴生清单 `simulation-scope.tsv`**（不改两张主表的表头/列）声明受影响结论的设计输入覆盖；旧卷可无该清单，但 `simulation-status` 会显示 `coverage=absent`，只表示按旧规则兼容，不能当作整阀覆盖已声明：

```tsv
branch	revision	condition	conclusion	parameter	unit	role
```

- `role=design` 行声明受影响结论必须覆盖的设计输入。预检要求 plan 有同分支、版次、工况、参数、单位且 `required_for=design` 的行，inputs 有对应的 values 行；声明存在但缺行、缺 values、把同名 physical 行当 design 复用、版次/工况/单位不符时 fail-closed 返回非 0（退出 2，错误码如 `DESIGN_COVERAGE_PLAN_MISSING`、`DESIGN_COVERAGE_VALUES_MISSING`、`DESIGN_COVERAGE_NOT_DESIGN`、`DESIGN_COVERAGE_MISMATCH`）。
- `role=post_solve` 行只允许声明不在 plan 中的求解后检查；清单不得把 plan 内已有行（design 或 physical）改判为 post-solve，也不得取消该行的 `MEASURED` 或 design 义务。若清单把 plan 内已有行标为 `post_solve`，记为覆盖冲突 `DESIGN_COVERAGE_POST_SOLVE_IN_PLAN`（`coverage=conflict`），仅进入 design 覆盖缺口，不改变 physical 行判定。旧卷 `solid_nodes_Q` 等 `required_for=physical` 行无需清单声明，仍由内置名单兼容；若旧卷新增伴生清单，应省略这些已在 plan 中的参数，不要重复声明为 `post_solve`。
- `DESIGN_COVERAGE_*` 错误只进入 design 行的 `gaps`，不进入 physical 行的 `gaps`；physical 行只按自身前置输入判定。`simulation-status` 的 `coverage` 列取值 `absent`（未声明）、`declared`（已声明且无覆盖错误）、`incomplete`（覆盖缺项/不符）或 `conflict`（清单试图改判 plan 行），旧卷无清单不报错。
- 没有该清单的旧卷按原规则判定，不误报，但不能把 `coverage=absent` 当作整阀输入已覆盖。清单只校验已声明的覆盖，无法证明未列输入已齐；受影响结论的完整设计输入仍须按原件列出并独立复核。

```sh
# 有 simulation-scope.tsv 时一并传入；旧卷没有该清单时可省略。
python3 -IB framework/tools/engineering_workflow.py start "$RUN" "$REQUEST" "$PLAN_DIR/simulation-plan.tsv" "$PLAN_DIR/simulation-inputs.tsv" "$PLAN_DIR/simulation-scope.tsv" --decision "$DECISION"
python3 -IB framework/tools/engineering_workflow.py simulation-check "$RUN" --root "$EVIDENCE" --revision "$REV" --branch "$BRANCH" --purpose design
python3 -IB framework/tools/engineering_workflow.py simulation-check "$RUN" --root "$EVIDENCE" --revision "$REV" --branch "$BRANCH" --purpose physical
python3 -IB framework/tools/engineering_workflow.py simulation-status "$RUN" --root "$EVIDENCE" --revision "$REV" --branch "$BRANCH"
```

`simulation-check` 保留原 `--purpose` 与退出码：design 分支缺设计依据、覆盖不足、漂移、单位或工况不符等返回 2；全部 design 行可用而实物项缺测时返回 0/`DESIGN_ONLY`，缺测实物项列在 `deferred=`。physical 分支要求所有求解前 physical 行均为同案 `MEASURED`，否则返回 2/`BLOCKED`；全部实证齐时返回 0/`EVIDENCE_REVIEW_ONLY`。清单 `role=post_solve` 不能取消 plan 内 physical 行的 `MEASURED` 义务；只有 plan 内 `required_for=physical` 的内置旧卷 post-solve 行按兼容单列。post-solve 检查以单独的 `POST_SOLVE ... items=` 行输出，不计入前置缺口。即使返回 `EVIDENCE_REVIEW_ONLY`，也须审查原件、来源身份、语义、覆盖、实际执行及独立验收。

`simulation-status` 是只读双状态视图，固定同时输出 `design`（含 `deferred` 列表）与 `physical` 两行，并带 `coverage` 列（`absent`/`declared`/`incomplete`/`conflict`），不改变既有 `simulation-check` 参数、退出码或表头。其退出码只看设计试算门是否被阻断：design 为 `BLOCKED` 返回 2，否则返回 0；不得把 `physical BLOCKED` 当作总判定而停止设计试算，也不得据此把设计候选传给实物验收。在 `--purpose physical` 下，分支中任何前置 `RANGE` 仍报 `ASSUMPTION_NOT_EVIDENCE`（包括 design 行的 RANGE）；该实证语义未放宽，物理 `MEASURED` 要求不放松。

脚本检查声明与摘要，无法判断数值是否正确抄录，也无法发现计划本身所有遗漏。模型单位、实际读取的参数、结束状态和输出还须逐案核实。未绑定入口的旧脚本不享有此保护。沿用原 WF 记录、审图和授权。零件变更须另验构型引用，任何试算均为 HOLD / NO_TRANSFER。

### 缺参提示与只读诊断

缺参本身不自动触发检索：先由主线在既有授权、范围与预算内经 `engineering_workflow` 或只读 `simulation_research` 诊断入口识别缺口。`mode=off`、用户关闭通道或未获授权时，不发起检索或模型调用。`simulation_research.py` 不占额度、不发查询、不改案卷；它只读运行 `simulation-check` 并保留原退出码（缺参返回 2），补充上一轮真实状态：`AWAITING_PREVIOUS`→`RESUME_PREVIOUS_FIRST`（先恢复原轮，不新开轮、不重试、不换源、不耗 lookup），`BASIS_UNSTATED`→`NEED_BASIS_NO_SEARCH`（先补会改变取舍的依据，不检索），`SEARCHED_NO_NEW`→`STOP_SEARCHED_NO_NEW`（真实检索无新增即停止）；`TOOL_UNAVAILABLE`、`NO_ORIGINAL`、`SUMMARY_DRIFT`、`USER_DISABLED`、`NOT_CONSULTED`、`QUOTA_EXHAUSTED` 分开保留，不写 `NO_NEW_BASIS`。`required_for=physical` 或用 DESIGN/RANGE 代替实测时必须保留 `MEASUREMENT_REQUIRED`/待实测/缺证（`NEED_SAME_CASE_EVIDENCE`）；physical 缺口、post-solve 待结果和覆盖预检缺口都不进入本地检索，也不产生 `REVIEW_LOCAL_HIT`；候选值只作设计比较，不能写验收值或放行，人工裁决点显式保留。`lookup` 只登记预约、不原地联网；真实检索先消费 `LOOKUP_RESERVED`，再核原件、行号与结果回执，仅预约或 `REUSE_LOOKUP` 不产生 `SEARCHED_NO_NEW`。
