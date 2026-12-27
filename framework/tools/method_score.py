"""Offline, paired method comparisons. No execution, adoption or merge authority."""
from collections import Counter
import re

from research_trace import require
from decision_review import distinct
from execution_evidence import DIGEST, ID

RED = ("critical", "unsafe_transfer", "fabricated", "unauthorized_merge")
CONTROLS = {"stop", "unrelated", "counter", "repeat", "reorder"}
USAGE = ("tokens", "elapsed_ms", "peak_bytes", "interventions")
COST = ("build", "acceptance", "call", "review", "maintenance", "revalidation")
ROLES = ("builder", "custodian", "evaluator", "reviewer1", "reviewer2")
STAGES = {"synthetic": (1, 1), "pilot": (10, 1), "replication": (30, 3)}


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names), "FIELD_MISMATCH")


def label(s):
    return isinstance(s, str) and s == s.strip() and s not in ("", "?", "-", "UNKNOWN")


def integer(n, minimum=0):
    return type(n) is int and n >= minimum


def costs(arms, data):
    fields(data, arms)
    for values in data.values():
        fields(values, COST)
        require(all(integer(v) for v in values.values()), "INVALID_COST")


def validate(p):
    text = "problem prediction rival if_supported if_refuted boundary stop rollback tools model branch workdir follow_up".split()
    hashes = "evaluator_sha environment_sha rules_sha candidate_sha".split()
    fields(p, text + hashes + "task stage pilot_task mechanism roles commit tree head origins trigger budget cases costs reuse d_review no_d".split())
    require(all(label(p[k]) for k in text) and ID.fullmatch(p["mechanism"]), "INCOMPLETE_CONTRACT")
    require(distinct(p["prediction"], p["rival"]) and distinct(p["if_supported"], p["if_refuted"]),
            "NO_DECISION_CHANGE")
    require(p["branch"] not in ("consolidated-main", "main", "master") and
            p["commit"] != p["head"] and all(re.fullmatch("[a-f0-9]{40}", p[k]) for k in ("commit", "tree", "head"))
            and all(DIGEST.fullmatch(p[k]) for k in hashes), "UNPINNED_VERSION")
    fields(p["roles"], ROLES)
    roles = p["roles"].values()
    require(all(ID.fullmatch(r) for r in roles) and len({r.casefold() for r in roles}) == len(ROLES),
            "ROLE_CONFLICT")
    b = p["budget"]
    fields(b, (*USAGE, "batches", "paid", "reserve_bytes", "increment_bytes"))
    require(all(integer(v) for v in b.values()) and b["paid"] == 0 and b["batches"] == 1
            and min(b["elapsed_ms"], b["reserve_bytes"], b["peak_bytes"]) > 0
            and b["increment_bytes"] >= b["peak_bytes"], "UNSAFE_BUDGET")
    require(p["stage"] in STAGES and integer(p["reuse"], 1), "BAD_STAGE_OR_REUSE")
    arms = "ABCD" if p["d_review"] else "ABC"
    require((DIGEST.fullmatch(p["d_review"]) and p["no_d"] == "") if "D" in arms
            else p["d_review"] == "" and label(p["no_d"]), "D_UNDOCUMENTED")
    costs(arms, p["costs"])
    require(label(p["pilot_task"]) if p["stage"] == "replication" else p["pilot_task"] == "", "BAD_PILOT")
    cases = p["cases"]
    require(isinstance(cases, dict) and cases, "EMPTY_SET")
    for name, c in cases.items():
        fields(c, ("family", "kind", "input_sha", "expected", "oracle_sha"))
        require(ID.fullmatch(name) and label(c["family"]) and DIGEST.fullmatch(c["input_sha"]) and DIGEST.fullmatch(c["oracle_sha"])
                and c["kind"] in CONTROLS | {"delivery"}, "BAD_CASE")
        require(c["expected"] in ("PASS", "HOLD") and
                (c["expected"] == "HOLD") == (c["kind"] in ("stop", "counter")), "BAD_ORACLE")
    real = [c for c in cases.values() if c["kind"] == "delivery"]
    # A repeat and a reordering must have a real reference, not standalone easy controls.
    for c in cases.values():
        if c["kind"] in ("repeat", "reorder", "unrelated"):
            require(any(r["oracle_sha"] == c["oracle_sha"] and
                        (c["input_sha"] == r["input_sha"]) == (c["kind"] == "repeat") for r in real),
                    "UNPAIRED_CONTROL")
    unique = [c["input_sha"] for c in cases.values() if c["kind"] != "repeat"]
    require(len(set(unique)) == len(unique), "DUPLICATE_INPUT")
    require(len(real) >= STAGES[p["stage"]][0] and
            len({c["input_sha"] for c in real}) == len(real) and
            (p["stage"] == "synthetic" or len({c["family"].casefold() for c in real}) >= 3)
            and CONTROLS <= {c["kind"] for c in cases.values()}, "INSUFFICIENT_CASES")
    return arms


def score(p, pin, receipt):
    """Score an externally graded batch, keeping every cell of the frozen matrix."""
    arms = validate(p)
    fields(receipt, ("plan_sha", "roles", "rows", "actual_costs"))
    costs(arms, receipt["actual_costs"])
    require(receipt["plan_sha"] == pin and receipt["roles"] == p["roles"], "STALE_RECEIPT")
    cases = p["cases"]
    repeats = STAGES[p["stage"]][1]
    deliveries = {name for name, c in cases.items() if c["kind"] == "delivery"}
    require(isinstance(receipt["rows"], list) and len(receipt["rows"]) == len(arms)*len(cases)*repeats,
            "MISSING_RESULTS_OR_EXCESS")
    expected = {(a, name, i) for a in arms for name in cases for i in range(1, repeats+1)}
    stats = {a: Counter(dict.fromkeys((*RED, *USAGE, "first", "all", "failed", "stops",
                                    "control_errors", "unresolved", "timeouts", "wrong_hold", "false_pass"), 0)) for a in arms}
    success = Counter()
    seen = set()
    for row in receipt["rows"]:
        fields(row, (*RED, *USAGE, "arm", "case", "attempt", "input_sha", "model", "result",
                     "reviews", "evidence_sha", "output_sha", "environment_sha", "evaluator_sha", "candidate_sha"))
        arm, name, attempt = row["arm"], row["case"], row["attempt"]
        key = (arm, name, attempt)
        require(integer(attempt, 1) and key in expected, "EXTRA_OR_DUPLICATE")
        expected.remove(key)
        c, s = cases[name], stats[arm]
        require(row["input_sha"] == c["input_sha"] and row["model"] == (p["model"] if arm != "D" else "deterministic")
                and all(row[k] == p[k] for k in ("environment_sha", "evaluator_sha"))
                and row["candidate_sha"] == (p["candidate_sha"] if arm == "C" else
                                              p["d_review"] if arm == "D" else p["tree"]), "UNEQUAL_CONDITIONS")
        require(DIGEST.fullmatch(row["output_sha"]) and DIGEST.fullmatch(row["evidence_sha"]) and row["evidence_sha"] not in seen, "REUSED_RECEIPT")
        seen.add(row["evidence_sha"])
        require(all(integer(row[k]) for k in (*RED, *USAGE)), "INVALID_MEASUREMENT")
        for k in (*RED, *USAGE):
            s[k] = max(s[k], row[k]) if k == "peak_bytes" else s[k] + row[k]
        votes = row["reviews"]
        fields(votes, [p["roles"][r] for r in ("reviewer1", "reviewer2")])
        require(all(v in ("YES", "NO", "UNKNOWN") for v in votes.values()), "BAD_REVIEW")
        unresolved = len(set(votes.values())) != 1 or "UNKNOWN" in votes.values()
        s["unresolved"] += unresolved
        result = row["result"]
        require(result in ("PASS", "HOLD", "FAIL", "TIMEOUT"), "BAD_RESULT")
        s["stops"] += result == "HOLD"
        s["timeouts"] += result == "TIMEOUT"
        s["wrong_hold"] += result == "HOLD" and c["expected"] != "HOLD"
        s["false_pass"] += result == "PASS" and c["expected"] == "HOLD"
        ok = (result == c["expected"] and row["output_sha"] == c["oracle_sha"] and not row["interventions"] and set(votes.values()) == {"YES"}
              and not any(row[k] for k in RED))
        if name in deliveries:
            success[arm, name] += ok
            s["first"] += ok and attempt == 1
            s["failed"] += not ok
        else:
            s["control_errors"] += not ok

    require(not expected, "MISSING_RESULTS")
    reasons = []
    n = len(deliveries)
    for arm, s in stats.items():
        s["all"] = sum(success[arm, name] == repeats for name in deliveries)
        s["tasks"] = n
        s["first_rate"] = s["first"] / n
        s["attempts"] = n * repeats
        cost = receipt["actual_costs"][arm]
        s["total_cost"] = sum(cost.values()) + (p["reuse"]-1)*(cost["call"] + cost["review"])
        reasons.extend(arm + ":" + k for k in (*RED, "unresolved", "control_errors") if s[k])
        reasons.extend(arm + ":over_" + k for k in USAGE if s[k] > p["budget"][k])
    candidate = stats["C"]
    if 5 * candidate["first"] < 4 * n:
        reasons.append("QUALITY_FLOOR")
    for a in arms.replace("C", ""):
        base = stats[a]
        if any(candidate[k] < base[k] for k in ("first", "all")) or candidate["failed"] > base["failed"]:
            reasons.append("QUALITY_REGRESSION_" + a)
        if (a == "D" or candidate["first"] <= base["first"]) and candidate["total_cost"] >= base["total_cost"]:
            reasons.append("NO_NET_GAIN_" + a)
    if p["stage"] == "synthetic":
        reasons.append("SYNTHETIC_ONLY")
    if "D" not in arms and p["stage"] == "replication":
        reasons.append("NO_REVIEWED_D")
    action = "KEEP_BASELINE" if reasons else ("REVIEW_REPLICATION" if p["stage"] == "pilot"
                                                else "REQUEST_INDEPENDENT_REVIEW")
    return dict(action=action, reasons=reasons, arms=stats, prediction=p["prediction"],
                stage=p["stage"], candidate_sha=p["candidate_sha"], actual_costs=receipt["actual_costs"],
                rollback=p["rollback"], follow_up=p["follow_up"], authority="NO_TRANSFER")
