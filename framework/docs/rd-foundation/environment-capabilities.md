# 环境能力、MCP 注册与命令桥

通用环境层实现在 `framework/foundation/env/`。它只做**只读探测、能力登记与受限命令调用**，不自动安装软件、不修改系统设置、不启动工业应用、不改 Codex 配置。

## 1. 能力卡

`env_registry.py` 将主机/软件/版本/许可/接口/探测结果写入 SQLite：

- `host`、`name`、`interface`（如 CLI/API/MCP）
- `version`、`license`、`status`（`AVAILABLE_COMMAND`、`MISSING_COMMAND`、`VERSION_CHECK_FAILED`、`UNVERIFIED`、`BLOCKED`、`MANUAL`）
- `probe_command`、`probe_output`、`notes`、`updated_at`

`probe-executable` 只查 PATH/文件；只有显式加 `--execute-version` 才运行 `--version`（无 shell、带超时），不自动探测未知软件或安装依赖。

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

## 3. 受限命令桥

`command_bridge.py` 用 `subprocess.run(..., shell=False)` 执行显式 argv，带超时、输出截断和 JSON 回执：

```sh
python3 -IB framework/foundation/env/command_bridge.py --timeout 10 -- python3 -c "print('ok')"
```

安装/升级/许可/凭据操作不在本工具内自动执行；执行者必须先获得授权，保存 dry-run、版本、回执与回滚方案。低档模型可负责探测/脚本执行，强模型负责判据和异常复核。
