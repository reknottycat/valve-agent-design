"""Read-only WF-001 simulation-check + search of a pinned local library for missing inputs.

Preserve the frozen gate's exit. Local hits are unreviewed leads. This does not
reserve consultation slots, send queries, alter a case or start any solver.
Physical gaps, post-solve checks and coverage failures never enter local search.

The advice maps the recorded WF-001 receipt to one action and never re-decides it:
AWAITING_PREVIOUS -> RESUME_PREVIOUS_FIRST, BASIS_UNSTATED -> NEED_BASIS_NO_SEARCH,
SEARCHED_NO_NEW -> STOP_SEARCHED_NO_NEW only for the sealed gap and queries.
Uncovered gaps keep the prior receipt but need their own research scope.
A lookup reservation or REUSE_LOOKUP alone is not a search receipt, so neither
becomes SEARCHED_NO_NEW here.
"""
import argparse
import csv
import io
from pathlib import Path
import re
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import research_consult as consult
import research_sources as sources
from simulation_scope import NEEDS, is_post_solve

ACTIONS = {
    "AWAITING_PREVIOUS": "RESUME_PREVIOUS_FIRST",
    "BASIS_UNSTATED": "NEED_BASIS_NO_SEARCH",
    "SEARCHED_NO_NEW": "STOP_SEARCHED_NO_NEW",
    "QUOTA_EXHAUSTED": "STOP_QUOTA_EXHAUSTED",
    "USER_DISABLED": "USER_OFF_NO_CONSULT",
    "NOT_CONSULTED": "NOT_CONSULTED",
    "NO_ORIGINAL": "RECHECK_RECEIPT_NO_SEARCH",
    "SUMMARY_DRIFT": "RECHECK_RECEIPT_NO_SEARCH",
    "TOOL_UNAVAILABLE": "RECOVER_TOOL_NO_RETRY",
    "NO_SAFE_QUERY": "REVIEW_RECEIPT_NO_SEARCH",
    "NO_LIBRARY": "REVIEW_RECEIPT_NO_SEARCH",
    "NO_LOOKUP": "REVIEW_RECEIPT_NO_SEARCH",
    "UNSTRUCTURED": "REVIEW_RECEIPT_NO_SEARCH",
    "NEW_MATERIAL_ONLY": "REVIEW_RECEIPT_NO_SEARCH",
    "UNCLASSIFIED": "REVIEW_RECEIPT_NO_SEARCH",
}


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", strict=True))


def _sealed_scope(directory, i, summary):
    """Read only the query rows covered by the verified owner's receipt."""
    try:
        _, _, owner = (directory / f"r{i}.tsv").read_text().rstrip("\n").split("\t")
        out = Path(owner) / f"research-{i}"
        manifest = (out / "receipt.sha256").read_bytes()
        if consult.key(manifest) != summary:
            return ()
        entries = set(manifest.decode().splitlines())

        def sealed_rows(name, fields):
            path = out / name
            if not path.is_file() or path.is_symlink():
                return ()
            raw = path.read_bytes()
            if f"{consult.key(raw)}  {name}" not in entries:
                return ()
            rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="\t", strict=True)
            if tuple(rows.fieldnames or ()) != fields:
                return ()
            return (r for r in rows if None not in r and
                    all(v and v.strip() not in {"", "-", "?"} for v in r.values()))

        texts = {r["node"]: r["text"] for r in sealed_rows("queries.tsv", ("node", "text"))}
        gaps = sealed_rows("gap-queries.tsv", NEEDS + ("node", "query"))
        return tuple(r for r in gaps if r["node"] == r["branch"] + "__" + r["parameter"]
                     and r["query"] in texts.get(r["node"], ""))
    except (OSError, ValueError, csv.Error):
        return ()


def _covered(need, queries, scope):
    """One searched phrase cannot stand for a second requested phrase."""
    requested = {r.get("query") for r in queries if r.get("parameter") == need["parameter"]}
    searched = {r["query"] for r in scope if all(r[k] == need[k] for k in NEEDS)}
    return bool(requested) and requested <= searched


def _ledger_return(row):
    """Read only: the verified receipt state of the round the intake refers to."""
    key = row["key"]
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("INVALID_DECISION")
    i = int(row["round"])
    if not 1 <= i <= consult.CAP:
        return "RECEIPT_UNAVAILABLE", ()
    try:
        common = subprocess.check_output(
            ["git", "-C", TOOLS, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return "RECEIPT_UNAVAILABLE", ()
    path = Path(common) / "wf001-consult" / key
    if not (path / f"r{i}.tsv").is_file():
        return "RECEIPT_UNAVAILABLE", ()
    try:
        _, resolved, _, summary = consult.previous_return(path, i)
    except (OSError, ValueError, IndexError):
        return "RECEIPT_UNAVAILABLE", ()
    if resolved == "SEARCHED_NO_NEW":
        return resolved, _sealed_scope(path, i, summary)
    if resolved == "AWAITING_PREVIOUS" and consult.budget is not None:
        # A lookup limit is booked on the round row as QUOTA_EXHAUSTED without
        # creating a receipt; keep it visible instead of re-opening the round.
        try:
            recorded = {r["round"]: r["state"] for r in consult.budget.read(path)}.get(str(i))
        except (OSError, ValueError):
            recorded = None
        if recorded == "QUOTA_EXHAUSTED":
            return "QUOTA_EXHAUSTED", ()
    return resolved, ()


def _round_advice(folder):
    row, = records(folder / "consult.tsv")
    state = row["state"]
    if row["mode"] != "auto":
        return state, "LOCAL_ORIGINALS_ONLY", ()
    if not re.fullmatch(r"[a-f0-9]{64}", row["key"]):
        raise ValueError("INVALID_DECISION")
    if state in {"REQUESTED", "AWAIT_PREVIOUS", "NO_NEW_BASIS", "SEARCHED_NO_NEW"}:
        return state, *_ledger_return(row)
    if state in {"NO_NEW_BASIS_REQUEST", "BASIS_UNSTATED"}:
        # Keep the real state of the returned round when it was a real search
        # without a hit or a failure/closed channel; otherwise the request
        # itself lacks the stated basis and must state one before any search.
        resolved, scope = _ledger_return(row)
        if resolved in {"SEARCHED_NO_NEW", "QUOTA_EXHAUSTED", "TOOL_UNAVAILABLE",
                        "NO_ORIGINAL", "SUMMARY_DRIFT", "USER_DISABLED", "NO_SAFE_QUERY",
                        "NO_LIBRARY", "NO_LOOKUP", "UNSTRUCTURED", "NEW_MATERIAL_ONLY",
                        "UNCLASSIFIED"}:
            return state, resolved, scope
        return state, "BASIS_UNSTATED", ()
    if state in {"ROUND_LIMIT", "LOOKUP_LIMIT", "QUOTA_EXHAUSTED"}:
        return state, "QUOTA_EXHAUSTED", ()
    if state == "REUSE":
        return state, "REUSE", ()
    if state in {"TOOL_UNAVAILABLE", "NO_ORIGINAL", "SUMMARY_DRIFT", "USER_DISABLED",
                 "NOT_CONSULTED", "ANSWERED", "NO_SAFE_QUERY",
                 "NO_LIBRARY", "NO_LOOKUP", "UNSTRUCTURED", "NEW_MATERIAL_ONLY",
                 "UNCLASSIFIED"}:
        return state, state, ()
    return state, "NOT_REVIEWED", ()


def advice(folder):
    """Keep the existing round-level API. Only the CLI evaluates a specific gap."""
    return _round_advice(folder)[:2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--purpose", choices=("design", "physical"), required=True)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--review", type=Path, help="Review already retrieved passages only, no new searches")
    p.add_argument("--topics", type=Path, required=True, help="parameter, query as TSV")
    a = p.parse_args()
    call = [sys.executable, "-IB", TOOLS / "engineering_workflow.py", "simulation-check", a.folder,
            "--root", a.root, "--revision", a.revision, "--branch", a.branch, "--purpose", a.purpose]
    result = subprocess.run(call, capture_output=True, text=True)
    sys.stderr.write(result.stdout + result.stderr)
    if not result.returncode:
        return 0
    prefix = f"{a.branch} {a.revision} BLOCKED gaps="
    if result.returncode != 2 or not result.stdout.startswith(prefix) or " deferred=" not in result.stdout:
        return result.returncode
    gaps = result.stdout[len(prefix):].split(" deferred=", 1)[0].split(",")
    needs = {r["parameter"]: r for r in records(a.folder / "simulation-plan.tsv")
             if r["branch"] == a.branch}
    state, receipt, scope = _round_advice(a.folder)
    # An incomplete draft cannot trigger new searches or take over a previous round.
    # A review may still match the operator's pre-existing local evidence to a gap.
    reviewed = records(a.review) if a.review else []
    eligible = False
    if (state == "REQUESTED" and receipt == "AWAITING_PREVIOUS" and not a.review
            and (a.folder / "first.pin").is_file()):
        import engineering_workflow as wf
        import research_actions
        research_actions.owner(wf, a.folder, int(consult.info(a.folder)["round"]))
        eligible = True
    queries = records(a.topics)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("branch","parameter","unit","gap","intake","prior_receipt","action",
                     "local_file","sha256","lines","transfer"))
    docs = None
    for gap in gaps:
        key, _, error = gap.partition("=")
        need = needs.get(key, {})
        cols = [a.branch, key, need.get("unit", "-"), error, state, receipt]
        if need.get("required_for") == "physical" or error == "ASSUMPTION_NOT_EVIDENCE":
            action = "NEED_SAME_CASE_EVIDENCE"
        elif not need or error != "MISSING" or is_post_solve(need.get("parameter", "")):
            action = "REPAIR_INPUT"
        elif receipt == "LOCAL_ORIGINALS_ONLY":
            action = "USER_OFF_NO_CONSULT"
        elif a.review or eligible:
            qs = [(key, r["query"]) for r in queries if r["parameter"] == key and r["query"].strip()]
            if docs is None:
                docs = list(sources.documents(a.library))
            if a.review:
                accepted = set()
                for hit in reviewed:
                    if (hit["输入名"], hit["本次查询"]) not in qs:
                        continue
                    for doc, text in docs:
                        if (doc["sha256"],Path(doc["source"]).name) != (hit["锁定摘要"],hit["文件"]):
                            continue
                        a1,b1 = map(int,hit["行号"].split("–"))
                        if not 1 <= a1 <= b1 <= len(text.splitlines()):
                            raise ValueError("BAD_LINE_RANGE")
                        accepted.add((hit["文件"],hit["锁定摘要"],f"{a1}-{b1}"))
                if accepted:
                    for item in sorted(accepted):
                        writer.writerow(cols + ["REVIEW_EXISTING_ONLY", *item, "NO_TRANSFER"])
                    continue
                writer.writerow(cols + ["NO_VERIFIED_PASSAGE", "-", "-", "-", "NO_TRANSFER"])
                continue
            found = sources.find_passages(qs, docs, limit=3) if qs else []
            if found:
                for _, _, doc, lo, hi, *_ in found:
                    writer.writerow(cols + ["REVIEW_LOCAL_HIT", Path(doc["source"]).name,
                                             doc["sha256"], f"{lo}-{hi}", "NO_TRANSFER"])
                continue
            action = "NEED_RESEARCH_SCOPE" if not qs else "LOCAL_MISS"
        elif state == "REQUESTED" and receipt == "AWAITING_PREVIOUS":
            # This round is still awaiting its first sealed draft, not a prior round.
            action = "REVIEW_INTAKE_OR_SEAL"
        elif receipt == "SEARCHED_NO_NEW" and not _covered(need, queries, scope):
            action = "NEED_RESEARCH_SCOPE"
        elif receipt in ACTIONS:
            action = ACTIONS[receipt]
        else:
            action = "REVIEW_INTAKE_OR_SEAL"
        writer.writerow(cols + [action, "-", "-", "-", "NO_TRANSFER"])
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
