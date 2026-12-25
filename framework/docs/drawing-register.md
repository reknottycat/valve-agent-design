# 图纸登记册（只读核对）

`drawing_register.py` 从 `configuration-graph.json` 的 `DrawingLink` 节点汇总图号、版次、文件摘要、视图、引用与历史，并提供旧版/悬空引用检查。**用途仅限内部核对，NO_TRANSFER。不是 PDM，不建 UI，不改图纸、原生文件、基线或原件，也不认证签审或放行。**

## 对象与来源

输入是已登记的配置图和图中 `Evidence` 摘要。不使用“最新文件”“文件名日期”或目录遍历来猜版次。

- **图号 `drawing`**：按 Unicode NFC + `casefold` 归并；同一归并键出现多个原始写法时记 `DRAWING_NAME_CONFLICT`。
- **版次 `revision`**：取 `DrawingLink.revision` 原值。一个图号在本图只登记一个版次时，该版次即当前版次。
- **视图 `view`**：一条 `DrawingLink` 是一个视图级链接。同一图号/版次可以有多个视图，也可以跨配置绑定不同目标、状态和模型（如 `MJ_N01`、`S03-U_N01` 同页跨 `J`/`B60`）。这些差异原样分组保留，不视为冲突。
- **`config`、`state`、`target`、`model_sha256`**：按节点原值登记。`model_sha256` 是视图所连模型的摘要；图号级 `model_sha256` 是当前版次去重后的列表。
- **`native`、`pdf` 与摘要**：`native`/`pdf` 字段通常是 `Evidence` 节点 ID，摘要取该 Evidence 的 `sha256`。若字段直接给相对路径且传入 `--root`，才按磁盘文件实算摘要。`--root` 还用于核对 Evidence 记录的 `path` 实际字节摘要。
- **`references`**：该视图图面引出的图号+版次（页面交叉引用），保留原值；`uses`、`evidence`、`status` 原样保留。

## 判定口径

### 当前版次与历史

- 一个图号只有 1 个已登记版次 → 当前版次就是它，`history.state=UNKNOWN`、`history.order=[]`，除非另有历史证据。
- 同一图号出现多个已登记版次 → 必须由历史证据给出唯一先后链且链尾是已登记版次，才取链尾为当前版次；否则 `current_revision=UNKNOWN`，记 `AMBIGUOUS_CURRENT_REVISION`。
- 历史证据只能来自配置图同目录的可选 `drawing-history.tsv`（或 `--history` 指定）：

  ```tsv
  drawing	older	newer	evidence
  B01	N01	N02	src:path/to/registered-evidence.tsv
  ```

  每行 `evidence` 必须是图中已登记且带合法 `sha256`、非空 `path` 的 `Evidence` 节点 ID。每个图号的行必须连成唯一链；分叉、成环或出现多个端点记 `HISTORY_CONFLICT`，无效行记 `INVALID_HISTORY`。没有证据时一律写 `UNKNOWN`，不从旧引用、文件名、目录或审计文本推断先后或替代关系。

### 引用检查

每条 `references` 的 `(drawing, revision)` 对照被引图号的当前登记版次：

| 情况 | 状态 | 问题码 |
|---|---|---|
| 版次一致 | `OK` | — |
| 版次不同（旧版或未登记版次） | `STALE` | `STALE_REFERENCE` |
| 被引图号完全未登记 | `DANGLING` | `DANGLING_REFERENCE` |
| 被引图号当前版次未知 | `UNKNOWN` | `UNVERIFIED_REFERENCE` |

`STALE_REFERENCE` 详情写明原引用与被引图号当前版次，例如 `references B01 N01; current N02`。该比对是图号级全局登记视角，不按配置分别“找最新”；同一配置同时登记同一图号的两个版次另记 `CONFIG_MIXED_REVISION`。

### 摘要与冲突检查

- `model_sha256` 缺失 → `MISSING_DIGEST`；`native`/`pdf` 无可用摘要 → `MISSING_DIGEST`；摘要不是 64 位小写十六进制 → `INVALID_DIGEST`。
- 同一 `drawing`+`revision` 的 `native_sha256` 或 `pdf_sha256` 不一致 → `DRAWING_REVISION_CONFLICT`。同一图号/版次的不同视图可绑定不同模型摘要，不按此报冲突。
- 同一 `config`+`drawing`+`revision`+`view` 重复 → `DUPLICATE_VIEW`。
- 重复节点 ID → `DUPLICATE_NODE_ID`；缺 `drawing`/`revision`/`view`/`config`/`state`/`target`/`status`/`id` → `MISSING_FIELD`；非法引用条目 → `INVALID_REFERENCE`。
- 传入 `--root` 时核对 Evidence 文件：不存在 → `FILE_MISSING`；实算摘要与记录不符 → `FILE_SHA256_MISMATCH`；路径越界/不安全 → `UNSAFE_EVIDENCE_PATH`（路径为空/非法时按 `FILE_MISSING` 处理）。

以上全部为阻断项。登记册顶层 `blocking=true` 且 `issues` 非空时，检查/导出命令退出码为 **2**；无阻断退出 **0**。每图 `status` 在自身有问题或有非 `OK` 入边引用时为 `BLOCKED`，否则 `OK`；`issues` 字段只计本图作为来源或主体的记录。

## 输出文件

导出（输出目录必须尚不存在，不覆盖旧结果）：

```sh
python3 -B framework/tools/drawing_register.py <configuration-graph.json> <out_dir> [--root <项目根>] [--history <drawing-history.tsv>]
```

写出 4 个文件：

- `register.tsv`：每图一行。列：`drawing`、`current_revision`、`revisions`、`configurations`、`states`、`targets`、`model_sha256`、`native_sha256`、`pdf_sha256`、`records`、`views`、`outbound`、`inbound`、`history`、`issues`、`status`。
  - 列表用 `;` 分隔；`views` 为 `revision:config:view`；
  - `outbound` 为 `被引图号@版次[状态]`（重复计 `xN`）；
  - `inbound` 为 `来源图号(配置)/来源视图@来源版次->被引版次[状态]`；
  - `history` 为 `N01->N02`、`UNKNOWN` 或 `CONFLICT`；
  - 当前版次未知时，`native_sha256`/`pdf_sha256` 按 `版次=摘要` 分列，摘要冲突写 `CONFLICT`。
- `records.tsv`：每条 `DrawingLink` 一行，含 `id`、`drawing`、`revision`、`view`、`config`、`state`、`target`、`model_sha256`、`native`、`native_sha256`、`pdf`、`pdf_sha256`、`references`、`uses`、`evidence`、`status`、`reference_checks`。`uses` 以 `parameter|state|unit|datum|value` 逐项列出。
- `issues.tsv`：`code`、`drawing`、`revision`、`node`、`detail`，排序稳定。
- `register.json`：完整结构，含 `source`（图版次、图指纹、节点/链接计数、`root`、`history_file`）、`summary`、`records`、`drawings`（每图的 `revision_details`、`views`、`outbound`、`inbound`、`history`、`issues`、`status`）、`issues`、`blocking`。`note` 固定标注内部只读与 NO_TRANSFER。

## 查询入口

```sh
# 只检查，不写文件
python3 -B framework/tools/drawing_register.py --check <configuration-graph.json> [--root <项目根>]

# 查询单个图号：当前版次/视图/历史/出边入边引用/问题/状态
python3 -B framework/tools/drawing_register.py --drawing B01 <configuration-graph.json> [--root <项目根>]
python3 -B framework/tools/drawing_register.py --drawing B01 --json <configuration-graph.json>

# 回归
cd framework && python3 -B tests/test_drawing_register.py
```

`--check` 打印汇总行和 `issues.tsv` 同格式的问题行；`--drawing` 找不到图号时向 stderr 打印 `UNKNOWN_DRAWING` 并退出 2，找到时退出 0（即使该图被阻断，也如实打印阻断状态与问题）。输入、导出目录等错误退出 2。`--root` 相对路径按当前工作目录解析，通常从项目根运行并传 `--root .`。

## 真实数据核对（2026-12-23）

对 `outputs/r05q-config-20261223/当前/configuration-graph.json`（`R05Q-FIT23-DRAW`，140 节点）运行：

- 26 条 `DrawingLink` 归并为 10 个图号、26 个视图；共 9 条 `references`。
- 7 条引用与当前版次一致；2 条旧版引用；0 条悬空、0 条当前版次未知。
- 两处旧引用均指 `B01 N01`，而 `B01` 当前版次为 `N02`：
  - `view:B01_Z_N02:1`（`B01_Z N02`，`工程图视图1`）；
  - `view:S03-U_N01:1`（`S03-U N01`，`工程图视图1`）。
- `--root .` 核对 20 个原生/PDF 文件摘要，与图中 `Evidence` 记录及 `当前/页证.tsv` 一致，无 `FILE_*` 问题。
- 无历史证据表，10 个图号的历史均为 `UNKNOWN`；`B01` 自身视图无问题，但两条旧入边引用使它标为 `BLOCKED`。
- 导出结果在 `outputs/drawing-register-20261223/`，命令因 2 条阻断项退出 2（符合预期），全部 NO_TRANSFER。

## 限制

- 不建 PDM，不写 CAD/图纸/基线/原件，不新建或替换版本，不处理权限、签审、批准或放行。`CONFIRMED` 只是原图节点状态，不是工程批准。
- 只消费配置图的 `DrawingLink` 与 `Evidence` 记录，不打开 SOLIDWORKS/PDF，不读取图面文字，不证明几何、标注、视图绑定或实际文件版本正确；图上文字与实际引用的专项核验仍归 `drawing_gate`、`config_identity`、`revision_links`、`config_graph` 及人工阅图。
- “当前版次”是本登记册所见版次，不是供应商最新版或未来版；多版次时只接受显式证据链，不做时间、文件名或语义推断。
- 可选历史表只是本工具的证据入口，不是版本控制系统或签审记录；校验只到图内 `Evidence` 节点及其摘要，不自动验证历史声明的工程效力。
- 文件摘要核对只有显式传 `--root` 才实读；否则采用图中 Evidence 记录的摘要。`--root` 只算字节摘要，不判断图模内容是否合格。
- 不自动与其他图纸包、旧目录或未接入脚本同步；配置图、证据或引用变化后须对新图重新导出到新目录，不覆盖旧结果。
