# Reusable R&D Foundation · Architecture

Date: 2026-12-24 · status: generic framework, not a product approval.

This document is the general foundation. A product's current engineering or
review state is tracked separately in project records and is never a generic
rule.

## 1. Six working agreements

| ID | Agreement | Why |
|---|---|---|
| D1 | **Core is software-agnostic.** The core owns objects, parameters, rules, evidence and gates; CAD/CAE/EDA/PLM are adapters behind stable interfaces. | A foundation must survive a change of product domain or software. |
| D2 | **Research is a first-class stage, not a one-shot substitute for knowledge.** At least two search rounds (broad search → deep verification; third round when needed), with search execution separated from the main decision-maker. | A single search or model memory turns catalogs, examples or guesses into false conclusions. |
| D3 | **Every claim and option carries confidence.** Use 0–100 plus a basis; defaults are 60 for exploration, 75 for design/material candidates, and verified original evidence plus tests/signoff for safety, compliance or release. Below threshold: search again or keep an unresolved item. | Makes evidence sufficiency checkable rather than rhetorical. |
| D4 | **At least three genuinely different options, exactly one primary.** Include a real fallback such as further evidence, external test or an unresolved decision when fewer than three technical paths exist; state why alternatives lost and what would flip the choice. | Avoid anchoring on the first idea or presenting cosmetic variants as options. |
| D5 | **Inputs carry uncertainty.** Rough sketches, non-1:1 drawings, benchmark tables, standards and samples are different evidence classes; a rough input produces a decision-sufficient parametric model, not a false exact replica. | Prevents false precision in geometry, analysis and BOM. |
| D6 | **Stage the foundation.** Stage 1 closes a reproducible reference loop; Stage 2 extracts a portable engine and validates it on a second specification/part family/state and a minimal second-software adapter smoke; Stage 3 productises only after stability. | A reusable foundation is proved by reuse, not by a single showcase. |

### Generic red lines

- Unresolved items are not silently transmitted as confirmed values, and an
  agent does not sign for a human.
- A demo, research seed, parameter study or partial validation is never
  automatically a product release.
- Unknown values are not invented; sources, versions and conditions stay
  traceable.
- Generic framework documents do not contain a project's current state or
  statuses; those stay in the project ledger.

## 2. Five layers and one flow

```text
Inputs: rough/dimensioned drawings · requirements/contract · reference product tables · standards · samples/old versions
                                  │
                                  ▼
Task gate: TaskOrigin → stage → decision → fixed baseline / variable / to-prove → acceptance → stop condition
                                  │
                ┌─────────────────┴──────────────────┐
                ▼                                    ▼
Adaptive research (≥2 rounds)                 DecisionBoundary / roles
  broad search → deep verification → targeted round
  evidence ledger + confidence + coverage + candidate ecology
                │
                ▼
From outcome backwards: result ↔ function/load/physics ↔ parameter/tolerance/interface ↔ acceptance
                │
                ▼
Option comparison: ≥3 distinct routes → criteria → one primary + rejected reasons + flip evidence
                │
                ▼
Single source of truth: Product/spec · Configuration · PartRevision · Parameter · Rule · Evidence
  AssemblyOccurrence · DrawingLink · BOMRow · ProcessInspectionLink · Issue · DrawingTemplate
  change → dependency propagation → stale downstream → reopen only affected work
                │
                ▼
Adapters: ModelPort · DrawingPort · AnalysisPort · BomPort · KnowledgePort · ReviewPort
                │
                ▼
Gates: rule/size/interference/reference/SHA/BOM closure → freeze → independent review → human signoff
```

Across all layers: evidence/version/confidence · permission/licence/audit ·
methods and skills library · change impact/staleness.

## 3. Three architecture routes

| Route | Approach | Trade-off | Decision |
|---|---|---|---|
| A Commercial native/plugin route | Use mature native configurators and commercial PDM/BOM tools with small glue code. | Fast start; check interface depth, cost, data boundaries and lock-in. | Alternate |
| **B Five-layer interchangeable foundation** | Research/knowledge + object/rule core + adapters + gates; reuse open/closed/commercial tools behind adapters. | Moderate engineering effort; needs schema/interface/evidence governance, but avoids vendor lock-in. | **Selected** |
| C Full self-built 10-module/multi-agent platform | Build every module, orchestrator and database immediately. | Highest cost and complexity; repeats existing tools and delays the foundation. | Rejected for now |

## 4. Inputs, task origin and boundaries

**TaskOrigin** only accepts: user/contract mandate, delivery/acceptance gap, or
new evidence/change/conflict. Other ideas go to an optional research pool and
do not occupy the critical path.

**DecisionBoundary** records: current stage, decision, object/version/state,
fixed baseline, variables, evidence to obtain, acceptance criteria, depth/time
budget, stop condition and reopen triggers. When no formal R&D file exists, the
agent may propose a provisional boundary and mark assumptions; cost,
irreversible action or authority decisions need user confirmation.

**A fixed baseline is not permanently locked.** A chosen part, contract
requirement or approved standard is recorded with its authority and reopen
conditions; only new evidence, changed conditions or conflict reopens it.

**Three entry modes:**

- **Cold start:** rough drawing/requirement, no standard/report → provisional
  boundary + at least three routes + prioritized evidence plan + unresolved
  items.
- **Midstream / inverse from deliverables:** existing report, partial workspace,
  old version or selected parts → verify originals, reverse out methods,
  capabilities and remaining tasks; do not restart closed work.
- **Fixed-baseline fast lane:** known standard/method or sufficiently verified
  baseline → check version/applicability/interface/compatibility only.

When standards and reports do not exist, use the method order: contract/user
requirement → current standard → public mature method/example → verified
internal method → LLM-generated hypotheses and priority. LLM output is a
candidate, never a standard.

## 5. Adaptive research and confidence

Search roles (a dedicated role, sub-agent or independent tool pass) keep the
query log, sources, original passages and coverage; the main agent defines the
problem, integrates evidence and decides. A final review is separate where
possible; otherwise label it self-review.

| Round | Purpose | Output |
|---|---|---|
| 1 broad | Local repository, standards, reference products, algorithms, open/closed software, native plugins | Candidate list, conflicts, gaps |
| 2 deepen | Open primary text/source, check version/unit/condition/applicability, counterexamples, independent cross-check | Locator, evidence strength, confidence |
| 3 targeted | Only unresolved critical gaps, conflicts or version changes | Updated conclusion or explicit unresolved item |

The evidence ledger, source cards, decision records and coverage map use:
`claim`, `scope` (object/version/condition/unit), `sources`, `source_type`,
`search_rounds`, `confidence`, `confidence_basis`, `evidence_status`,
`last_checked`, `recheck_trigger`.

Confidence is evidence sufficiency, not probability of correctness or approval:

- 0–29: no basis → must not decide;
- 30–59: catalog/secondary/unverified → lead only, continue searching;
- 60–74: traceable primary source/initial cross-check → exploration and test plan;
- 75–89: original/authoritative source + cross-check or recomputation → design candidate with applicability check;
- 90–100: same-version evidence + recomputation/test/independent review → frozen/signoff input, not signoff itself.

Conflicts, version mismatch or missing pages cap confidence at 59. Two copies
of the same error are not two sources. A directory/catalog is not clause text.

## 6. Knowledge base accumulation

The knowledge base grows from real tasks rather than an empty encyclopedia.
At least five layers:

1. original sources and evidence (standards, manuals, public repositories,
   tests/measurements, reports);
2. domain facts, parameters, specifications and standards;
3. methods and algorithms (problem, input/output, applicability, counterexamples);
4. software and adapters (version, interface, licence, tested capability, failures);
5. issues and failure cases (symptom, cause, fix, reopen condition).

Reuse candidate ecology: search existing algorithms, open-source implementations,
closed-source/commercial software, native plugins/APIs and model/parts libraries
before building. License is recorded, not used as a blanket exclusion; a
website/repository existing is not evidence of capability—validate on a small
same-condition case.

Stage-2 implements task-driven accumulation with a controlled promotion gate:
task-scoped `knowledge-delta` records carry provenance, scope, confidence and
recheck triggers; an append-only promotion ledger accepts only validated items
after independent or human review, keeps superseded versions, blocks conflicts
and exports a versioned shared snapshot. See
[Knowledge increment and controlled promotion](knowledge-promotion.md).

## 7. Core objects and adapters

The single-source object graph has 12 kinds:

`Product`, `Configuration`, `PartRevision`, `Parameter`, `Rule`, `Evidence`,
`AssemblyOccurrence`, `DrawingLink`, `BOMRow`, `ProcessInspectionLink`, `Issue`,
`DrawingTemplate`.

Invariants:

- a reference resolves to a unique object/revision/state/SHA;
- same basename with different SHA in one configuration is rejected;
- BOM quantities/units close against occurrences; unknown material/mass remains
  visible;
- a `HOLD`/unverified value cannot feed a confirmed downstream object;
- a change propagates along dependencies, marks downstream stale and reopens
  only affected work;
- evidence paths are resolved against an explicit data root, never an assumed
  checkout depth.

Adapter capability interfaces:

| Port | Contract |
|---|---|
| `ModelPort` | template/parameters/version → rebuilt geometry, mass properties, native/exchange files, change digest |
| `DrawingPort` | model/configuration/template → native drawing, views, dimensions, references, PDF |
| `AnalysisPort` | same-version geometry/material/BCs/conditions → run log, residuals, results, uncertainty |
| `BomPort` | occurrences/revisions/units → BOM rows, quantities, masses and unknowns |
| `KnowledgePort` | standards/methods/catalog queries → sources, version, applicability, confidence |
| `ReviewPort` | frozen manifest/rules/evidence → checks, issues, review/signoff records |

The software environment is discovered by the agent within authorised access
(installed software/version/API/licence/permission), not supplied as a fixed
precondition. Local native access is preferred when already installed and
reversible; other machines use an authorised relay/VPN/SSH; new or conflicting
installs go to an isolated VM/container. No specific software (for example
SOLIDWORKS, Aspen, FreeCAD or KiCad) is part of the core contract.

## 8. Gates and stages

Automated tools may reach `READY_FOR_HUMAN_SIGNOFF`; they never sign or release
for a human. Human signoff, independent review, real material/test evidence and
project-specific hold/transfer rules are separate layers.

| Stage | Exit (generic) |
|---|---|
| 1 Reference loop | one reproducible, bounded single-product loop with frozen inputs/outputs and independent checks; product-specific residual issues remain in project status |
| 2 Extract foundation | generic schema + validators + confidence/research record; reuse validated on a second spec/part family/state; one minimal second-software adapter smoke; no domain ID/SHA hardcoded in core |
| 3 Productisation | at least two independent reuse cases pass; interfaces/gates/evidence discipline stable; maintenance and cost clear |

## 9. New task → data foundation

When a new task arrives (new product, unfamiliar domain, new standard/tool, or a
substantial change):

1. Enter through `engineering-research`: pass the research gate, write the
   boundary card, record `TaskOrigin` and inspect existing repository knowledge.
2. Verify user-provided files (version, unit, condition, consistency); do not
   treat user input as automatically confirmed.
3. If the domain data foundation is incomplete, create a **task-scoped
   provisional data/knowledge pack** in a controlled data root: terminology,
   units, source cards with provenance/confidence, provisional parameter/schema
   fields, coverage/gaps and search log.
4. Derive requirements, parameters and at least three candidate routes; choose
   a primary or a minimal evidence step. Low-confidence items remain explicit.
5. Only validated assets/schemas enter shared knowledge through a controlled
   promotion/review step. The agent does not silently recreate or overwrite a
   formal database or product state.

Current implementation level: this repository supplies the schema/validators,
the research skill contract, and a task-scoped knowledge-delta plus append-only
controlled promotion ledger. Promotion is explicit (`validate -> propose ->
independent/human review -> apply`) and writes only a versioned snapshot under
a controlled data root. A background service that automatically migrates and
republishes a database on every new task is not implemented; the task-scoped
data pack is created by the agent under the controlled workflow and promoted
only after review.

## 10. Related files

- [Stage-2 minimal work package](stage2-foundation.md)
- [Task/iteration event ledger](task-iteration-ledger.md)
- [Knowledge increment and controlled promotion](knowledge-promotion.md)
- [Environment capabilities and MCP registry](environment-capabilities.md)
- [Model routing](model-routing.md)
- [Editable Draw.io overview](architecture.drawio)
- [Foundation engine README](../../foundation/README.md)
- [Engineering research skill](../../../.agents/skills/engineering-research/SKILL.md)
- [Knowledge-base builder skill](../../../.agents/skills/knowledge-base-builder/SKILL.md)
