"""Custodian-side adapter for WF-001 lessons and the existing task ledger.

Consumes pre-registered evidence only. Never launches a builder, changes a
capability or grants merge authority. See docs/rd-foundation/method-trial.md.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "foundation/workflow"))
import task_ledger as ledger
import engineering_lessons as lessons
import execution_evidence as origin
from research_trace import require, table
from method_score import fields, label, validate, score


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "DUPLICATE_KEY")
    return dict(pairs)


def read(path):
    if not path.exists() and not path.is_symlink():
        raise FileNotFoundError(path.name)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 4*1024**2,
            "UNSAFE_INPUT")
    raw = path.read_bytes()
    return raw, lessons.digest(raw)


def document(path):
    data, pin = read(path)
    return json.loads(data.decode(), object_pairs_hook=unique), pin


def rules_sha():
    files = ("method_score.py", "method_trial.py", "decision_review.py", "engineering_lessons.py",
             "research_trace.py", "execution_evidence.py", "review_cycle.py",
             "../foundation/workflow/task_ledger.py")
    return lessons.digest("".join(read(HERE/f)[1] for f in files).encode())


def comparison(p):
    return {k: p[k] for k in ("candidate_sha", "mechanism", "model", "tools", "commit", "tree",
                               "head", "environment_sha", "rules_sha", "evaluator_sha")}


def check_pilot(tasks, p):
    prior = tasks[p["pilot_task"]]["runs"]
    require(len(prior) == 1 and prior[0]["verdict"] == "SUCCESS" and
            prior[0]["actor_role"] == "METHOD_TRIAL" and len(prior[0]["evidence"]) == 1, "NO_PILOT")
    report = prior[0]["evidence"][0]
    require(report["stage"] == "pilot" and report["action"] == "REVIEW_REPLICATION"
            and report["comparison"] == comparison(p) and report["receipt_sha"] == prior[0]["receipt_sha"]
            and origin.DIGEST.fullmatch(report["review_sha"]) and origin.DIGEST.fullmatch(report["second_sha"])
            and not set(report["inputs"]).intersection(c["input_sha"] for c in p["cases"].values()),
            "PILOT_DRIFT_OR_REUSED_CASE")


def evidence_versions(folder, task, run, name, row):
    if name == "lessons.tsv":
        require(origin.DIGEST.fullmatch(row["evidence"]), "SOURCE_DRIFT")
        return (row["evidence"],)
    # harvest_from_records fingerprints include issue/event IDs. Resolve the
    # original source IDs to bytes through the same run's frozen source table.
    # Allow an aliased workspace root, but keep each evidence path lexical.
    folder = folder.resolve(strict=True)
    raw, digest = read(folder/"sources.tsv")
    links = [a["sha256"] for a in task["artifacts"] if a["run_id"] == run
             and a["path"] == f"{folder.name}/sources.tsv"]
    require(links == [digest], "SOURCE_DRIFT")
    entries = table(raw.decode("utf-8-sig"), "id\tlabel\tpath\tsha256")
    sources = unique([(key, (path, sha)) for key, _, path, sha in entries])
    versions = set()
    for key in origin.rc.ids(row["evidence"]):
        require(key in sources, "SOURCE_DRIFT")
        path, expected = sources[key]
        target = origin.rc.local_source(folder, path)
        require(folder/path == target and read(target)[1] == expected, "SOURCE_DRIFT")
        versions.add(expected)
    require(versions, "SOURCE_DRIFT")
    return tuple(sorted(versions))


def signal(root, tasks, p):
    """Only ledger-linked WF candidate files, never a user-supplied path or glob."""
    sources, signatures, versions = set(), set(), set()
    require(isinstance(p["origins"], list) and p["origins"], "NO_SIGNAL")
    for item in p["origins"]:
        fields(item, ("run", "file", "sha256", "fingerprint", "node"))
        run = item["run"]
        tid = run.split("#")[0]
        require(ledger.TASK_RE.fullmatch(tid) and ledger.RUN_RE.fullmatch(run)
                and tid != p["task"] and tid in tasks, "INVALID_SOURCE_TASK")
        name = item["file"]
        require(name in ("lesson-candidates.tsv", "lessons.tsv") and not (root/tid).is_symlink(),
                "NOT_ALLOWLISTED")
        path = root/tid/name
        raw, sha = read(path)
        links = [a for a in tasks[tid]["artifacts"] if a["run_id"] == run
                 and a["path"] == f"{tid}/{name}"]
        require(any(r["run_id"] == run and r["status"] == "CLOSED" for r in tasks[tid]["runs"])
                and len(links) == 1 and links[0]["sha256"] == sha == item["sha256"], "SOURCE_DRIFT")
        rows = [dict(zip(lessons.COLUMNS, r)) for r in table(raw.decode(), "\t".join(lessons.COLUMNS))]
        matches = [r for r in rows if r["fingerprint"] == item["fingerprint"] and r["node"] == item["node"]]
        require(len(matches) == 1 and origin.DIGEST.fullmatch(item["fingerprint"]), "UNKNOWN_LESSON")
        row = matches[0]
        require(row["state"] == "CANDIDATE_ONLY" and row["confidence"] == "UNVERIFIED_CAUSE"
                and all(label(row[k]) for k in ("evidence", "trigger", "method", "opposite"))
                and row["method"] != "待提炼" and row["opposite"] != "待构造不同预期", "NOT_A_CANDIDATE")
        sources.add(tid)
        signatures.add((row["trigger"], row["method"], row["opposite"]))
        versions.add(evidence_versions(root/tid, tasks[tid], run, name, row))
    require(len(signatures) == 1, "DIFFERENT_MECHANISMS")
    require(len(sources) == len(versions) == len(p["origins"]), "DUPLICATE_ORIGIN")
    require((p["trigger"] == "repeat" and len(sources) >= 2)
            or (p["trigger"] in ("severe", "high_value") and len(sources) == 1), "CANDIDATE_ONLY")


def signed(root, p, pin, phase, basis, reviewer="reviewer1"):
    """No local reviewer flag. Reuse external registration and signed TASK review."""
    records = root/"records"
    bundle = origin.active(records, root, "TASK", p["task"] + "-" + phase)
    plan = bundle[1]
    require(plan["input_sha"] == pin and plan["basis_sha"] == basis and
            plan["reviewer"] == p["roles"][reviewer] and plan["revision"] == p["candidate_sha"],
            "WRONG_REVIEW_SCOPE")
    return origin.verified_decision(records, root, bundle, "review")


def authorization(root, p, pin):
    if p["stage"] == "synthetic" and p["trigger"] == "repeat":
        return "synthetic-only"
    return signed(root, p, pin, "PLAN", p["candidate_sha"])


def follow_up(conn, root, p, pin, decision, decision_sha, tasks):
    """Read a later, separate business run. Preserve adverse and inconclusive results."""
    effect, digest = document(root/"effect.json")
    fields(effect, ("decision_sha", "run", "observed", "result", "receipt_sha"))
    tid = decision["follow_up_task"]
    latest = tasks[tid]["latest_run"]
    require(effect["decision_sha"] == decision_sha and label(effect["observed"])
            and effect["result"] in ("gain", "regression", "unknown"), "UNBOUND_FOLLOW_UP")
    require(latest and latest["status"] == "CLOSED" and latest["run_id"] == effect["run"]
            and latest["receipt_sha"] == effect["receipt_sha"] and origin.DIGEST.fullmatch(effect["receipt_sha"])
            and latest["actor_role"] != "METHOD_TRIAL", "MISSING_BUSINESS_RECEIPT")
    if effect["result"] == "gain":
        require(latest["verdict"] == "SUCCESS", "UNSUPPORTED_GAIN")
    events = {e["run_id"]: e["seq"] for e in ledger.load_events(conn)
              if (e["event_type"] == "RUN_STARTED" and e["run_id"] == effect["run"])
              or (e["event_type"] == "RUN_FINISHED" and e["task_id"] == p["task"])}
    require(events[effect["run"]] > events[p["task"]+"#R1"], "NOT_A_LATER_RUN")
    effect["review_sha"] = signed(root, p, pin, "EFFECT", digest)
    return effect


def execute(conn, root, command):
    p, pin = document(root/"plan.json")
    validate(p)
    require(p["rules_sha"] == rules_sha(), "RULES_CHANGED")
    tid = p["task"]
    require(ledger.TASK_RE.fullmatch(tid), "BAD_TASK_ID")
    tasks = {t["task_id"]: t for t in ledger.project(conn)["tasks"]}
    task = tasks[tid]
    historical = command in ("review", "decision", "follow-up")
    require((historical or task["is_current_iteration"]) and task["acceptance"] == "method-v1:" + pin,
            "NOT_FROZEN")
    run = tid + "#R1"
    runs = task["runs"]
    if command == "reserve":
        signal(root, tasks, p)
        require(not runs and task["state"] == "READY", "BATCH_ALREADY_SPENT_OR_NOT_READY")
        require(not any((root/f).exists() for f in ("receipt.json", "decision.json", "effect.json")),
                "RESULT_BEFORE_RESERVATION")
        b = p["budget"]
        require(shutil.disk_usage(root).free >= b["increment_bytes"] + b["reserve_bytes"],
                "DISK_RESERVE")
        if p["stage"] == "replication":
            check_pilot(tasks, p)
        approval = authorization(root, p, pin)
        # A fixed id, not a read/increment/write counter. start_run checks uniqueness
        # inside BEGIN IMMEDIATE, including when another client just closed R1.
        ledger.start_run(conn, tid, "METHOD_TRIAL", p["model"], provider=approval, run_id=run, prompt_sha=pin)
        return dict(run=run, plan_sha=pin, status="RESERVED", authority="NO_TRANSFER")

    require(len(runs) == 1 and runs[0]["run_id"] == run and runs[0]["actor_role"] == "METHOD_TRIAL"
            and runs[0]["prompt_sha"] == pin and runs[0]["model"] == p["model"], "NOT_RESERVED")
    if command in ("interrupt", "fail"):
        verdict = "INTERRUPTED" if command == "interrupt" else "FAIL"
        ledger.finish_run(conn, tid, run, verdict, summary="KEEP_BASELINE", cost={"batches": 1},
                          to_state="BLOCKED")
        return dict(run=run, status=verdict, action="KEEP_BASELINE", authority="NO_TRANSFER")

    signal(root, tasks, p)
    require(runs[0]["provider"] == authorization(root, p, pin), "STALE_AUTHORIZATION")
    receipt, sha = document(root/"receipt.json")
    report = score(p, pin, receipt)
    report.update(plan_sha=pin, receipt_sha=sha, run=run, comparison=comparison(p),
                  inputs=sorted(c["input_sha"] for c in p["cases"].values()))
    if p["stage"] != "synthetic":
        report["review_sha"] = signed(root, p, pin, "RESULT", sha)
        report["second_sha"] = signed(root, p, pin, "SECOND", sha, "reviewer2")
    if command == "finish":
        success = report["action"] != "KEEP_BASELINE"
        ledger.finish_run(conn, tid, run, "SUCCESS" if success else "FAIL", summary=report["action"],
                          receipt_sha=sha, evidence=[report], cost={"batches": 1, "estimates": p["costs"]},
                          to_state="REVIEW" if success else "BLOCKED")
        return report
    require(runs[0]["status"] == "CLOSED" and runs[0]["receipt_sha"] == sha
            and runs[0]["evidence"] == [report], "UNBOUND_RESULT")
    if command == "review":
        return report

    decision, digest = document(root/"decision.json")
    fields(decision, ("action", "receipt_sha", "pr", "head", "reason", "follow_up_task", "rollback"))
    require(decision["receipt_sha"] == sha and decision["head"] == p["head"]
            and decision["rollback"] == p["rollback"] and label(decision["reason"])
            and ledger.TASK_RE.fullmatch(decision["follow_up_task"]) and decision["follow_up_task"] != tid
            and type(decision["pr"]) is int and decision["pr"] > 0, "DECISION_DRIFT")
    require(decision["action"] in ("reject", "revert") or (decision["action"] == "accept"
            and report["action"] == "REQUEST_INDEPENDENT_REVIEW"), "ADOPTION_BLOCKED")
    report["decision_review_sha"] = signed(root, p, pin, "DECISION", digest)
    report["external_decision"] = decision
    if command == "follow-up":
        report["effect"] = follow_up(conn, root, p, pin, decision, digest, tasks)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("reserve", "finish", "fail", "interrupt", "review", "decision", "follow-up"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(args.db.is_file() and not args.db.is_symlink(), "EXISTING_LEDGER_REQUIRED")
        with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=rw", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            result = execute(conn, args.root.resolve(strict=True), args.command)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    except origin.ERRORS + (TypeError, AttributeError, sqlite3.Error) as exc:
        print("METHOD_HOLD", str(exc)[:140], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
