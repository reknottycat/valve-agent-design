# RD Foundation Graph · Stage-2 minimal slice

Generic, software-agnostic foundation for the R&D workflow. It defines a typed
object graph, four read-only validators and synthetic regression tests. It does
not contain product CAD data, proprietary evidence, approvals or release
authority.

## What is in this directory

```text
framework/foundation/
├── README.md
├── schema/foundation-graph.schema.json
├── tools/
│   ├── foundation_schema.py
│   ├── validate_identity.py
│   ├── validate_configuration.py
│   ├── validate_semantics.py
│   ├── validate_change.py
│   └── validate_all.py
├── workflow/
│   ├── task_ledger.py
│   └── workflow_templates.json
├── env/
│   ├── env_registry.py
│   └── command_bridge.py
├── routing/
│   ├── model_router.py
│   └── model_policy.json
└── tests/
    ├── test_foundation.py
    ├── test_workflow_ledger.py
    ├── test_env_registry.py
    └── test_model_routing.py
```

The schema has 12 node kinds: `Product`, `Configuration`, `PartRevision`,
`Parameter`, `Rule`, `Evidence`, `AssemblyOccurrence`, `DrawingLink`, `BOMRow`,
`ProcessInspectionLink`, `Issue` and `DrawingTemplate`.

## Validators

- `validate_identity.py`: evidence files exist under an explicit evidence root,
  SHA-256 matches, references resolve, same basename with different SHA in one
  configuration is rejected.
- `validate_configuration.py`: assembly occurrences and BOM rows close by
  quantity, units and material; optional masses are checked when both sides are
  known; missing masses remain visible as warnings.
- `validate_semantics.py`: parameter definitions/usages, state/unit/datum/value
  consistency, `HOLD` values cannot feed a confirmed downstream object, and
  `Rule`/`DrawingTemplate` records must carry confidence and basis.
- `validate_change.py`: read-only dependency and change-impact paths. It can
  simulate a parameter value change in memory and write an affected-object TSV;
  it never writes a value into a product or source file.
- `validate_all.py`: runs structure, identity, configuration and semantics.
  Exit `0` = no validation errors, `1` = validation errors, `2` = input error.
- `workflow/task_ledger.py`: append-only task/iteration/run/blocker events,
  deterministic task breakdown, current-vs-history iterations, project and flow
  projections (`framework/foundation/tests/test_workflow_ledger.py`).
- `env/env_registry.py` and `env/command_bridge.py`: read-only capability probes,
  declarative MCP registry/config emission, bounded shell-free command runs;
  no automatic install or Codex config edits.
- `routing/model_router.py`: role/tier selection, escalation and human-only
  approval boundary; no provider calls or stored credentials.

The self-contained test suite currently has 25 synthetic tests and runs without
any CAD, network or domain data.

## Run

From the repository root:

```sh
python3 -IB -m unittest discover -s framework/foundation/tests -v
python3 -IB framework/foundation/tools/validate_all.py /path/to/graph.json --root /path/to/evidence/root
python3 -IB framework/foundation/tools/validate_change.py /path/to/graph.json \
  --param-change ID=VALUE --out /tmp/impact.tsv
```

`--root` is the directory against which all `Evidence.path` values are resolved.
It defaults to the current directory; pass it explicitly in CI and scripts.

Task ledger and environment live databases should also be placed under a
controlled data root, not committed here. See
`framework/docs/rd-foundation/task-iteration-ledger.md` and
`framework/docs/rd-foundation/environment-capabilities.md`.

## Data roots and repository boundary

This repository ships only synthetic fixtures. Domain seeds (for example a
specific valve or PCB configuration), native CAD/PDF evidence and their
reproducible builder remain under a controlled data root or private archive.
That separation is deliberate:

- the public repository can run generic tests without CAD files;
- source evidence and customer/project data keep their own access and licence
  boundary;
- a seed is always validated against an explicit `--root`, not an assumed
  checkout depth.

The current generic schema does not migrate or overwrite a formal knowledge
database. It records confidence on decisions, rules and templates; mapping
confidence into a separate standards database is a later integration step.

## New task behaviour

When a new task arrives, the `engineering-research` skill is the required entry:

1. After the research gate, write a boundary card (stage, decision, fixed
   baseline, variables, evidence gaps, stop/reopen conditions).
2. Inventory existing knowledge, standards and data. If the domain data
   foundation is missing, create a **task-scoped provisional data pack** under
   a controlled data root (schema fields, sources with version/SHA/conditions,
   coverage gaps, confidence and search log).
3. Use that pack for at least three candidate routes and a single primary
   decision; low confidence triggers another search or an explicit unresolved
   item.
4. Promote validated data/schemas to shared knowledge only through a controlled
   review step; do not silently rewrite the shared database or product state.

The skill and validators make this contract visible and checkable. A background
orchestrator that automatically creates/migrates a new database for every task
is not implemented in this slice.

See [foundation architecture](../docs/rd-foundation/architecture.md) and the
[engineering research skill](../../.agents/skills/engineering-research/SKILL.md).
