"""SR-001..003: inspect locked research evidence inside WF-001. No solver or release API."""
import argparse
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
import operator
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "standards")]
import engineering_workflow as wf
import research_trace as trace
import standards_adapter as kb
from research_trace import require

SCOPE = "scope revision condition"
RULES = (f"id issue {SCOPE} metric unit op limit proposer kind effect source sha256 anchor "
         "reason alternative refute review")
READINGS = f"sample id {SCOPE} metric unit source sha256"
INDEX = f"id issue {SCOPE} gap state source sha256 phrase decision"
GAPS = {"formula", "parameter", "practice", "applicability", "measurement", "conflict"}
ORIGINS = {"user", "contract", "regulation", "standard", "software", "reference",
           "supplier", "experience", "test", "hypothesis", "project"}
EXTERNAL = {"user", "contract", "regulation"}
OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
       ">=": operator.ge, "==": operator.eq}


def rows(text, fields):
    return [dict(zip(fields.split(), v)) for v in trace.table(text, "\t".join(fields.split()))]


def locked(root, source, digest):
    body = kb._read(kb._file_path(root, source))
    require(wf.digest(body) == digest, "SOURCE_DRIFT " + source)
    return body


def inventory(root):
    """Only the four formula files in the production lock. No snapshot code is executed."""
    data = kb._read(kb.DEFAULT_LOCK)
    require(wf.digest(data) == kb.LOCK_SHA256, "LOCK_DRIFT")
    lock = kb._json(data, "upstream.lock")
    files = {k: locked(root, k, h) for k, h in lock["files"].items() if k.startswith("kb/formulas/")}
    require(files, "NO_FORMULAS")
    return [(key, r["evidence"]["status"], r["evidence"]["grade"], lock["commit"], path,
             lock["files"][path], "NO_TRANSFER") for key, (r, path) in sorted(kb._entries(files).items())]


def frozen(folder, attachment, fields):
    """Accept only a table locked as a WF input before the proposal was sealed."""
    wf.check_case(folder)
    case = folder / "case"
    pin = (folder / "first.pin").read_text().strip()
    wf.audit(folder, "first", pin, False)
    main = (case / "main.md").read_text()
    data = kb._read(attachment)
    tag = f"　{attachment.name}　SHA256 {wf.digest(data)}"
    require(any(line.startswith("附件 ") and line.endswith(tag) for line in main.splitlines()),
            "NOT_FROZEN_INPUT " + attachment.name)
    nodes = trace.initial((case / "first.tsv").read_text(), main)
    index = {}
    for r in rows(data.decode(), fields):
        require(r["id"] not in index and r["issue"] in nodes, "DUPLICATE_OR_UNKNOWN_NODE")
        require(all(r[k] not in ("-", "?") for k in ("id " + SCOPE).split()), "UNKNOWN_SCOPE")
        r["affected"] = ",".join(k for k, *_, state in trace.impacts(nodes, {r["issue"]}, {})
                                 if state == "REOPEN")
        index[r["id"]] = r
    return index


def number(text):
    require(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text),
            "INVALID_NUMBER")
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ValueError("INVALID_NUMBER") from None


def criterion(root, r, read=locked):
    kind, effect, op, limit = (r[k] for k in ("kind", "effect", "op", "limit"))
    require(kind in ORIGINS and effect in {"target", "warning", "stop", "required"},
            "UNKNOWN_PROVENANCE")
    require(effect != "required" or kind in EXTERNAL, "UNSUPPORTED_EXTERNAL_MANDATE")
    require(effect != "stop" or kind == "project", "SEPARATE_PROJECT_STOP")
    require(op in OPS or op == "is", "BAD_COMPARATOR")
    if op != "is":
        number(limit)
    require(all(r[k] not in ("-", "?") for k in
                ("proposer", "metric", "unit", "limit", "reason", "alternative", "refute")),
            "INCOMPLETE_RATIONALE")
    require(r["review"] in {"pending", "self", "reported", "conflict"}, "INVALID_REVIEW")
    require(r["review"] != "conflict", "SOURCE_CONFLICT")
    if "-" in (r["source"], r["sha256"], r["anchor"]):
        return "UNSOURCED_HYPOTHESIS"
    raw = read(root, r["source"], r["sha256"]).decode()
    require(trace.cited(r["anchor"], raw), "AMBIGUOUS_SOURCE")
    # Numeric predicates must be literal. A conversion or a stricter limit needs its own rationale.
    if op != "is":
        token = r"(?<![<>=!])" + re.escape(op) + r"\s*" + re.escape(limit) + r"(?![0-9.eE])"
        literal = r["anchor"].replace("≤", "<=").replace("≥", ">=")
        require(re.search(token, literal), "LIMIT_NOT_IN_ANCHOR")
    else:
        require(limit in r["anchor"], "TERM_NOT_IN_ANCHOR")
    return "LOCATED_" + r["review"].upper()


def plan(attachments):
    """Early applicability check, separate from frozen node review and measured evidence."""
    known = {(path.name, wf.digest(body)):body for path, body in attachments}
    def supplied(_, source, digest):
        name = Path(source).name
        if (name, digest) not in known:
            if any(n == name for n, _ in known):
                raise ValueError("SOURCE_DRIFT")
            raise ValueError("MISSING_ATTACHMENT")
        return known[name,digest]

    notes = []
    identities = set()
    for _, raw in attachments:
        fields = next((f for f in (RULES, INDEX) if raw.split(b"\n",1)[0].strip() ==
                       "\t".join(f.split()).encode()), None)
        if not fields:
            continue
        for r in rows(raw.decode(), fields):
            tag = " ".join(r[k] for k in ("id issue " + SCOPE).split())
            try:
                require((fields,r["id"]) not in identities, "DUPLICATE_RULE_OR_REQUEST")
                identities.add((fields,r["id"]))
                require(all(r[k] not in ("-", "?") for k in SCOPE.split()), "UNKNOWN_SCOPE")
                if fields == RULES:
                    result = criterion(None, r, read=supplied)
                    tag += f" {r['kind']}/{r['effect']} {r['metric']} {r['op']} {r['limit']} {r['unit']}"
                else:
                    result = gap_action(r)
                    if result == "covered":
                        require(len(r["phrase"].strip()) >= 4, "MISSING_SOURCE")
                        text = supplied(None, r["source"], r["sha256"]).decode()
                        require(text.count(r["phrase"]) == 1, "UNVERIFIED_COVERAGE")
                        result = "REUSE_EVIDENCE"
                    if result == "search":
                        result = "CHECK_APPLICABILITY"
            except (ValueError, OSError) as exc:
                result = "PENDING " + str(exc)
            notes.append(f"{tag} · {result}")
    if not any(fields == RULES for fields, _ in identities):
        notes.append("UNSOURCED_HYPOTHESIS 未提供冻结规则表。先确认现有约束和证据，不能据此认定强制。")
    notes.append("来源定位只说明文字和摘要相符，须复核口径、对象及例外。")
    return notes


def gap_action(r):
    require(r["gap"] in GAPS, "UNKNOWN_GAP")
    if r["gap"] == "conflict" or r["state"] == "conflict":
        return "BLOCKED_CONFLICT"
    if r["state"] == "measured_only" or (r["gap"] == "measurement" and r["state"] != "covered"):
        return "NEEDS_MEASUREMENT"
    if r["state"] == "no_change" or r["decision"] in ("-", "?"):
        return "NO_DECISION_CHANGE"
    require(r["state"] in {"covered", "search"}, "UNKNOWN_STATE")
    return r["state"]


def review(folder, rules, readings, root):
    specs = frozen(folder, rules, RULES)
    observations = {}
    for item in rows(kb._read(readings).decode(), READINGS):
        key = item["sample"], item["id"]
        require(key not in observations and key[1] in specs, "CONFLICT_OR_UNKNOWN_READING")
        observations[key] = item
    result = []
    for sample in sorted({s for s, _ in observations}):
        for name, rule in specs.items():
            item = observations.get((sample, name))
            effect, op = rule["effect"], rule["op"]
            status, comparison, action = "UNRESOLVED", "UNKNOWN", "BLOCKED"
            try:
                status = criterion(root, rule)
                require(item is not None, "MISSING_OBSERVATION")
                for k in (SCOPE + " metric unit").split():
                    require(rule[k] == item[k], "MISMATCH_" + k)
                text = locked(root, item["source"], item["sha256"]).decode()
                hits = [v[1] for line in text.splitlines() if len(v := line.split(None, 1)) == 2
                        and v[0] == rule["metric"]]
                require(len(hits) == 1 and hits[0].strip() not in {"-", "?", "UNKNOWN"},
                        "MISSING_OR_CONFLICTING_METRIC")
                limit = rule["limit"]
                ok = (hits[0] == limit if op == "is" else OPS[op](number(hits[0]), number(limit)))
                comparison = "SATISFIED" if ok else "BREACHED"
                if not ok and effect in ("stop", "required"):
                    action = "STOP"
                elif status == "UNSOURCED_HYPOTHESIS":
                    action = "BLOCKED" if effect in ("stop", "required") else "REVIEW"
                else:
                    action = "WITHIN_RULE" if ok else ("WARN" if effect == "warning" else "TARGET_MISSED")
            except (ValueError, OSError) as exc:
                status = str(exc)
            result.append((sample, name, rule["issue"], rule["affected"], effect, status, comparison,
                           action, rule["source"], rule["sha256"], item["sha256"] if item else "-",
                           "NO_TRANSFER"))
    return result


def local_search(text, phrase):
    """Replace only this in-memory locator, never the WF budget or the identity checks."""
    lines = [i for i, line in enumerate(text.splitlines(), 1) if phrase in line]
    require(len(lines) == 1, "MISSING_OR_AMBIGUOUS_CITATION")
    return lines[0]


def lookup(folder, index, key, root, round_no, consult=None, search=local_search):
    """SR-003 real-search entry: consume LOOKUP_RESERVED, verify the original, locate a line.

    research_consult.operation("lookup") only books a bounded slot and never
    reaches the network or a model. After LOOKUP_RESERVED this entry reads the
    locked original with its registered sha256 and locates one unique 1-based
    line. It returns a CANDIDATE lead with source, sha256 and line, not a round
    receipt and not an approval; REUSE_LOOKUP or LOOKUP_LIMIT returns without
    searching and never writes SEARCHED_NO_NEW.
    """
    wf.check_case(folder)
    info = wf.consult.info(folder)
    if info["mode"] == "off":
        return "NOT_CONSULTED", ()
    if consult == "off":
        print("UNAUTHORIZED_OFF_IGNORED original order is automatic", file=sys.stderr)
    consult = info["mode"]
    if info["state"] != "REQUESTED":
        return info["state"], ()
    require(wf.extra_ready(folder, consult), "CONSULT_BLOCKED")
    items = frozen(folder, index, INDEX)
    require(key in items, "UNKNOWN_REQUEST")
    r = items[key]
    require(1 <= round_no <= wf.consult.CAP, "ROUND_OUT_OF_RANGE")
    action = gap_action(r)
    if action not in {"covered", "search"}:
        return action, ()
    require(len(r["phrase"].strip()) >= 4 and re.fullmatch("[0-9a-f]{64}", r["sha256"]),
            "MISSING_SOURCE")
    if r["state"] == "covered":
        # A mere assertion of coverage without an existing, same-byte attachment is insufficient.
        main = (folder / "case/main.md").read_text()
        tag = f"　{Path(r['source']).name}　SHA256 {r['sha256']}"
        require(any(line.startswith("附件 ") and line.endswith(tag) for line in main.splitlines()),
                "UNVERIFIED_COVERAGE")
        text = locked(root, r["source"], r["sha256"]).decode()
        require(text.count(r["phrase"]) == 1, "UNVERIFIED_COVERAGE")
        return "REUSE_EVIDENCE", (key, r["issue"], r["affected"], r["source"], r["sha256"])
    query = " ".join(r[k] for k in ("issue", "scope", "revision", "condition", "sha256", "phrase"))
    request = argparse.Namespace(command="lookup", round=round_no, query=query, consult=consult)
    ticket = wf.consult.operation(wf.ROOT, folder, request)
    if not ticket.startswith("LOOKUP_RESERVED"):
        return ticket, ()
    text = locked(root, r["source"], r["sha256"]).decode()
    line = search(text, r["phrase"])
    lines = text.splitlines()
    require(type(line) is int and 1 <= line <= len(lines) and r["phrase"] in lines[line-1],
            "INVALID_CITATION")
    return "CANDIDATE", (key, r["issue"], r["affected"], r["source"], r["sha256"], line,
                         lines[line-1], r["decision"], ticket)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inventory").add_argument("root", type=Path)
    for cmd in ("review", "lookup"):
        p = sub.add_parser(cmd)
        p.add_argument("folder", type=Path)
        p.add_argument("root", type=Path)
        if cmd == "review":
            p.add_argument("rules", type=Path)
            p.add_argument("readings", type=Path)
        else:
            p.add_argument("index", type=Path)
            p.add_argument("key")
            p.add_argument("--round", type=int, required=True)
            p.add_argument("--consult", choices=("auto", "off"))
    a = parser.parse_args(argv)
    write = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    try:
        if a.command == "inventory":
            data = inventory(a.root)
            write.writerow("id status grade lock_commit source sha256 transfer".split())
            write.writerows(data)
            print("LOCK", data[0][3], "FORMULAS", len(data), file=sys.stderr)
            for label, i in (("STATUS", 1), ("GRADE", 2)):
                for value, n in sorted(Counter(row[i] for row in data).items()):
                    print(label, value, n, file=sys.stderr)
        elif a.command == "review":
            data = review(a.folder, a.rules, a.readings, a.root)
            write.writerow(("sample id issue affected effect basis comparison action "
                            "source sha256 observation_sha256 transfer").split())
            write.writerows(data)
            if any(row[7] == "BLOCKED" for row in data):
                return 2
            if any(row[7] == "STOP" for row in data):
                return 1
        else:
            state, fields = lookup(a.folder, a.index, a.key, a.root, a.round, a.consult)
            write.writerow((state, *fields, "NO_TRANSFER"))
            # A prior ticket, including a failed search, is not evidence that a result exists.
            if state not in {"CANDIDATE", "NOT_CONSULTED", "REUSE_EVIDENCE", "NO_DECISION_CHANGE"}:
                return 2
        return 0
    except (OSError, ValueError, csv.Error, StopIteration) as exc:
        print("BLOCKED", exc, "NO_TRANSFER", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
