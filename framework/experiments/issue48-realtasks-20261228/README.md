# #48 公开真实题源核验：HOLD

核验时间：2026-12-28 UTC。原委托为 issue #48“科研循环升级”的公开真实题集第一版。基线 `266e58b8c733215bc50ea3a4906178e85d9ce4a3`，远端 consolidated-main 同 SHA（`git ls-remote origin refs/heads/consolidated-main`）。[issue #48](https://github.com/reknottycat/valve-agent-design/issues/48)、[PR #52](https://github.com/reknottycat/valve-agent-design/pull/52)、仓库 method-trial 和 benchmark/protocol.md 已只读核对。#48 要求至少 10 道未见有效任务，另有对照；method-trial 还要求至少三族及 stop、unrelated、counter、repeat、reorder。PR #52 的 SOFC-Exp 11 题已被实际调用且只有一类，本轮不复用。

**状态：HOLD；此处是来源排查回执，不是冻结试卷或通过报告。** 未确认至少 10 道覆盖三族、可独立复核且合乎许可的任务，也不能证明题目对待测系统未见。不得按本记录启动盲测或晋升。公开 benchmark 数据不自动构成未见集；独立保管人必须核对实际模型及工具历史、隔离可见材料，并另行封存评估器和金标。无独立审题或签认。本次没有模型调用、真实计分或受控晋升。

## 边界与比较

固定条件：零付费、无需新增账号凭据、最多三候选，不更改生产入口或 #44/#47，不扩大检索。本次仅选最小取证路径，不选用任何候选作为合格题集。停止或重开：要取得同版、可合法使用的题目与可复算金标，独立审查至少 10 题和三族并核对未见与对照，才可重新判断。

| 候选 | 固定公开来源与许可 | 数量、任务族、判分 | 成本、凭据与结论 |
| --- | --- | --- | --- |
| SciCode（优先补证） | [代码 e3158ea](https://github.com/scicode-bench/SciCode/tree/e3158ea011d4235245a547460d3688d7ccbf9900)，[数据 4510f6a](https://huggingface.co/datasets/SciCode1/SciCode/tree/4510f6a6aa27c43fad7b43da2c59602a86e88480)。代码 LICENSE 为 Apache-2.0；[数据卡](https://huggingface.co/datasets/SciCode1/SciCode/blob/4510f6a6aa27c43fad7b43da2c59602a86e88480/README.md)标注 Apache-2.0，分发须遵守许可、保留声明并标记变更。外置金标文件许可及版本**未核**，不能推定由代码许可覆盖。 | 80 个主问题、338 子问题；物理、数学、材料、生物、化学；数据浏览器显示 test 65、validation 15。源 README 将问题描述为从真实研究问题转化的科研编程题；这不等于整个研发循环。测试执行比较结果与数值金标。[README](https://github.com/scicode-bench/SciCode/blob/e3158ea011d4235245a547460d3688d7ccbf9900/README.md) 要求另行下载 Google Drive 的 `test_data.h5`。 | 数据浏览器可读且标记 ungated，无须新增账号即可阅读数据卡；完整金标下载及其固定字节、许可、依赖和本环境离线运行未核，零付费完整复现尚不能确认。README 模型 API 示例需要凭据；本地模型另议，不能假设已有额度。本轮不将其题目计为合格。 |
| Anikethh/ResearchGym（不同于仅凭名称可推断的 PR #52 切片） | [代码 0adc08e](https://github.com/Anikethh/ResearchGym/tree/0adc08e93754b606d8a76055ed2f1c9574504312)。仓库根目录未见 LICENSE，部分子目录有各自 LICENSE；不得把子目录许可扩大到全仓或全部题目。 | [README](https://github.com/Anikethh/ResearchGym/blob/0adc08e93754b606d8a76055ed2f1c9574504312/README.md) 列 5 道 test，跨视觉、检索、强化学习、材料 NLP 和时序；评价量化指标是否改善基线。五题不足 10 道，不能拆成伪独立题。 | 官方默认 12–24 小时、10 美元 API 预算，配置至少一种模型服务 key，某些任务另需资源；零付费及无需新凭据完整复现未证。排除。不能仅凭同名断言它是 PR #52 的 SOFC 数据来源。 |
| SWE-bench Verified | [评测代码 02e7a74](https://github.com/SWE-bench/SWE-bench/tree/02e7a74ffd0b707aab73d203fe87bdc7c76afc8e)，[数据 78f471b](https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/tree/78f471bf655a3137b2e8a75af1501690ec009ec3)。代码 MIT；数据卡未标数据许可，底层问题、补丁与项目许可须逐项核查，不能从代码许可推及数据。 | [数据卡](https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified/blob/78f471bf655a3137b2e8a75af1501690ec009ec3/README.md)说明 500 个经人工核验的 GitHub issue/PR 对；单元测试检查修复前后行为。覆盖软件问题而非直接证明科研循环或三种研发任务族。 | 代码 README 建议 Docker、120GB 空间、16GB 内存和 8 核；公开数据 ungated，但本机完整环境、依赖和零付费执行未核。模型 API 非必要但使用时凭据另议。排除：数据许可和三族适配均未核。 |

第一轮：按 issue 和现有协议限定研究循环、公开性、题量及预算，查三个官方仓库和数据卡。第二轮：检查固定 commit、代码 LICENSE、数据卡、数据结构和测试接口；不是把二手摘要当作许可。相反解释：SciCode 的测试字段可能足够复核部分题，也可能依赖外置 `target`；必须逐题读取及复算，不能由数据集有测试字段推断整套金标齐全。当前未实际下载或核算 `test_data.h5`。

## 排除与不确定项

- SciCode test `problem_id=11`（[数据集](https://huggingface.co/datasets/SciCode1/SciCode/tree/4510f6a6aa27c43fad7b43da2c59602a86e88480)）公开浏览结果中的主测试使用变量 `target`，目标数值未在该测试表达式中给出；不能仅凭表达式复算，排除直至核查对应外部数据和许可。测试分步内容的浏览输出被截断，不声明所有子题均不可解。
- SciCode test `problem_id=77` 的主测试浏览结果被截断；输入说明出现 `P_target` 单位行混入残余文字。未核全题、测试和裁定前排除，不能根据片段补写金标或判定必然不可用。
- ResearchGym 五道 test 总量不足；SWE-bench Verified 数据许可、任务族适配未审；均不计入有效任务。
- 没有编造 10 道正常题或对照。也没有哈希一个不存在的题集，或产生伪评分回执。下方校验只覆盖本核验记录。

## 可复核与下一步

在本目录运行 `sha256sum -c SHA256SUMS` 检查报告字节；该检查只证实本报告未被改动，**不验证来源真伪、任务金标、未见性或评分接口**。本轮没有完整题集、自检评分接口或模型实验，无法报告其退出码。变更报告须重算 SHA256SUMS，且该清单本身不是独立签认。

最小后续行动：由具备权限的独立保管人核查 SciCode 官方 README 链接的数值金标是否公开可获取、其许可、固定哈希和与数据版本的对应关系；在无需付费或新增凭据前提下抽取并逐题复算至少 10 个覆盖三族的可交付任务，独立设计并审查五类配对对照。任一不满足继续 HOLD。确定真实待测系统的历史后核验未见、独立封存，预算、候选、D、评审角色及同模型同预算另按现有 method-trial 预登记。公开试题选择和金标不能被当作隐藏测试；不通过本报告自签。

## 2026-12-28 续查：金标文件已定位，本机读取受阻

本次继续核验同一 SciCode，不扩展新的 benchmark。结论仍为 **HOLD**：未读取金标字节或逐题复算，不能冻结题集、对照和评分器。以下状态是实际工具响应，不代表上游不存在文件或其对所有人不可访问。

1. 固定版本 [官方 README](https://github.com/scicode-bench/SciCode/blob/e3158ea011d4235245a547460d3688d7ccbf9900/README.md) 指向 [Google Drive 文件夹](https://drive.google.com/drive/folders/1W5GZW6_bdiDAiipuFMqdUhvUaHIj6-pR)。本环境执行 `curl -IL --max-time 20 'https://drive.google.com/drive/folders/1W5GZW6_bdiDAiipuFMqdUhvUaHIj6-pR?usp=drive_link'` 返回代理 CONNECT `HTTP/1.1 403 Forbidden`，curl 退出码 56。云环境网络策略已生效且未列 drive.google.com；这是环境出站阻断，不是 Google 对文件权限的结论。
2. 用现有 Google Drive 连接按官方文件夹列目录成功，发现 [test_data.h5](https://drive.google.com/file/d/17G_k65N_6yFFZ2O-jQH00Lh6iaw3z-AW/view)，大小 1,049,345,865 字节，修改时间 `2024-07-05T00:17:09.000Z`。Google 元数据给出的 SHA-256 为 `48b0272a88b17dbd29777c217e1b4fb2b019b92e11cc2add847409db9541b890`，MD5 为 `96d5d815aee54434deba01eb27646f22`。这是**服务端元数据，不是本地实际计算的哈希**。文件夹和文件均返回 `shared: true`，但权限元数据未返回，`source_visibility_status: access_not_verified`；故连接能列出不证明匿名可下载。不存在已验证的官方文件版本历史或数据与此哈希绑定声明。
3. 连接对该文件执行 `fetch(download_raw_file=true, include_base64=false)` 返回 `HTTP 413`：`File too large to download: 1049345865 bytes exceeds the 268435456-byte limit.` 因此未下载、未落盘。当前环境有约 30 GiB 空闲，但空间充足不解决连接的请求上限。
4. [官方 Hugging Face 数据固定版本](https://huggingface.co/datasets/SciCode1/SciCode/tree/4510f6a6aa27c43fad7b43da2c59602a86e88480) 的目录仅含 `.gitattributes`、README 和 `problems_dev.jsonl`、`problems_test.jsonl`，未包含 HDF5。数据卡标注 Apache-2.0，但没有明示外置 Drive 文件许可。官方 [scicode.py](https://github.com/scicode-bench/SciCode/blob/e3158ea011d4235245a547460d3688d7ccbf9900/eval/inspect_ai/scicode.py) 用 `step_id` 和测试数从 HDF5 装载 `target`；[parse.py](https://github.com/scicode-bench/SciCode/blob/e3158ea011d4235245a547460d3688d7ccbf9900/src/scicode/parse/parse.py) 使用 `<step_id>/test<序号>` 寻址。可见接口的对应机制，但由于没有读取 HDF5，未确认该文件的具体键、完整覆盖和与固定数据版本的逐项一致性。
5. 发现非官方公开镜像 [xantheocracy/scicode-mirror@2f903a64](https://huggingface.co/datasets/xantheocracy/scicode-mirror/tree/2f903a64a1c4eb62c7c649b0caf7ecb2c0217590)，列出的 `test_data.h5` 大小与 Drive 文件一致，镜像卡仅含 `license: apache-2.0`。相同大小不能证明同一文件，第三方标签也不能单独证明版权人对官方外置文件的许可。`curl -sS -L --max-time 20 -o /dev/null -w 'HTTP %{http_code}\\n' 'https://huggingface.co/datasets/xantheocracy/scicode-mirror/resolve/2f903a64a1c4eb62c7c649b0caf7ecb2c0217590/test_data.h5'` 在本环境返回 `HTTP 000`、`curl: (56) CONNECT tunnel failed, response 403`；Hugging Face 连接的文本读取则返回 `binary file type; use hf_repo_paths_info for metadata`，不返回文件字节。镜像尚未校验 SHA-256，不能视为官方一致。

**具体阻塞和最小下一步：** 在允许匿名访问上述文件的环境中取得实际文件，计算 SHA-256 并与 Google 元数据比对；核实其许可或使用条款、版本与测试的对应，离线读取全部候选测试键后逐题复算。若允许的匿名路径仍不可用或许可不允许评测，则按委托停止。之后才能制作并自检至少 10 题及五类对照；未见性、独立保管和签认仍须独立角色确认。本次未调用付费模型、未生成真实模型结果，也没有题集或评分自检退出码。
