# 审图-发布门禁与人工签审占位

本模块把「校对、审核、批准、发布」中的自动可判定部分固化为**审图-发布门禁状态机**与**发布就绪判定**。它只判断冻结图纸包是否完成两轮审图、是否还存在未清问题、是否可以提交外部人工签审。

它不批准、不代签、不发布。自动路径的最高状态是 `READY_FOR_HUMAN_SIGNOFF`，仍为待人工；`HUMAN_SIGNOFF`、`RELEASED` 只能由外部有权人员在项目流程中记录，`APPROVED` 请求同样被拒绝。任何评估结果都保持 `release_authorized=false` 与 `transfer=NO_TRANSFER`。

实现：[`../tools/review_release_gate.py`](../tools/review_release_gate.py)　测试：[`../tests/test_review_release_gate.py`](../tests/test_review_release_gate.py)

## 状态机

```text
DRAFT
  │  已冻结（frozen=true + 有效 manifest_sha256 + 版本一致）
  ▼
REVIEW_ROUND_1
  │  R1 完成、unresolved=0、清单摘要与冻结清单绑定
  ▼
REVIEW_ROUND_2
  │  R2 完成、unresolved=0、清单摘要一致、R2 审查者独立
  │  无未清 HOLD / CONFLICT / UNKNOWN / STALE / 旧图号 / NO_TRANSFER 等
  ▼
READY_FOR_HUMAN_SIGNOFF   ← 自动路径的最高状态，仍为待人工

────────────── 以下仅外部人工记录，本工具不生成、不推进、不代填 ──────────────
HUMAN_SIGNOFF ──► RELEASED
```

`evaluate_gate` 的 `status` 只有两种取值：

- `BLOCKED`：任一规则不通过；`blocked=true`，`reasons` 列出阻断理由。
- `READY_FOR_HUMAN_SIGNOFF`：自动前置条件全部满足；`blocked=false`，`reasons=[]`，仍待外部人工签审。

`review_state` 表示当前所处阶段（`DRAFT`、`REVIEW_ROUND_1`、`REVIEW_ROUND_2`、`READY_FOR_HUMAN_SIGNOFF`）。冻结有效但第二轮完成仍有未决项时，停在 `REVIEW_ROUND_2`；冻结无效时为 `DRAFT`。

`request_transition(state, target)` 只负责校验请求并拒绝非法请求：

- 目标为 `APPROVED`、`HUMAN_SIGNOFF`、`RELEASED`（不区分大小写）时，一律抛出 `ValueError`，错误含 `EXTERNAL_HUMAN_ACTION_REQUIRED`。
- 目标为其他未知值或门禁仍为 `BLOCKED` 时，抛出 `ValueError`。
- 只有评估结果为 `READY_FOR_HUMAN_SIGNOFF` 且目标等于该状态时，返回评估结果；不会返回或写入任何批准/发布状态。

## 输入 state JSON

输入是一个 JSON 对象。最小正例：

```json
{
  "revision": "R-EXAMPLE",
  "state": "DRAFT",
  "freeze": {
    "frozen": true,
    "revision": "R-EXAMPLE",
    "manifest_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  },
  "drawing_author": "author-a",
  "rectifiers": [],
  "rounds": [
    {
      "round": 1,
      "status": "COMPLETE",
      "manifest_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "unresolved": 0
    },
    {
      "round": 2,
      "status": "COMPLETE",
      "manifest_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "unresolved": 0
    }
  ],
  "reviewers": {
    "round_1": {"id": "checker-1", "independent": true},
    "round_2": {"id": "independent-2", "independent": true}
  },
  "open_issues": [],
  "hold": [],
  "conflicts": [],
  "unknowns": [],
  "stale": [],
  "old_drawing_references": [],
  "blocked": [],
  "no_transfer": []
}
```

字段约定：

| 字段 | 说明 |
|---|---|
| `revision` | 被评估的图纸/构型登记号；若与 `freeze.revision` 不一致则阻断。 |
| `freeze.frozen` | 必须为 JSON 布尔 `true`。 |
| `freeze.manifest_sha256` | 冻结清单的 64 位十六进制 SHA-256；缺失或格式不对按未冻结处理。 |
| `drawing_author` | 出图身份，字符串或数组；决定第二轮审查者是否同人。也可使用 `authors`/`author`。 |
| `rectifiers` | 整改身份数组；决定第二轮审查者是否同人。也可使用 `rectifier`。 |
| `rounds` | R1、R2 两轮记录数组。`status` 必须为 `COMPLETE` 或 `COMPLETED`；`unresolved` 必须为 `0`；`manifest_sha256` 必须与冻结清单相同。 |
| `reviewers.round_1` / `round_2` | `{ "id": "...", "independent": true }`。缺失 `id`、`independent` 非 `true`、或与出图/整改/首轮审查身份重合，均阻断。也可在 `rounds` 对应项中放 `reviewer` 与 `independent`，但两者冲突会报 `REVIEWER_CONFLICT`。 |
| `people` | 可选身份表（`{id: {name, public_key}}`）。用于把同一人的不同 ID、姓名和公钥归并后比对；不提供时按规范化字符串比对。 |
| `hold`、`conflicts`、`unknowns`、`stale`、`old_drawing_references`、`open_issues` | 未决集合。按「未清」契约，任一非空即阻断；条目可以是非空字符串或带 `id`/`code`/`detail`/`source` 的对象。 |
| `blocked`、`no_transfer` | 从同版核对导出的有效 `BLOCKED` 与 `NO_TRANSFER` 对象；非空同样阻断。 |

未决集合只应列出未关闭项。不要把已关闭项留在集合里期待工具忽略；工具不会因条目内的状态文字放行。两轮完成后仍有未决项，必须整改、重新冻结并重审，旧证据只留档。

`reviewers` 的键支持 `round_1`、`round_2`、`1`、`2`、`R1`、`R2` 等写法。`state` 字段只是输入标签，实际状态始终由证据推导；任何把输入 `state`、`status`、`requested_state`、`target_state` 或 `human_signoff` 写成 `APPROVED`/`RELEASED`/`HUMAN_SIGNOFF` 的尝试都会抛出 `ValueError`。

## 门禁规则与理由代码

| 规则 | 阻断条件 | 主要理由代码 |
|---|---|---|
| 冻结 | 缺少 `freeze`、`frozen` 非真、摘要无效、冻结版本不一致 | `UNFROZEN`、`REVISION_MISMATCH` |
| 两轮完整 | 0/2、1/2、跳轮、重复或无效轮次 | `ROUNDS_INCOMPLETE`、`ROUND_SEQUENCE_INVALID` |
| 轮次问题清零 | `unresolved` 缺失或不为 0、轮次清单与冻结清单不一致、缺少轮次审查者 | `ROUND_n_UNRESOLVED`、`ROUND_n_MANIFEST_MISSING`、`ROUND_n_MANIFEST_MISMATCH`、`ROUND_n_REVIEWER_MISSING` |
| 末轮独立 | R2 审查者为 `independent=false`、未确认独立、与出图人/整改人/首轮审查者为同一身份、身份未提供 | `SECOND_ROUND_NOT_INDEPENDENT`、`SECOND_ROUND_INDEPENDENCE_UNVERIFIED`、`REVIEWER_CONFLICT` |
| 未清问题 | `hold`、`conflicts`、`unknowns`、`stale`、`open_issues` 非空 | `UNRESOLVED_HOLD`、`UNRESOLVED_CONFLICT`、`UNRESOLVED_UNKNOWN`、`UNRESOLVED_STALE`、`OPEN_ISSUES` |
| 图号引用 | `old_drawing_references` 非空 | `OLD_DRAWING_REFERENCE` |
| 同版阻断与传值 | `blocked`、`no_transfer` 非空 | `OBJECTS_BLOCKED`、`NO_TRANSFER` |

正例要求：冻结有效 + R1/R2 完成 + R1/R2 清单均绑定冻结摘要 + 两轮 `unresolved=0` + R2 审查者与出图、整改、首轮审查身份均不同且 `independent=true` + 所有未决集合为空。满足时 `status=READY_FOR_HUMAN_SIGNOFF`，而不是批准或发布。

## 真实 R05Q 导出

`state_from_r05q(graph_path, status_path, issues_path, blocked_path=None, *, hold_ledger_path=None, project_root=None)` 只读以下文件导出初始状态：

- `outputs/r05q-config-20261223/当前/configuration-graph.json`：核对版本、节点身份与状态；`HOLD` 节点转成 `hold` 记录。
- `outputs/r05q-config-20261223/同版核对/status.tsv`：核对对象全集、`effective` 与 `transfer`；导出的 `effective=STALE` 进入 `stale`，`effective=BLOCKED` 进入 `blocked`，`NO_TRANSFER` 进入 `no_transfer`。
- `outputs/r05q-config-20261223/同版核对/issues.tsv`：按代码分派 `MASS_UNKNOWN`/`MASS_BASIS_UNKNOWN`/`UNRESOLVED_FIELD` 到 `unknowns`，`PLAN_DRIFT` 到 `conflicts`，`DRAWING_REFERENCE_REVISION` 到 `old_drawing_references`，`SOURCE_BLOCKED` 与配置图 `HOLD` 节点核对对应。
- `outputs/r05q-config-20261223/同版核对/blocked.tsv`：核对阻断/陈旧对象全集；缺失或不一致会报错，不静默放行。
- `hold_ledger_path`：可选的 R05 原放行父项台账；命令行默认追加 `outputs/rd-r05-er-b01-20261222/05_27项关闭台账/27项父项总表.tsv`。只传配置图与同版三表时不读取该台账，`hold` 仅 11 个配置图节点。

导出状态中：

- 不存在的冻结审图包与 R1/R2 记录一律初始化为空，`freeze.frozen=false`、`rounds=[]`，不根据产品描述代填轮次。
- 原始输入路径与 SHA-256 写入 `provenance.inputs`，供对照同版；不写入任何新证据或新轮次。
- 同版表状态全集、`issues.tsv` 代码计数及 `blocked.tsv` 一致性写入 `provenance`，并做交叉核对；不一致时抛出 `ValueError`。

当前真实 R05Q 快照（`R05Q-FIT23-DRAW`，2026-12-23）的评估结果保存在 [`outputs/review-release-gate-20261223/`](../../../../../outputs/review-release-gate-20261223/README.md)：

- 配置图 140 个对象：129 个 `CONFIRMED`，11 个 `HOLD`（5 个 `Issue` + 6 个 `ProcessInspectionLink`）。
- 原放行父项 27 项（`Q01`–`Q27`）全部保持 `HOLD / NO_TRANSFER`。
- 审图轮次 0/2；无冻结清单，无 R1/R2。
- 同版核对：`status.tsv` 140 行，有效状态 `CONFIRMED=59`、`BLOCKED=72`、`STALE=9`，全部 `NO_TRANSFER=140`。
- `issues.tsv` 59 条诊断：`DRAWING_REFERENCE_REVISION=2`、`PLAN_DRIFT=2`、`SOURCE_BLOCKED=11`、`MASS_UNKNOWN=19`、`MASS_BASIS_UNKNOWN=14`、`UNRESOLVED_FIELD=11`。
- 两处旧图号引用：`view:B01_Z_N02:1` 与 `view:S03-U_N01:1`，均仍引用 `B01_N01`，当前受控主图为 `B01_N02`。
- 结论：`BLOCKED`，`review_state=DRAFT`，`release_authorized=false`。

上述 `hold` 共 38 条记录，是 27 个原放行父项与 11 个配置图级 HOLD 节点的并列统计；诊断行和下游派生阻断可能重复指向同一对象，不是 38 个独立设计缺陷，也不能与 72 个 `BLOCKED` 对象简单相加。

## 命令行

在项目根执行（默认自动定位真实 R05Q 输入）：

```sh
python3 -B inputs/rd-phase4-sw03-20261221/issue-focus/framework/tools/review_release_gate.py
python3 -B inputs/rd-phase4-sw03-20261221/issue-focus/framework/tools/review_release_gate.py --json
```

真实 R05Q 当前状态输出首行应为 `REVIEW_RELEASE_GATE	R05Q-FIT23-DRAW	BLOCKED`，退出码为 2，并列出 0/2 轮、27 项父项 HOLD + 11 项配置 HOLD、9 个 STALE、2 条 PLAN_DRIFT、44 条 UNKNOWN/UNRESOLVED、2 处旧图号引用等理由。

对其他 state JSON 评估：

```sh
python3 -B inputs/rd-phase4-sw03-20261221/issue-focus/framework/tools/review_release_gate.py \
  --state path/to/state.json --json
```

把结果写入新目录（目录必须不存在，避免覆盖旧基线）：

```sh
python3 -B inputs/rd-phase4-sw03-20261221/issue-focus/framework/tools/review_release_gate.py \
  --out-dir outputs/review-release-gate-<new-date>
```

输出目录包含 `state.json`、`evaluation.json`、`reasons.tsv` 和 `README.md`。命令行退出码：`0` 仅表示 `READY_FOR_HUMAN_SIGNOFF`（仍为待人工，不表示批准/发布）；`2` 表示 `BLOCKED` 或输入/请求错误。

## 边界与验证

- 本门禁是独立新增工具，不替代 `drawing_gate.py`、`review_cycle.py` 或 `engineering_workflow.py` 中已有的冻结、审图执行凭据和发布前检查，也不修改既有记录。
- 门禁通过仍不能证明几何、材料、工艺、实物或生产合格；不得把 `READY_FOR_HUMAN_SIGNOFF` 写成批准，更不得据其加工、采购或发布。
- 人工签审、批准和发布属于外部有权人员记录；本工具没有自动批准/自动发布路径。
- 回归测试覆盖正例、0/2 与 1/2 轮、跳轮、同人复审、未冻结、清单不绑定、未清 HOLD/CONFLICT/UNKNOWN/STALE、旧图号、自动签审/发布拒绝、真实 R05Q 导出和命令行：

```sh
cd inputs/rd-phase4-sw03-20261221/issue-focus/framework
python3 -B tests/test_review_release_gate.py
```
