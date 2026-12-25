# R05Q 案例发布包（公开仓库用）· 2026-12-25

**议题**：R05Q / BS01 密封圈批处理与原生自动网格复用（#26）、整阀热分析门禁与设计试算（WH23–WH29）、配置门禁补齐（#39 / #44–#48）  
**性质**：通用方法研究与设计试算资料包；不是产品验收、放行、图纸批准或签审依据。  
**固定边界**：27 HOLD / NO_TRANSFER；审图 0/2；不签审；不传 Q15/Q16；不改图纸、模型、产品台账、冻结快照和工程结论。

本包只收集可公开脱敏的文本、TSV、日志和复核脚本；**不含**原始图纸、受控原件、模型/网格大二进制、求解输入输出大文件（CWR、NPZ、INP、DAT 等）。每个结果表行都带来源路径与来源 SHA256；关键数字与既有已核报告逐项对应，来源见文中引用及 `结果表/`。

---

## 1. 案例背景、对象与条件

### 1.1 对象
- **BS01 密封圈 15° 双侧对称扇区**，轴心 (300, 0) mm；母件 `S03_B60.SLDPRT`，SHA256 `f8faf2ed9e2731d22b9ae93fc956630726acf7a887ce1ac25fd3f7c2f4fd87db`。
- **结构 A / B**：A 自由唇厚 4.53 mm、托阶 4.50 mm；B 自由唇厚 4.54 mm、托阶 4.50 mm。
- **材料 M1 / M2**：各向同性线弹性参考材（非实物胶料牌号）：M1 `E=1.0 MPa`，M2 `E=1.065 MPa`；`ν=0.49`，`ρ=1020 kg/m³`。
- **边界**：背面 z=26 mm 锁 `ux=uy=0`、`uz=−0.15 mm`；全唇给轴移（A −0.12 mm / B −0.11 mm，`ux/uy` 自由）；无摩擦刚壁平面 z=12.30 mm；座面 z=12.35 mm（初始隙 0.05 mm，主带压入 0.10 mm）；两侧径向对称；15° 周期扇区 ×24 得整圈。
- **原生环境**：SOLIDWORKS Simulation 2026 SP0（Revision 34.0.0，COSMOS 接口 891107，Simulation Premium Package），FFEPlus，AL 节点-面接触；Windows 原生。
- **外部环境**：CalculiX 2.24（SPOOLES 直接求解器，单线程），复用冻结的 SOLIDWORKS C3D10 网格；Gmsh 5.0.0 为对照/重建工具（本批 Gmsh 路线未执行）。

来源：`outputs/r05q-issue26-engineer-final-20261225/README.md`、`outputs/r05q-batch03-mesh-20261225/README.md`、`outputs/r05q-batch04-external-20261225/README.md`。

### 1.2 整阀热分析对象（WH23–WH29）
- **WH23**：MC02/D50 同版主传热链的简化三维模型（Gmsh 5.0.0 + CalculiX 2.24），15 分区、30,684 节点、126,474 C3D4；**不是 SOLIDWORKS 网格或解**。
- **WH24**：S05 原网格等温解核读（20,556 节点、12,008 单元）。
- **WH25–WH28**：整阀 R09/R10 物理门禁、all_k 研究候选回填、solid_h_p / installed_exchange 缺口核收；物理分支保持 BLOCKED。
- **WH29**：整阀三维设计温度场（R09 design）与设计热应力（R10 design），23 角色/84 实例；简化几何，**DESIGN_ONLY**，不是原生整阀装配 `M96_D50_MC02.SLDASM`。

来源：`outputs/r05q-whole23-openthermal-20261224/复核说明.md`、`outputs/r05q-whole24-20261224/复核说明.md`、`outputs/r05q-whole25-20261224/复核说明.md`、`outputs/r05q-whole29-thermal-design-20261224/复核说明.md`。

### 1.3 配置门禁对象（#39 / #44–#48）
- 基线配置图 `R05Q-FIT23-DRAW`：140 节点，SHA256 `2f441862c2d85b9eeb1c1c7a3892da156f39d512e9fb96f9c8f4f8e690cd293a`。
- 合并候选 `R05Q-GAPFILL-MERGED-20261225`：147 节点；仅合并材料字段与质量字段/证据，装态/问题/依赖保持基线。
- 基线文本/证据与原生图纸原件不由本包分发；本包引用既有已核报告路径与 SHA。

来源：`outputs/r05q-gapfill-merged-20261225/README.md`。

---

## 2. 实验与数据来源

| 批次/卷 | 内容 | 主要文件/来源 |
|---|---|---|
| batch01 | A 结构冷开 A1/A2 + 同受控会话暖算 A1/A2；B 结构暖算 B1/B2；7 次 rc24 中断记录 | `outputs/r05q-batch01-20261223/` |
| batch02 | B 结构 B1/B2 单开冷解补齐；USER_NOT_IDLE 与冻结脚本错误重试记录 | `outputs/r05q-batch02-20261225/` |
| batch03 | B 结构曲率自动网格（5060/3129）；Abaqus/Nastran 导出与许可实测；复用判定 | `outputs/r05q-batch03-mesh-20261225/` |
| batch04 | B 结构 M1/M2 外部 CalculiX 7 案（含灵敏度）；回原生离线复核闭环；选型评分 | `outputs/r05q-batch04-external-20261225/` |
| batch05 | #26 只读收口：三路径耗时/质量、四条验收、限制表、选型与使用边界、哈希链 | `outputs/r05q-batch05-summary-20261225/` |
| WH23–WH29 | 整阀热分析：开源试算、S05 等温、门禁、all_k 回填、缺口核收、设计热分析 | `outputs/r05q-whole23-openthermal-20261224/` 至 `outputs/r05q-whole29-thermal-design-20261224/` |
| gapfill #39/#44–#48 | 配置门禁材料/质量/装态补齐、合并候选、旧引文核对 | `outputs/r05q-gapfill-material-20261225/`、`...-mass-...`、`...-state-...`、`...-merged-...`、`...-fix4-...` |
| 框架修复 | #39 信封分派与输出防覆盖；FIX-42 设计/物理分层 | `outputs/architecture-fix-39/`、`outputs/architecture-fix-39-r3/`、`outputs/framework-fix-42-design-physical-20261224/` |

---

## 3. 结果与结论（工程师先看）

### 3.1 原生 8 案与三路径（#26）

**原生 8/8 案全部有解**：A/B 两种结构 × M1/M2 两种材料，冷开 4 案 + 同会话暖算 4 案。冷/暖同案逐点差均为 **0.0**。

| 案 | 路径 | 网格节点/单元 | 座力 N | 托唇 N | 背反力 N | APE% |
|---|---|---|---:|---:|---:|---:|
| A1 (M1) | 冷开 | 4528/2764 | 80.385349039 | 102.195903225 | −182.581205881 | 7.87096 |
| A2 (M2) | 冷开 | 4528/2764 | 85.610396727 | 108.838637413 | −194.448983426 | 7.87096 |
| B1 (M1) | 冷开 | 4522/2762 | 80.342777655 | 136.330843706 | −216.673642310 | 10.08890 |
| B2 (M2) | 冷开 | 4522/2762 | 85.565058203 | 145.192349110 | −230.757428194 | 10.08890 |
| A1/A2 | 暖算 | 4528/2764 | 同冷开 | 同冷开 | 同冷开 | 7.87096 |
| B1/B2 | 暖算 | 4522/2762 | 同冷开 | 同冷开 | 同冷开 | 10.08890 |

来源：`outputs/r05q-batch05-summary-20261225/02-三路径质量对照.tsv`、`outputs/r05q-issue26-engineer-final-20261225/README.md`；逐行来源 SHA 见 `结果表/01-八案与三路径质量.tsv`。

**三路径实测（口径不完全一致，不报统一提速倍数）**：

| 路径 | 口径 | 实测 | 说明 |
|---|---|---:|---|
| P1 每案冷开 | A1/A2（batch01）+ B1/B2（batch02）阶段合计 | **54.6379 s**（A1 12.6645、A2 20.7477、B1 10.4665、B2 10.7592） | 官方 DONE/总计时相加 54.6393 s；跨两批、B1 close 未单列、A/B 几何网格不同；不含 7 次 batch01 中断与 4 次 batch02 aborted |
| P2 同受控会话多研究 | A/B 各一个受控会话，4 案 | **47.5338 s**（A 23.9513、B 23.5825） | 换材增量约 3.1–3.2 s；缓存/会话状态与冷开不同；与 P1 对应案逐点 0 差 |
| P3 外部筛选→回原生复核 | B 几何 M1/M2 最小闭环 | 单案 M1 **6.6933 s**、M2 **6.6607 s**；最小闭环 **13.7248 s** | 外部单案=输入生成+求解；闭环含 7 案共享解析 0.078009 s 与冻结原生离线复核 0.292827 s；非新原生求解 |

来源：`outputs/r05q-batch05-summary-20261225/01-三路径耗时对照.tsv`、`README.md`；逐行来源 SHA 见 `结果表/02-三路径耗时.tsv`。

**曲率自动网格（B 结构 M1）**：
- 5060 节点 / 3129 单元（相对标准 2.4 mm 网格 4522/2762 增 **+11.90% / +13.29%**）；最大长宽比 2.875（基准 3.934）；APE 9.89187%。
- 座力 **79.918738946017 N**，较基准 B1 低 **0.5278%**；托唇 136.796394965553 N（+0.3415%）；活动接触点 269（基准 238）。
- 偏差：请求 `MinElementSize=0.6 mm`，网格后回读 `0.00012 m`（0.12 mm，与 Tolerance 相同）；不能确认 0.6 mm 按请求生效，保留为 UNKNOWN（见 4.3）。
- 导出：Abaqus 调用挂起 >7 min，仅 12 个 COSMOS 中间文件、0 个 `.INP`；Nastran 返回 0 但 DAT 仅 603 B/22 行骨架，无 GRID/CTETRA/载荷/约束；许可实测 `SOLIDWORKS Simulation 2026 SP0 / Simulation Premium Package`；导出可用性 **UNKNOWN**。

来源：`outputs/r05q-batch03-mesh-20261225/README.md`、`02-一案对比.tsv`、`04-许可实测.tsv`、`08-仍UNKNOWN.tsv`；逐行见 `结果表/03-曲率网格.tsv`。

**外部 CalculiX 2.24 对照（B 几何）**：
- 7 个外部算例全部 rc=0、`Job finished`、12 增量；M1/M2 主案求解 6.6285/6.5966 s，输入生成 0.0647/0.0641 s。
- 同网格 M1：b03 **+0.2735%**（80.137320 vs 79.918738946 N），b02 **+0.3687%**；跨网格 M1/M2 对冷开基准均 **−0.2557%**。
- 灵敏度：M2 固定 K −0.3011%；K8/K32 −0.4233% / +0.6256%；NLGEOM −1.7558%。
- 同网格位移场 RMS **0.119469 μm**、最大 **0.839725 μm**；接触面积 304.1475 mm² vs 初始网格 301.6956 mm²（+0.813%），位形重算 304.2519 mm²（−0.034%），不是几何/边界错误。
- 选型：**S1 外部快速筛选（90.1 分，置信 85）+ S3 原生正式复核/签审参照（86.5 分，置信 98）** 组合；S2 64.0/45（Gmsh 未实测备用）、S4 43.0/15（导出阻塞）、S5 77.5/95（维持 HOLD 退路）。
- 四条验收：**C1 部分满足、C2 部分满足、C3 部分满足、C4 满足**；未满足项集中在口径不齐与 batch03/04 固有 UNKNOWN，不报统一提速倍数。

来源：`outputs/r05q-batch04-external-20261225/README.md`、`02-外部-原生对照.tsv`、`07-选型建议.tsv`；`outputs/r05q-batch05-summary-20261225/README.md`、`03-四条验收映射.tsv`；逐行见 `结果表/04-外部CalculiX对照.tsv`、`05-外部选型建议.tsv`、`06-四条验收映射.tsv`。

### 3.2 整阀热分析 WH23–WH29

**WH23（开源热分析试算，HOLD / NO_TRANSFER）**
- 15 分区、30,684 节点、126,474 C3D4、32 个稳态算例；最大能量残差 **0.0101 W**（16 组基础对照最大 0.0099 W，口径见原报告）。
- HT01-N 体均温度：B01 **47.89**、C02 **47.23**、C01 主体 **46.93**、桥顶 **38.12**、T02 基座 **37.60**、T02 六方 **37.27**、T03 **36.79**、T04 **37.26** ℃；水侧膜面 49.32（B01）/47.66（C01）℃；水侧入热 **190.48 W**（B01 108.53、C01 81.95），空气侧 190.47 W。
- R10 子模型：C01 von Mises 最大 **5.8817 MPa**、P99 3.3795 MPa、中位 1.9585 MPa；粗网格峰值 5.225 MPa，峰值随网格增大未收敛，不是 R10 验收。

来源：`outputs/r05q-whole23-openthermal-20261224/复核说明.md`、`结果/热应力_R10.tsv`。

**WH24（S05 等温核读）**
- 原网格隔离副本：20,556 节点 / 12,008 单元，`RunAnalysis rc=0`，T=**323.1499938964844 K**；max|∇T|=**4.986e-7 K/m**、max|q|=**6.233e-6 W/m²**（数值零）；未启动整阀 R09/R10。

来源：`outputs/r05q-whole24-20261224/复核说明.md`。

**WH25（整阀热场与热应力门禁）**
- 原装核查 `ORIGINAL_STUDIES 0`；96 张材料卡中 86 张 `KX=0.0`、10 张无卡；WF 物理分支 `all_k` / `solid_h_p` / `installed_exchange` / `solid_nodes_Q` 均 MISSING，状态 **BLOCKED**；20 份 CWR 仅 S05 等温 2、S03 结构 16、C01 结构 2，无整阀 R09/R10；保持 UNKNOWN/HOLD。

来源：`outputs/r05q-whole25-20261224/复核说明.md`。

**WH26（门禁准备与 T0 敏感性）**
- 96 例/25 种参与名单；125 对几何相接基线（79/16/1 件，103/22/0 对）；20 处×2 点×3 级共 120 行局部网格矩阵；13 项接触/网格核对、8 条能量判据、17 项门禁、9 项缺口。
- 径向零交点 T0 **48.26657399–51.94345027 ℃**，斜率 **−0.190918831 μm/K**，T0=50 ℃ 令 **112/160** 案径向热差反向；单轴 7 点×160 案零交点 30.77520458–49.42886596 ℃。物理分支仍 BLOCKED，R09/R10 未启动。

来源：`outputs/r05q-whole26-thermal-gate-20261224/复核说明.md`、`复算/复核结果.txt`。

**WH27 / WH28（all_k 回填与缺口核收）**
- all_k：16/25 角色、81/96 实例、104 行 k(T)，4 个公开一手来源；9/25 角色、15/96 实例 MISSING/HOLD；全部为研究候选，**不是 MEASURED**、不是受控材料卡。
- solid_h_p：实机可填 0/29；13 个 DESIGN_ONLY 设计对照候选、16 个 HOLD；X2 禁止赋 h。
- installed_exchange：10/10 界面族全部 UNKNOWN/HOLD，实机可填 0；覆盖 25 角色 96 实例。
- WF 回读：design DESIGN_ONLY；physical BLOCKED；all_k=MEASUREMENT_REQUIRED；solid_h_p / installed_exchange / solid_nodes_Q 均 MISSING；等待路线决定。

来源：`outputs/r05q-whole27-allk-20261224/复核说明.md`、`outputs/r05q-whole28-gap-basis-20261224/复核说明.md`。

**WH29（整阀设计热分析，DESIGN_ONLY）**
- 模型/网格：23 角色/84 实例；L0 **60,811 节点 / 270,661 C3D4 / 90 区域 / 18 边界组**；未建 F07×6、WP×6（2 角色/12 实例）；简化几何，非原生装配。
- 能量：qin=**190.76 W**，qout=**190.76 W**（空气 112.97 W + 辐射 77.79 W），残差 **−0.0047 W**（相对 2.44e-5；E01 阈值 0.1908 W）；全局温度 **21.46–50.00 ℃**。
- 角色均温：B01 **49.42**、C02 **48.40**、E01 **49.61**、T01 **49.80**、C03 **47.42**；C01 桥顶 **33.58**、T02 基座 **32.44**、T03 **30.87**、T04 **32.04**、T05a **32.14**；T06 **21.97**；T07a/T07b **41.96 / 43.21** ℃。
- R10：T0=20 ℃ 时 vm_max **60.15 MPa**、u_max **267.3 μm**；T0=50 ℃ 时 **34.72 MPa**、**69.3 μm**；等温对照 T0=20/50 均为 0；T0 使径向位移符号反转。
- 门禁：E01 **15/15 通过**（仅边界膜/辐射积分闭合；主算例最大 |resid| 0.0179 W）；E02/E06 **未通过/未独立核验**（区域面热流净残差 **+38.84 W**、绝对值和 58.50 W；B01 +29.0 W、C01body +13.7 W 为主）；E03/E04 未独立核验/不适用；E05 15/15 通过；E07 基本通过（薄层 **0.11–0.41 K 过冲**）；E08/Q11 **120/120 设计值**（最大 ΔT 0.086 K，Δvm 1.557/1.895 MPa，未证网格无关）。
- WF：design exit **0 / DESIGN_ONLY**；physical exit **2 / BLOCKED**；25 design + 4 physical plan；96 假设行；25 次求解（15 热 + 10 静力）。全部结果仅设计参考，**不是物理验收、图纸批准、签审或制造依据**。

来源：`outputs/r05q-whole29-thermal-design-20261224/复核说明.md`、`结果/R10_T0对照.tsv`、`结果/门禁实际状态.tsv`、`复算/复核结果.txt`；关键行见 `结果表/09-wh23-29-整阀热分析.tsv`。

### 3.3 配置门禁 #39 / #44–#48
- **#39 合并候选**：147 节点（基线 140 + 7 Evidence 并集）；`configuration-graph.json` SHA256 `59c9599ed773be550abfc55ca9a71d93f3a22e5de6306d7b6717755004257a92`；`configuration-plan.tsv` SHA256 `76aa380cf889ab44a03cd6832067d723577f6b983899ba69a4a00ae37ff35c02`。
- **诊断 59→15**：清除 44 条（11 `UNRESOLVED_FIELD` material + 14 `MASS_BASIS_UNKNOWN` + 19 `MASS_UNKNOWN`）；保留 11 `SOURCE_BLOCKED` + 2 `DRAWING_REFERENCE_REVISION` + 2 `PLAN_DRIFT`；0 新增；`config-check` 退出 2 属预期。
- **#44 材料**：59→48，146 节点，清除 11 条 material（6 PartRevision + 5 BOMRow）；材料均为设计试选、未批准 / HOLD。
- **#45 质量**：59→26，146 节点，清除 33 条 `MASS_*`；J 合计 **77.074136312897 kg**、B60 **0.127078143609 kg**；设计试算，密度随试选，**非实测、非受控、非整阀重量**；J 与 B60 不可相加当整阀。
- **#46 装态**：59→59，11 项保留 HOLD（5 issue + 6 check），0 节点改动；现有同版证据不足，不把自由态当整装。
- **#47/#48 fix4**：诊断 15→15、4 条保留；`view:B01_Z_N02:1` notes 第 71 行与 `view:S03-U_N01:1` notes 第 84 行仍引用 `B01_N01`，而当前受控 B01 为 `B01_N02`；独立 nativeset 副本 SHA `c8dd2ff0…` / `15501eb2…` 与读回一致；不硬改，保留待核缺件。
- **架构修复**：`architecture-fix-39` 实现信封分派（v1 三图 140/149/205 节点 exit 0 `NOT_APPLICABLE`；rd 两图 220/19 节点 `APPLICABLE + OK`；fail-closed 反例）；`architecture-fix-39-r3` 修复 new-parent hardlink 覆盖，测试 **49/49 OK**；FIX-42 修复设计/物理混层，测试 **23/23**，WH27/WH28 重放 `design 0 / DESIGN_ONLY`、`physical 2 / BLOCKED`、`coverage=absent`。

来源：`outputs/r05q-gapfill-merged-20261225/README.md`、`outputs/r05q-gapfill-material-20261225/README.md`、`outputs/r05q-gapfill-mass-20261225/README.md`、`outputs/r05q-gapfill-state-20261225/README.md`、`outputs/r05q-gapfill-fix4-20261225/README.md`、`outputs/architecture-fix-39/README.md`、`outputs/architecture-fix-39-r3/README.md`、`outputs/framework-fix-42-design-physical-20261224/交付说明.md`；逐行见 `结果表/10-gapfill-39与框架修复.tsv`。

---

## 4. 设计试算、数值结果与物理实证的边界

| 类别 | 本包中的对象 | 可以怎样用 | 不可以怎样用 |
|---|---|---|---|
| **数值方法结果（可复算）** | batch01–05 原生/外部求解结果 | 方法比较、误差/耗时/追溯研究、复算冻结结果 | 不是产品验收、放行、签审依据；不可外推到其他构型/材料/工况 |
| **DESIGN_ONLY 设计试算** | WH23 简化热试算、WH29 R09/R10 design、WH29 敏感性/热点、gapfill 材料/质量试选 | 设计参考、敏感性/趋势、恢复条件识别 | 不得写成 MEASURED、受控材料卡、物理门禁通过、整阀重量或制造依据 |
| **研究候选** | WH27/WH28 all_k 公开一手 k(T)、solid_h_p 设计对照 | 明确标注来源/限制的候选输入 | 不是同炉批/同供态受控材料卡；不得写入物理分支或当实测 |
| **MEASURED / 物理实证** | 本包**没有**产品实测数据；WH24 仅为 S05 等温数值核读 | 只能引用为数值验证 | 不得把研究候选、设计试算或简化模型说成 MEASURED |
| **HOLD / BLOCKED** | WH25–WH29 物理分支；27 HOLD；审图 0/2；gapfill HOLD | 保留缺口、恢复条件、待核项 | 不得签审、放行、传 Q15/Q16；不得把 PASS 当作门禁/验收通过 |

**固定结论**：27 HOLD / NO_TRANSFER；审图 0/2；不签审；不传 Q15/Q16；物理分支 BLOCKED；`all_k=MEASUREMENT_REQUIRED`，`solid_h_p` / `installed_exchange` / `solid_nodes_Q` 均 MISSING。任何“PASS/exit 0”只表示对应离线核对或设计分支声明一致，不表示物理门禁、产品验收或放行。

---

## 5. 踩坑、失败与限制（摘要）

完整逐项记录（现象、根因、处置、恢复/验收条件、来源路径与 SHA256）见 `踩坑与失败/踩坑与失败记录.tsv` 和 `.md`；关键日志节选见 `脱敏日志/`。

1. **P01 batch01 rc24**：7 案 `SOLVE_RC 24`/AssertionError，均发生在上一已解文档关闭、文档数回到 0 后新开再求解；机制未最终确认；batch01 保留 6/8 + 7 中断，batch02 用同一存活进程保持既有文档常开，B1/B2 冷解成功。
2. **P02 batch02 `USER_NOT_IDLE`**：b201/b203/b205 在 35 s 内未达 15 s 空闲阈值，未建件/未求解；未绕过守卫，条件满足后重试。
3. **P03 batch02 冻结脚本错误**：b202 `NameError: name '_bi' is not defined`，未 RunAnalysis，自有副本清洁关闭；修正导入后才测 B1/B2。
4. **P04 batch03 Abaqus 导出挂起**：m301 调用未返回 >7 min，cos2abq.exe PID 45852、12 个中间文件、0 个 `.INP`；确认无写入/求解后按精确 PID 回收，SOLIDWORKS 存活；未重试；导出可用性 UNKNOWN。
5. **P05 batch03 Nastran 空壳**：m306/m307 返回 0（约 0.21/0.09 s），但重开 `MeshState=0`，DAT 603 B/22 行骨架，无 GRID/CTETRA/载荷/约束；不能当完整导出。
6. **P06 `MinElementSize` 回读偏差**：请求 0.6 mm，网格后回读 0.00012 m（0.12 mm，与 Tolerance 相同）；曲率网格生效不等于最小尺寸按请求生效；保留 U01/L01。
7. **P07 fresh-parent hardlink 覆盖风险（已修）**：`validate_all.py --out` 在新父目录场景可能覆盖输入图；r3 早拒 + mkdir 后复查 + 非截断 open + dev/ino 比较；49/49 tests；`new-parent-hardlink` exit 2、stdout 空、原图不变；`new-parent-distinct` exit 0 正常写报告。
8. **P08 设计试算与实物实证混层（FIX-42）**：`post_solve` 不能改判 plan 行；内置 post-solve 名单不能吞 design 行；coverage 错误只阻断 design；23/23 tests；WH27/WH28 重放见上。
9. **P09 v1 与 rd-foundation schema 不兼容（#39）**：`validate_all.py` 先识别顶层信封再分派；v1 图 exit 0 仅表示 `NOT_APPLICABLE`，不是校验通过；要求通过须 `APPLICABLE + OK`；双信封/无信封/未知 schema/字段不符 fail-closed。
10. **P10 2 处旧图纸注释引用（#48）**：两视图 notes 仍写 `B01_N01`，当前受控 `B01_N02`；真实待核缺件，不硬改；恢复须改原生图纸并重导出、核 SHA 与引用后另建修订。

**其他主要限制**：Abaqus/Nastran 研究导出不可用；曲率网格下 M2 同网格实测缺失；Gmsh 路线未执行；外部仅覆盖 B 几何；AL 接触内部参数/局部压力分布不可恢复；`MinElementSize` 未证实；无第二档网格收敛；WH29 几何简化、F07/WP 未建模、E02/E03/E04/E06 未通过/未核；WH physical 分支缺 all_k 同批实测、solid_h_p、installed_exchange、solid_nodes_Q；配置门禁仍保留 15 条阻断；材料/质量均为设计试选/试算 HOLD。详见 `结果表/07-限制表.tsv` 与 `结果表/09-wh23-29-整阀热分析.tsv`。

---

## 6. 恢复条件（摘要）

- **batch01 rc24 / batch02 失败**：保留相同初始条件、应用/插件初载、失败/资源恢复与实际端到端耗时；共享锁/资源守卫/空闲桌面检查通过且 `wait_user_idle` 达阈值；冻结/诊断脚本先自检；有新观测或确认修复后才单独测案；不得把固定对照补固定案；不得循环重跑。
- **导出口**：仅在交互台/官方支持/日志诊断下重试；验收需完整 INP/DAT（节点、单元、载荷、约束/接触语义可核对）；当前导出可用性 UNKNOWN，Abaqus 未重试，Nastran 需先在活会话确认 `MeshState=1`。
- **`MinElementSize`**：后续做设置×回读×网格对照，或按 SOLIDWORKS 文档/支持核实 API 单位与覆盖规则；核实前不用于定量解释。
- **WH 物理分支**：需补同批/同供态实测 all_k、solid_h_p、installed_exchange、同版 25 种 96 例整阀模型与节点热流 `solid_nodes_Q`，以及 R08 预紧/接触/约束、同版几何/网格；E02/E03/E04/E06 需原生节点热流/接触两侧 Q/守恒后处理并重核；物理分支重开后才可能改变 R09/R10 状态。
- **gapfill**：材料需同炉/同供态/受控来源与试验；质量需受控密度/实测单重/整机明细与正式口径批准；装态 11 项需同版夹持态/实测/配组证据；#48 两处旧引文需改原生图纸并重新导出；#39 已修但隔离补丁未写 live（主线合并时按流程处理）。
- **产品层面**：本包不改变 27 HOLD / NO_TRANSFER、审图 0/2、不签审、不传 Q15/Q16；任何恢复均另立任务/修订并重新核验，不自动刷新旧基线。

---

## 7. 复核命令

在项目根目录执行（本包内命令在包根执行）：

```sh
# 1) 本发布包：清单/哈希/脱敏扫描/关键内容自检（无需网络）
python3 -I 复核/verify.py

# 2) 标准 SHA256 清单复核（macOS 用 shasum；Linux 可用 sha256sum -c SHA256SUMS）
shasum -a 256 -c SHA256SUMS

# 3) 源批次复核（项目根目录；batch01–05 各自 verify；batch05 会只读复跑 batch01–04）
python3 -IB outputs/r05q-batch01-20261223/复核/verify.py
python3 -IB outputs/r05q-batch02-20261225/复核/verify.py
python3 -IB outputs/r05q-batch03-mesh-20261225/复核/verify.py
python3 -IB outputs/r05q-batch04-external-20261225/复核/verify.py
python3 -IB outputs/r05q-batch05-summary-20261225/复核/verify.py

# 4) 整阀热分析卷复核（项目根目录）
python3 -IB outputs/r05q-whole23-openthermal-20261224/复算/核对.py
python3 -IB outputs/r05q-whole24-20261224/复算/核对.py
python3 -IB outputs/r05q-whole25-20261224/复算/核对.py
python3 -IB outputs/r05q-whole26-thermal-gate-20261224/复算/核对.py
python3 -IB outputs/r05q-whole27-allk-20261224/复算/核对.py
python3 -IB outputs/r05q-whole28-gap-basis-20261224/复算/核对.py
python3 -IB outputs/r05q-whole29-thermal-design-20261224/复算/核对.py

# 5) gapfill 配置门禁复核（项目根目录）
python3 -IB outputs/r05q-gapfill-material-20261225/复核/verify.py
python3 -IB outputs/r05q-gapfill-mass-20261225/复核/verify.py
python3 -IB outputs/r05q-gapfill-state-20261225/复核/verify.py
python3 -IB outputs/r05q-gapfill-merged-20261225/复核/verify.py
python3 -IB outputs/r05q-gapfill-fix4-20261225/复核/verify.py
```

说明：batch01/02 的 verify 依赖项目内既有冻结目录与对应 Python/NumPy 环境；只解压本包时，`复核/verify.py` 校验的是本包文件、哈希、脱敏扫描与关键数字，不重新求解。源批次复核以各目录 `README.md` 的期望输出与边界说明为准。

---

## 8. 包内容与脱敏记录

| 路径 | 内容 |
|---|---|
| `README.md` | 本文件：背景/条件、实验、结果、边界、踩坑、恢复条件、复核命令 |
| `结果表/01-八案与三路径质量.tsv` | 8 个原生案 + 外部/参照共 11 行，逐行来源路径与 SHA256 |
| `结果表/02-三路径耗时.tsv` | P1/P2/P3 阶段与总计 11 行，逐行来源与 SHA256 |
| `结果表/03-曲率网格.tsv` | 曲率网格 vs 标准基准 2 行，逐行来源与 SHA256 |
| `结果表/04-外部CalculiX对照.tsv` | R1–R9 外部/原生对照 9 行，逐行来源与 SHA256 |
| `结果表/05-外部选型建议.tsv` | S1–S5 评分/边界 5 行，逐行来源与 SHA256 |
| `结果表/06-四条验收映射.tsv` | C1–C4 验收映射 4 行，逐行来源与 SHA256 |
| `结果表/07-限制表.tsv` | L01–L20 限制表 20 行，逐行来源与 SHA256 |
| `结果表/08-批次选型与使用边界.tsv` | batch05 选型/边界 5 行，逐行来源与 SHA256 |
| `结果表/09-wh23-29-整阀热分析.tsv` | WH23–WH29 关键结果 34 行，逐行来源与 SHA256 |
| `结果表/10-gapfill-39与框架修复.tsv` | #39/#44–#48 + architecture-fix-39/r3 + FIX-42 共 16 行，逐行来源与 SHA256 |
| `踩坑与失败/踩坑与失败记录.tsv` / `.md` | P01–P10 现象、根因、处置、恢复/验收、来源与 SHA256 |
| `脱敏日志/` | 15 份关键日志：失败/重试/成功求解/外部运行/复核 |
| `脱敏记录.tsv` | 原文件→脱敏文件、替换规则/内容、替换次数、日志说明 |
| `文件清单.tsv` | 除自身与根 `SHA256SUMS` 外全部文件的相对路径、字节数、SHA256 |
| `SHA256SUMS` | 除自身外全部文件的标准 SHA256 清单（含 `文件清单.tsv`） |
| `复核/verify.py` | 本包离线自检：清单/哈希/脱敏扫描/必需文件/日志数量/包大小/二进制排除 |

**脱敏规则**：绝对工作区路径统一替换为 `<workspace>`；用户名/主机名/内部会话标识如出现则替换为 `<redacted>`；令牌、私钥、邮箱、内网托管链接不收集；时间戳、退出码、PID/阶段计时、力/位移/网格等关键数值原样保留（仅路径前缀变化）。逐文件替换次数见 `脱敏记录.tsv`。全包敏感模式扫描结果：**0 命中**（由 `复核/verify.py` 复跑）。

**公开边界**：本包只含文本/TSV/日志/复核脚本；不含原始图纸、受控原件、模型/网格二进制、CWR、NPZ、INP、DAT、图片或大 HTML；不含任何生产批准、签审或对外联系内容。包内引用的 `outputs/...` 路径为项目仓库相对路径，来源摘要见各表；未随包分发的原件仍以项目受控目录为准。

---

## 9. 仍不确定 / 未收内容

- **未收**：原始图纸/受控原件、SOLIDWORKS 零件/装配/CWR/网格/结果大二进制、CalculiX INP/DAT、NPZ、WH29 图片、完整原始日志全集（仅选 15 份关键日志脱敏入包）、未列出的历史脚本/会话记录。
- **仍不确定**：batch01 rc24 的最终机理；batch01 B1 close 未单列；batch02 `USER_NOT_IDLE` 的最终触发条件；Abaqus 挂起根因与导出可用性；Nastran 重开 `MeshState=0` 原因；`MinElementSize` 实际生效值/单位规则；曲率网格下 M2 同网格实测；Gmsh 路线未执行；外部仅 B 几何；AL 接触内部参数与局部压力分布不可恢复；无第二档网格收敛；WH29 简化几何、F07/WP 未建模、E02/E03/E04/E06 未通过/未核、薄层过冲与热点局部网格非网格无关；WH physical 分支缺 all_k/solid_h_p/installed_exchange/solid_nodes_Q；gapfill 仍保留 15 条阻断及 2 处旧引文；材料/质量均为设计试选/试算 HOLD。
- **状态**：27 HOLD / NO_TRANSFER、审图 0/2、不签审、不传 Q15/Q16；本包不改变任何工程结论、图纸/模型、产品台账或冻结快照。
