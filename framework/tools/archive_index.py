"""Rebuild a review trail from event evidence and optional archive mappings."""
import hashlib
from pathlib import Path

import review_cycle as rc

COLUMNS = "issue category ref path sha256 when note".split()
MAP = " ".join(COLUMNS)
CATEGORIES = ("COMMUNICATION", "MODEL", "DIFF", "FAILURE")
MESSAGES = "记录号 会话ID 回合ID 回合开始 回合结束 原消息ID 角色或收件线 文件 导出正文SHA256"


def messages(archive):
    if archive is None:
        return {}
    path = rc.local_source(Path(archive).resolve(), "communications/消息索引.tsv")
    return rc.table(path, MESSAGES, key="记录号", empty=True) if path.is_file() else {}


def message_texts(path):
    """The export pins each message body, not the entire conversation file."""
    meta, *blocks = path.read_text(encoding="utf-8-sig").split("\n" + "─"*46 + "\n")
    thread = next((s for s in meta.splitlines() if s.startswith("来源会话 ")), "")
    entries = {}
    for part in blocks:
        header, sep, body = part.partition("\n\n")
        ref = header.split("】", 1)[0].removeprefix("【")
        rc.require(sep and ref not in entries, "invalid or duplicate message " + ref[:60])
        # Each block ends with one export newline in addition to the body.
        signature = hashlib.sha256(body.removesuffix("\n").encode()).hexdigest()
        entries[ref] = (thread, header, signature)
    return entries


def verified_message(row, source, workspace, archive, cache):
    folder = Path(archive).resolve() / "communications"
    target = rc.local_source(folder, source["文件"])
    if row["path"] != "-":
        rc.require(rc.local_source(workspace, row["path"]) == target,
                   "communication file mismatch " + row["ref"])
    if workspace not in target.parents:
        raise ValueError("communication outside workspace " + row["ref"])
    if target not in cache:
        cache[target] = message_texts(target)
    header = (f'【{row["ref"]}】 {source["角色或收件线"]}　{source["回合开始"]} 至 {source["回合结束"]}\n'
              f'回合 {source["回合ID"]}　记录 {source["原消息ID"]}')
    expected = ("来源会话 " + source["会话ID"], header, source["导出正文SHA256"])
    if cache[target].get(row["ref"]) != expected or row["sha256"] not in ("-", expected[2]):
        return False
    row.update(path=str(target.relative_to(workspace)), sha256=expected[2])
    return True


def build(records, workspace=None, archive=None):
    """Return the index rows and outstanding problems. A dry preview has no evidence authority."""
    records = Path(records)
    root = Path(workspace).resolve() if workspace is not None else None
    issues = rc.table(records / "issues.tsv", rc.ISSUES, empty=True)
    events = rc.table(records / "events.tsv", rc.EVENTS, empty=True)
    sources = rc.table(records / "sources.tsv", "id label path sha256")
    rows, problems = [], []
    verified = {}
    for event in events.values():
        rc.require(event["issue"] in issues, "orphan event " + event["id"])
        refs = rc.ids(event["evidence"])
        rc.require(refs, "no evidence " + event["id"])
        for ref in refs:
            rc.require(ref in sources, "unknown evidence " + ref)
            source = sources[ref]
            if root is not None:
                if ref not in verified:
                    verified.update(rc.source_availability({ref:source}, root))
                if not verified[ref]:
                    problems.append(event["issue"] + ": missing or changed evidence " + ref)
            rows.append({"issue": event["issue"], "category": "EVIDENCE", "ref": ref,
                         "path": source["path"], "sha256": source["sha256"],
                         "when": event["when"], "note": event["action"] + " " + event["id"]})

    mapping = records / "archive-map.tsv"
    registered = rc.read_rows(mapping, MAP) if mapping.is_file() else []
    index = messages(archive) if any(r["category"] == "COMMUNICATION" for r in registered) else {}
    cache = {}
    for row in registered:
        rc.require(row["issue"] in issues, "unknown issue " + row["issue"])
        rc.require(row["category"] in CATEGORIES, "bad category " + row["category"])
        rc.parse_time(row["when"])
        if row["category"] == "COMMUNICATION":
            ref = row["ref"]
            if not index or root is None:
                problems.append(row["issue"] + ": communication not verified " + ref)
            else:
                rc.require(ref in index, "unknown communication " + ref)
                try:
                    ok = verified_message(row, index[ref], root, archive, cache)
                except OSError:
                    ok = False
                if not ok:
                    problems.append(row["issue"] + ": communication missing or changed " + ref)
        elif row["path"] == "-" or root is None:
            problems.append(row["issue"] + ": missing source " + row["ref"])
        else:
            target = rc.local_source(root, row["path"])
            if not target.is_file():
                problems.append(row["issue"] + ": missing " + row["path"])
            elif rc.digest(target) != row["sha256"]:
                problems.append(row["issue"] + ": digest missing or changed " + row["path"])
        rows.append(row)
    rows.sort(key=lambda row: (row["issue"], row["category"], row["ref"]))
    return rows, list(dict.fromkeys(problems))


def render(rows):
    """One rebuildable table. Never a source of truth."""
    body = "\t".join(COLUMNS) + "\n"
    for row in rows:
        body += "\t".join(str(row.get(key, "-")).replace("\t", " ").replace("\n", " ")
                           for key in COLUMNS) + "\n"
    return body
