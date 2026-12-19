# WF-001 执行来源与独立签认

## 现有入口

`engineering_workflow.py review`、`join` 和 `next` 读取同一套复审记录。原文字证明必须先完整。凡申报通过，额外核对站点预登记、原程序的运行记录、独立检查和签署来源。未核的任务显示待审或受阻，关联前置项不能被跳过。没有关联问题号的疑似通过项也会在续办时出现。ER 的 ACCEPT 和 CLOSE 缺来源时保持受阻，不能从待办中消失。早期工作可继续，原卷无需改写。

**原始申报、来源已核、工程正确、生产放行是四件事。** 退出成功、文件摘要、两个人名、第二个模型以及工作台历史中的“通过”均不足以代替独立签审。旧卷只追加真实的新核验，禁止补签旧时间。保持 NO_TRANSFER。

## 站点准备

部署前由独立的站点管理人核对人员和授权。实际执行、复核及批准账号须分别持有自己的签名能力。由管理员维护以下两个严格 TSV，首行为字段名，列间为制表符。不可由案卷或普通 Agent 写入。工具只读取固定路径，不接受环境变量、项目内公钥表及自选配置。站点需保护运行中的核验器和 Git 公共账本，不能让提交者替换验收程序。

- `/etc/wf-001/people.tsv` 使用 `id name role public_key`。前三列与项目人员表一致。公钥为无注释的 `ssh-ed25519` 公钥行。执行者为 engineer，复核者为 reviewer，另行关闭问题的是 approver。不同角色的姓名和公钥都必须不同。
- `/etc/wf-001/active.tsv` 使用 `id project kind subject plan_sha`。由站点独立核查计划、工具源码、验收范围和原始要求后，按 `plan.tsv` 前述对应字段和全文件 SHA-256 登记。每个项目、对象类型和对象号只可有一条当前授权。撤销旧票后保留历史归档，禁止重用同一次尝试。表、目录和父路径必须由系统管理员持有，普通运行账号不可写，不能用软链接替换站点文件。
- 站点未配置、来源读不到或缺少系统 OpenSSH 时保持待核。工具不安装密钥、不自动注册登记人、不在工作台调用工程软件。私钥和凭据严禁存入工单、仓库及日志。

## 如何运行

下例沿用同一份记录。先执行常规派工与接单，尚未运行之前再登记计划。参数值来自原动作和人员表。`RUNNER` 和 `VERIFIER` 是经管理人检查的两个不同的独立 Python 文件。`INPUT` 与 `BASIS` 为来源号。真实项目按实际要求指定逐项检查编号，不能直接以示例充数。

```sh
wf() { python3 -IB framework/tools/engineering_workflow.py "$@"; }
proof() { wf evidence "$1" "$RECORDS" --workspace "$WORKSPACE" --kind ER --subject "$ISSUE" "${@:2}"; }

proof plan --revision "$VERSION" --decision "$DECISION" --action "$ACTION" \
  --attempt "$ATTEMPT" --input "$INPUT" --basis "$BASIS" \
  --runner "$RUNNER" --verifier "$VERIFIER" --checks "$CHECKS" \
  --executor "$EXECUTOR" --reviewer "$REVIEWER" --approver "$APPROVER"
```

`plan` 只生成候选。记录打印的 `$RECORDS/evidence/<票号>` 为下文的 `$BUNDLE`。等待独立站点审核登记。ER 必须在原派单处于 DISPATCHED 时准备，绑定共享 Git 日志中的决策、行动、尝试、输入、派工及接收记录。独立任务改用 `--kind TASK --subject 任务号`，不传 approver。只有本来就无派工台账的独立任务才能在站点核准后用 `--decision DIRECT --action 任务号`。ER 不支持此方式。

1. 执行方在受控环境显式执行 `proof run --tool "$RUNNER"`。适配器按固定命令 `python -IB entry.py input basis product` 运行，工作目录内是输入与验收依据的副本。运行器创建独立的 `product`。工具记录时间、运行时、退出码、工具、输入、产物、标准输出与错误输出摘要。只支持 120 秒内结束的单文件适配器。临时目录不提供安全沙箱。仅可运行经授权的工具。长时或专有求解器须另行接入受控采集，不能以手填回执替代。
2. 执行方核对控制台原始输出和运行器实际读入后独立签署 `run.tsv`。按原 WF 的 `claim --state return` 交回与 `product` 字节一致的文件，提供对应尝试号、真实量测和退出码。未交回、已退回或已重开不能进入独立核验。独立无派工任务按站点登记的任务票核对。
3. 复核方在独立环境执行 `proof check --tool "$VERIFIER"`。验证器从副本重新取数，应按预登记顺序向标准输出逐行发出 `检查号<TAB>PASS<LF>`。任何一项缺失、重复、跳过、失败、额外检查或非零退出都不通过。诊断写入标准错误。验证器本身必须预先经过反例审查。单纯打印 PASS 的工具不得登记。
4. 复核人核对原件及反证后按原格式登记对应任务证明和最新任务事件，或 ER 的 CHANGE、SUBMIT、ACCEPT。SUBMIT 必须引用本轮真实产物和另外的影响复查依据。运行 `proof review`，复核者独立核对并签署 `review.tsv`。该签署绑定执行凭据、检查结果、原始台账、证据及最新事件。登记动作本身不证明通过。
5. 仅 ER 需要批准方核实后另行登记 CLOSE，运行 `proof close` 并由批准者签署 `close.tsv`。最后用 `proof inspect` 查来源，再用原 `review` 和 `next` 核查全部门槛。检查签名不能替代原条件核查或产品放行。

每一角色只在自己受控的终端，对确认过的本阶段文件执行一次下列签署。`PHASE` 按角色取 run、review 或 close。所选密钥由该角色自己持有，内置流程不接收私钥。签名文件保留在原文旁。平台采用 [OpenSSH 的签署和核验接口](https://man.openbsd.org/ssh-keygen)。

```sh
ssh-keygen -Y sign -f "$MY_SIGNING_KEY" -n "wf001-$PHASE" "$BUNDLE/$PHASE.tsv"
```

## 中断与复审

已启动阶段在同一 Git 公共目录一次性占用尝试。换输出目录不可重复运行。核对已经形成的记录，能继续签认的只继续未做环节。部分执行、检查失败时保留日志，按原问题号办理失败、退回或重开，不能清空记录重来。跨机器防重还依赖站点统一派单。连续失败后的咨询仍按原上限执行。验收依据、版本、原件、签署身份或当前派单改变时重新核验，旧签名不得移用。

隔离测试通过临时身份检查真实签名及状态流转，不会登记正式身份。运行 `python3 -B -m unittest discover -s framework/tests -p test_execution_evidence.py -v`。
