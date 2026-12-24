# 模型角色与路由

路由策略位于 `framework/foundation/routing/model_policy.json`，实现位于
`framework/foundation/routing/model_router.py`。它只选择**逻辑档位/配置 profile**，不调用真实模型、不保存凭据、不授予批准权。

## 1. 角色分层

| 角色 | 工作流 | 最低档位 | 说明 |
|---|---|---|---|
| `PLANNER` | `REQ`、`DEL` | strong | 反推、边界、三案比选、交付整合 |
| `REVIEWER` | `VER` | strong | 独立语义复核/升级异常 |
| `DESIGN_WORKER` | `DES`、`CAD`、`CAE` | strong | 新 2D/3D 设计、几何/公差、设计变更 |
| `KNOWLEDGE_WORKER` | `KB` | economy | 抽取候选概念/映射、摘要、分类 |
| `ENV_WORKER` | `ENV` | economy | 环境盘点、依赖/MCP 脚本、日志与常规文件转换 |
| `CHECK_WORKER` | `BOM` 等批量校验 | economy | 跑测试、SHA/单位/BOM/回归检查并收集证据 |
| `HUMAN` | 授权/签审 | human | 付费、许可、不可逆操作、工程批准/签审 |

升级条件（`model_policy.json`）：`risk` 为 `high/critical`、`novelty` 为 `high`、失败次数 ≥2、置信度 <60。`strong_default` 需具备推理/代码/工具/视觉/CAD 脚本等能力；`economy_default` 只需文本/代码/工具。若没有满足能力/档位的 profile，返回 `BLOCKED`。

## 2. 关键原则

- 模型档位不等于工程资格：任何模型都不能自动批准、签审或替代独立复核；`approval_authority` 永远是 `HUMAN_ONLY`。
- 便宜模型可在强模型定义判据、确定性校验器/测试监督下执行脚本校验；它们只产生证据，不负责最终判断。
- “最新”不等于“最好”：具体模型/版本由 `provider_profile`/`model_ref` 配置并在任务 run 中留痕，按实际能力/基准选择，不在代码中写死厂商名。
- 任务账本的 `start-run`/`finish-run` 记录实际 role/model/receipt；前端能按任务看到谁做了什么，而不是只看“用了某个模型”。

## 3. CLI

```sh
python3 -IB framework/foundation/routing/model_router.py --workstream ENV --risk low --novelty low
python3 -IB framework/foundation/routing/model_router.py --workstream CAD --risk medium
python3 -IB framework/foundation/routing/model_router.py --role ENV_WORKER --risk high --failures 2
```

## 4. Codex 默认宿主

Codex 作为控制面保留：skill、MCP、工具、沙盒/权限、事件记录和最终编排仍由 Codex 负责。插件内只放薄的 `ModelGateway` 适配层：

- 配置 `role → provider_profile/model_ref`；Codex 自带模型、本地 CLI 或经授权的 HTTP/CLI bridge 都只是 profile 实现；
- 外部 worker 只接收最小任务包和回执协议，不能直接修改系统/正式数据；
- 若当前 Codex 版本不能按子任务切成不同模型，就用本地 bridge 承接 worker，Codex 保持调度与权限边界；这个能力边界在接入前实测，不假定；
- 强模型不可用时保留 `WAITING_HUMAN/BLOCKED` 或已批准替代，不降验收标准；便宜模型结果异常时升级强模型复核。
