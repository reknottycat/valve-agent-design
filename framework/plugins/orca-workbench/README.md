# Orca second-stage panel candidate

Same C workbench, built from the canonical Codex HTML. No duplicate page or runtime. Uses installed Orca v1.4.326 frame API typings: `workspace.readContext`, `agents.list`, `orca.on('workspace.changed', ...)` and `orca.on('agent.status.changed', ...)`. The plugin only requests workspace:read and agent:read. Native status is separate from project ledger and is never automatically bound to ambiguous task/run identities. No worker, network, terminal send, scheduling, model configuration or writes.

Build a new disposable directory (do not overwrite):

    python3 framework/plugins/orca-workbench/build.py --out /tmp/industrial-workbench-orca-v1
    orca plugin validate /tmp/industrial-workbench-orca-v1

This candidate does not assume the sandbox frame can access the Codex loopback service: ledger snapshots may be imported manually. Future trusted adapter should bind project/run/session IDs through existing Ensemble runtime, and subscribe to confirmed task/receipt events. No duplicated scheduler or global model settings. Full load requires approval of the exact native read capabilities and should wait until active tasks are safe; no live installation or Orca restart is part of this candidate. Offline validation does not establish real rendering or native runtime events.
