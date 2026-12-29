# 开放词表的候选关系复核工具

**研究分支 · 属性级变更传播 · 2026-12-28**

在同一份资料中，压力改变不应被解释为温度改变。本工具比较两个版本的输入主张，沿每个发生变化的属性单独查找受影响工单。使用 Python 3.10+ 标准库，只读运行。保留 [v0.1.0-alpha.1 基线](https://github.com/reknottycat/valve-agent-design/tree/v0.1.0-alpha.1/research/open-vocabulary-review)。

[查看离心泵反例与减速机原始 PDF 对照试验](gp42c.md)

## 如何选择入口

|已有资料|入口|输出含义|
|---|---|---|
|两版资料和两份独立抽取的完整图|inspect_changes.py --compare|给出输入属性、前后值、来源、各工单的每个原因及对应路径|
|有旧图及相对它的三表差量|inspect_changes.py --delta|先展开差量，再执行与完整图相同的双版本校验和比较|
|只知道某份资料有改动|inspect_changes.py --changed|列候选工单。存在路径且同源有多条主张或只命中一条 derived 时返回 ATTRIBUTE_REQUIRED，留空解释路径|
|需要检查所有图结构差异|candidate.py --new|给出结构变化，包含文本改写和指纹更新。只作排查，不作业务归因|

资料编号用于定位。资料摘要由保管人预先锁定，模型不负责计算或更换摘要。两个版本分别校验，保持工单编号、复核节点和属性身份稳定。工单被增删或改名时先核对范围，当前接口拒绝直接对齐。模型自行命名物体和关系。

## 两版比较

在此目录运行。示例中 x、y 共用来源，只有 y 的值改变。joint 同时依赖两项，left 只依赖 x。

~~~sh
work=$(mktemp -d)
python3 -IB - "$work" <<'PY'
import copy, json, sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from test_field_impact import sample
a, old = sample()
b, new = dict(a, sheet='right changed'), copy.deepcopy(old)
new['claims']['y']['object'] = 'upper'
for name, data in [('a',a),('b',b),('old',old),('new',new)]:
    (Path(sys.argv[1])/(name+'.json')).write_text(json.dumps(data),encoding='utf-8')
PY
a=$(python3 -IB handoff.py "$work/a.json")
b=$(python3 -IB handoff.py "$work/b.json")
python3 -IB inspect_changes.py "$work/a.json" "$work/old.json" --pin "$a" --subjects joint left --compare "$work/b.json" "$work/new.json" --new-pin "$b"
~~~

预期 reasons 只有 joint 对应 y。field_changes.y 包含 mid 到 upper 的值变化，前后两条路径均为 y → calc → r1。将最后一行的 --compare 及后续参数换为 --changed sheet，应只报告候选 joint 和 left，退出码 2。

维护者只返回差量时，也可在同一示例中运行

~~~sh
python3 -IB - "$work" <<'PY'
import json, sys
from pathlib import Path
work = Path(sys.argv[1])
y = json.loads((work/'new.json').read_text(encoding='utf-8'))['claims']['y']
patch = dict(entities={}, predicates={}, claims={'y': y})
(work/'patch.json').write_text(json.dumps(patch),encoding='utf-8')
PY
python3 -IB inspect_changes.py "$work/a.json" "$work/old.json" --pin "$a" --subjects joint left --delta "$work/b.json" "$work/patch.json" --new-pin "$b"
~~~

三张字典表都须提供。未列的键沿用旧值，列出的键整项替换，null 删除已有键。每次从原图展开，不串用两次独立变更。缺字段、引用断裂、未知删除项或摘要不符都拒绝比较。差量只是录入方式，不能证明维护者已核完新资料。

- 每个 kind=input 独立表达一个可比较属性，以主张 ID 为跨版稳定键，subject 是稳定对象或槽位，predicate 定义保持一致，object 包含值和单位。直接来源只能有一条，upstream 留空。旧图兼容无上游的其他非任务主张，使用前人工核对粒度。
- kind=derived 要有上游。工况、限值、位置等实际条件应各自建输入并成为有关结论的上游。多个来源共同支持一个结论时保留全部必要依赖。不得把共享文档、整行、标题、料号机械地挂在每项推导上。
- 比较器只在身份、类型、定义和绑定可对齐时比较输入值或记录撤回。对每个根在两版内各自找一条最短路径，保留所有根。新旧边不会拼成一条路径。下游结果变动本身不充当原因。没有路径只表示图上未声明，可能存在漏边。
- pending 单独保留错位、范围疑问、定义或依赖变化、来源更新却没有相应属性变化、无输入支持的输出变化等情况。pending_only_subjects 列出仅因待核差异涉及的工单。同一工单可以有明确原因且另有待核项，须保留 pending 的逐项记录。requires_review 表示有待消歧项，退出 2。输入校验失败会报错。退出 0 仅表示完成计算。
- 未提供类型标注时依赖一致的值表示，不自动换算单位。需要比较物理量和适用条件时，先从三表[生成工程输入草稿并核对两版摘要](../../framework/foundation/engineering_semantics/README.md)，在 --compare 或 --delta 后增加 --semantics 和 --semantic-pins。核对 semantic_results 中的等价性、见证和当前点判断。任何模式都不自动推断同义键、签审条件、求解物理公式或检查抽取完整性。一份资料若同时改了两个字段，图只录入一个，程序不能据此证明另一个没变。所有结果保留 RESEARCH_ONLY 与 engineering_release=false。

~~~sh
python3 -IB -m unittest discover -s .
~~~

## 分开保存适用条件和原文位置

新图可在每条主张上增加 citation 对象。键须和 evidence 中的资料编号完全相同，值写非空页、行、列或图位。举例，evidence 为 `["P"]`，citation 可写 `{"P":"第 3 页表 2，A 列"}`。scope 专写适用条件。位置变化单列在 citation_changes。证据绑定、摘要和条件照常校验，新增定位字段无法清除任何待核项。若实际限值和适用条件一起变化，既报告新旧值，又提示条件需要复核。

旧图常把料号、列号与条件混进 scope。输入属性的 scope 改动一律留待核，包括同时改值的情况。scope_groups 按来源、替换文本和 value_changed 分组，pending 保留改动前后的完整范围与路径。不得因替换模式相同就认定两版语义相同。推导节点的旧 scope 常包含计算过程，随上游重算的文本改写只列入 provenance_or_scope。使用 citation 分开记录定位后，推导条件变化也单列待核。需要精确传播的条件应各自建为输入属性。

## 接入

资料保管方预先锁定 records.json 的内容摘要。索引键是资料定位号，值可含版本、定位、原文或原件和裁片的指纹。模型只提交一个包含三张表的 JSON 对象，详见 test_field_impact.py 的 sample()。

- entities 以实体 ID 为键，值为类型字符串。
- predicates 以谓词 ID 为键，值含 subject_type、object_type、meaning、counterexample。
- claims 以主张 ID 为键，值含 subject、predicate、object、scope、kind、status、evidence、upstream。evidence 列直接来源的定位号，upstream 列上游主张 ID，引用不自动形成依赖。主客体必须是不同实体，类型与谓词声明一致。状态限 CANDIDATE、HOLD、CONFLICT、WITHDRAWN。
- 每个指定对象一项 kind=review 的复核任务，subject 使用该对象 ID，状态 HOLD，必须有上游。变更从非任务主张开始沿依赖反查。资料指纹只用于一致性检查，独立保留原始输入和首投。
- evidence_roles.check_roles 可在交付前检查某个判定所需的资料类别。由保管方确定要查的类别、各来源所属类别。例如判断订单是否随卷提供，需同时看到条款和卷内目录。若目录未列出某项，只能说本卷未见。类别齐全不代表引文内容支持结论。程序不会自动补引。
- 两个版本可分别用 handoff.py 绑定，再用 candidate.py 的 --new 比较。输入是已核完整的同标识版本。若缺资料、编号重排、证据冲突或辨识有疑点，需另行人工核实。

工具无法自行判定资料有效性、语义、方向定义是否正确、同类对象是否错配、所有必要关系是否都已提取。不得直接把候选提交给自动写入接口。
