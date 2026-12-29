# 工程属性与条件 · 只读研究接口

适用于已知来源、可绑定到稳定输入主张的数量、区间、枚举和有限条件。Python 3.10+，仅用标准库。公共模块不读取产品目录。产品换型时由 Agent 根据该版资料定义轴、量的角色、材料集合和条件，再用原三表检查依赖和传播。没有来源的槽位保持空白。旧定义及其适用结论不自动继承到新产品。

## Agent 从三表起草

1. 复用 [关系定义与实例](../../docs/rd-foundation/knowledge-promotion.md#领域关系登记)。每项物理输入和每条可变规则各用稳定的 input 主张。用 object 指向实体，在 scope 保留原文，按 evidence 和 citation 定位原件。同一计算直接依赖规则和所有引用的轴。不要把整份手册当一项条件。
2. 用下面的命令为每版生成独立 JSON。只填 slots。先核对物理量、基准、原始单位、控制列、定义版本和反例。量或规则无法结构化时保留 null。对确实只看实体身份的输入显式填 {"opaque":true}。不从 ID、数值量级或相似文字猜单位。
3. 至少用一个成立点、一个不成立点、边界点与一次等价变换检查候选。独立复核后由保管人固定两版标注的摘要。摘要只证明版本一致，不能证明 Agent 抄对了原文。规则、来源、单位表和审批版本仍须按已有协议管理。
4. 对照 semantic_results、field_changes、pending。记录变化原因、前后路径、见证点、缺证和当前点是否翻转。保留原有复核与签认。不得用本工具消除图纸原单位约束或跳过知识晋升。

从仓库根进入工具目录。下例使用原来的 records、graph 和工单名，替换为实际路径。实际应用应使用保管人预先核对的摘要。生成草稿后在单独文件中完成标注，避免重定向覆盖历史版本。

```sh
cd research/open-vocabulary-review
a=$(python3 -IB handoff.py old-records.json)
b=$(python3 -IB handoff.py new-records.json)
python3 -IB semantic_inputs.py old-records.json old.json --pin "$a" > old-draft.json
# 从 old-draft.json 核对并填写 old-types.json
x=$(python3 -IB handoff.py old-types.json)
python3 -IB semantic_inputs.py new-records.json new.json --pin "$b" \
  --reuse old.json old-records.json old-types.json "$x" > new-draft.json
# 从 new-draft.json 核对并填写 new-types.json
y=$(python3 -IB handoff.py new-types.json)
python3 -IB inspect_changes.py old-records.json old.json --pin "$a" --subjects joint left \
  --compare new-records.json new.json --new-pin "$b" \
  --semantics old-types.json new-types.json --semantic-pins "$x" "$y"
```

同一产品线改版可选 --reuse。只复制上版和本版的原生指纹一致且仍为候选的输入。指纹包含主张、来源摘要、定义与端点类型。规则引用的轴有任何一个不稳定也须重填。跨项目从空草稿开始。--delta 使用展开后的新图生成标注。缺槽、旧图、旧来源或标注摘要不符即拒绝。新增、撤回、依赖改接、范围原文变化和来源变化沿用 #56 的保护。未提供两份标注时走旧模式。

## slots 示例

以下为合成片段。键是 input 的主张 ID，axes 可以换成任何当前产品的输入键。值用十进制字符串。规则中每个轴的量和基准继承自对应输入，必须先核实一致。若手册与现场采用不同压力基准且无法还原，留空待核。

```json
{
  "supply": {"domain":{"quantity":"voltage","datum":"terminal"},"value":{"value":"12000","unit":"mV"}},
  "mode": {"domain":{"choices":["eco","boost"]},"value":["eco"]},
  "limit": {"axes":["supply","mode"],"rule":{"any":[
    {"supply":{"lo":"10","hi":"15","unit":"V","ends":"[]"},"mode":["eco"]},
    {"supply":{"lo":"12","hi":"14","unit":"V","ends":"(]"},"mode":["boost"]}
  ]}}
}
```

同一框架可把 supply 换成压力、温度、直径等输入，把 mode 换成材料、工艺或型号。枚举是显式封闭集合，未知成员待核。实际点只能用单值。一个分支内各轴同时满足，分支之间满足任一即可。分支必须写齐所有轴。端点支持 []、()、(]、[)。规则可在同一语义域内重排、换单位或拆分。逐轴切出端点及相邻开区间，联合遍历，超出所有有限区间的点均被拒绝。见证点按规范单位输出精确分数。最多 12 轴、12 支、50,000 个联合格，超过预算或不支持的表达式返回 UNKNOWN。未覆盖连续曲线、任意函数或自然语言自动理解。

## 公共接口与新量

```python
from framework.foundation.engineering_semantics import relation, equivalent, evaluate, screen_columns

p = {"quantity":"pressure", "datum":"absolute"}
a = {"value":"1.6", "unit":"MPa"}
b = {"value":"16", "unit":"bar"}
assert relation(p, a, b) is True
```

- relation 支持 equal、subset、overlap。evaluate(axes, rule, context) 返回当前点判断。axes 为轴名到 domain 的映射，context 为轴名到 value 的映射。equivalent(axes, old, new) 返回全域等价性和差异见证或失败原因。严格区分 True、False 和字符串 UNKNOWN，请用 is True 检查。
- [单位表](values.py) 内置规范单位 Pa、K、ΔK、mm、N、V、A、Hz、s、1。绝压、表压、差压分别声明 absolute、gauge、differential。绝对温度与温差分开。误差和公差用显式区间，空缺不能补零。screen_columns(spec, columns, allowed, control=None) 保留各列筛查值。区间跨限或未指定控制列且各列判断冲突时 HOLD。控制列必须另有采用依据。
- 新的比例单位必须用 local. 命名空间，并附来源定位。例 `{"quantity":"local.energy","datum":"rated","units":{"local.Wh":"1","local.kWh":"1000"},"source":"synthetic-table:v1"}`。因子为转到该域规范量的正比例。新量须有因子 1。扩展已知量时沿用其规范单位，禁止覆盖内置名称、扩展绝对温标或执行代码。局部定义随域和标注固定，变更时保留待核。这里的 source 是定位文字，证据仍由绑定的原始记录提供。禁止将标准公式的常数比直接作为通用因子。
- 等价只排除物理量或条件本身发生变化。原文范围不同仍保留 SCOPE_REVIEW。仅改标注导致的变化保留 ANNOTATION_ONLY。任何研究输出均无工程放行权。

## 复验

```sh
python3 -IB -m unittest discover -s framework/foundation/tests -p test_engineering_semantics.py
python3 -IB -m unittest discover -s research/open-vocabulary-review -p test_semantic_inputs.py
```

A05 为缩减历史回归。采用与历史展示结果相容的固定几何情景，仅复现英寸列与毫米列跨过 10% 研究筛线的差别。没有补齐缺失公差，不确认控制列或产品合格。其他工况均为合成对照。

设计参考 [Pint 的单位定义](https://pint.readthedocs.io/en/stable/advanced/defining.html)、[温差处理](https://pint.readthedocs.io/en/stable/user/nonmult.html)及 [OPA 的规则测试](https://www.openpolicyagent.org/docs/policy-testing)。本接口采用受限 JSON 与精确有理数，不要求外部引擎。
