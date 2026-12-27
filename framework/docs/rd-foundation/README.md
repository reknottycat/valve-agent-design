# Reusable R&D Foundation

This folder describes the general R&D foundation, separate from any one
project's current status or product data.

- [Architecture](architecture.md): five-layer, software-agnostic research and
  design foundation, boundaries, confidence and delivery gates.
- [Stage-2 minimal work package](stage2-foundation.md): schema, validators,
  controlled data roots, synthetic tests and acceptance criteria.
- [Task/iteration event ledger](task-iteration-ledger.md): task IDs, append-only
  events, current/historical iterations, dynamic flow projection and frontend
  data contract.
- [Method trials](method-trial.md) connect lesson candidates to a pre-registered
  ledger run, paired comparisons, independent review and follow-up evidence.
- [Knowledge increment and controlled promotion](knowledge-promotion.md):
  task-scoped knowledge delta, evidence/SHA validation, proposal -> independent
  or human review -> apply, versioned shared snapshot and recheck report.
- [Environment capabilities and MCP registry](environment-capabilities.md):
  capability cards, read-only probes, declarative MCP registry and bounded
  command bridge.
- [Model routing](model-routing.md): role/tier policy and Codex-hosted
  `ModelGateway` boundary.
- [Editable Draw.io overview](architecture.drawio): generic overview of the
  architecture and new-task data foundation flow.
- [Executable foundation package](../../foundation/README.md): schema,
  validators, task ledger, knowledge promotion, environment registry, model
  router and synthetic tests.
- [Engineering research skill](../../../.agents/skills/engineering-research/SKILL.md):
  research gate, boundary card, multi-round search, three-option comparison and
  confidence record.
- [Knowledge-base / ontology builder skill](../../../.agents/skills/knowledge-base-builder/SKILL.md):
  concepts, mappings, relationships, metrics, lineage, certification,
  confidence, coverage and ontology-builder references.

**Scope rule:** this directory contains generic method and contracts. Project
facts such as a particular valve's drawing-review count, unresolved items or
product statuses belong in the project ledger/current plan, not in generic
rules. A project can reuse the framework without inheriting another project's
state.
