# 工程研究记录与复核入口

配合[研究方法](autonomous-review.md)使用。分析者提出失效机理、因果关系和候选，独立角色提供反证，另一名评审按冻结要求判卷。程序查依赖、来源和传值许可。没有程序出口可以批准图纸或实物。

## 一条研究记录如何复核

发布方给出本轮可见的 UTF-8 原始资料 `main.md`。研究者提交 `first.tsv` 后存证。先固定证据版本和首稿，再向独立反方给出第二批资料 `later.md`。反方提交 `challenge.tsv` 后向研究者发出新增证据。更新只交一次 `update.tsv`。各次文件保留原字节，另存由保管方给出的 SHA-256 清单。每行使用 64 位十六进制摘要、两个空格和不带目录的文件名。与研究者共享主机时，权限约定和摘要不能证明操作系统隔离。

所有 TSV 均用制表符分隔，字段内没有制表符和换行，首行必须精确匹配。以下命令在仓库根目录运行。三个阶段只读取截至该阶段的锁定资料。不同臂使用各自文件夹。

```sh
python3 -IB framework/tools/research_trace.py --stage first --arm "$ARM" --folder "$DIR" --manifest "$SEAL"
python3 -IB framework/tools/research_trace.py --stage impact --arm "$ARM" --folder "$DIR" --manifest "$SEAL"
python3 -IB framework/tools/research_trace.py --stage update --arm "$ARM" --folder "$DIR" --manifest "$SEAL"
```

| 文件 | 有序列名 | 语义 |
|---|---|---|
| first.tsv | id, kind, needs, anchor, claim | 每个节点一行，依赖在前，派生在后。英文代号唯一，直接依赖用逗号分隔，无依赖填 `-` |
| challenge.tsv | arm, id, anchor, objection | 每臂 1 至 3 条。定位原稿最先受影响的节点，逐条引用 later.md。盲测时按事前约定隔离不同角色 |
| update.tsv | id, action, anchor, reason | 原顺序、所有节点各一行。新增发现写到相关行。逐项说明证据、决策和复核办法 |

初稿包括一个 `base`、至少一个 `risk`、一个 `link`、一个 `check`、至少两个 `option` 和一个 `pick`，共不超过 40 行。首选的直接或间接依赖须覆盖所比较的备选。只有一行表示整个基线。原文引用是所在阶段输入中的精确连续字串，至少四个非空白字符。首稿仅在有前项依据时可省引文并填 `-`，更新稿至少一处须引用 later.md。原文匹配无法判断内容是否相关，独立判卷要回查实际含义。

更新动作有 `keep` 直接沿用、`verify` 重验后确认、`change` 更改、`drop` 撤回和 `open` 待核。质疑及后三种动作从受影响节点沿全部已声明依赖传递。汇合处保留多个起因。输出 `REOPEN` 表示需要复核，`UNCHALLENGED` 仅说明图中没有触发源。遗漏的物理联系仍可能造成漏报。受影响节点直接沿用会得到 `STALE_KEEP` 和退出码 1。错误、缺项与摘要变化退出 2。退出 0 只证明已执行形式检查。审查失败保留原卷，可以离线诊断，不能补填或据此传值。

## 一维同向接触的独立检查

仅适合单调刚性相对运动。不同装配、工况、运动件、方向或参考系分开建表。处理多自由度、热变形、摩擦自锁、柔性结构、反向或旁路时先建立额外依据。距离统一为沿同一有向射线从相同原点量起的非负 mm，界限应含不确定度。未知填 `?`，不代入名义量。

```text
trace	revision	state	member	frame	ray	event	role	near_mm	far_mm	evidence
```

同一 trace 下恰有一项 `drive`，给出无外加限位时可保证到达的下界和最大行程上界。每个 `interface` 记录待查首次接触位置范围。阻挡物先作 `possible_limit`。只有提交 `limit` 且控制方独立核实同工况啮合和承载能力，才可用它排除更远的接触。审查表绑定原表和证据文件，末两列为各自逐字摘引。无法验证承载和接合时保留未知。需要独立审查摘引能否支持对应的运动、工况与载荷。

```text
table_sha256	trace	event	basis_sha256	engagement	load_capacity
```

```sh
python3 -IB framework/tools/contact_order.py "$TABLE"
python3 -IB framework/tools/contact_order.py "$TABLE" --basis "$BASIS" --review "$REVIEW" --trusted-sha256 "$REVIEW_SHA256"
```

- `EXCLUDED` 需要可信行程或已核限位的上界严格早于接口的最近位置。相等不算挡在前面。
- `REACHABLE` 需要保证行程和所有可能限位的最近位置都不早于接口最远位置。仅在上述假设下表明几何可达。
- `UNRESOLVED` 保留缺证及区间重叠。三个分类都可能退出 0。程序不能证明实际运动、分载、磨损或泄漏。

## 数值隔离与测试

只有独立交付入口（计算器单独部署）可以向本流程交付研究数值。原始诊断仅供审查。启用新的项目、标准或工具版本时重新核对，不沿用旧收据。

```sh
python3 -IB framework/tests/test_research_trace.py -v
python3 -IB framework/tests/test_contact_order.py -v
```

## 首轮揭晓后的改进

下列两项在首轮盲判完成后加入。它们能复现旧缺陷，尚未在新题上验收。不得向首轮作答者回送修复意见，也不据此重算首轮成绩。

### 查找绕开工作件的候选支承路径

[alternate_support.py](../tools/alternate_support.py) 从同版装配中的水平面投影出发。输入者给出移动件、工作件和固定支承。程序先查是否存在经过工作件的初始支承路径，再搜索移动件的其他向下面能否在沿负 z 的位移中与静止件的向上面相遇，并沿已有共面关系到达支承。搜索时排除重入工作件。它不读取零件名称词典或已知失效清单。

以下是平面表首行。每个面的矩形范围严格递增，坐标、原点和单位一致，法向取 `+z` 或 `-z`。face 在本表内唯一，basis 指向原始资料。不同工况另表分析。原始形状有孔或缺口时分片，不能仅凭包围盒确认存在承压面。

```text
revision	state	frame	member	face	normal	x0_mm	x1_mm	y0_mm	y1_mm	z_mm	basis
```

```sh
python3 -IB framework/tools/alternate_support.py "$FACES" \
  --driver "$DRIVER" --working "$WORKING" --support "$SUPPORT"
python3 -IB framework/tools/alternate_support.py "$FACES" \
  --driver "$DRIVER" --working "$WORKING" --support "$SUPPORT" --stroke-mm "$TRAVEL"
```

| 提示 | 需要再问的问题 |
|---|---|
| REFERENCE_ONLY | 输入是否足以代表当前工作件和支承？初始路径仅为几何假设 |
| CHECK_AVAILABLE_TRAVEL | 补偿需求是否可能耗尽剩余行程？哪条独立证据给出极限？ |
| CHECK_LOAD_SHARING | 若另一条支承路径接合，新增载荷还有多少经过工作件？同步观察驱动输入、相对位移、工作件反力和实际功能能否推翻分载解释？ |
| BEYOND_ASSUMED_TRAVEL | 给定行程不够。实际行程、工况和公差变化后结论还成立吗？ |

同时保留标准错误中的独立提醒。边或角相接记录为 `REVIEW_EDGE_OR_CORNER`，不算正面积接触。被另一层完整遮盖记录为 `REVIEW_OCCLUSION`，核对遮挡件是否有避空、会让位或变形。没有找到显露的候选分支也要复核。每个入口显示一条最短支承路径，不能据此断言找全了路径。

此方法只检查单向轴向移动、正投影和给定参考位的面高。静止链上各接合面使用名义等高，界面制造偏差、力平衡、刚度、转动、软体、旁路接触的先后以及多次状态切换均需另核。调用者指定的角色和证据索引也需独立查证。不同接合面可先后承载，任何输出都不能证明实际分载或功能结论。

### 定性任务交卷前自查

[research_preflight.py](../tools/research_preflight.py) 只读当时可见的原文和草稿，不能访问判据或另一臂。它一次列出基线数量、摘引和结构问题。定性答卷中未能在同题原文找到的常见单位数值会触发提醒。按单题传入原文，避免从另一题借用数值。

```sh
python3 -IB framework/tools/research_preflight.py --source main.md --draft first.tsv --format first
python3 -IB framework/tools/research_preflight.py --source problem.md --draft note.md --format prose
python3 -IB framework/tests/test_alternate_support.py -v
python3 -IB framework/tests/test_research_preflight.py -v
```

退出 1 时隔离交付并保留问题记录，退出 2 时检查输入。自查不能补写证据、自动修订或重交。词面检查不覆盖无单位数值、全部单位写法、换算与量纲语义，同一数字也可能被错用。数值许可仍依赖独立交付单和真实执行结果。
