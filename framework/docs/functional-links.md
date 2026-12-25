# 换件、配组与图纸联查

普通任务走 WF-001 的 start。换件前从受控明细、功能配合表、装配和应交图号冻结关系，换件后从已保存副本取实际引用。每个应用构型各用一个目录。由同一决策沿用证据和预算。旧卷保留原判。

1. 仅查工艺时把含“工序键、件、前序、依赖”列的原表交给 start，同目录有 functional-plan.tsv 即自动比较。也可显式带计划。附件缺计划时报缺件，不能跳过。仅编辑无关文本不需要图模。换件、改版、沿用原生件时另附同目录 revision-plan.tsv、revision-refs.tsv 及 functional-drawings.tsv。原生输入仍须通过原有引用检查。
2. 入口冻结 functional-links.tsv 和 functional-impact.tsv。先看变更工序、顺序后续、命中的功能组和额外需要复核的成员，连同对应图、总装及导出页。配对件只复核，不自动改尺寸。另一个成员确实改变时将它作为新变更点再算。互斥路线未定必须显式 pending，只限制相关组合。
3. record、join、next 重读输入和工具摘要。未交回的复核组留在待办里，不会自动派工。单独复算用 `python3 -IB framework/tools/engineering_workflow.py functional-check 构型目录 --revision 受控版本`。外置历史引用清单可以加 `--root 原件受控根目录`，只影响 CAD 引用文件的定位。revision-check 发现功能计划也做联查。没有功能表的历史 revision-check 只核文件引用。新 delivery-scope 从独立清单核功能表、物料、受影响文件与证据。
4. 复查需要新目录。保持原问题号和原件，补充复核证据，按相同决策重开。退出 2 时查具体错版、缺件或 RECHECK 列表。退出 0 最多证明所登记的文件和回件关系可复核。尺寸、实物、机床、签审及生产另验。旧程序、绕过入口的保存动作及未登记的真实关系不受此工具保护。

## TSV 约定

UTF-8 表头以下用空格示意列分隔。文件内用制表符。摘要为 SHA-256，路径相对于受控构型目录，禁用软链和跨目录回退。正式交接须由独立范围清单锁定各原始表，不能拿交回物重生应交要求。

- functional-plan.tsv 每个目录一行。表头 `revision configuration before before_sha256 after after_sha256 groups groups_sha256 changed choices`。涉及图模时再加 `drawings_sha256` 钉住功能图册。before、after 各指一份原始工序表，工序键唯一，前序填“起点”或以“ / ”分隔，依赖为“全部”或“二选一”。自动比对整行，changed 填 auto 或追加空格隔开的变更键。增删、改挂件号需要重建受控基线。choices 填 none 或空格分隔的“合流键=选中前序键”，尚未决定填“合流键=pending”。
- groups 指向独立表，表头 `组合 工序 改变后核什么 依据`，工序为同一功能组所有工序键，空格分隔。可覆盖多个件和多个交叉组。来源应包括原始功能、接口和装配关系，不能从后续工序列表自行推定完整。
- functional-drawings.tsv 表头 `revision configuration part prior_model_sha256 model_sha256 drawing drawing_sha256 export export_sha256 proof`。part 对应工序表的件及原生实例的 child，drawing、export 分别是 view 和 derived 关系的 parent。每张主附图和每份导出各一行。比较旧件与现件摘要，主动重开换件牵涉的工序。初次录入没有旧版差分时以同一现件对照并在 changed 显式指定范围。resolved 仅供有同件实读依据的关系。archived 为历史记录待复核。缺图用 missing 填最后五列，保留实装身份。原图与脱敏导出件各自核摘要，不能相互替代。一个构型不能冒充所有应用状态。
- functional-reviews.tsv 表头 `plan_sha256 revision configuration change group members disposition evidence sha256 finding`。按输出的 change、group、members 原样回交，分别记录 recheck、blocked、reviewed。缺图和路线未定先补源，不接收纸面关闭。reviewed 只为文件证据登记，需指向本次复核记录 TSV，原件同一行须含完整计划摘要、变更键、组名、成员集合与具体结论各列。独立审查另走原程序。
- 坐标配对可调用 functional_links.station_pairs。输入应先按图纸方向、状态和同一基准换算到相同单位。公差参数仅抵消记录量化误差。点数不等、一对多、重复使用、无匹配均阻断。孔号不能从建模次序推断。
