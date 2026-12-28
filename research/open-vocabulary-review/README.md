# 开放词表的候选关系复核工具

**v0.1.0-alpha.1 · 实验预发布 · 2026-12-28**

独立研究工具，使用 Python 3.10+ 标准库。只读指定资料，不联网，不订阅事件，不修改知识库。新对象和关系可自行命名，记录、来源与依赖的表达方式固定。所有输出均不能作为签认或工程放行。

## 已知缺口

输出列出需要人复核的候选对象。跨行业试验中，读图者能给出正确答案，程序仍出现过多报。请分别核对单条规则和完整版本更新。

|触发条件|本版行为|复核方法|
|---|---|---|
|多项规则引用同一份报告|若把共同出处也列入上游，改动一项可能波及无关对象|逐条核对依据和业务依赖。两条资料共同决定一个结论时须保留两条依赖|
|多项主张共用一个谓词|修改谓词定义会使共用它的主张一并进入检查|先核对定义，再判断哪些对象的实际适用条件或数值改变|
|新版改写了范围、编号或上游列表|指纹会变化，即使业务结论相同也可能触发复核|核对新旧标识及实际含义。旧关系被撤回时保留原有影响路径|

当前版本保留上述行为。缺失的依赖也可能造成漏报。请勿将返回结果直接接入自动派单、写库或签审。

## 合成示例

在这个目录运行以下命令。例子来自两种出版物。纸质版和网络版共用文风规范，只有纸质版需要印刷术语表。装帧有来源但不在文字审校的范围内。

~~~sh
python3 -IB test_changes.py -v
work=$(mktemp -d)
python3 -IB - "$work" <<'PY'
import sys, json
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from test_changes import demo
sources, proposal = demo()
for name, data in [('records',sources),('proposal',proposal)]:
    (Path(sys.argv[1])/(name+'.json')).write_text(json.dumps(data),encoding='utf-8')
PY
pin=$(python3 -IB handoff.py "$work/records.json")
python3 -IB inspect_changes.py "$work/records.json" "$work/proposal.json" --pin "$pin" --subjects print web --changed guide term binding
~~~

guide 应命中 print 和 web，term 只命中 print，binding 有源主张而无已声明路径。另试 --changed unread，资料索引存在但找不到上游主张，状态 UNOBSERVED，退出码 2。退出 0 只表示执行完成。没有已声明路径仍可能是漏边。测试中有能通过结构检查的语义错误反例。

## 接入

资料保管方预先锁定 records.json 的内容摘要。索引键是资料定位号，值可含版本、定位、原文或原件和裁片的指纹。模型只提交一个包含三张表的 JSON 对象，详见 test_changes.py 的 demo()。

- entities 以实体 ID 为键，值为类型字符串。
- predicates 以谓词 ID 为键，值含 subject_type、object_type、meaning、counterexample。
- claims 以主张 ID 为键，值含 subject、predicate、object、scope、kind、status、evidence、upstream。evidence 列直接来源的定位号，upstream 列上游主张 ID，引用不自动形成依赖。主客体必须是不同实体，类型与谓词声明一致。状态限 CANDIDATE、HOLD、CONFLICT、WITHDRAWN。
- 每个指定对象一项 kind=review 的复核任务，subject 使用该对象 ID，状态 HOLD，必须有上游。变更从非任务主张开始沿依赖反查。资料指纹只用于一致性检查，独立保留原始输入和首投。
- evidence_roles.check_roles 可在交付前检查某个判定所需的资料类别。由保管方确定要查的类别、各来源所属类别。例如判断订单是否随卷提供，需同时看到条款和卷内目录。若目录未列出某项，只能说本卷未见。类别齐全不代表引文内容支持结论。程序不会自动补引。
- 两个版本可分别用 handoff.py 绑定，再用 candidate.py 的 --new 比较。输入是已核完整的同标识版本。若缺资料、编号重排、证据冲突或辨识有疑点，需另行人工核实。

工具无法自行判定资料有效性、语义、方向定义是否正确、同类对象是否错配、所有必要关系是否都已提取。不得直接把候选提交给自动写入接口。
