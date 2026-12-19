"""Compare two prospective predictions for a single qualitative observation.

The two independent manifests bind a prospective plan and subsequent evidence.
Their trusted origin, time order, physical meaning and independence must be
checked by a separate custodian. No automatic finding or design approval.
"""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_gate as gate
from research_trace import require, table

SCOPE = "revision\tstate\tinterface\tindicator\tmethod"
PLAN = "id\t" + SCOPE + "\texpected\trival\trival_claim"
OBS = SCOPE + "\tobserved\tref"
CATEGORY = re.compile(r"[a-z][a-z_]{0,40}")
PLACEHOLDERS = {"unknown", "none", "missing", "untested", "uncertain", "unresolved", "ambiguous",
                "inconclusive", "indeterminate", "unavailable", "na", "未知", "未定", "no_data",
                "not_observed", "no_observation", "not_recorded", "unmeasured", "not_measured",
                "not_tested", "not_available", "absent_data", "unchecked", "no_evidence"}
IDENTITY = re.compile(r"[\w.-]{1,60}")


def categories(text):
    values = text.split(",")
    require(len(set(values)) == len(values) <= 16 and all(CATEGORY.fullmatch(v) and
            v not in PLACEHOLDERS for v in values), "BAD_CATEGORY")
    return set(values)


def scope(values):
    require(all(v.lower() not in PLACEHOLDERS
                and IDENTITY.fullmatch(v) and any(c.isalpha() for c in v)
                for v in values), "MISSING_OR_AMBIGUOUS_SCOPE")
    return tuple(values)


def compare(prior, fresh=None):
    """Compare declared labels only. Exit 0 does not authenticate observations."""
    require(set(prior) <= {"main.md", "first.tsv", "target.tsv", "predictions.tsv",
                           "parts.tsv", "dimensions.csv", "sections.tsv"}, "UNEXPECTED_PRIOR")
    gate.evaluate("target", prior)
    target, _, _ = gate.one_row(prior["target.tsv"], gate.TARGET)
    key, *names, predicted, alternative, rival = gate.one_row(prior["predictions.tsv"], PLAN)
    require(key == target, "DIFFERENT_TARGET")
    expected = scope(names)
    members = {r[3] for r in table(prior["parts.tsv"], gate.coverage.PARTS)} if "parts.tsv" in prior else set()
    gate.qualitative(rival, gate.facts(prior["main.md"], "E"), members, cite="E")
    left, right = categories(predicted), categories(alternative)
    if fresh is None:
        if left == right:
            return 1, "NO_DISCRIMINATOR"
        return 0, "PARTIAL_DISTINCTION" if left & right else "DISJOINT_PREDICTIONS"
    require(set(fresh) == set(prior) | {"later.md", "challenge.tsv", "observations.tsv"}
            and all(fresh.get(k) == v for k, v in prior.items()), "EARLY_PLAN_CHANGED")
    gate.evaluate("challenge", fresh)
    _, status, source, _ = gate.one_row(fresh["challenge.tsv"], gate.CHALLENGE)
    late = gate.facts(fresh["later.md"], "L")
    matched, seen = {}, set()
    mismatched = False
    for *fields, value, ref in table(fresh["observations.tsv"], OBS):
        require(ref in late and ref not in seen, "BAD_OBSERVATION_SOURCE")
        seen.add(ref)
        require(value == "unknown" or ("," not in value and len(categories(value)) == 1),
                "EXPECTED_ONE_OBSERVATION")
        if scope(fields) != expected:
            mismatched = True
        else:
            matched[ref] = value
    if not matched:
        return 1, "OUT_OF_SCOPE"
    if source not in matched or mismatched:
        return 1, "REVIEW_MIXED_SCOPE_OR_REFERENCE"
    values = set(matched.values())
    return distinguish(left, right, values, tested=status=="tested")


def distinguish(left, right, values, *, tested):
    """One event, matched scope only. A matching label is not independent proof."""
    if not tested or not values or "unknown" in values:
        return 1, "OBSERVATION_PENDING"
    if len(values) != 1:
        return 1, "CONFLICTING_OBSERVATIONS"
    fact = next(iter(values))
    if fact in left and fact in right:
        return 1, "BOTH_COMPATIBLE"
    if fact not in left and fact not in right:
        return 1, "REOPEN_BOTH"
    return 0, "CHALLENGE_PREMISE" if fact in right else "CHALLENGE_RIVAL"


ADVICE = {
    "NO_DISCRIMINATOR": "两种解释给出相同预期。需要另一项能区分它们的观察。",
    "PARTIAL_DISTINCTION": "预期部分重合。落在共同范围的观察不能作为反证。",
    "DISJOINT_PREDICTIONS": "已声明互斥预期，仍需独立核查两种解释和测法。",
    "OUT_OF_SCOPE": "没有对应本对象、状态、界面、观察量和测法的记录。",
    "REVIEW_MIXED_SCOPE_OR_REFERENCE": "范围混用或反方未引用对应记录。停止下传。",
    "OBSERVATION_PENDING": "尚无可用的明确观察。保留未知，不能据此淘汰方案。",
    "CONFLICTING_OBSERVATIONS": "同一事件的记录冲突。先核对状态和观测来源。",
    "BOTH_COMPATIBLE": "两种解释都符合这项观察。需要不同的辨别依据。",
    "REOPEN_BOTH": "两种解释均未预期这一观察。复核数据和模型，不能强选其一。",
    "CHALLENGE_PREMISE": "CANDIDATE_ONLY 申报标签仅与竞争解释匹配。未验证原记录是否支持标签。",
    "CHALLENGE_RIVAL": "CANDIDATE_ONLY 申报标签仅与原前提匹配。未验证原记录是否支持标签。",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--before-digest", required=True)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--after-digest")
    args = parser.parse_args()
    try:
        require((args.after is None) == (args.after_digest is None), "NEED_AFTER_LOCK")
        plan = gate.package(args.folder, "target", args.before, args.before_digest,
                            extra_files=("predictions.tsv",))
        if args.after is None:
            require(not any((args.folder / f).exists() for f in
                    ("later.md", "observations.tsv", "challenge.tsv")), "LATE_FILES_ALREADY_PRESENT")
            fresh = None
        else:
            fresh = gate.package(args.folder, "challenge", args.after, args.after_digest,
                                 extra_files=("predictions.tsv", "observations.tsv"))
        rc, label = compare(plan, fresh)
    except (OSError, ValueError) as error:
        print("BLOCKED", error, file=sys.stderr)
        return 2
    print(label, ADVICE[label])
    print("LABEL_COMPARISON_ONLY. SOURCE_UNVERIFIED. NO_AUTOMATIC_VERDICT. PRODUCT HOLD.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
