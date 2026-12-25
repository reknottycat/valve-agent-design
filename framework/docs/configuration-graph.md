# WF-001　配置图与改版复查

先分清一次交付包括哪些装配状态。独立清单列出每个构型的应有件、版次、数量与计量单位、原生和阅图视图、适用工序与检验、参数及上下游用途。候选、历史、试装、包络、预孔、装后与自由件分别取证。未决按使用范围开问题，缺件不可从现有文件倒推为无需交付。

## 输入和责任

- 按 [V1 格式](../tools/configuration-graph.schema.json) 在受控目录存放 configuration-graph.json。每次用唯一对象 ID。节点有证据引用、配置归属、原始状态和显式前提。文件使用相对证据根的路径。Evidence 还要说明定位。由 CAD 读取脚本或人工核读导出身份、视图、标注、实例和矩阵。本检查不会凭扩展名判断几何正确或从 PDF 自动恢复原生数据。
- Product 下分 Configuration。assembly 以装配实例计件，允许一个 role 为 assembly_root 的 PartRevision 表示总装自身，挂装配视图且不重复计重。独立件用 standalone，不产生装配实例或 BOM 行。以 count_unit 锁定件、对或套的口径。装配实读的十六元矩阵按九项旋转、三项平移、比例和三项保留值登记。
- AssemblyOccurrence、BOMRow、DrawingLink、ProcessInspectionLink 分别绑定零件版本 ID、状态和模型摘要。工检项指向同件的实际图纸视图。工检之间及装配复查需要的附加关系用 depends 显式登记。图注中的版本从源注提取，不能用索引中的新值覆盖原文。跨构型共用一页时按视图分别绑定。
- Parameter 的语义键为构型、零件版本、状态、特征、物理量。工检与图纸读数用 uses 按参数 ID 逐一比对值、单位、测量基准与状态。禁止按相同数值配对。质量是 kg 十进制字符串，未知用空串。比较容差 0.000001 kg 只用于账面换算，不能用作产品允差。校验器不证明密度或供货条件。
- 跨态、跨构型只需触发复核时，Issue.review_sources 指向同一产品的 Parameter，affected 指向该问题所在配置的复查对象。只传播复查义务，禁止代填数值。活动问题在 V1 内不可自行结案。需在外部复审核凭处置，保留旧记录后另建受控版本。
- 配置图之外单独保管 configuration-plan.tsv。首行按顺序为 revision、id、kind、config、target、state、unit、digest，以制表符分隔。revision 是整次核对登记号。局部图版和零件版在节点内。没有的列留空。按独立要求登记全部节点和应有关系，最后一列用 config_graph.fingerprint 计算目标节点的规范化摘要。只锁定已确认的对照范围，不能由待核图遍历后直接宣布齐套。检查入口不会刷新计划。初始计划的真实性仍需外部核定。
- 如资料目录只读，项目根下 coordination/handoffs/WF-001/configuration-index.tsv 可以单独绑定原目录。列依次是 register、folder、revision、graph_sha256、plan_sha256，前两列为原引用表目录和新配置图目录相对项目根的路径。要求图内证据指向原 revision-plan.tsv、revision-refs.tsv。一个来源解析到多条绑定时停止。保留旧登记，换版换目录。登记表自身须由主线控制。

## 调用

    python3 -IB framework/tools/engineering_workflow.py config-check 核查目录 --revision 登记号 --out 新结果目录
    python3 -IB framework/tools/engineering_workflow.py config-check 新目录 --revision 新登记号 --previous 旧目录/configuration-graph.json --out 新差异目录
    python3 -IB framework/tools/engineering_workflow.py revision-check 原目录 --revision 登记号
    python3 -IB framework/tests/test_config_graph.py

config-check 可用 --root 明示证据根，--changed 对象ID 追加影响分析起点。普通 start 随附件发现同目录或上一级的两张表、已登记的来源路径或上次配置凭据。分离输入可显式带图文件和 --configuration-root。签入后 configuration.pin 参与任务摘要，接续与汇合重验实际文件。换件检查也识别已登记目录，手动分离可用 --configuration 与 --configuration-root。无配置的历史资料只沿用原专项核对结果，不获配置合格结论。已签入任务禁止省略控制文件。

## 判读和停止

退出 0 仅表示登记范围内检查无冲突，仍为 NO_TRANSFER。退出 2 时凭 issues.tsv 和 blocked.tsv 定位未核来源，依据 impact.tsv 的最短路径找需重验对象。解析失败可能在写表前停止。status.tsv 保留原状态和本轮有效状态。STALE 优先展示，其他缺证为 BLOCKED，未变不等于已批准。改动前后边集取并集，删件同样追旧使用者。诊断用副本与实际图纸分开。图模改版后按原流程重新冻结、两轮审图、独立复核。缺失的物理关联需从独立要求补入，程序不会发现一条在计划和事实中同时缺失的任意关系。

适用范围为已导出并登记的资料。项目以外的副本、未接入的脚本和在 CAD 内尚未落盘的变化不在保护范围。不可据此替代交付清点、装配干涉、密封试验或生产审批。
