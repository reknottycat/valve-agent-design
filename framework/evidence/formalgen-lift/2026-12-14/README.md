# DN200 升程复核｜保留 50 mm 候选，先核对阀座与密封

2026-12-14 · 无后缀 522-35.4179 · 固定升程研究 · 目标流量 100 m³/h

**本轮决定**　继续用 57 mm 作历史对照，保留 50 mm 供后续几何复核。没有充分依据把设计升程改为 50 mm。现阶段可继续读图、查原件和复算，无需新建三维模型。CAD、网格生成和流体求解继续暂停，产品维持 HOLD。

[研究决策与灵敏度](research-decision.md) · [进口、喉孔与导向件](flow-review.md) · [原始流道 STEP](step-readback.md) · [座面、阀盘与密封](geometry-review.md)

## 证据如何使用

- **固定升程。** [理想模型](../v1.1.0/README.md)以名义孔径 Ø200 和轴向升程近似有效直径与均匀开口。两者乘积需达到 10,000 mm² 才能与 DN200 圆面积相等。50 mm 没有余量。图纸参考行程、阀杆位置和实际阀盘位移不能互相代替。
- **进口过渡段。** 57 mm 冻结流道内 x = 155 mm 处为半轴 120 和 65 mm 的完整椭圆。与旧网格邻近截面结果一致。两者来自同一设计，不能据此判断整阀压损来源。
- **开态间距。** [72 组轴向交点](sections.txt)覆盖 9 个半径、每处 8 个方位。部分射线有多重交点。[三处原件读数](step_readback.txt)与归档相符。胶圈在开态模型中省略，局部金属间隔不能代替实际最小净隙。
- **导向。** [AGR1 A03](../../../../research/reusable-framework-20261022/sources/AGR1.txt)给出 57 mm 姿态两处轴向余量 3、5 mm。仅按刚体平移推算，50 mm 时分别余 10、12 mm。导向处约 1 mm 的径向缝不能用作阀座开口。

## 本机核验与缺件

已按 SHA-256 核对原始关闭装配、57 mm 开态流道和阀盘 STEP，以及 GA1、PDR1 两个研究包。原始文件保留在公开仓库之外。早期仅得到登录页的记录已由本次原件读回取代。另一个发布附件中的 STL 解压后摘要以 `2c2cf926` 开头，未匹配 `a94c6456`，未采用。

| 2026-12-14 已挂载资料 | 结果 |
|---|---|
| 仓库记录与 R1 | 7/7、4/4 匹配，9 工况 27 个物性数值复算通过 |
| FDG1 | 11/17 匹配。缺 `build_fluid_domain.py` 和 `source/` 中的 `body_source.step`、`retainer_source.step`、`seat_source.step`、`shoe_source.step`、`stem_source.step` |
| 标准 | 固定快照载入 95 条，原件 16/48。未挂载历史补取包 |
| 完整重载 | `--reload-data` 退出 2，缺 6 个几何输入。历史 [v1.0.0](../../data-revalidation/v1.0.0/README.md) 曾核到 17/17 与标准原件 28/48，属于另一次挂载 |

## 候选审核

1. **输入**　[原入口](../../../tools/formalgen_lift.py)增加可选 `--review-pose`。按[基线锁](../../data-revalidation/v1.0.0/baseline.lock.json)核对 7 份仓库文件，把参数合同、FDG1、四件名义位移和未确认的阀座基准关联到同一母方案。对照 17 项历史几何输入标识，本次没有重新取回全部 17 项原件。原有纯算术入口继续可用。
2. **复算**　五档升程和 57 mm、80 m³/h 流量对照均已运行。升程变化使姿态、流道、网格、压力、实际阻力等 8 类结果失效。单独改变流量保留几何身份，另使 5 类结果失效。正常输入的 study 内容与修改前一致。
3. **判定**　写入候选决定前复核单位、角色、摘要、不可复用项、候选选择、计划依赖和证明状态。以原版同一生成入口注入 23 组错误输出，原版均未拦截，修订版全部阻断。它们是人为构造的回归样例，不能推断历史正常运行发生过这些错误。另验证错版或缺失姿态记录会阻断姿态复核。
4. **既往失败**　按现有检查程序回放，v18、v19 未达到数值质量要求，v22 无有效压力结果。4 次历史网格检查均失败，重试策略仍为暂停。当前压降、实际阻力系数和自然升程均未知。
5. **独立检查**　另复现 3 次异常，包括生成器原地篡改母方案、引用不存在的定理、带入旧证明绑定。现保留独立输入并在附加本次证明前核对每个候选所需的 6 个定理。
6. **决策**　按本次冻结记录重算五档升程及四组假设。研究建议只对该批输入有效。任一观察记录变动即停止。尚未完成 #15、#8–#10 的全部目标。

## 复核入口

在仓库根目录运行。前两条只需仓库记录，第一条同时复核姿态和候选。CI 另用 `--review-pose --verify-proof` 编译 Lean 并执行反例检查。CI 未读取私有原件。

```sh
D=framework/evidence/formalgen-lift/2026-12-14
python3 -B framework/tools/lift_decision.py | diff -u "$D/research-decision.md" -
python3 -B -m unittest discover -s framework/tests -v
python3 -B "$D/archived_sections.py" "$V22_GZIP" | diff -u "$D/sections.txt" -
```

第三条需要同版 [v22 压缩网格](https://github.com/reknottycat/valve-agent-design/releases/tag/valve-3d-v1)。其他原件的用法见页首各报告。本次本地框架用例 100 项，98 项通过，需完整私有原件的 2 项跳过。两版固定快照下的标准适配器测试 24 项通过。

C2 来源为 [parameters.json](https://github.com/reknottycat/valve-agent-design/blob/aa80b87b6ee9617754101a238f70bec99393ad9a/runs/20261006/C2/T11/parameters.json) 和 [build_lift_model.py](https://github.com/reknottycat/valve-agent-design/blob/aa80b87b6ee9617754101a238f70bec99393ad9a/runs/20261006/C2/T12/build_lift_model.py#L45-L115)。本次核对两份原件字节后只读文本，没有执行历史构造器。
