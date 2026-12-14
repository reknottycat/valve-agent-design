# DN200 FormalGen 方法试点 v1.1.0

日期：2026-12-10，Asia/Shanghai。对象：无后缀 `522-35.4179`。

**本版本已经把来源核对、独立语义审查、实际 Lean 证明、升程候选与失效反馈接起来。** 这是同径理想帘幕面积模型的有界研究试点。它为原自主设计目标增加一个可复算的公式环节，没有完成整个阀门设计，也没有产生新的CAD、网格或流场。

基线为 PR #4 的 `e419bbf4d0853abbbc737f9e6e5ece92d1a3f0e3`；方法参考为作者 [FormalGen@84c9d2a](https://github.com/lamm-mit/FormalGen/tree/84c9d2a565a9c4be022d13d3ca33522b044030e4)。这里采用冻结科学合同、证明修复不改变命题、独立物理语义审查以及失败反馈的核心方法。没有安装或宣称复现上游完整的范畴组合、多智能体发现与模拟器编排。

## 实际运行结果

完整入口：[results/run.json](results/run.json)。通用数学证明由本次实际调用 Lean 重新编译获得；每个实例另外保存参数摘要、归一化单位与可用域检查。

| 名义轴向升程 | 理想面积比 | 几何筛选 | 当前几何状态 |
|---:|---:|---|---|
| 40 mm | 0.80 | 低于同径等面积条件 | 未生成 |
| 45 mm | 0.90 | 低于同径等面积条件 | 未生成 |
| 50 mm | 1.00 | 满足条件，下一几何核查候选 | 未生成 |
| 55 mm | 1.10 | 满足条件 | 未生成 |
| 57 mm | 1.14 | 保留父研究方案 | 引用已归档父几何，未重新验证 |

100 m³/h、名义D=0.2 m、既定研究物性下，名义参考速度约0.884194 m/s，参考Re约168344。只改升程时，这些参考值保持不变。57 mm / 80 m³/h 对照的速度约0.707355 m/s、参考Re约134675；研究K=6限值换算约1538.45 Pa，100 m³/h时约2403.82 Pa。**这些压差是研究限值换算，实际压降、实际K和实际流量均为null。**

[原R1计算](../../../../research/reusable-framework-20261022/sources/sources_C2_T15_calc_results.json.txt)已经给出50 mm等面积和57 mm对应1.14。本轮新增的是来源和数学合同的机器核验、独立审查、逐候选证据与反馈，不能把这个已知阈值称为新科学发现。

## 数学模型和语义边界

一般的理想圆帘幕模型为：

\[
A_b=\frac{\pi D_{reference}^{2}}4,\qquad
A_c=\pi D_{curtain}g_{eff},\qquad
\frac{A_c}{A_b}=\frac{4D_{curtain}g_{eff}}{D_{reference}^{2}}.
\]

本试点显式采用两项**研究假设**：`D_curtain=D_reference`，且 `g_eff=h`，其中h是名义轴向位移。现有D来自名义DN研究记录，实际阀座直径、有效帘幕直径、阀盘与阀座净隙都没有因证明成功而变为已确认数据。导向缝、阀笼遮挡、密封与其他流道也未包含在这个面积代理中。

在上述假设下，Lean证明六个固定实数命题：参考圆面积为正、非负升程给出非负帘幕面积、面积比等于4h/D、等面积阈值h≥D/4、固定D时面积随h不减、h=D/4时比值等于1。数学声明见 [Specification.lean](../../../formal/valve_lift/Specification.lean)，具体证明及工具链见[证明包说明](../../../formal/valve_lift/README.md)。

**Lean证明的是模型内的数学结论。** 物理量角色、单位转换及7条量纲关系由单独的Python检查完成；实际几何正确性、压降、自然开启、接触、气蚀、强度、试验条件和产品合规仍待相应证据。此试点不会把这些层合并成一个产品PASS。

## 输入、证明及候选如何绑定

| 文件或入口 | 作用 |
|---|---|
| [source_card.json](source_card.json) | 固定5份实际读取的来源字节与定位，标明本轮未重新执行原始物性程序 |
| [theory_card.json](theory_card.json) | 量的角色、单位、量纲、表达式、物理假设与候选范围 |
| [frozen_reference.json](frozen_reference.json) | 候选生成前固定的独立代数参考，含面积比和流量对照的预期变化 |
| [semantic_review.json](semantic_review.json) | 另一个agent从原来源完成的语义审查；没有使用Lean verdict作依据，不是外部产品认证 |
| [inputs.lock.json](inputs.lock.json) | 固定上述卡、命题接口、证明审计器、verifier与工具链；锁本身由执行入口的已审查摘要固定 |
| [formalgen_lift.py](../../../tools/formalgen_lift.py) | 读取真实字节、执行量纲/独立参考比较、实际运行Lean并绑定结果 |
| [lift_research_core.py](../../../tools/lift_research_core.py) | 无I/O的确定性参数枚举、逐实例检查和变更影响分析 |
| [results/lean.receipt.json](results/lean.receipt.json) | 当次Lean/Lake版本、8项依赖提交、源摘要、命令退出码、6项公理清单 |
| [results/lean.receipt.log](results/lean.receipt.log) | 实际编译与公理输出 |

固定命题时，证明体可修复；定义、前提和命题改变必须显式更新模型版本和审查锁。所有实际候选均要求正直径、正升程、有限值、明确单位和研究范围。仅存在某个数学可行实例不代替当前实例核验。不同升程可复用同一个通用模型证明，但仍有各自的参数摘要和实例回执。

执行入口不接受上传JSON自报“已证明”。只有本次锁定verifier实际退出0、源文件未改变、固定命题、公理和依赖字段完整时才写`FRESH_KERNEL_VERIFIED`。回执不是数字签名或恶意主机的远程证明；实际执行环境、官方工具链和受控源代码仍是信任边界。失败重跑会覆盖当前输出目录的旧派生判定，不留下可冒充本次成功的决策文件。

## 研究范围的T35 / T36 / T37

- [evidence_matrix.json](results/evidence_matrix.json)：来源、语义、条件算术、Lean、实际实例及物理验证分别记账。
- [decision.json](results/decision.json)：研究决策为`ITERATE`，选择50 mm进入几何语义核查；产品仍为`HOLD`，无最优性声明。
- [next_round_plan.json](results/next_round_plan.json)：保留父57 mm；50 mm仅作为参数提案。改变升程使姿态CAD、流体域、网格、压降、K、流体力及接触/净隙结果失效；未变的物性与名义参考量可以复用。
- [mutation_feedback.json](results/mutation_feedback.json)：每个候选的几何筛选结果及下一层要核查的问题。

这些文件的scope为`lift_proxy_research`。原生产T35还依赖T22/T30/T32/T33/T34，本版本没有把它们标为完成。`OPERATOR_PAUSED`保持为真；子候选未生成几何时其`geometry_revision=null`，不会把父STEP摘要冒充新几何。

## 重放

仅检查来源和算术，不运行Lean：

```bash
python3 -B framework/tools/formalgen_lift.py --output /tmp/valve-lift-inspect-v1.1.0
```

该命令返回`CONDITIONAL_ARITHMETIC_READY`、`formal_proof=NOT_RUN`。它不会因为仓库里有历史成功回执而提升状态。

按[证明包说明](../../../formal/valve_lift/README.md)安装固定Lean4.12.0、加载固定mathlib依赖后，完整执行：

```bash
python3 -B framework/tools/formalgen_lift.py \
  --verify-proof --output /tmp/valve-lift-verified-v1.1.0
python3 -B framework/formal/valve_lift/check_negative.py \
  --receipt /tmp/valve-lift-verified-v1.1.0/lean.receipt.json \
  --output-dir /tmp/valve-lift-verified-v1.1.0
```

退出0表示该任务完成了指定层的检查；退出2表示阻断。取证命令没有调用CAD、网格或CFD。失败结果和缺项不可通过降低旧网格/残差门槛消除。

## 验证记录与下一步

本次新增29项Python回归（候选17项、来源/证明接线12项）。框架全集97项，2项需要本轮未挂载的私有原件而跳过；另运行现有标准适配器检查。Lean6/6实际通过，错误阈值D/3的负例由真实编译器拒绝。详见[validation目录](validation)。CI另设实际Lean编译任务，上传每次独立运行的回执；本地通过与远端CI状态分别报告。

下一步应先核对实际阀座/帘幕直径及“升程→净隙”的对应关系，确认代理模型能否用于本阀，再决定是否重建50 mm候选和57 mm对照。缺失的20份GB/T15530.1来源继续按原任务补齐，但不阻断没有用到该标准的本数学任务。当前没有合格压力解、没有已验证的压降改善、没有制造放行。

## 变更记录

| 版本 | 日期 | 内容 |
|---|---|---|
| v1.0.0 数据阶段 | 2026-12-10 | 重载核心来源、条件公式合同；Lean未运行，详见原数据阶段目录 |
| v1.1.0 本试点 | 2026-12-10 | 独立语义审查、固定公式/命题、真实Lean、公理检查、逐候选检查、影响失效、T35/T36/T37研究回执和CI |
