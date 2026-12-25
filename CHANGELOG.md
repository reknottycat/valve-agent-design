# Changelog

## 2026-12-25

- 补回 P1 协作包清单中的 `validation-output.log`。CI 从 Git 提交导出文件，在自检前核对原始摘要，并验证缺少日志时校验会失败。
- 合并本地 `research/issue-focus-20261221` 现行工程工作流（FIX-37/37-04/42、`simulation_scope`、`simulation_research` 等）到发布分支，同时保留 `consolidated-main` 的通用研发底座、任务账本、知识晋升与 `validate_all.py` 信封分派；冲突按双方新增保留、工作流行为以 issue-focus 为准解决。
- 新增可公开 R05Q 案例发布包 `cases/r05q-20261225/`（32 文件，SHA256SUMS 摘要 `a9fb1c2bf9d67655b40b2d3e0f2b96dfb1a94935800ee4cf0030f1a2a3588bcd`，`复核/verify.py` PASS）与 `cases/README.md`；包内 `outputs/...` 仅为内部来源追溯路径。
- 新增顶层通用研发底座入口 `foundation/README.md`，与阀门案例解耦；纳入多 Bot 工作分配方案 `foundation/docs/multi-bot-work-allocation.md`、协作契约 `foundation/collaboration/` 与 `.agents/teams/*.team.json` 模板。
- 根 README 顶部新增「通用研发底座」与「阀门专用框架与 R05Q 案例」两入口；CI 扩展 `cases/**`、`foundation/**`、`.agents/teams/**`、`framework/docs/rd-foundation/**` 路径并在 replay 增加 R05Q 复核步骤。
- 边界不变：27 HOLD / NO_TRANSFER、审图 0/2、不签审、不传 Q15/Q16；WH29 为 DESIGN_ONLY 设计试算，不写成 MEASURED；本仓库不构成制造放行或实物合格证据。
