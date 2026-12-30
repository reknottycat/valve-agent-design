# C 工作台 · 逐件证据审查（只读）

复用 configuration-graph v1、configuration-plan、BOM 派生和 config_impact，不存储另一份配置树、不增加执行或审批接口。workbench-snapshot/1 的可选 parts 子对象使用 workbench-parts/1。缺配置时旧客户端仍可读；工作台明确显示 HOLD。

## 明确选择、隔离与候选预览

既有 projection 或 serve_workbench CLI 参数：

    --config-dir /controlled/configuration
    --config-product PRODUCT-ID
    --config-id CONFIG-ID
    --config-evidence-root /controlled/evidence
    --standard-bindings /controlled/part-standard-binding.json
    --enable-pdf-preview

前 3 项同时提供，证据根默认配置目录。只从明确选择的配置图读取 Product、Configuration、PartRevision、DrawingLink、ProcessInspectionLink、Issue、现有 BOM。当前没有任务账本到产品配置的持久绑定证据，selection_scope=EXPLICIT_LOCAL_SELECTION_NOT_PROJECT_BOUND；不可按同名零件跨构型合并。配置图中的 assembly_root 是总装，其他零件按本配置列出；图 v1 occurrence 没有可信子装配父子关系，不凭名称重建层次。standalone 不产生 BOM 行。

记录源图/计划 SHA-256、零件版本、模型/图纸 Evidence ID 与 SHA-256，复用计划 fingerprint、BOM evaluate、config_impact。读取时的文件哈希检查限明确选择的文件及 64 MiB 总预算，超过预算 HOLD；使用现有受控根路径解析器拒绝逃逸和符号链接。不是完整 config_graph.audit，不替代真实 CAD/CAE、材料或工序校核。计划缺失/漂移与实际哈希改变引发审查，仅输出元数据，不传原路径或文件内容。服务原有本地账本事件桥接对 graph/plan/bindings 变更重新投影；证据字节改变最多等原有 15 秒兜底读取，不是原生 CAD 事件，不是 Agent 在线状态。

PDF 候选预览默认关闭。明确 enable-pdf-preview 后，只有同一配置下显式 DrawingLink.pdf 的证据文件、模型版本绑定、对照计划、哈希一致，且实际候选 PDF 文件在 8 MiB 内，才可能出现入口；每次请求读取同一受控账本，前后重新生成同一只读 parts 投影，再核范围、token、图、计划、目标模型、标准声明/来源状态及候选 PDF 内容 SHA。token 绑定项目、配置、图/计划/标准声明文件哈希与 PDF 哈希；标准源变化、绑定版次变化或投影撤销候选时，旧链接拒绝。仅回环既有服务，离线导入及 Orca 适配器不开放此链接；预览并非图纸审定，当前没有 CAD 交互渲染、自动截图或自行打开外部应用。

## 可选严格类型的标准绑定声明

原配置图 Evidence 是通用证据、DrawingLink.references 仅是图号/版次，不是标准物理适用条件。未具备真实标准 KB/工程签审连接前，使用显式本地文件；不从名称或自由文本猜标准关系。精确字段校验由 workbench_parts.validate_bindings 实现。

合成声明示意（所有代号均虚构，真实使用必须换成控制目录中真实记录；Hash 为占位，不能直接使用）：

    {
      "schema":"part-standard-binding/1",
      "product_id":"PRODUCT-SYN",
      "configuration_id":"CFG-SYN",
      "graph_revision":"G1",
      "bindings":[{
        "binding_id":"BIND-SYN",
        "part_id":"PART-SYN",
        "part_revision":"R1",
        "model_sha256":"<64 lowercase hex>",
        "standard":{
          "code":"SYN-STANDARD","edition":"SYN-EDITION","clause":"SYN-CLAUSE",
          "locator":"Synthetic page 1","source_evidence_id":"EV-SYN",
          "source_sha256":"<64 lowercase hex>",
          "validity":"UNKNOWN","valid_until":null
        },
        "applicability":{
          "status":"UNKNOWN",
          "conditions":[{"property":"synthetic property","operator":"EQ","value":"synthetic value","unit":null}]
        },
        "verification":null,
        "human_review":"NOT_REVIEWED"
      }]
    }

standard.validity：CURRENT_DECLARED / EXPIRED / UNKNOWN；valid_until：ISO 日期或 null。声明当前不等于官方核验，过期或未知 HOLD。适用状态 APPLICABLE_DECLARED / NOT_APPLICABLE_DECLARED / UNKNOWN；条件操作 EQ, NE, GT, GE, LT, LE, IN，值用字符串，单位可 null。不比较物理量、不推断适用性。来源 ID 必须属于该对象或其显式链接节点的 evidence，散列须匹配真实文件。

verification 可为 null，或包含 artifact_id、run_id、sha256、result（PASS_DECLARED / FAIL_DECLARED / UNKNOWN）。只有实际当前项目账本中同一运行/证据哈希匹配才显示 ledger_artifact_match；匹配只表示当前账本存在相同运行及产物哈希，尚不能证明这次运行关联该零件、该构型、该工况或该条标准，更不能证明符合性。人审声明仅 NOT_REVIEWED、REVIEW_REQUESTED 或 UNKNOWN；禁止输入 APPROVED、SIGNED、代签身份。引用、符合性、签审独立展示，始终 NO_TRANSFER，缺证 HOLD。图版/零件版/model SHA/来源换版不一致触发 STALE 及已有依赖影响分析，未决不能自动通过。

## R1 来源适用性和验证上下文

`--standard-bindings` 仍可读取 `part-standard-binding/1`。R1 工况核对选择 `part-standard-binding/2`，保留上面的逐件字段，在根对象增加以下字段。

```json
{
  "project_id": "SYN",
  "graph_sha256": "<configuration-graph.json 原始字节的 SHA-256>",
  "r1_sources": {
    "research_basis": "EV-R1-BASIS",
    "variant_input_matrix": "EV-R1-MATRIX"
  },
  "duty": {
    "variant_id": "522-35.4179-02",
    "medium": "seawater",
    "temperature_degC": [-2, 50],
    "drawing_note": 4
  }
}
```

两个证据须由该零件或其显式链接节点引用，并位于授权证据根内。原件来自本仓库固定修订 [aa80b87b](https://github.com/reknottycat/valve-agent-design/tree/aa80b87b6ee9617754101a238f70bec99393ad9a/runs/20261006/CALCULATIONS/R1/sources)，分别为 `C4/T06/research_basis.json` 和 `C2/T06/variant_input_matrix.json`。投影核对固定原字节的 SHA-256，读取矩阵 `service_cases`、型号允许图注和图注适用型号，并用研究依据交叉核对 base 工况。只检查 base 与 -02 的精确组合。海水 −2 至 50°C 图注 4 适用于两者，28% 氯化钙 −40 至 50°C 图注 5 仅适用于 -02。未知字段留空或用 null，结果为 HOLD。

每件零件在同一 R1 工况下只登记一个条款绑定。`standard.code` 填 `R1-MATRIX`，`edition` 填上述完整修订 SHA，`clause` 与 `locator` 按图注填写（例如 `note 4` 和 `notes 4`）。来源 ID 与散列填写矩阵证据。`applicability.conditions` 用四条 EQ 声明逐项对应 `duty`，值填字符串（如 `"[-2, 50]"`），温度单位填 `degC`，其他单位用 null。

投影输出 `kb_source_status`、`source_applicability`、`reference_status` 与原因。来源经核对且工况匹配时，引用状态为 `SOURCE_APPLICABLE_ENGINEERING_HOLD`。工况不符时，适用性为 `NOT_APPLICABLE`，引用状态给出不适用或与声明冲突。缺件、版本不符、相互矛盾或超出型号范围时，状态和原因可在原逐件证据视图与快照中查看。

验证执行方可在同一运行的账本下，用现有 `link_artifact` 登记类型为 `workbench_verification_context` 的独立原件。授权证据根内的副本位于 `verification/<原件 SHA-256>.json`，大小最多 4 KiB。原件仅含六个字段。

```json
{
  "schema": "workbench-verification-context/1",
  "context_sha256": "<执行所用的上下文 SHA-256>",
  "task_id": "SYN-E1-VER-001",
  "run_id": "SYN-E1-VER-001#R1",
  "artifact_id": "ART-CONTEXT",
  "result": "PASS_DECLARED"
}
```

上下文摘要对 UTF-8 JSON 字节计算 SHA-256，序列化参数为 `sort_keys=True, separators=(",", ":"), ensure_ascii=False`。对象字段为 `project_id`、`product_id`、`configuration_id`、`graph_revision`、`graph_sha256`、`plan_sha256`、`part_id`、`part_revision`、`model_sha256`、`binding_id`、完整 `standard`、`r1_sources` 和 `duty`。图摘要覆盖登记图版、模型与证据版本。执行方按实测所用输入登记，工作台读回固定原件、账本和当前上下文进行交叉核对。关联状态为 `CONTEXT_MATCH_ENGINEERING_HOLD` 时，具备同上下文的记录。两种均适用的 -02 工况之间切换也需要独立关联。人工签审保持 `UNVERIFIED`，工程结论保持 HOLD，交付权限保持 `NO_TRANSFER`。

## 验收

- 配置与产品不一致拒绝，另一个配置的同名零件不出现。
- 错版、来源不匹配、过期、缺证、错 run、计划漂移、模型真实字节变化不得标绿；伪签审拒绝。
- 只有授权且真实匹配的 PDF token 可由回环只读入口读取，错误配置/过期 token/任意路径拒绝。
- SSE 变化只更新状态；intake/settings/experiment 编辑节点与 IME 生命周期不被重建。
- 未完成：真实 CAD 渲染器、子装配明确父子契约、正式标准全文与工况计算、独立签审权威绑定、实际业务配置及图纸试验与真人验收。

合成回归：python3 -B -m unittest discover -s framework/foundation/tests -p 'test_workbench*.py' -v。不运行工程求解、不写生产 ledger。
将 `WORKBENCH_R1_FIXTURES` 指向存有两份固定原件的目录，可运行同一套测试并检查原始字节。图、模型、账本、验证原件和人为错标仍使用测试样例。
