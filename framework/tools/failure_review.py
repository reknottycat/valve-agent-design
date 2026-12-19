"""WF-001 repeated failure review. Views never call a model. No engineering approval."""

from datetime import datetime
from pathlib import Path
import re
import importlib.util
import subprocess
import csv

import next_action as na
import research_consult as consult

FIELDS = "ticket action opinion_sha disposition lead reason method counterexample when".split()
LIMIT = 2


def streak(code, history, events):
    """Use the longer trail. The same rejection may be on both ledgers."""
    formal, local, sent = [], [], {}
    submitted = cutoff = None
    for e in events:
        if e["issue"] != code:
            continue
        op = e["action"]
        if op in ("ACCEPT", "CLOSE"):
            cutoff = datetime.fromisoformat(e["when"])
            submitted, formal = None, []
        elif op == "SUBMIT":
            submitted = e["id"]
        elif op in ("REJECT", "RETURN"):
            if submitted:
                formal.append("ER:" + submitted + "/" + e["id"])
            submitted = None
    for r in history:
        if code not in na.key_issues(r["key"]):
            continue
        if cutoff and datetime.fromisoformat(r["when"]) <= cutoff:
            continue
        ref = r["key"] + "#" + r["attempt"]
        if r["state"] == "DISPATCHED":
            sent[ref] = "DISPATCHED"
        elif r["state"] == "RETURNED" and sent.get(ref) == "DISPATCHED":
            sent[ref] = "RETURNED"
        elif (r["state"], sent.get(ref)) in (("FAILED","DISPATCHED"), ("REVISION_REQUIRED","RETURNED")):
            del sent[ref]
            local.append(ref + "/" + na.digest(r["state"] + r["reason"] + r["artifact_sha"]))
    return max((local, formal), key=len)


def _path(journal, ticket):
    return journal.parent / "failure-review" / ticket


def _mark(row, side, state, text):
    row["_side"] = dict(side, state=state, detail=text)
    row["_flags"] = na._distinct([row["_flags"], state])
    if state != "SIDE_READY":
        row.update(_dispatch="NO", _eligible=False, _state=state)
    row["action"] = text + "。原任务 " + row["action"]


def _verify_attempts(history, trace):
    """A superseded bad revision still matters to this diagnosis."""
    refs = {ref.split("/", 1)[0] for ref in trace.split(",") if not ref.startswith("ER:")}
    for r in history:
        if (r["key"]+"#"+r["attempt"] not in refs
                or r["state"] not in ("FAILED","REVISION_REQUIRED")):
            continue
        na.check_refs(r)
        if r["state"] == "REVISION_REQUIRED":
            name, _, pin = r["reason"].rsplit(" · ",1)[-1].rpartition("#")
            if not na._intact(r) or Path(name).is_symlink() or na.file_digest(name) != pin:
                raise ValueError("REVIEW_EVIDENCE_DRIFT")


def apply(root, folder, journal, rows, history, events):
    """Project only. Replay valid model pins and lead decisions before any further claim."""
    for row in rows:
        if not row["_eligible"]:
            continue
        cases = [(code, streak(code, history, events)) for code in row["issue"].split(",")]
        affected = [(code, trace) for code, trace in cases if len(trace) >= LIMIT]
        if not affected:
            continue
        ticket = na.digest(repr((row["decision"], row["input_sha"], affected)))
        count = max(len(trace) for code, trace in affected)
        side = dict(count=count, trace=",".join(k for code, seq in affected for k in seq),
                    challenge=count > LIMIT, sha="-", number=0)
        for _ in range(consult.CAP + 1):
            area = _path(journal, ticket)
            side.update(ticket=ticket, sha="-", number=0)
            try:
                _verify_attempts(history, side["trace"])
                state, i = consult.side_status(root, folder, ticket)
                side.update(number=i)
                if state == "NEW":
                    if any(importlib.util.find_spec(name) is None for name in
                           ("research_sources", "research_providers")):
                        _mark(row, side, "SIDE_BLOCKED", "TOOL_UNAVAILABLE，缺少本地咨询组件")
                        break
                    _mark(row, side, "SIDE_REQUIRED", f"连续失败 {count} 次，暂停原路重试。需新的独立诊断")
                    break
                if state == "USER_DISABLED":
                    side["local"] = True
                    if not (area/"decision.tsv").exists():
                        _mark(row, side, "SIDE_BLOCKED", "USER_DISABLED，未咨询。主线可以用另行核验的本地反证换方法")
                        break
                    local = area/"local-evidence.md"
                    side.update(sha=na.file_digest(local), report=local.read_text())
                elif state != "REUSE":
                    reason = state
                    if state == "PENDING" and (area/"error.txt").is_file():
                        reason += " " + (area/"error.txt").read_text().strip()
                    _mark(row, side, "SIDE_BLOCKED", "诊断受阻 " + reason + "，保留失败记录，禁止盲重试")
                    break
                else:
                    raw = consult.read_side(root, folder, ticket, i)
                    side.update(sha=consult.key(raw), report=raw.decode())
                if not (area/"decision.tsv").exists():
                    _mark(row, side, "SIDE_WAIT", "新意见已回，主线须判定换方法、再质疑或停下补证")
                    break
                if (area/"decision.sha256").read_text().strip() != na.file_digest(area/"decision.tsv"):
                    raise ValueError("DECISION_DRIFT")
                d, = na.read_rows(area/"decision.tsv", FIELDS)
                side["decision"] = (area/"decision.tsv").read_text()
                if (d["ticket"], d["action"], d["opinion_sha"]) != (ticket,row["_key"],side["sha"]):
                    raise ValueError("STALE_DECISION")
                if d["disposition"] == "challenge":
                    ticket = na.digest(ticket + na.file_digest(area/"decision.tsv"))
                    side = dict(count=count, trace=side["trace"], challenge=True)
                    continue
                if d["disposition"] == "stop":
                    _mark(row, side, "SIDE_STOP", "停下补证，恢复条件 " + d["reason"])
                    break
                if d["disposition"] != "change" or "-" in (d["method"], d["counterexample"]):
                    raise ValueError("INVALID_DECISION")
                note = "用户关闭咨询，仅核本地证据。" if side.get("local") else ""
                _mark(row, side, "SIDE_READY", note + "仅按主线裁决换方法 " + d["method"] + "。反证 " + d["counterexample"])
                break
            except (OSError, ValueError, RuntimeError, csv.Error) as exc:
                code = str(exc).split(" ")[0]
                if not re.fullmatch("[A-Z0-9_]+", code):
                    code = type(exc).__name__
                _mark(row, side, "SIDE_BLOCKED", "咨询或历史凭据待核 " + code)
                break
        else:
            _mark(row, side, "SIDE_BLOCKED", "ROUND_LIMIT")


def consult_once(root, folder, journal, row, history):
    """Run only in a live receipt transition, never in next/join or board generation."""
    side = row["_side"]
    ticket = side["ticket"]
    area = _path(journal, ticket)
    try:
        from research_sources import concepts
        from research_providers import recovery_opinion
        recent = [r for r in history if r["key"]+"#"+r["attempt"]+"/" in side["trace"]
                  and r["state"] in ("FAILED", "REVISION_REQUIRED")]
        # Only fixed vocabulary selected locally goes to the isolated, no-tool client.
        clues = " ".join(r["reason"].split(" · /")[0] for r in recent[-2:])
        tags = sorted(concepts(clues)) + sorted(concepts(" ".join(row[k] for k in
                    ("scope", "action", "expected", "falsifier", "accept_ref"))))
        if re.search("间隙|余量|距离|干涉|碰撞|clearance|overlap", clues, re.I):
            tags = ["clearance", "geometry"] + tags
        if re.search("反力|抬离|支承方向|reaction force", clues):
            tags = ["reaction", "constraint", "load"] + tags
        status, i = consult.reserve_side(root, folder, ticket)
        print("SIDE_CONSULT", status, ticket, "ROUND", i)
        if status != "REQUESTED":
            return
        question, provider, answer = recovery_opinion(
            tags, challenge=side["challenge"],
            reviewed=all(r["state"] == "REVISION_REQUIRED" for r in recent[-2:]))
        report = area / "opinion.md"
        na.publish(report, f"# 方法咨询 · 第 {i} 轮\n\n{provider}\n\n{question}\n\n{answer}\n\n仅供主线复核，不构成独立签审。\n")
        sha = consult.record_side(root, folder, ticket, i, report)
        print("SIDE_OPINION", ticket, sha, provider, "NO_TRANSFER")
    except (ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError, csv.Error) as exc:
        # Fail closed. Never replay an ambiguous call or leak CLI diagnostics.
        what = str(exc) if isinstance(exc, ValueError) and re.fullmatch("[A-Z0-9_]{1,80}", str(exc)) else type(exc).__name__
        na.publish(area/"error.txt", what+"\n")
        print("SIDE_UNAVAILABLE", ticket, what, "NO_TRANSFER")


def adjudicate(journal, row, args, now):
    side = row.get("_side", {})
    local = side.get("local") and side.get("state") == "SIDE_BLOCKED"
    if (side.get("ticket") != args.ticket or not args.ticket
            or not local and (side.get("state") != "SIDE_WAIT" or side["sha"] != args.opinion_sha)):
        raise ValueError("CURRENT_OPINION_REQUIRED")
    if local:
        path = args.local_evidence
        if (args.disposition == "challenge" or not path or path.is_symlink()
                or not path.is_file() or args.ticket not in path.read_text().split()):
            raise ValueError("LOCAL_COUNTERCHECK_REQUIRED")
        proof = path.read_text()
        side = dict(side, sha=na.digest(proof))
    fields = (args.reviewer, args.reason, args.method, args.counterexample)
    if (not args.disposition or any(not v or v.strip() in ("", "-") for v in fields)
            or args.reviewer.casefold().strip() == args.owner.casefold().strip()
            or args.method.strip() == args.counterexample.strip()
            or args.method.strip().casefold() in {"retry", "重试", "再试一次", "原样重试", "同上"}):
        raise ValueError("LEAD_METHOD_AND_FALSIFIER_REQUIRED")
    area = _path(journal, args.ticket)
    route = lambda s: "".join(s.casefold().split())
    for old in area.parent.glob("*/decision.tsv"):
        item, = na.read_rows(old, FIELDS)
        if (set(na.key_issues(item["action"])).intersection(na.key_issues(row["_key"]))
                and route(item["method"]) == route(args.method)):
            raise ValueError("SAME_METHOD")
    values = [args.ticket, row["_key"], side["sha"], args.disposition, *fields, now]
    if any(v.strip() != v or re.search(r"[\t\r\n\0]", v) for v in values):
        raise ValueError("DIRTY_DECISION")
    if (area/"decision.tsv").exists():
        raise ValueError("EXISTING_DECISION")
    if local:
        na.publish(area/"local-evidence.md", proof)
    body = "\t".join(FIELDS)+"\n"+"\t".join(values)+"\n"
    na.publish(area/"decision.tsv", body)
    na.publish(area/"decision.sha256", na.digest(body)+"\n")


def export(work, rows):
    body = "action\tfailures\tticket\tstate\tround\topinion_sha\ttrace\tdetail\n"
    for row in rows:
        side = row.get("_side")
        if not side:
            continue
        values = (row["_key"], side["count"], side["ticket"], side["state"], side["number"],
                  side["sha"], side["trace"], side["detail"])
        body += "\t".join(str(v).replace("\n"," ").replace("\t"," ") for v in values)+"\n"
        if side.get("decision"):
            na.publish(work/(side["ticket"]+"-decision.tsv"), side["decision"])
        if side.get("report"):
            na.publish(work/(side["ticket"]+".md"), side["report"])
    na.publish(work/"failure-review.tsv", body)
