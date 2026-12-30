# 环境能力、MCP 注册与命令桥

通用环境层实现在 `framework/foundation/env/`。它只做**只读探测、能力登记与受限命令调用**，不自动安装软件、不修改系统设置、不启动工业应用、不改 Codex 配置。

## 1. 能力卡

`env_registry.py` 将主机/软件/版本/许可/接口/探测结果写入 SQLite：

- `host`、`name`、`interface`（如 CLI/API/MCP）
- `version`、`license`、`status`（`AVAILABLE_COMMAND`、`MISSING_COMMAND`、`VERSION_CHECK_FAILED`、`UNVERIFIED`、`BLOCKED`、`MANUAL`）
- `probe_command`、`probe_output`、`notes`、`updated_at`

`probe-executable` 只查 PATH/实际可执行文件（普通文件不算）；只有显式加 `--execute-version` 才运行 `--version`（无 shell、带超时），不自动探测未知软件或安装依赖。

```sh
DB=/controlled/path/env.sqlite
python3 -IB framework/foundation/env/env_registry.py --db "$DB" probe-host
python3 -IB framework/foundation/env/env_registry.py --db "$DB" probe \
  --name python --command python3 --interface CLI --execute-version
python3 -IB framework/foundation/env/env_registry.py --db "$DB" list-capabilities
```

## 2. MCP 注册与检查

`mcp_servers` 保存 `name`、`transport`（stdio/http/sse）、`command`/`args`/`env`（stdio）或 `endpoint`（http/sse）、用途和探测结果。

- `check-mcp` 对 stdio 只验证命令是否存在；不启动 MCP、不访问网络。
- `emit-mcp` 只输出可供审核的配置片段，**不写入** Codex/用户配置；真正注册需单独授权。

```sh
python3 -IB framework/foundation/env/env_registry.py --db "$DB" add-mcp \
  --name example --transport stdio --command python3 --arg -m --arg package.module
python3 -IB framework/foundation/env/env_registry.py --db "$DB" check-mcp --name example
python3 -IB framework/foundation/env/env_registry.py --db "$DB" emit-mcp --name example
```

## 3. 工作台的环境就绪数据契约

`readiness` 输出 `environment-readiness/1`，只包含配置/探测状态、证据时间与恢复动作，不输出 endpoint、命令参数、环境变量、凭据、原始响应、许可证内容。旧 `list-mcp`/`emit-mcp` 仍为管理员配置接口，不能作为普通工作台输出。

| 层 | 含义 | 下一步 |
|---|---|---|
| MCP CONFIGURED | 仅有注册配置 | 离线命令位置核实，或获授权后使用绑定的 MCP 适配器 |
| AVAILABLE_COMMAND/MISSING_COMMAND | 本机实际可执行路径存在/不存在 | 不能证明服务器可连接；缺失时配置正确路径 |
| INITIALIZE_FAILED | 连接/协议协商未得到受支持的版本 | 检查协议、连接或授权 |
| TOOLS_UNVERIFIED | 已观察到受支持协议版本，但工具清单未完整验证 | 检查工具列表授权、连接或分页 |
| TOOLS_VERIFIED | 授权适配器实际返回受支持协议版本与完整工具名清单 | 核验专业软件对应能力，不能据此判定软件运行通过 |
| SSH ALIAS_REGISTERED / UNVERIFIED | 用户登记的 SSH 别名，未证明配置文件或连接 | 授权的外部连接验证 |
| AUTHENTICATION_RECEIPT_RECORDED | 外部执行方登记了连接认证回执摘要，并非本模块独立认证 | 再进行专业软件能力核验 |
| CONNECTION_FAILED | 外部回执记录失败 | 查看目标主机连接/授权 |
| 软件 CANDIDATE | 命令、接口、版本、许可登记均不足以证明工程操作成功 | 独立授权操作并取得真实回执；复用 `framework/tools/execution_evidence.py` 的项目执行证据层，不在本模块伪造或替代该层 |

```sh
python3 -IB framework/foundation/env/env_registry.py --db "$DB" add-ssh-alias --alias windows-lab
python3 -IB framework/foundation/env/env_registry.py --db "$DB" readiness
```

SSH 别名由用户提供；本模块不读取或修改 SSH 配置、不建立连接、不执行远程命令。真实连接由已经授权的外部客户端实施，`record_ssh_observation` 仅登记绑定版本、认证结果、回执 SHA-256。该摘要只是外部回执引用，本模块不声称验证原件来源。原有本机 `probe --host` 不再允许把本机命令探测标记成远端主机的结果；远端仅可登记来源明确的能力信息。

MCP 协议探测由调用者提供已授权且绑定当前配置版本的适配器，`verify_bound_mcp` 仅调用适配器的 initialize 和 tools/list，适配器负责会话协议、支持版本集合、运行超时、授权及审计。不自动启动程序、不调用实际工具、不主动连接外部端点。配置版本 binding 只是版本标识，不是认证凭据，外层授权必须独立执行。更改/重新登记配置会清空旧检查结果；并发配置变更拒绝过期回执。分页缺失/循环/超限不当成空工具列表或完整通过，元数据不记录适配器未经脱敏的错误正文。此处已用独立测试替身验证，真实 MCP/SSH 客户端接入仍需实施及单独验收。

## 4. 受限命令桥

`command_bridge.py` 用 `subprocess.run(..., shell=False)` 执行显式 argv，带超时、输出截断和 JSON 回执：

```sh
python3 -IB framework/foundation/env/command_bridge.py --timeout 10 -- python3 -c "print('ok')"
```

安装/升级/许可/凭据操作不在本工具内自动执行；执行者必须先获得授权，保存 dry-run、版本、回执与回滚方案。低档模型可负责探测/脚本执行，强模型负责判据和异常复核。

重复登记等价 MCP 传输配置或仅更新用途文字不改变绑定版本；本机可执行文件消失或已确认路径发生变化时，旧协议/工具证据与在途检查失效。前端仍应独立核真实版本、工具和许可证/执行回执。已验证协议不意味着专业软件可运行；本轮授权适配器使用本地替身测试，没有启动或连接实际外部服务。
