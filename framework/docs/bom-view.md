# WF-001　BOM 视图派生与闭合核对

`bom_view.py` 从受控 `configuration-graph.json` 按 `Configuration` 派生 BOM 视图，并与图内现有 `BOMRow` 做闭合对照。产物全部属于内部核对、`NO_TRANSFER`；不改变配置图、配置计划、图纸、模型或基线，也不批准材料、重量口径或生产。

## 口径

- 输入只有 `configuration-graph.json`。证据文件散列、引用和对象状态仍由 `config_graph.py`、`config_completeness.py` 审计；本工具不替代它们。
- 每个 `Configuration` 单独成表，绝不跨配置合并或合计。
- `scope=assembly`：从同配置的 `AssemblyOccurrence` 按 `(target, state, model_sha256)` 分组，`qty = Σ quantity`。v1 schema 将 `quantity` 固定为 1；一个 occurrence 代表一个 BOM 计量单位，该单位可以是“件”“对”或“组”。取 `PartRevision.count_unit` 为单位，“对”仍按 1 个实例计，禁止自行乘 2 换算成“片”。
- `role=assembly_root` 的 `PartRevision` 是总装自身（本项目 `METAL_J`），不产生 BOM 行，也不重复计重。
- `scope=standalone` 的自由件/单件（本项目 B60 的 `S03` 自由圈）不产生装配 BOM 行，只在 `configurations` 和 `coverage` 单列，不并入 J，也不合计重量。
- 整机全册口径（项目台账 22 件号 / 83 实例）在当前配置图内没有对应 `Configuration`，标 `COVERAGE_UNKNOWN`；不把 J 的 15 实例与 B60 自由圈合并，不推算整机 BOM 或重量。

## 调用与产物

在 `inputs/rd-phase4-sw03-20261221/issue-focus/framework` 目录执行：

    python3 -B tools/bom_view.py <graph.json> <out_dir>

`<out_dir>` 不存在时创建；已存在时只覆盖下列同名产物：

| 文件 | 内容 |
|---|---|
| `bom-view.tsv` | 派生 BOM 行，13 列（见下） |
| `bom-view.json` | 完整视图：`graph`、`fields`、`rows`、`configurations`、`coverage`、`issues`、`summary`、`closed`、`exit_code` |
| `issues.tsv` | `code severity config part detail`；`severity` 为 `BLOCK` 或 `HOLD` |
| `coverage.tsv` | `scope status rows instances detail`；含 `COVERED`、`COVERED_STANDALONE`、`COVERAGE_UNKNOWN`、`BLOCKED` |

退出码：闭合且无 `BLOCK` 问题返回 0（允许保留 `UNKNOWN`/`HOLD`）；存在任何 `BLOCK` 问题、图不合格或读写失败返回非 0（当前为 2），终端逐条列出 `BLOCK` 问题。图解析/`config_schema` 校验失败时不写视图。

## 视图字段

| 字段 | 说明 |
|---|---|
| `row_id` | 有 `BOMRow` 时沿用其节点 ID（如 `bom:B01`）；无 `BOMRow` 时为 `bom-view:<config>:<part>`（同件多状态/模型组时追加状态与模型摘要） |
| `config` | `Configuration` ID |
| `part` | `target` 零件 ID；JSON 同时保留 `target` 字段 |
| `state` | 该行装配状态（来自 occurrence / `BOMRow` / `PartRevision`） |
| `qty` | 派生实例数：`Σ AssemblyOccurrence.quantity` |
| `unit` | 计量单位：取 `PartRevision.count_unit`；缺失时退回 `BOMRow.unit` 并记 `COUNT_UNIT_MISSING`；都无则记 `UNIT_UNKNOWN` |
| `material` | 材料原文；`UNKNOWN`/空/占位原样保留，不推断 |
| `mass_basis` | 质量基准原文；`UNKNOWN`/空/占位原样保留 |
| `unit_mass_kg`、`total_mass_kg` | 十进制 kg 字符串原文；空串保持空，不当 0，不凑数 |
| `status` | 视图状态：`CONFIRMED` / `HOLD` / `BLOCKED`（见下） |
| `evidence` | 来源节点 `evidence` 的并集（`PartRevision`、`BOMRow`、全部 occurrence）；TSV 以 `;` 分隔 |
| `issues` | 该行问题代码；TSV 以 `;` 分隔，完整说明见 `issues.tsv` 与 JSON `issues` |

JSON 行另含 `bom_row_id`、`bom_qty`、`bom_unit`、`occurrence_count`、`occurrence_ids`、`instances`、`model_sha256`。`configurations` 汇总每配置的行数、实例数、出现次数、闭合状态、`row_status`、未知字段计数及 standalone 单件清单；`coverage` 说明各口径覆盖；`summary` 汇总全局计数。

### 视图状态

- `CONFIRMED`：本配置内数量、单位、质量算式闭合；材料、单重、总重、质量基准均已知，且来源节点状态为 `CONFIRMED`/`DERIVED`。**仅表示本视图的账面闭合，不是材料、重量口径、工程或制造批准。**
- `HOLD`：闭合无冲突，但材料/质量/基准未知、缺少 `count_unit`、`PartRevision` 单重未知而 `BOMRow` 有值，或来源节点状态非 `CONFIRMED`/`DERIVED`。
- `BLOCKED`：存在任一闭合冲突（见下）。

## 闭合规则

1. **实例数量**：`qty = Σ quantity`，`quantity` 必须为正整数（v1 固定为 1）；`BOMRow.qty` 必须等于派生 `qty`，否则 `BOM_QTY_MISMATCH`。出现 `quantity != 1` 记 `OCCURRENCE_QUANTITY`（CLI 在读取 v1 图时也会先被 schema 拒绝）。
2. **计量单位**：`BOMRow.unit` 必须等于 `PartRevision.count_unit`，否则 `BOM_UNIT_MISMATCH`。v1 图没有显式换算字段，任何“6 对→6 片/12 件”的单位改写均阻断；不自动按 2 倍换算。
3. **单行质量算式**：`total_mass_kg == unit_mass_kg × qty` 用 `Decimal` 精确计算，容差 `0.000001 kg`（只用于账面换算，不是产品允差）；超出记 `BOM_LINE_MASS_MISMATCH`。只有单重或只有总重记 `MASS_LINE_INCOMPLETE`；非十进制/非正数或显式 0 记 `MASS_INVALID`（未知请留空串）。
4. **质量基准**：任一质量值非空而 `mass_basis` 为空/`UNKNOWN`/占位，记 `MASS_BASIS_MISSING`（阻断）。行与零件/配置基准不一致记 `BOM_MASS_BASIS_MISMATCH` / `MASS_BASIS_MISMATCH`。
5. **UNKNOWN 保留**：材料或质量为空/`UNKNOWN` 时，输出保持原值，不当 0、不参与求和、不使行变成 `CONFIRMED`；记 `MATERIAL_UNKNOWN` / `MASS_UNKNOWN` / `MASS_BASIS_UNKNOWN`（`HOLD`，不阻断退出码）。`Configuration.total_mass_kg` 非空时：非法记 `CONFIG_MASS_INVALID`，行质量未全知记 `CONFIG_TOTAL_MASS_UNPROVEN`，行质量全知但合计不等记 `CONFIG_MASS_MISMATCH`。
6. **与 `BOMRow` 闭合**：按同配置、同 `target`/`state`/`model_sha256` 一一对照。缺行 `BOM_ROW_MISSING`；重复 `BOM_ROW_DUPLICATE`；无实例的 BOM 行 `BOM_ROW_WITHOUT_OCCURRENCE`；无实例的零件 `MISSING_OCCURRENCE`；目标不在本配置 `BOM_TARGET_UNKNOWN` / `OCCURRENCE_TARGET_UNKNOWN`；总装自身被当成员 `ASSEMBLY_ROOT_AS_MEMBER`；状态/模型/材料不一致分别记 `BOM_STATE_MISMATCH`、`OCCURRENCE_STATE_MISMATCH`、`BOM_MODEL_MISMATCH`、`OCCURRENCE_MODEL_MISMATCH`、`BOM_MATERIAL_MISMATCH`；`BOMRow.unit_mass_kg` 与 `PartRevision.unit_mass_kg` 不等记 `BOM_UNIT_MASS_MISMATCH`。
7. **来源状态**：任一来源节点非 `CONFIRMED`/`DERIVED` 时行至多 `HOLD`，记 `SOURCE_STATUS_<状态>`（非阻断）。
8. **范围隔离**：`assembly_root` 不产生行；`standalone` 不产生 BOM 行；跨配置引用记 `INVALID_CONFIG`；图内没有对应 `Configuration` 的 J/B60 或整机口径记 `COVERAGE_UNKNOWN`。

## 不做 / 不能做

- 不写工程结论，不批准材料、密度、单重、总重、质量基准、加工或产品放行；不替代两轮审图、独立复核、干涉、密封、强度或工艺验证。
- 不把 `HOLD` 行合计成“配置总重”或“整机重量”，不对 `UNKNOWN` 做 0 值、密度或重量估算填充。
- 不做单位换算（对↔片/件）、不拆分组/对、不按 `BOMRow` 反推数量；没有显式换算依据就阻断。
- 不合并不同 `Configuration`/scope（J 金属试装 15 实例、B60 自由圈、整机 22 件号/83 实例）。
- 不读 CAD/STEP/PDF，不联网，不安装依赖，不启动 SOLIDWORKS；不写回配置图、配置计划、正式图纸、模型、基线或台账。
