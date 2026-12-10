# Valve lift: frozen specification and Lean proofs

This package is the first actual Lean proof component for the valve research
workflow. It proves six conditional mathematical facts about an **ideal curtain
area model**. It does not certify the actual valve geometry or a flow prediction.

## Model and claims

`Specification.lean` defines, over the real numbers:

\[
A_b(D)=\pi D^2/4,\qquad A_c(D,h)=\pi D h,\qquad R(D,h)=A_c(D,h)/A_b(D).
\]

The diameter and lift must use the same length unit. Physical application requires
`D > 0`, `h >= 0`, and a separate, recorded assumption that the curtain
circumference and the reference bore use the same diameter. Lean proves the
conditional algebra; it does not prove that this physical identification holds
for DN200 or for the measured seat diameter. The geometric model, positive
diameter guard, and units must be checked by the application before use.

| Fixed proposition | Proven theorem | Mathematical conclusion |
|---|---|---|
| `BoreAreaPositive` | `boreArea_positive` | `D > 0` implies `A_b(D) > 0` |
| `CurtainAreaNonnegative` | `curtainArea_nonnegative` | `D > 0` and `h >= 0` imply `A_c(D,h) >= 0` |
| `AreaRatioIdentity` | `areaRatio_identity` | `D > 0` implies `R(D,h) = 4h/D` |
| `EqualAreaThreshold` | `equalArea_threshold` | `D > 0` implies `A_c(D,h) >= A_b(D)` iff `h >= D/4` |
| `CurtainAreaMonotone` | `curtainArea_monotone` | At fixed positive `D`, increasing `h` cannot decrease `A_c` |
| `EqualAreaRatioOne` | `equalArea_ratio_one` | `D > 0` implies `R(D,D/4) = 1` |

Every name is in the `ValveLift` namespace. The universal mathematical claims are
slightly broader than the application domain: some algebraic claims remain true
for negative `h`, but the application must reject negative physical lift.

At a reference diameter of 200 mm, the algebraic equal-area threshold is 50 mm;
57 mm gives a ratio of 1.14. These numbers characterize this ideal screen only.
They do not determine the true minimum passage, pressure drop, loss coefficient,
cavitation margin, natural valve opening, or an optimal design.

## Freeze and repair boundary

- `Specification.lean` contains all definitions, assumptions, and proposition
  types. Its frozen SHA-256 is
  `49893de20905051d50d4e6fee2cd4e68288cbca76bc45c6300f54aa5ba4bb7b9`.
- `Proofs.lean` contains only proofs of those propositions. Proof repair must
  retain the fixed definitions and statements; proved helper lemmas may be added.
- `AxiomAudit.lean` first typechecks each proof against the fixed proposition,
  then runs `#print axioms` for each of the six theorem constants.
- `verify.py` pins the specification, audit, Lake configuration, toolchain file,
  and dependency manifest by hash. A model change needs an explicit specification
  revision and a fresh verification, not a proof-repair exception.

The initial draft needed a `noncomputable section` and its matching `end` for
Lean's real-number definitions. Those were syntax-only corrections before the
first accepted build. No mathematical expression, premise, or claim changed.

## Reproduce the actual verification

The package pins **Lean 4.12.0** and mathlib commit
`809c3fb3b5c8f5d7dace56e200b426187516535a` (`v4.12.0`). All eight transitive Git
dependency revisions are recorded in `lake-manifest.json`. They match the
upstream FormalGen toolchain used as the methodological reference.

Use the pinned Lean/Lake binaries on `PATH`. `VALVE_LEAN_ROOT` below is the directory
of an isolated, extracted Lean 4.12.0 distribution; `VALVE_CACHE_ROOT` is a cache
directory chosen for this project. A standard installation of the pinned Lean
toolchain also works.

```bash
cd framework/formal/valve_lift
export PATH="$VALVE_LEAN_ROOT/bin:$PATH"
XDG_CACHE_HOME="$VALVE_CACHE_ROOT" lake exe cache get \
  Mathlib/Analysis/SpecialFunctions/Trigonometric/Basic.lean \
  Mathlib/Tactic/FieldSimp.lean \
  Mathlib/Tactic/NormNum.lean \
  Mathlib/Tactic/Ring.lean
python3 verify.py --output verification.receipt.json
python3 check_negative.py
```

`verify.py` deletes only the project's own compiled objects and recompiles the
specification and proofs. It checks dependency revisions and tracked-source
cleanliness, confirms the six proposition types, and rejects any axiom outside
`propext`, `Classical.choice`, and `Quot.sound`. It also rejects unproved
declarations, changed frozen input hashes, missing audit records, and input
changes during compilation. Failed runs write `NOT_VERIFIED` and return nonzero;
they do not leave a previous pass receipt at the requested output path.

CLI: `python3 verify.py [--output RECEIPT] [--log LOG]`.
Python API: `run_verification(output: pathlib.Path, log_path: pathlib.Path) -> dict`.
The verifier depends only on Python's standard library, Git, and the pinned
Lean/Lake toolchain. It performs no CAD or CFD operation.

## Recorded evidence

- `verification.receipt.json` records actual compiler versions, executable
  hashes, eight dependency revisions, source hashes, commands and exit codes,
  six theorem axiom lists, compiled-object hashes, and the log hash.
- `verification.receipt.log` contains the real build and `#print axioms` output.
- `toolchain-provenance.json` records the official binary download URL, locally
  calculated archive SHA-256, pinned upstream commits, and primary sources.
- `negative/IncorrectThreshold.lean` deliberately replaces `D/4` by `D/3` while
  attempting to reuse the certified proof. It is excluded from normal build
  roots and must fail with a type mismatch. `negative-check.json` and
  `negative-check.log` preserve that observed rejection.

A receipt is evidence for its hashed sources and compiler run. Application
acceptance must bind it to the current source model, candidate input, normalized
units, physical assumptions, and numerical checks. The receipt is not a digital
signature or a substitute for re-execution when an untrusted artifact is supplied.

## Methodological sources

- [FormalGen verification contract, pinned commit](https://github.com/lamm-mit/FormalGen/blob/84c9d2a565a9c4be022d13d3ca33522b044030e4/docs/verification.md): freeze definitions and statements during proof repair; audit kernel axioms; keep mathematical, numerical, and experimental evidence separate.
- [FormalGen toolchain](https://github.com/lamm-mit/FormalGen/blob/84c9d2a565a9c4be022d13d3ca33522b044030e4/lean/lean-toolchain) and [dependency manifest](https://github.com/lamm-mit/FormalGen/blob/84c9d2a565a9c4be022d13d3ca33522b044030e4/lean/lake-manifest.json).
- [Official Lean 4.12.0 release](https://github.com/leanprover/lean4/releases/tag/v4.12.0).
- [Pinned mathlib definitions and positivity of real pi](https://github.com/leanprover-community/mathlib4/blob/809c3fb3b5c8f5d7dace56e200b426187516535a/Mathlib/Analysis/SpecialFunctions/Trigonometric/Basic.lean).

This is a focused adaptation of FormalGen's core verification method. It does not
claim to reproduce the complete composition, mutation-agent, or simulator loop.
