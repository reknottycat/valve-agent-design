# valve-agent-design

**面向工业产品自主研发的 Agent 框架。** 从一个有验收要求的工程问题出发，找出适用的证据、可比较的方案和需要复核的下游对象。保留输入版本、计算条件和反例，让工程人员能判断哪些结论可以沿用，哪些应当重算。

[工业研发架构与数据来源](framework/docs/industrial-rd.md) · [研究计划](CURRENT_PLAN.md) · [通用研发底座](foundation/README.md) · [阀门案例](cases/README.md)

[阶段一收口 2026-12-29](docs/phase-1-closeout.md) · 已交付内容、版本记录与已知限制

第一项实际任务是 **DN200 止回截止阀的密封研究**。本仓库用这台阀验证流程，保留从图纸、设计计算到仿真与试验的依据。

[工程研发评测](benchmark/README.md) ｜ [如何衡量模型独立交付率与项目已核覆盖](benchmark/protocol.md)

---

**2026-12-14 · [当前计划](CURRENT_PLAN.md) ｜ [密封自主研究任务](framework/docs/dn200-seal-research.md) ｜ [升程筛选与研究决策](framework/evidence/formalgen-lift/2026-12-14/research-decision.md) ｜ [证据与复算](framework/evidence/formalgen-lift/2026-12-14/README.md)**

[方案筛查](framework/tools/research_options.py)比较三种密封构造。[第一轮联合复核与独立盲测](framework/docs/dn200-seal-research.md#7-第一轮联合复核)追查胶圈、阀盘、阀座和止挡之间的影响。仅胶圈分档不能排除金属提前接触，联合方案仍需同版测量。优先复用现有计算与验证工具，暂停全量手册提取。

升程与进口过渡段保留为流道子课题。50 mm 用于几何核查，55 mm 备用，57 mm 保留历史对照。离线研究迭代已推进到原生网格与本地原生求解（WH01 整阀两档 L4 网格/求解细度档研究观察；此处 L4/L5 指网格/求解细度档，不是 [research-boundary](framework/docs/research-boundary.md) 的 L1–L4 研究深度分级）。产品仍 HOLD：L5、实物、动态与真实胶料未证，正式审图 0/2，图样与验收判据不变。尚无有效整阀压降。C0 仅供追溯。[早期错误阀型、失败网格与归档恢复清单](framework/docs/rd-foundation/retired-mesh-evidence/README.md)。

## 目标产品

| 项 | 值 | 来源 |
|---|---|---|
| 图号 | **522-35.4179 СБ** | 图纸标题栏 |
| 品名 | Клапан невозвратно-запорный проходной фланцевый бронзовый | 图纸标题栏 |
| 中文 | 止回-截止 两用直通式 法兰 青铜阀 | 翻译 |
| 通径 | **ДУ 200** | 图纸标题栏 |
| 压力标记 | **Ру 6**；若按 kgf/cm² 解读则换算为 0.588399 MPa，产品设计/试验压力仍待确认 | 图纸标题栏；[研究口径](framework/evidence/physical-input-recovery/flow_study_plan_R1_original.json) |
| 连接 | 双法兰，按 ГОСТ 1536-76（船用） | 技术要求 п.10 |
| 结构 | 当前采用轴向升降研究模型；早期摆盘解释不作为本阀构建依据 | [姿态证据](framework/cad/p08-pose/README.md) |
| 整机质量 | 119.0 kg | 明细表 |

**工况**：基础型号海水 −2…+50 °C；仅 −02 变型另含 28% 氯化钙溶液 **−40…+50 °C**。当前选择无后缀基础型号；−02 的低温盐水工况不混入本轮材料或流动输入。

---

## 选择工程计算工具

进入新领域或现有方法无法满足计算要求时，先用[工程工具发现与比选](.agents/skills/engineering-tool-discovery/SKILL.md)核对可复用证据。计算密集任务优先检索 GPU 实现，按同条件误差和完整任务成本决定取舍。直接给出目标、工况和精度即可，无需指定软件名。

## 研发底座与研究技能

遇到没接触过的对象、行业、材料、标准、工具、机理或证据缺口，先读[工程研究技能](.agents/skills/engineering-research/SKILL.md)：先过研究闸，写清边界与任务来源，至少两轮检索、至少三条原理不同的候选路线择优，置信度不足再搜或保留未决项。

需要从零建立或补齐知识/本体底座时，读[知识库与本体构建技能](.agents/skills/knowledge-base-builder/SKILL.md)，按概念、映射、关系、指标、血缘和认证组织，并保留来源与置信度。

任务产生可复用知识时，写成任务级 `knowledge-delta.json`，按 [知识增量与受控晋升](framework/docs/rd-foundation/knowledge-promotion.md) 经 `validate_delta.py` → `promotion.py propose` → 独立/人工 `review` → `apply` 进入版本化共享快照；未核、HOLD、冲突和合成数据默认阻断。

通用研发底座架构、任务/迭代事件账本、环境能力/MCP 注册与模型路由见 [framework/docs/rd-foundation/README.md](framework/docs/rd-foundation/README.md)；可执行 schema、四个只读校验器、任务账本、环境注册、模型路由与合成夹具测试见 [framework/foundation/README.md](framework/foundation/README.md)。

## 目录结构

```
图纸/                     19 张原始图纸 JPG + 3 份 PDF（ИТШЛ 设计局资料）
valve_agent_bundle/       编排框架：43 任务 DAG、策略、schema、校验器
runs/20261006/C0/         早期原型工作产物（历史；旧CAD与可重做裁切见退役索引）
├─ T01/  资料入库与 SHA256 登记
├─ T02/  外形参数提取（含 OCR 与局部放大核验图）
├─ T03/  能力实测矩阵
├─ T06/  设计契约 design_contract.yaml
├─ T09/  结构候选与参数登记表
├─ T12/  参数化三维模型 + 几何校验
├─ T15/  解析计算
├─ T23/  CFD 流水线
├─ T24/  结构分析
├─ T40/  GA 包络 CAD
└─ 10_handoff/  交付报告
```

---

## 早期原型工具记录（不是当前本阀构建配置）

| 能力 | 工具 | 实测证据 |
|---|---|---|
| CAD | AutoCAD 2026 简体中文 25.1.60.0 | DXF → `accoreconsole` → DWG 往返成功 |
| 参数化 CAD | CadQuery 2.x（OpenCASCADE） | 6 零件 STEP/BREP，**导出往返体积误差 = 0** |
| CFD | OpenFOAM v2506 + Gmsh 4.12.1 | 网格 110,141 单元，checkMesh **Mesh OK** |
| FEA | CalculiX ccx 2.21 | 厚壁圆筒基准：**FE 2.8957 MPa vs Lame 解析解 2.827 MPa，偏差 2.43%** |
| OCR | PaddleOCR-VL-1.6 | 2 张扫描件解析 + 3–4× 局部放大复核 |

---

## 结论的证据等级

按方案的证据分级：

- **E0** 工具能运行
- **E1** 数值与公式自洽 ← **本仓库绝大多数结论在此级**
- **E2** 在可比物理数据范围内得到验证
- **E3** 本产品/同等样机的相关实测支持

**本仓库不构成实物合格证据，不构成制造放行依据。**

---

## 尚未解决（重要）

设计输入有三处硬缺口，未解决前**不得冻结产品设计或放行制造**；本次冻结的仅是研究输入和证据：

1. **青铜牌号** —— 图纸只写「бронзовый」，无正式选定牌号和材料证书。历史候选不能作为本型号批准用材；许用应力及适用温度仍需来源和选型确认。
2. **设计压力 / 试验压力未给** —— 仅有公称压力，公称压力 ≠ 设计压力，P-T 组合编不出来。
3. **内部几何与湿域资格未闭合** —— 当前是轴向升降研究模型，原件恢复不等于真实湿域认证；密封省略、压缩垫片基准、导向/装配间隙及两姿态再生仍待核对。早期摆盘/铰轴解释已退出本阀当前路线。

另有一处矛盾未解：图纸标题栏标「Ру 6」，而它自己引用的 ГОСТ 1536-76 压力档位里
只有「Ру 6,3」，没有「Ру 6」。该阀法兰尺寸（Ø295 / 螺栓圆 Ø264 / 12×Ø15）与标准吻合，
但压力等级的写法对不上，需要回原图或制造厂 ТУ 确认。

---

## 说明

图纸为 ИТШЛ（苏联设计局）资料，请勿另行转发原始图纸。
