# P1 阀座/阀盘几何实测报告 — A-03 验证

> **历史 C0 原型，不是当前阀型。** 倾斜摆盘/铰轴模型及其测量仅供历史反证，不是当前轴向升降研究或产品验收依据。旧 CAD 已移出当前树，原件可按[固定归档索引](../../../framework/docs/rd-foundation/retired-mesh-evidence/README.md)恢复。下文保留当时记录。


日期: 2026-11-23 | 方法: STEP AP214 文本解析（measure_seat.py，无 FreeCAD 环境下的直接实体提取）
数据来源: reknottycat/valve-agent-design @ consolidated-main,
`runs/20261006/C0/T12/out/assembly/{seat_ring_asm,disc_asm}.step`（gh api 单文件下载）

## 1. 关键发现：CAD 中不存在锥形阀座

两个零件的 STEP 文件中 **CONICAL_SURFACE（锥面）实体数量 = 0**，也没有 TOROIDAL/B_SPLINE_SURFACE。
表面类型统计（raw_surfaces.json）：

| 零件 | 锥面 | 圆柱面 | 平面 | 圆(边) |
|---|---|---|---|---|
| seat_ring_asm.step | **0** | 8 | 4 | 12 |
| disc_asm.step | **0** | 12 | 8 | 34 |

**结论：A-03 假设的"60° 阀座锥角"在该 CAD 模型中不存在。**
密封结构实际为**斜盘式（tilted-disc）平面密封**：倾斜阀盘的平面密封面压在环形阀座端面上。
这与 geometry_check.json 的 params 一致：`disc_inclination=45°`、`seat_width=8`、`seal_line_width=4`、
`pivot_offset_e=15` —— 这是一组**倾斜阀瓣截止止回阀**参数，不是锥座截止阀参数。

## 2. 实测几何要素

### seat_ring（阀座环）
| 要素 | 数值 | 位置/说明 |
|---|---|---|
| 流道内孔半径 | **100 mm**（D=200） | 圆柱面 id418/1055，轴向=X（bore 轴向），**与 DN200 吻合** |
| 外圆半径 | 116 mm | 圆柱面 id55/696 |
| 端面 | x=137 与 x=163 | 法线均沿 X，环面宽 26 mm（安装/密封功能面） |
| 阀座端面宽 | 环面 100→116 mm 径向 | 有效密封线宽按 params seal_line_width=4 mm（CAD 面宽 26 mm 含支撑） |

### disc（阀盘）
| 要素 | 数值 | 说明 |
|---|---|---|
| 外缘半径 | 120 mm | 圆柱面 id32 |
| 密封边缘半径 | **104 mm** | 圆柱面 id602/662；对应倾斜圆边 id596/898（r=104） |
| 轮毂/枢轴孔 | r=38、r=15、r=6 | 与 pivot_offset_e=15 的枢轴结构一致 |
| 倾斜密封边 | 轴线与 bore 轴夹角 10.223°/8.801° 的圆边 | 45° 斜盘在正视图中的投影特征边 |

### 交叉验证
- 阀座内孔 D200 ↔ 阀盘密封边 r104（D208）：盘直径比座孔大 8 mm（208 > 200），
  需斜置 45° 才能入座 —— **与 disc_inclination=45° 自洽**（斜置时投影弦长减小， oversized disc 是斜盘阀的标准设计）。
- 密封接触线估算直径 ≈ **200–208 mm**，即密封线落在 DN200 流道上。✓

## 3. 无法测得的量（诚实声明）

| 量 | 状态 | 原因 |
|---|---|---|
| 阀座锥角 | **不适用**（模型中无锥面） | A-03 原假设形式与实际设计不符 |
| 阀盘升程（lift） | **无法从静态 STEP 提取** | STEP 只有关闭位几何，无开启位/运动学数据；geometry_check.json 也无 lift 字段。升程需原图纸或运动学模型确认 |
| 密封比压 | 未计算 | 需密封面实际接触宽度（4 mm 线密封 vs 面密封）与关闭力，超出本次范围 |

## 4. A-03 处置建议

**建议：修订假设而非简单解除 HOLD。**

- ❌ 原假设"60° 阀座锥角"——与 CAD 不符，应**废除**该表述；
- ✅ 改为："斜盘式平面密封：阀盘倾斜 45°（CAD 参数 disc_inclination），密封线直径 ≈200–208 mm，
  密封线宽 4 mm（CAD 参数），枢轴偏置 e=15 mm" —— 这些全部有 CAD 实测/参数佐证，可解除该部分 HOLD；
- ⏳ "升程 = 0.25×DN = 50 mm" —— **维持 HOLD**：静态几何无法验证，需要原制造图纸的运动学尺寸或开启位模型。

### ASSUMPTIONS.md A-03 更新草稿

> ### 3. 内部几何（2026-11-23 修订，依据 P1 CAD 实测）
> - **已验证**：斜盘式平面密封结构（非锥形阀座）；阀盘倾斜 45°；密封线直径 ≈200–208 mm（DN200 吻合）；
>   密封线宽 4 mm；枢轴偏置 15 mm。来源：seat_ring/disc STEP 实测 + geometry_check.json 参数。
> - **仍待验证（HOLD 项）**：阀盘升程（原假设 0.25×DN=50 mm）——静态 CAD 无法验证，
>   需原图纸运动学尺寸确认；原"60° 锥角"假设已废除。

## 5. 产出文件

- `measure_seat.py` — STEP 实体提取脚本（可复现）
- `raw_surfaces.json` — 全部圆柱/平面/圆实体原始数据
- `seat_measurements.json` — 结构化测量结果（本报告的机器可读版，已更新）
- `seat_ring_asm.step` / `disc_asm.step` — 输入文件（本地副本）
