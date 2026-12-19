"""Turn an unfinished engineering issue into one accountable next action.

plan_next is a pure projection. Local helpers persist checked receipts in the
Git common directory. Only the active operator can actually dispatch work.

The action key is built from the issue, the source event, the decision, the
earliest affected node, the substantive input digest, the criterion version and
the action itself. A changed input therefore yields a new key, and an older
receipt becomes stale instead of silently satisfying the new work.
"""
from contextlib import contextmanager
import os
import re
import subprocess
import tempfile
import csv
import hashlib
from pathlib import Path

ACTIONS = ("issue source_event decision node input_sha scope action owner depends "
           "budget_key expected falsifier accept_ref resume_if").split()
RECEIPTS = ("key attempt owner dispatch receipt input_sha artifact artifact_sha "
            "measure exit_code state reason when").split()
STATUS = ("CLAIMED", "DISPATCHED", "RETURNED", "FAILED", "ABANDONED", "REVISION_REQUIRED")
OPEN = ("CLAIMED", "DISPATCHED")
LEVELS = ("P0", "P1", "P2")

# The order of the states decides which one survives a merge of two issues that
# share a root cause. A blocked item never hides behind a waiting item.
RANK = {"BLOCKED": 0, "REDESIGN": 1, "OPEN": 1, "WAIT_REVIEW": 2,
        "WAIT_APPROVAL": 3, "CLOSED": 4}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def action_key(issue, event, decision, node, input_sha, criteria, action):
    """A stable identity for one piece of work. Changing any part changes the key.

    The issue numbers stay readable in front of the digest, so a receipt can be
    traced back to its issues without adding a column to the ledger.
    """
    raw = repr((issue, event, decision, node, input_sha, criteria, action))
    if any(ch in str(issue) for ch in ("/", "\\", "+", "\0")):
        raise ValueError("INVALID_ACTION_ID")
    return issue_part(issue) + "-" + digest(raw)[:16]


def issue_part(issue):
    """The readable issue part of an action key."""
    return "+".join(sorted(code for code in str(issue).split(",") if code and code != "-"))


def review_basis(issue, events, sources):
    import review_cycle as rc
    basis = [issue[k] for k in ("accept", "impact", "next", "blocker", "cause", "returnTo")]
    for ev in events:
        if ev["issue"] == issue["id"]:
            basis.extend([ev["id"], ev["revision"], ev["action"], ev["summary"]])
            basis.extend(sources.get(i,"-") for i in rc.ids(ev["evidence"]))
    return digest(repr(basis))


def key_issues(key):
    """The issue numbers an action key belongs to."""
    head = str(key).rsplit("-", 1)[0]
    return [code for code in head.split("+") if code]


def root_key(issue):
    """Same cause and same owner are one piece of work, not two."""
    def norm(value):
        return " ".join((value or "").split())
    return norm(issue.get("owner")) + "|" + norm(issue.get("cause"))


def read_rows(path, fields):
    """Strict TSV. A column that is not exactly as declared stops the read."""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        if reader.fieldnames != list(fields):
            raise ValueError("columns: " + Path(path).name)
        rows = []
        for row in reader:
            if None in row or any(v is None or not v.strip() or v.strip() != v
                                  for v in row.values()):
                raise ValueError("missing/dirty field: " + Path(path).name)
            rows.append(row)
        return rows


def read_receipts(path):
    """key -> receipt row. An empty or absent ledger is an empty ledger."""
    if not Path(path).is_file():
        return {}
    rows = read_rows(path, RECEIPTS)
    out = {}
    for row in rows:
        if row["key"] in out:
            raise ValueError("duplicate receipt " + row["key"])
        if row["state"] not in STATUS:
            raise ValueError("bad receipt state " + row["key"])
        out[row["key"]] = row
    return out


def clean_cell(value):
    """One free-text value, safe for a strict TSV cell.

    A tab or a newline would break the column count, so it becomes a space.
    Leading and trailing blanks are removed and an empty cell becomes the
    placeholder '-'. The plan view and the receipt ledger use this one
    cleaning, so a command line text can never break the strict reader.
    """
    text = "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch
                   for ch in str("" if value is None else value))
    text = text.strip()
    return text or "-"


def flag_token(entry):
    """The flag part of an 'ID:FLAG' entry. An exact token, never a substring."""
    return str(entry).rsplit(":", 1)[-1]


def write_actions(path, rows):
    """Rebuildable view of the plan. Never a source of truth."""
    body = "\t".join(ACTIONS) + "\n"
    for row in rows:
        body += "\t".join(clean_cell(row.get(name, "-")) for name in ACTIONS) + "\n"
    publish(path, body)


def _distinct(items):
    return ",".join(dict.fromkeys(item for item in items if item and item != "-")) or "-"


def _intact(row):
    try:
        artifact = Path(row["artifact"])
        return (not artifact.is_symlink() and artifact.is_file()
                and file_digest(artifact) == row["artifact_sha"])
    except (OSError, KeyError):
        return False


def plan_next(outcome, issues, trials=None, receipts=None, limits=None):
    """One decision per compatible group. Caller rechecks files and supplies their status."""
    receipts = receipts or {}
    limits = limits or {}
    state = outcome.get("issues", {})
    decision = outcome.get("decision", "-")
    input_sha = outcome.get("input_sha", "-")
    groups = {}
    for code, row in sorted(issues.items()):
        info = state.get(code, {})
        status = info.get("state", "OPEN")
        if status == "CLOSED":
            continue
        # Do not co-dispatch a reviewed, waiting or unrelated item on a shared phrase.
        owner = info.get("owner", row.get("owner", "-")) or "-"
        root = root_key(row) if owner != "-" and row.get("cause") not in (None, "", "-") else code
        key = (root, status, owner, info.get("dispatch", "YES"), info.get("action"),
               row.get("accept"), row.get("next"), info.get("depends"))
        groups.setdefault(key, []).append((code, row, info))
    actions = []
    for (_, status, owner, permission, *_), members in groups.items():
        code, primary, info = members[0]
        codes = [m[0] for m in members]
        def collect(field):
            return _distinct(t.strip() for _, _, item in members
                             for t in (item.get(field) or "-").split(","))
        scope = _distinct(t.strip() for _, row, _ in members
                          for t in (row.get("impact") or "-").split(","))
        text = info.get("action") or primary.get("next") or "按原问题号继续并交回可核结果"
        events, nodes = collect("event"), collect("node")
        criteria = outcome.get("criteria", "-")
        if info.get("basis"):
            criteria += "|" + _distinct(i["basis"] for _, _, i in members)
        key = action_key(",".join(codes), events, decision, nodes, input_sha, criteria, text)
        flags = [ident + ":" + flag for ident, _, item in members
                 for flag in (item.get("flags") or "").split(",") if flag and flag != "-"]
        # An exact token only. A provisional marker of the workflow path
        # is not the hard block of the review path and must not be caught by it.
        eligible = (status in ("REDESIGN", "OPEN") and permission == "YES"
                    and not any(flag_token(f) == "MISSING_ACCEPT" for f in flags))
        if status in ("WAIT_REVIEW", "WAIT_APPROVAL", "WAIT_EVIDENCE"):
            flags.append("WAIT_ONLY")
        if status == "BLOCKED":
            flags.append("BLOCKED")
        if not outcome.get("process", {}).get("complete", True):
            flags.append("UNFINISHED")
            eligible = False
        prior = receipts.get(key)
        if prior:
            if prior.get("input_sha") not in ("-", None, input_sha):
                flags.append("VERSION_CONFLICT")
                eligible = False
            if owner == "-":
                owner = prior["owner"]
            elif owner != prior["owner"]:
                flags.append("OWNER_CONFLICT")
                eligible = False
            if prior["state"] in OPEN:
                flags.append("IN_FLIGHT")
                if prior.get("_intact") is False:
                    flags.append("DISPATCH_RECEIPT_DRIFT")
                    eligible = False
            elif prior["state"] == "RETURNED":
                eligible = False
                if prior.get("_intact") is False:
                    status, text = "BLOCKED", "交回原件缺失或已变，先核对原始回执并恢复同版证据"
                    flags.append("ARTIFACT_DRIFT")
                else:
                    flags.extend(["ALREADY_RETURNED", "NEEDS_DISPOSITION"])
                    status, text = "WAIT_REVIEW", "核对交回物与原反例，交独立复审，禁止重复派工"
            else:
                flags.append("REOPEN_REQUIRED")
                if prior["state"] == "REVISION_REQUIRED":
                    text = "仅修订已退回的回件并复查原反例。"+prior["reason"]
                    flags.append("REVISION_REQUIRED")
                    if prior.get("_intact") is False:
                        status, eligible = "BLOCKED", False
                        flags.append("REVISION_EVIDENCE_DRIFT")
        if owner == "-":
            flags.append("NO_OWNER")
        for old_key, old in receipts.items():
            if old_key == key or not set(codes).intersection(key_issues(old_key)):
                continue
            if old["state"] in OPEN:
                flags.append("STALE_RECEIPT")
                eligible = False
            if old.get("input_sha") not in ("-", "", None, input_sha):
                flags.append("VERSION_CONFLICT")
        row = dict(zip(ACTIONS, [
            ",".join(codes), events, decision, nodes, input_sha, scope, text, owner, collect("depends"),
            limits.get("budget_key") or info.get("budget") or decision,
            info.get("expected") or primary.get("next") or "-",
            info.get("falsifier") or primary.get("blocker") or "-",
            primary.get("accept", "-"), collect("resume_if"),
        ]))
        row.update(_key=key, _state=status, _flags=_distinct(flags), _eligible=eligible,
                   _dispatch="YES" if eligible and owner != "-" and (
                       not prior or prior["state"] == "CLAIMED") else "NO",
                   _levels=",".join(sorted({m[1].get("level", "-") for m in members})),
                   _trials=_distinct(sorted(k for k, v in (trials or {}).items() if v.get("id") in codes)))
        actions.append(row)
    return sorted(actions, key=lambda r: (r["_levels"].split(",")[0] not in LEVELS,
                                          r["_levels"], r["issue"]))


def claim(receipts, key, owner, now, input_sha="-"):
    """First claim registers atomically. The same owner resumes it; another owner
    is refused. A returned action cannot be claimed again under the same key."""
    if not owner or owner.strip() in ("", "-"):
        raise ValueError("NO_OWNER")
    ledger = dict(receipts)
    row = ledger.get(key)
    if row is None:
        ledger[key] = {"key": key, "attempt": "1", "owner": owner, "dispatch": "-",
                       "receipt": "-", "input_sha": input_sha or "-", "artifact": "-",
                       "artifact_sha": "-", "measure": "-", "exit_code": "-",
                       "state": "CLAIMED", "reason": "-", "when": now}
        return ledger, ledger[key], "CLAIMED"
    if row["owner"] != owner:
        raise ValueError("RESOURCE_CLAIMED " + key + " " + row["owner"])
    if row["state"] == "RETURNED":
        raise ValueError("ACTION_ALREADY_RETURNED " + key)
    if row["state"] not in OPEN:
        raise ValueError("REOPEN_REQUIRED " + key)
    return ledger, row, "RESUME"


def reopen(receipts, key, owner, now, reason):
    """A failed or lost attempt keeps the key and raises the attempt number."""
    ledger = dict(receipts)
    row = ledger.get(key)
    if row is None:
        raise ValueError("UNKNOWN_ACTION " + key)
    if row["owner"] != owner:
        raise ValueError("RESOURCE_CLAIMED " + key + " " + row["owner"])
    if row["state"] not in ("FAILED", "ABANDONED", "REVISION_REQUIRED"):
        raise ValueError("NOT_REOPENABLE " + key + " " + row["state"])
    attempt = int(row["attempt"]) + 1
    ledger[key] = dict(row, attempt=str(attempt), dispatch="-", receipt="-", artifact="-",
                       artifact_sha="-", measure="-", exit_code="-", state="CLAIMED",
                       reason=reason or "-", when=now)
    return ledger, ledger[key], "REOPENED"


def dispatch(receipts, key, owner, dispatch_ref, receipt_ref, input_sha, now):
    """A dispatch needs the outgoing and the receiving receipt. Without both the
    action stays claimed; it is never written as sent."""
    ledger = dict(receipts)
    row = ledger.get(key)
    if row is None:
        raise ValueError("UNKNOWN_ACTION " + key)
    if row["owner"] != owner:
        raise ValueError("RESOURCE_CLAIMED " + key + " " + row["owner"])
    if row["state"] == "RETURNED":
        raise ValueError("ACTION_ALREADY_RETURNED " + key)
    if row["state"] != "CLAIMED":
        # A sent action is never sent again under the same attempt.
        raise ValueError("ALREADY_DISPATCHED " + key)
    if not (dispatch_ref and dispatch_ref.strip() and receipt_ref and receipt_ref.strip()):
        raise ValueError("NO_DISPATCH_RECEIPT " + key)
    ledger[key] = dict(row, dispatch=dispatch_ref, receipt=receipt_ref,
                       input_sha=input_sha if input_sha and input_sha != "-" else row["input_sha"],
                       state="DISPATCHED", when=now)
    return ledger, ledger[key], "DISPATCHED"


def returned(receipts, key, owner, artifact, measure, exit_code, now):
    """A return is only recorded from a real artefact read back from disk."""
    ledger = dict(receipts)
    row = ledger.get(key)
    if row is None:
        raise ValueError("UNKNOWN_ACTION " + key)
    if row["owner"] != owner:
        raise ValueError("RESOURCE_CLAIMED " + key + " " + row["owner"])
    if row["state"] == "RETURNED":
        raise ValueError("ACTION_ALREADY_RETURNED " + key)
    if row["state"] != "DISPATCHED":
        # A return is the counterpart of a dispatch. Without one there is
        # nothing that was sent and nothing that came back.
        raise ValueError("NOT_RETURNABLE " + key + " " + row["state"])
    if not artifact or Path(artifact).is_symlink() or not Path(artifact).is_file() or not Path(artifact).stat().st_size:
        raise ValueError("NO_ARTEFACT " + key)
    if str(exit_code) != "0":
        raise ValueError("NONZERO_OR_UNKNOWN_EXIT use fail and record the evidence")
    ledger[key] = dict(row, artifact=str(Path(artifact).resolve()), artifact_sha=file_digest(artifact),
                       measure=measure or "-", exit_code=str(exit_code),
                       state="RETURNED", when=now)
    return ledger, ledger[key], "RETURNED"


def correction(receipts, key, owner, reviewer, report, reason, now):
    """Reject the returned evidence only. Does not submit, approve or close an ER issue."""
    row = receipts.get(key)
    if not row or row["state"] != "RETURNED" or row["owner"] != owner:
        raise ValueError("NO_CURRENT_RETURN")
    if not reviewer or reviewer.strip() in ("", "-") or reviewer.strip().casefold() == owner.strip().casefold():
        raise ValueError("SEPARATE_CHECKER_REQUIRED")
    if not reason or reason.strip() in ("", "-") or not report or not report.is_file() or report.is_symlink():
        raise ValueError("MISSING_REVISION_BASIS")
    check_refs(row)
    if not _intact(row):
        raise ValueError("ARTIFACT_DRIFT")
    raw = report.read_bytes()
    words = raw.decode("utf-8").split()
    sha = hashlib.sha256(raw).hexdigest()
    if (key+"#"+row["attempt"] not in words or row["artifact_sha"] not in words
            or sha in (row["artifact_sha"],row["dispatch"].rsplit("#",1)[1],
                       row["receipt"].rsplit("#",1)[1])):
        raise ValueError("WRONG_REVIEW_TARGET")
    note = f"{reviewer} · {reason} · {report.resolve()}#{sha}"
    updated = dict(row, state="REVISION_REQUIRED", reason=note, when=now)
    return {**receipts,key:updated}, updated, "REVISION_REQUIRED"


def failed(receipts, key, owner, reason, now):
    """A failure keeps the key and the reason. The next attempt raises the number."""
    ledger = dict(receipts)
    row = ledger.get(key)
    if row is None:
        raise ValueError("UNKNOWN_ACTION " + key)
    if row["owner"] != owner:
        raise ValueError("RESOURCE_CLAIMED " + key + " " + row["owner"])
    if row["state"] not in ("CLAIMED", "DISPATCHED"):
        raise ValueError("NOT_FAILABLE " + key + " " + row["state"])
    if not reason or reason.strip() in ("", "-"):
        raise ValueError("NO_REASON " + key)
    ledger[key] = dict(row, state="FAILED", reason=reason, when=now)
    return ledger, ledger[key], "FAILED"


def workdir(out, *protected):
    """Keep derived files out of original runs, cases, evidence registries and archives."""
    out = Path(out).resolve()
    for original in protected:
        if original and (out == Path(original).resolve() or Path(original).resolve() in out.parents):
            raise ValueError("PROTECTED_OUTPUT " + str(out))
    return out


def publish(path, body):
    """Never truncate a live file, including a symlink to a sealed input."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("REDIRECTED_OUTPUT " + path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".wf-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _body(rows):
    """The receipt and the history ledger, written with the same cleaning as
    the plan view. Free text is normalised, so the strict reader keeps working."""
    lines = ["\t".join(RECEIPTS)]
    for row in rows:
        lines.append("\t".join(clean_cell(row.get(k, "-")) for k in RECEIPTS))
    return "\n".join(lines) + "\n"


def write_receipts(path, receipts):
    publish(path, _body(receipts[k] for k in sorted(receipts)))


def shared_history(root, decision):
    if not re.fullmatch(r"[a-f0-9]{64}", decision):
        raise ValueError("INVALID_DECISION")
    result = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute",
                             "--git-common-dir"], capture_output=True, text=True)
    if result.returncode:
        raise ValueError("NO_SHARED_LEDGER")
    return Path(result.stdout.strip()) / "wf001-actions" / decision / "action-history.tsv"


@contextmanager
def exclusive(history):
    """Serialize check + append across worktrees and output directories."""
    history.parent.mkdir(parents=True, exist_ok=True)
    with history.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def snapshots(history, work, *, check_artifacts=True):
    """One authoritative atomic event stream. Work directories are rebuildable views."""
    if history.is_symlink():
        raise ValueError("REDIRECTED_HISTORY")
    rows = read_rows(history, RECEIPTS) if history.exists() else []
    current = {}
    for row in rows:
        previous = current.get(row["key"])
        allowed = {None: {"CLAIMED"}, "CLAIMED": {"DISPATCHED", "FAILED"},
                   "DISPATCHED": {"RETURNED", "FAILED"}, "FAILED": {"CLAIMED"},
                   "ABANDONED": {"CLAIMED"}, "RETURNED": {"REVISION_REQUIRED"},
                   "REVISION_REQUIRED": {"CLAIMED"}}
        old = previous["state"] if previous else None
        count = (int(previous["attempt"]) if previous else 0) + int(row["state"] == "CLAIMED")
        if (row["state"] not in allowed.get(old, set()) or str(count) != row["attempt"]
                or previous and (previous["owner"], previous["input_sha"]) !=
                (row["owner"], row["input_sha"])):
            raise ValueError("INVALID_ACTION_HISTORY " + row["key"])
        current[row["key"]] = row
    # An older work directory can contain real receipts without a shared journal.
    # Never overwrite it or infer an empty decision from it.
    local = work / "action-receipts.tsv" if work else None
    if local and local.exists():
        known = {tuple(r[k] for k in RECEIPTS) for r in rows}
        if any(tuple(r[k] for k in RECEIPTS) not in known for r in read_receipts(local).values()):
            raise ValueError("UNRECONCILED_RECEIPTS " + str(local))
    for row in current.values():
        if check_artifacts and row["state"] in ("RETURNED", "DISPATCHED", "REVISION_REQUIRED"):
            try:
                check_refs(row)
                if row["state"] in ("RETURNED", "REVISION_REQUIRED"):
                    row["_intact"] = _intact(row)
                if row["state"] == "REVISION_REQUIRED":
                    ref = row["reason"].rsplit(" · ",1)[-1]
                    name, _, sha = ref.rpartition("#")
                    row["_intact"] &= bool(sha) and file_digest(name) == sha
            except (OSError, ValueError):
                row["_intact"] = False
    return rows, current


def write_views(work, rows, current):
    if rows:
        publish(work / "action-history.tsv", _body(rows))
        write_receipts(work / "action-receipts.tsv", current)


def evidence_refs(outgoing, incoming, key, attempt):
    """Bind two distinct saved handoff records to this key and attempt, not just two strings."""
    if not outgoing or not incoming:
        raise ValueError("NO_DISPATCH_RECEIPT " + key)
    refs = []
    for name in (outgoing, incoming):
        path = Path(name)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2**20:
            raise ValueError("NO_DISPATCH_RECEIPT " + key)
        body = path.read_bytes()
        stamp = f"{key}#{attempt}"
        if stamp not in body.decode("utf-8").split():
            raise ValueError("WRONG_DISPATCH_ATTEMPT " + key)
        refs.append(str(path.resolve()) + "#" + hashlib.sha256(body).hexdigest())
    if refs[0].rsplit("#", 1)[1] == refs[1].rsplit("#", 1)[1]:
        raise ValueError("IDENTICAL_RECEIPTS")
    return refs


def check_refs(row):
    for col in ("dispatch", "receipt"):
        name, sep, sha = row[col].rpartition("#")
        p = Path(name)
        if not sep or p.is_symlink() or not p.is_file() or file_digest(p) != sha:
            raise ValueError("DISPATCH_RECEIPT_DRIFT " + row["key"])
