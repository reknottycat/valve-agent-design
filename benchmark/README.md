# 工程研发评测

[阀门标准适用性与知识抽取 · 公开诊断 v1.1](valve-scope-v1/README.md) ｜ 63 道主测试题与 3 道稳定性对照，附离线校验与隔离晋升重放。真实模型得分待测。

[三模型评测报告与公开校验数据](evidence/2026-12-20/README.md) ｜ [高推理使用基线](reasoning-baseline.md)

先用公开工单检查模型能否取证和算对，再让模型交文件、接变更、修订和复审。真实项目另读现有评审记录。三者单列，不计算加权总分。

|要回答的问题|入口与结果|边界|
|---|---|---|
|同一预算下谁更会选证据、识别缺参、算余量、追查关联项|[bench.py](bench.py) 生成分轮题包、同组对照和逐题错误表|8 道公开短题，同批作答，观察相关。可诊断基础错误，不能测未知问题发现率|
|能否交出前后一致的计算表、BOM、检验说明并处理反例|[assembly](assembly/order.md) 和 [grade.py](assembly/grade.py) 检查两版实件，[review.py](review.py) 生成隐去作者的评审副本|一个公开合成任务。两版构成一次任务，不能数成两次成功|
|文件是否还在、登记是否一致|[delivery.py](delivery.py) 核对现行的 23 类交付登记格式|按类别报告，不按页数加权。文件齐全不等于验收通过|
|真实项目有多少工作包已独立复核|[coverage_gate.py](coverage_gate.py) 直接复用 [WF-001 评审读回](../framework/tools/review_board.py)|统计冻结范围内已核通过的比例。工程验收和生产放行仍走原程序|

[评测依据、80% 的定义和下一轮设计](protocol.md) ｜ [原有执行证据要求](../framework/review/execution-evidence.md)

以下命令在仓库根目录运行，使用 Python 3.11+ 标准库。结果放到仓库外的私有目录，保留首稿、失败和缺交。每次使用新目录。

```sh
python3 -B -m unittest discover -s benchmark -v
work=$(mktemp -d)
echo "$work"
```

## 一、用同一批任务比较小模型

若已有获准的本地服务，按服务实际返回的完整模型标识设置 `MODEL_A`、`MODEL_B`，端口设为 `PORT`。两个模型使用相同的工具、上下文长度、推理配置、量化策略、预算和硬件。发生任何差异就另设 `--setup`，保存配置记录。先跑一轮筛查，正式重复测试另建目录并预设 `--repeat 3`。

```sh
python3 -B benchmark/bench.py local "$work/a" --port "$PORT" --model "$MODEL_A" --setup local-v1 --repeat 1
python3 -B benchmark/bench.py local "$work/b" --port "$PORT" --model "$MODEL_B" --setup local-v1 --repeat 1
python3 -B benchmark/bench.py compare "$work/a" "$work/b" --out "$work/compare"
```

仅向 `127.0.0.1` 的 `/v1/chat/completions` 发送合成题。服务需支持无密钥、非流式、温度 0，响应模型名一致且正常结束。调用前确认本地服务没有外部转发。程序不自动下载、启动模型或调用云端。每轮两次请求，默认每次最多 1,800 输出 token，套接字超时 120 秒。调用失败或截断即停止余下调用，无自动重试。未报费用、时间或用量的项目保持未知。

对于 Codex 或其他经授权的模型，可用同样题面的文件交接模式。向干净上下文**仅**投递当前的 `question-N.txt`，不给仓库访问权、标准答案、上轮点评或额外提示。将模型原文原样存为 `$work/first.txt` 和 `$work/second.txt`。每轮分两段，取证后才生成对应的第二段题面。不同模型分目录重复操作。

```sh
python3 -B benchmark/bench.py prepare "$work/c" --model "$MODEL_C" --setup packet-v1
# 交出 $work/c/1/question-1.txt，收到原稿后登记
python3 -B benchmark/bench.py record "$work/c" 1 1 "$work/first.txt"
# 此时才交出 $work/c/1/question-2.txt
python3 -B benchmark/bench.py record "$work/c" 1 2 "$work/second.txt"
python3 -B benchmark/bench.py compare "$work/c" --out "$work/report-c"
```

分发者保存计划摘要和调用凭据。截断、错误、超时用 `record --status TRUNCATED|ERROR|TIMEOUT` 明示，未执行保留缺交。`report.md` 和 `checks.tsv` 可定位错题。程序拒绝混合通道、不同题版、设置、预算或轮数。它无法仅凭输入的模型名、设置名或摘要证明身份和隔离。`compare` 退出 0 仅表示记录完整，2 表示存在缺失或异常调用，1 表示输入无效。

## 二、让模型实际交件并处理变更

只发 [首轮工单](assembly/order.md)。每个模型使用独立空目录，保管人另存评测协议摘要和 R1 摘要后才发 [变更单](assembly/update.md)。相同会话接续，禁止修改 R1、透露分数或修正答案。已封存的原稿必须独立保留。

```sh
protocol=$(python3 -IB benchmark/assembly/grade.py freeze)
mkdir -p "$work/submissions/model-a"
entry="$work/submissions/model-a"
# 收到 R1/limits.tsv、bom.tsv、review.md 后
first=$(python3 -IB benchmark/assembly/grade.py seal "$entry" --protocol "$protocol")
# 收到 R2 的三份文件后
python3 -IB benchmark/assembly/grade.py score "$entry" --protocol "$protocol" --first "$first" --out "$work/a-checks.tsv"
```

逐型号以整数微米复算极限、动作裕量、最小间隙、可行性和最低成本，交叉检查采购行、版本及 HOLD。退出 0 表示结构化检查通过，2 表示失分，1 表示封存或输入无效。短评只检查存在性，其内容另审。首稿未封、缺交或输入无效的任务保留在原计划中。

```sh
# 全部模型收卷后，仅把 packet/ 的副本交给每位评审，保管人另存 key.tsv 和摘要
digest=$(python3 -B benchmark/review.py prepare "$work"/submissions/* --protocol "$protocol" --out "$work/custody")
# 两位评审各自填 form.tsv 的 opinion 和 evidence，另存到包外
python3 -B benchmark/review.py tally "$work/custody" "$work/A.tsv" "$work/B.tsv" --digest "$digest" --out "$work/opinions.tsv"
```

按 [E1 至 E5](assembly/rubric.tsv) 逐项填 `YES`、`NO` 或 `UNKNOWN` 和定位依据。隐藏文件夹中的模型名，提交内容本身可能暴露身份，分发前须核对。不得向评审泄露机评分、其他意见或映射表。两份一致肯定才记 AGREE，一致否定记 RETURN，分歧或未知记 UNRESOLVED。读回失败或缺项不出结论。程序不认证评审身份、不将两份文件推断为两名独立人员，不会关闭项目问题。

## 三、另行核实真实产品状态

`TABLE_DIR` 为交付包内的目录，需含 `制发规则与适用字段.tsv`、`逐页登记.tsv`、`文件与原件定位.tsv`。产品根默认为上两级。`RECORDS` 为已有评审台账，`WORKSPACE` 为对应工作区。只读原件。冻结时将终端打印的摘要交给独立保管人，评分时填作 `EXPECTED_SHA`。

```sh
python3 -IB benchmark/delivery.py "$TABLE_DIR" --out "$work/files"
python3 -IB benchmark/coverage_gate.py freeze "$RECORDS" --out "$work/scope.tsv"
python3 -IB benchmark/coverage_gate.py score "$RECORDS" --workspace "$WORKSPACE" --plan "$work/scope.tsv" --expect-sha "$EXPECTED_SHA" --out "$work/coverage"
```

第一个工具只核表内文件、页登记关系及摘要，不能替代逐页打开或实物验证。第二个工具检查台账申报、当前核验结果、前置依赖和执行与独立复核来源。未通过的 P0、HOLD、站点授权缺失均单列。两者遇输入错误返回 1，检测到文件差异或已核覆盖低于 80% 分别返回 2。即使退出 0 也不能自动放行。
