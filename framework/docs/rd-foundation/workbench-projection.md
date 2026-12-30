# 共享工作台只读状态契约 v1

实现位于 framework/foundation/workflow/workbench_projection.py。复用 task_ledger.project、环境注册器和知识晋升账本。Orca / Codex 插件或独立页面都可消费同一投影，不在页面重造 Agent 调度器。不改任务、启动 Bot、发送工具调用、安装专业软件或连接远端。

## 使用

    python3 -B framework/foundation/workflow/workbench_projection.py \
      --db /controlled/tasks.sqlite --project VA \
      --env-db /controlled/env.sqlite --knowledge-db /controlled/promotion.sqlite

可选环境/知识数据库不提供时明确 UNKNOWN。复制/归档数据库须传 --offline。数据库以 SQLite mode=ro 和 query_only 打开，不存在则报错，不初始化空数据库。每次读均有 generated_at；每个数据库内部使用一致读取事务，而多个独立数据库不是一个原子快照。

## 页面消费约定

- schema: workbench-snapshot/1；generated_at 为此次读取时间，并不表示 Agent 在线时间。
- data_mode: LEDGER_SNAPSHOT 或 OFFLINE_SNAPSHOT；前者可重复刷新读取当前账本而不是实时运行证明；agent_presence 保持 UNKNOWN。
- iteration_id / iteration_status / ledger_revision: 迭代 ID、状态和当前项目最大事件序号。
- stages[] 固定为 foundation(REQ)、knowledge(KB)、tools(ENV)、workbench(DES)、execution_review(CAD/CAE/BOM/VER/DEL)。这是默认展示分组，不是控制顺序或强制依赖。自定义工作流未匹配时进入 unmapped_tasks；historical_task_count 不将旧任务混入当前工作台。
- stages[].status: NOT_PLANNED、NOT_ACTIVE、PLANNED、WAITING、READY、RUN_RECORDED、REVIEW、DONE、CLOSED；counts 是实际登记的任务状态数。RUN_RECORDED 仅表示账本记录，不能写成 Agent 在线；DONE 只是账本已接受，不等于工业交付签发。
- stages[].tasks[]: task_id、run_id、owner_role、model、status、run_status、run_verdict、workstream、template_slug、observed_at、source、wait_reasons、next_action、evidence、conversation。owner_role 和 model 来自最近一次真实 RUN_STARTED；无登记为 null，绝不用模型路由策略里的候选模型代替实际记录。wait_reasons 是当前迭代、待完成依赖、开放阻碍及人工决策的实际可追踪状态码；不自动改变任务原状态。
- evidence[] 只输出 artifact_id、sha256、run_id；不是文件下载地址，实际查看须由授权客户端解析。没有证据记录时为空。自由文本标题、源文件路径、命令参数、原始日志等不在公共投影。
- environment: 来自已有注册器的安全状态字段；主机注册器尚无项目绑定，scope 标明 HOST_REGISTRY_NOT_PROJECT_BOUND。支持新环境注册器的细分状态，旧版本保守显示未验证协议，不把可执行路径当作已连接。连接/协议工具清单不是工程软件验收。
- knowledge: 按 project_id 筛选晋升 proposal 状态、迭代、源 task/run 和 delta 摘要；标记 test_only，不当生产证据。revision 指整个知识存储的版本，不代表当前项目覆盖率。
- discovery: AUTHORIZATION_REQUIRED；只为本机软件/路径、MCP 登记、既有 SSH 别名提供下一步自然语言入口的范围。automatic_execution=false，客户端应由用户/Agent 确认并调用已授权的实际工具，不能由前端直接任意执行。

## 会话与证据导航

默认 conversation 为 UNVERIFIED、session_id 和 uri 为 null。即使存在 task_id、run_id，也不能捏造 Orca/Codex 会话。

可信任的插件适配器经实际会话系统验证后，可调用 build_snapshot(..., verified_conversation_refs=[...])，传入唯一与 task_id、run_id 严格绑定的 verified=true、真实 session_id 和（可选）已确认 URI。没有 URI 只提供已确认的会话 ID，不能自动拼接。仅接受绑定同一 session ID 的原生 URI，并拒绝 URL 查询、片段、凭据及不匹配目标。verified 标记只能由可信会话适配器从真实来源构造，不是用户输入或验证签名；适配器本身仍需 Orca/Codex 实机集成验证。本 CLI 不接收任意会话引用，不假装真实会话深链已打通。

前端可周期刷新该只读快照、显示来源和时间，但事件订阅、真实会话深链、设备连接、任务推进、工业软件实际操作均须复用已授权的独立运行时，本模块不宣称实现这些功能。
