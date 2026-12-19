"""Revision gates for the correction loop: separate candidates, opened material
and retained falsifiers (plan line 37, P1-3).

A thin read-only view of the gates that review_cycle evaluates. The engine
lives in review_cycle, so the isolated review reader keeps working on its own
and the two cannot drift apart.

The gates check registration, byte identity and the order in which material is
opened to the independent reviewer. They never judge whether a new version
really solves the problem, never certify a reviewer's verdict and never
release anything. A closed review record is a review disposition, not a
release: see engineering_view.

Two optional read-only ledgers live in the review records directory.

candidates.tsv  issue / revision / candidate_id / stage / counterexample /
                affected / path / sha256 / released_at
                The candidate the reviser saved separately. stage is
                RAW_MATERIAL (the original material handed to the reviewer) or
                DESIGN_RATIONALE (the reasoning opened afterwards).
                counterexample names the evidence ids that are the original
                counterexamples and therefore the falsifiers to keep.

gates.tsv       id / gate
                The gates this directory declares as hard.

Tier rules
----------
A legacy ledger has neither table. Explicit hard gates require the candidate
table. Findings are advisory unless named in gates.tsv. The command returns
exit status 2 for hard violations and invalid registrations.

What raises and what only reports
---------------------------------
audit() collects the findings of every issue and never raises. The command
prints them and reports a hard violation with exit status 2. Only gates_of()
raises, and only for a gate that this directory declares hard.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_cycle as rc

CANDIDATES = rc.CANDIDATES
GATES = rc.GATES
STAGES = rc.STAGES
GATE_COUNTEREXAMPLE = rc.GATE_COUNTEREXAMPLE
GATE_RATIONALE = rc.GATE_RATIONALE
GATE_FALSIFIER = rc.GATE_FALSIFIER
GATE_CANDIDATE_MISSING = rc.GATE_CANDIDATE_MISSING
GATE_CANDIDATE_REVISION = rc.GATE_CANDIDATE_REVISION
GATE_CANDIDATE_DIGEST = rc.GATE_CANDIDATE_DIGEST
GATE_CANDIDATE_SCOPE = rc.GATE_CANDIDATE_SCOPE
GATE_NAMES = rc.GATE_NAMES

NO_TRANSFER = "NO_TRANSFER"
SIGNOFF_PENDING = "NOT_ESTABLISHED"


source_availability = rc.source_availability


def evaluate(issue, events, candidates, sources, valid=None):
    """The gate findings of one issue. Read-only; it decides nothing."""
    return rc.gate_findings(issue, events, candidates, sources, valid or {})


def gates_of(records, issue, events, sources, valid=None):
    """The findings of one issue; a declared hard gate raises."""
    records = Path(records)
    candidates = rc.load_candidates(records)
    findings = rc.gate_findings(issue, events, candidates, sources, valid or {})
    rc.gate_check(findings, rc.load_gates(records))
    return findings


def engineering_view(state):
    """The engineering view of a review state.

    Closing a review record settles the correction loop only. The engineering
    sign-off and the physical release are judged separately and stay pending
    until a human signs for them.
    """
    return {"review_state": state, "engineering_signoff": SIGNOFF_PENDING,
            "physical_release": NO_TRANSFER,
            "note": "复核关闭只是复核处置，不等于工程签审或实物放行"}


def audit(records, workspace=None):
    """Every gate finding of every issue in a records directory."""
    records = Path(records)
    issues = rc.table(records / "issues.tsv", rc.ISSUES, empty=True)
    events = rc.table(records / "events.tsv", rc.EVENTS, empty=True)
    sources = rc.table(records / "sources.tsv", "id label path sha256")
    rc.require(all(e["issue"] in issues for e in events.values()), "orphan event")
    candidates = rc.load_candidates(records, issues)
    hard = rc.load_gates(records)
    valid = source_availability(sources, workspace)
    out = {}
    for code, row in issues.items():
        out[code] = rc.gate_findings(row, [e for e in events.values() if e["issue"] == code],
                                     candidates, sources, valid)
    return out, hard


def main(argv):
    import argparse
    parser = argparse.ArgumentParser(description="Read-only revision gate audit.")
    parser.add_argument("records", type=Path)
    parser.add_argument("--workspace", type=Path)
    args = parser.parse_args(argv)
    try:
        findings, hard = audit(args.records, args.workspace)
    except (ValueError, OSError) as exc:
        print("REVISION_GATES_INVALID", exc, NO_TRANSFER, file=sys.stderr)
        return 2
    if not (args.records / "candidates.tsv").is_file():
        print("NOT_ENROLLED", NO_TRANSFER)
    if args.workspace is None:
        print("UNVERIFIED_WORKSPACE", NO_TRANSFER)
    violations = 0
    total = 0
    for code in sorted(findings):
        for item in findings[code]:
            mark = "HARD" if item["gate"] in hard else "SOFT"
            print(code, item["event"], item["gate"], mark, item["detail"], sep="\t")
            violations += item["gate"] in hard
            total += 1
    # The count is the number of gate findings. The number of issues that
    # were read is reported separately, so an issue without any finding is
    # never counted as a finding.
    print("REVISION_GATES", total, "VIOLATIONS", violations,
          "ISSUES", len(findings), "HARD", len(hard), NO_TRANSFER)
    return 2 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
