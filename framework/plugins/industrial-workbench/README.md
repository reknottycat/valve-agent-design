# Industrial Workbench / Codex adapter v0.1.1

This is a local Codex plugin with a reusable Skill and read-only browser cockpit, not a new task scheduler or a claimed native Codex panel. The same HTML and snapshot contract are intended for a later Orca native sub-plugin.

From an approved checkout:

    codex plugin marketplace add .
    codex plugin add industrial-workbench@industrial-rd-local
    codex plugin list --marketplace industrial-rd-local

The plugin can be installed from the local marketplace. No project data or credentials are bundled. Do not copy the checkout to install. Run the existing project adapter with explicit controlled ledger paths:

    python3 -B framework/foundation/workflow/workbench_projection.py --db <task.sqlite> --project <ID> --offline

Import output JSON into assets/workbench.html, or run the local read-only service:

    python3 framework/plugins/industrial-workbench/assets/serve_workbench.py --adapter framework/foundation/workflow/workbench_projection.py --db <task.sqlite> --project <ID>

Open the printed loopback address. Optional --env-db and --knowledge-db reference existing controlled ledgers. Add --offline for copied ledgers. Stop via Ctrl+C. No public network bind, remote tool calls, writes, or arbitrary HTTP actions. Each refresh reads the existing ledger; it is not proof of Agent liveness. The browser does not implement dispatch, engineering, model selection, nor native app session lookup; these require actual host/tool integration and verification.

See framework/docs/rd-foundation/workbench-product-v1.md and workbench-projection.md.

Event-driven UI: the local server exposes same-origin `GET /events` (SSE). A bridge checks the explicitly selected SQLite files/WAL sidecars, emits an initial snapshot and new snapshots only if content changes, and emits an unavailable signal when reads fail. This is a local ledger change bridge, not a native Codex/Orca event subscription. Reconnection yields a current snapshot; it never claims online Agents. Manual refresh remains available; only one projection can run concurrently.
