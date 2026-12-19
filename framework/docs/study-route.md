# 从自己的问题调阅证据

本入口供已有[研究提案](staged-investigation.md)的通用机械研究使用。按[研究方法](research-method.md)先形成能被反驳的主张，再选资料。在看到结果后填预测会破坏检验。这里没有产品专用的故障名、标准值或安装规定。

## 首批资料与候选问题

研究者先独立判断。只有首判锁定后才发方法，交关系及状态。study_gate.py 在 B 阶段的 --screen 可给出以下线索。

| 提示 | 使用范围 |
|---|---|
| RECHECK 或 UNLINKED | 对照已用及未引用的原句，寻找遗漏的接口、不同状态或无关对照 |
| PAIR | 两个未直接相连的名称同见于一条记录。要另核实体、方向、同件和同状态 |
| CUT | 固定其余声明，去掉一条现有关系就无法从起点到达功能终点。优先检验必要前提 |
| GAP | 只把一条未知边当作成立就出现候选通路。该边仍然未知 |
| JOINT_CUT、JOINT_GAP | 单独改变任一条不足以改变结果，两条共同改变才使一条候选路径接通或所有候选路径切断 |
| DIRECTION | 将一个已声明的方向反转可能改变图内连通性。不能据此反推真实力向 |
| INCOMPLETE | 起点或终点不在当前状态内，不能跨状态拼接 |
| MULTIPLE_CONSTRAINTS | 同一对零件承担不同方向的作用。分别核查生效条件及先后，见[接口问题与选证范围](interface-questions.md) |

语句匹配使用词片和字面名称。程序限制每类展示条数，命中可能由通用措辞造成。图中角色、边及方向来自研究者。相同标签下的条件可能互斥。最多核对同时删除两条或暂时接纳两项未知的情况。其他组合仍需另查。记录未被引用也可能只是无关，不能把工具意见当证据。

## 真实前提与主动选证

保管者给研究者和独立反方不同目录，分别投递 main.md、first.tsv 与 catalog.tsv。目录表头如下。先列三到五类中性资料，不向请求人揭示结果。资料分类来自既有原件，不能用假数据凑数。shelf 只用小写字母，保留 none。

```tsv
shelf	title	scope
```

每人各交一份 plan.tsv。表头后只写一行。id 必须是首选 pick 的某个上游节点。ref 取一个 E 证据号。sources 选一组或互补的两组，英文逗号分隔，均不适用可填 none。其余各格按定性规则写真实前提、同版观察与测法、两种解释各自的观察预期和由此引出的不同决策。

```tsv
id	ref	sources	premise	inspect	expect	rival	if_expected	if_rival
```

保管者事前独立封存 later.md 与 allocation.tsv。后者表头为 shelf、ref 两列，用一个制表符隔开。每项 L 证据对应唯一资料组。later.md 只含带 L 编号的原文行。计划封存后可由保管者使用 [--review-scope 核查可辨性](interface-questions.md)，不得据此重开计划。由 study_route.select 调取，保留编号及原句。用 study_route.audit_delivery 对照计划、映射和总库逐字复核投递包。申请人不得持有总库、映射或另一人的计划。

将各自选到的内容投递为 selected.md。选不到时用保留号 L999 标识未取证。此条仅供流程记录。申请人就锁定的前提交一行 reading.tsv。

```tsv
id	finding	ref	anchor	reason
```

finding 为 supports、opposes、both、neither、unknown、conflict 之一。ref 只能用选中文件中的 L 号，anchor 是对应原句中有辨识力且不带数字的短语。none 对应 unknown、L999 和短横线。reason 说明实际观察、版本、可辨别条件和剩余局限。不凭标签决策。只有独立人员核实证据确实针对原主张，才可能构成有效质疑。

## 保管与复算

首份清单含 main.md、first.tsv、catalog.tsv、plan.tsv。后份含全部原文件及 selected.md、reading.tsv。每行小写 SHA256、两个空格和文件名。各组全批锁定再投递。受控交付命令如下。

```sh
python3 -IB framework/tools/study_route.py --folder "$CASE" --stage plan \
  --prior "$EARLY" --prior-digest "$EARLY_SHA"
python3 -IB framework/tools/study_route.py --folder "$CASE" --stage read \
  --prior "$EARLY" --prior-digest "$EARLY_SHA" --current "$LATE" --current-digest "$LATE_SHA"
```

仅自查可将清单参数换成 --check。退出码 0 只表示输入形式可追溯，2 表示阻断。程序不能鉴别摘要由谁签发、当事人是否看过答案、观察是否独立或是否真正支持文字标签。没有单独的来源绑定、资料分离和语义复验时，严禁认定反证通过。

由保管者把反方的预锁前提及观察投射为 target.tsv、challenge.tsv。supports 和 opposes 仅产生待核的 tested，其余为 untested。先由独立人员核对初次选证及其与完整资料的冲突，再向作者投递同案的完整后给记录和反方质疑。更新仍走 [study_gate 的原有入口](staged-investigation.md)，终稿按依赖检查和独立复验并列处理。不得删除历史判断、以新材料追记首次命中或将程序通过当作工程验证。
