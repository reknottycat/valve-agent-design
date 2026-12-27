# ADR 47  确定性步骤的批内复用

2026-12-28，针对 [#47](https://github.com/reknottycat/valve-agent-design/issues/47)。保留现有 CLI 和 WF-001，只合入公开实验。工程运行没有启用缓存、常驻服务或第二套 MCP。选型依据为相同验收下的增量收益、权限与回收、平台适配和维护成本。

| 路线 | 已核证据与取舍 | 重新评估条件 |
| --- | --- | --- |
| A 首选，短命令和批处理 | [命令桥](../foundation/env/command_bridge.py) 已支持显式参数、超时和回执。固定小链能复用已有影响分析，热运行仍保留独立复核。 | 出现有重复成本记录的真实消费者，再核依赖覆盖、竞争写入和总成本。 |
| B 备选，SoL-Studio | [Chain](https://github.com/NVlabs/SoL-Pi/blob/9f549646f846df9a8c51980eaf0a399c31bc58d2/src/studio/plugin/studio/chain.py#L309-L391) 加工作区锁，对受监视内容的变更重跑整段 build。链和常驻引擎均限定 POSIX。 | 可信工作区需要具体引擎，实测隔离、回收和同任务净收益均合格。 |
| C 暂缓，给现有桥加有界会话 | 基线检索 Python 中的 `command_bridge` 仅见自身和测试。现有 [execute](../tools/engineering_workflow.py) 直接启动子进程，未见需要常驻的调用方。 | 原生工具启动占主耗时，先验证按批租期、状态重置、崩溃和超时回收。 |
| D 暂缓，Docker | 夹具仅用标准库。未见需镜像固定的冲突。[绑定挂载](https://docs.docker.com/engine/storage/bind-mounts/) 默认可写且依赖宿主。 | 可重现跨机依赖冲突，再对照固定镜像、只读输入、独立输出和许可。 |

C、D 未部署，无运行数据。[环境登记](../foundation/env/env_registry.py) 的 stdio 检查只定位命令，HTTP 不联机。它不能证明服务可用。保留 #8、#9、#10 的输入身份、影响传播和分层门禁边界，#20、#26 的发现与原生复用需按实际对象另验。本实验不关闭这些工作的验收项。

## 复现

在仓库根目录使用 Python 3.10+。默认运行不联网。云端沿用现有 [replay](../../.github/workflows/valve-flow-gates.yml) 的 unittest 发现入口，日志搜索 `test_public_cli_trial`、`cumulative_peak_KiB` 和 `TRIAL_OK`。可对照[实验代码版的运行](https://github.com/reknottycat/valve-agent-design/actions/runs/52161562659)。

```sh
python3 -IB -m unittest discover -s framework/tests -p test_chain_reuse.py -v
```

可选 B 对照在 POSIX 另跑，只下载固定版本的四份公开文件至新目录。[探针](../tests/chain_trial/studio_probe.py) 在导入前逐件核对 SHA-256。下载和引擎试验均不加入日常 CI。

```sh
set -e
src=$(mktemp -d)
base=https://raw.githubusercontent.com/NVlabs/SoL-Pi/9f549646f846df9a8c51980eaf0a399c31bc58d2/src/studio/plugin
for file in studio/chain.py studio/common.py studio/engines.py runtime/schema/studio_tools.json
do
  curl -fsSL --max-time 30 "$base/$file" -o "$src/${file##*/}"
done
python3 -IB framework/tests/chain_trial/trial.py --studio "$src"
```

## 同一任务和验收

[夹具](../tests/chain_trial/trial.py) 只在新临时目录生成整数毫米输入、标题、两份合成 Skill 版本文本、环境和实现记录。构建脚本求和写 `sum.txt`，按标题生成 `length.txt`。每次成功返回前，独立 Python 进程从原输入用 Decimal 复算并逐字节核对两件产物。合成 Skill 仅用于版本依赖测试。无模型、用户文件、生产回执或 CAD。模型调用及费用均为零。

A0 每次经桥调用完整批处理。A1 仅在测试中调用 [config_impact.impact](../tools/config_impact.py) 比对两次投影，用 [next_action](../tools/next_action.py) 的文件摘要和动作键、WF-001 实现清单绑定版本。旧键本身不能授权复用。先撤销上次可复用状态，核原始输入、实际产物和依赖，再决定整段构建、只生成文档或只复核。构建后和复核后重读，全部成功才保留批内状态。B 用原版 `Chain.look` 执行同一脚本，并保留相同外层复核和失败后强制重建。

| 反例 | A1 | B |
| --- | --- | --- |
| 无变化 | 仅复核 | 仅复核 |
| 标题或生成 Skill 变更 | 只生成和复核，核对总数文件内容、mtime 和 inode 不变 | 整段重跑 |
| 同 mtime 改数值输入、增加或移出输入、计算 Skill、环境记录或脚本内容变化 | 重算、生成和复核 | 同左 |
| 中间产物缺失、成品被改写 | 缺中间产物从计算恢复，成品被改只重新生成，均复核 | 整段重跑 |
| 写后退出 7、构建中输入漂移、退出 0 但结果错误 | 拒绝并在恢复后整段重建 | 同左 |
| 缺少 WF-001 入口清单，或登记后委托漂移 | 原 `check_case` 拒绝 | 同左 |

## 对照观察与限制

实验版 `ea2dd72`，macOS arm64、Python 3.13.17，五次新进程的中位数，单位 ms。每轮按 A0、A1、B 顺序执行。计时从检查输入到复核完成，冷指该工作区首次执行，热指原样再执行。未清操作系统缓存，未计下载、夹具初始化和引擎实验。计算和生成共用一个构建进程，复核另起一个进程。

| 方式 | 冷 | 热 | 仅改标题 | 冷／热子进程数 |
| --- | ---: | ---: | ---: | ---: |
| A0 | 43.728 | 36.650 | 未测 | 2 / 2 |
| A1 | 35.355 | 18.971 | 40.167 | 2 / 1 |
| B | 44.111 | 22.616 | 43.559 | 2 / 1 |

五轮累计高水位的最大观测值为父进程 39,216 KiB、已回收子进程 16,896 KiB，分别读取 `getrusage`，不能相加或当作单次增量。小样本受进程启动和主机负载影响。热路径省一次构建，改标题时 A1 少做计算仍要启动两次进程。未证明在真实工程中可抵消集成成本。

[Engines 和 Resident](https://github.com/NVlabs/SoL-Pi/blob/9f549646f846df9a8c51980eaf0a399c31bc58d2/src/studio/plugin/studio/engines.py#L44-L209) 单独实测。保留进程管理和 stdio 传输，以有 10 秒寿命上限的协议替身代替浏览器和依赖探测，超时用例将实际读写期限缩至 0.1 秒。同工作区复用 PID，切换和超时后旧进程退出。五次异常退出均观察到 macOS 上游清理 `killpg` 报 EPERM，调用方仅等待该子进程并核退出码 7。RPC 错误仍留活进程，调用方须显式关闭，批末再核回收。日志 `TRIAL_OK` 表示预期行为已被检验，包含上述缺陷。

原版 prepare 复制环境，构建也可继承环境。试验仅在专用进程清除环境并检查合成标记，未证明任意脚本或原版服务安全。未验证真实 Blender、web、MuJoCo、Windows 原生工具、并发写入、两次快照之间改后复原或未声明的依赖。工程授权、来源核验、独立签认与放行仍走原入口。
