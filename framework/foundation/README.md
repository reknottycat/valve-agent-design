# RD Foundation Graph · Stage-2 minimal slice

Generic, software-agnostic foundation for the R&D workflow. It defines a typed
object graph, four read-only validators, a controlled knowledge-promotion
ledger and synthetic regression tests. It does not contain product CAD data,
proprietary evidence, approvals or release authority.

## Computable engineering inputs

Use [engineering_semantics](engineering_semantics/README.md) for pinned research
quantities, intervals, categorical domains and joint conditions. Agents draft
product-specific slots from the existing candidate graph. Drawing, inspection
and controlled promotion retain their original evidence and unit checks.

## What is in this directory

```text
framework/foundation/
├── README.md
├── schema/
│   ├── foundation-graph.schema.json
│   ├── knowledge-delta.schema.json
│   └── knowledge-store.schema.json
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
├── knowledge/
│   ├── knowledge_schema.py
│   ├── validate_delta.py
│   ├── promotion.py
│   └── promotion_policy.json
└── tests/
    ├── test_foundation.py
    ├── test_workflow_ledger.py
    ├── test_env_registry.py
    ├── test_model_routing.py
    └── test_knowledge_promotion.py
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
- `validate_all.py`: dispatches by the top-level envelope, then runs structure,
  identity, configuration and semantics for `rd-foundation/0.1`. Legacy
  `configuration-graph/v1` (`version: 1`) is reported as `NOT_APPLICABLE`
  (outside `SUPPORTED_SCHEMA` scope) and is not rewritten, migrated or
  validated as `rd-foundation/0.1`; its report shows the envelope revision and
  node count only, without aggregating unvalidated node contents. The v1
  revision must satisfy the v1 text rule (no edge whitespace or control
  characters). Missing, conflicting or unknown envelopes fail closed with
  `UNSUPPORTED_SCHEMA_VERSION`. `--out` must not alias the input file
  (including relative paths, symlinks and hard links). The check is repeated
  after the report parent directory exists, and an existing report is opened
  without truncation so its device/inode can be compared with the input before
  writing. A collision or unverifiable target is an input error (exit `2`,
  empty stdout, input untouched). Exit `0` = rd-foundation validation passed,
  or a recognised v1 graph was explicitly reported `NOT_APPLICABLE`; `1` =
  validation/envelope errors; `2` = input error. Check `RESULT` and
  `APPLICABILITY`, not only the exit code, when validation is required.
- `workflow/task_ledger.py`: append-only task/iteration/run/blocker events,
  deterministic task breakdown, current-vs-history iterations, project and flow
  projections (`framework/foundation/tests/test_workflow_ledger.py`).
- `env/env_registry.py` and `env/command_bridge.py`: read-only capability probes,
  declarative MCP registry/config emission, bounded shell-free command runs;
  no automatic install or Codex config edits.
- `routing/model_router.py`: role/tier selection, escalation and human-only
  approval boundary; no provider calls or stored credentials.
- `knowledge/validate_delta.py`: validates a task-scoped knowledge delta,
  evidence paths/SHA-256, search rounds, confidence basis and promotion policy.
- `knowledge/promotion.py`: append-only proposal/review/apply ledger for
  versioned knowledge snapshots; blocks conflicts, unapproved changes, stale
  proposals, unreviewed items, policy weakening/drift and unlabelled or mixed
  synthetic data. Each proposal records its policy hash, review/apply recompute
  requirements under the stricter of pinned and current policy while historical
  ledgers stay readable when the baseline tightens, and read-decide-append runs
  under a SQLite write lock with unique event guards. See
  `framework/docs/rd-foundation/knowledge-promotion.md`.

The self-contained test suite currently has 68 synthetic tests and runs without
any CAD, network or domain data.

## Run

From the repository root:

```sh
python3 -IB -m unittest discover -s framework/foundation/tests -v
python3 -IB framework/foundation/tools/validate_all.py /path/to/graph.json --root /path/to/evidence/root
python3 -IB framework/foundation/tools/validate_change.py /path/to/graph.json \
  --param-change ID=VALUE --out /tmp/impact.tsv
python3 -IB framework/foundation/knowledge/validate_delta.py /path/to/delta.json \
  --root /path/to/evidence/root
python3 -IB framework/foundation/knowledge/promotion.py --db /path/to/promotion.sqlite init
```

`--root` is the directory against which all `Evidence.path` values are resolved.
It defaults to the current directory; pass it explicitly in CI and scripts.

Task ledger, promotion ledger, environment and knowledge-store live databases
should also be placed under a controlled data root, not committed here. See
`framework/docs/rd-foundation/task-iteration-ledger.md` and
`framework/docs/rd-foundation/environment-capabilities.md` and
`framework/docs/rd-foundation/knowledge-promotion.md`.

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

The current generic schema does not automatically migrate or overwrite a
formal knowledge database. Knowledge promotion is an explicit append-only
ledger with review/apply gates and versioned exports; mapping a promoted
snapshot into a separate standards or product database remains a controlled
integration step.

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
4. Write a task-scoped `knowledge-delta.json`, validate it, propose it, obtain
   independent/human review and apply it into the versioned promotion snapshot;
   do not silently rewrite the shared database or product state.

The skill and validators make this contract visible and checkable. A background
orchestrator that automatically extracts deltas, creates proposals or migrates
a database for every task is not implemented in this slice.

See [foundation architecture](../docs/rd-foundation/architecture.md) and the
[engineering research skill](../../.agents/skills/engineering-research/SKILL.md).
