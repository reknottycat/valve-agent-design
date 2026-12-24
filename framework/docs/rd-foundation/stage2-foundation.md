# Stage-2 Minimal Foundation Work Package

Status: generic work package; validates with synthetic fixtures in this repository.

## 1. Goal

Extract a portable minimal R&D foundation from real product evidence:

- typed object graph (12 kinds, including `Rule` and `DrawingTemplate`);
- four read-only validators (identity/SHA, configuration/BOM, semantics/HOLD,
  change impact);
- an explicit data-root contract so domain seeds and CAD evidence stay outside
  the public repository;
- self-contained synthetic tests for CI;
- research boundary and three-option decision records via the
  `engineering-research` skill.

## 2. Acceptance criteria

| ID | Criterion | Evidence |
|---|---|---|
| A1 | Both generic schema and structural validator accept a synthetic graph with all 12 kinds | `framework/foundation/tests/test_foundation.py` |
| A2 | Evidence files resolve under `--root`, SHA matches, unknown references fail, same basename/different SHA is rejected | identity tests |
| A3 | Occurrences/BOM quantities, units, material and optional masses close; unknown masses remain warnings | configuration tests |
| A4 | Parameter definitions/usages are unique and consistent; `HOLD` cannot feed confirmed objects; Rule/Template require confidence/basis | semantic tests |
| A5 | A parameter change produces only affected downstream objects; an unrelated second configuration stays untouched | dual-spec isolation test |
| A6 | Full synthetic suite passes from the repository root with Python stdlib only | `python3 -IB -m unittest discover -s framework/foundation/tests -v` |

## 3. Domain seed boundary

Domain seeds (such as a specific valve or PCB) are not stored in this public
repository. Place them and their evidence under a controlled data root and run:

```sh
python3 -IB framework/foundation/tools/validate_all.py /data/path/graph.json --root /data/path
python3 -IB framework/foundation/tools/validate_change.py /data/path/graph.json \
  --param-change ID=VALUE --out /tmp/impact.tsv
```

Keep `transfer: NO_TRANSFER` on research seeds until an authorised workflow
changes them. Missing materials, mass bases, product-family definitions or
second-domain validation stay visible as gaps.

## 4. What is intentionally not implemented yet

- no automatic database migration or overwrite from the public repo;
- no specific CAD/CAE/EDA adapter; adapters are designed as separate capability
  ports and tested only when an authorised environment is available;
- no product approval or release authority;
- no assumption that a domain seed exists at any fixed checkout depth;
- confidence fields are not yet propagated into a separate standards database.

For new-task data foundation handling, see [architecture §9](architecture.md#9-new-task--data-foundation).
