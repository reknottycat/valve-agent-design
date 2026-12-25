"""Optional second opinion within WF-001. Only local receipts, no model or network service.

The quota of one decision is kept in a ledger next to the round markers in the
shared Git common area. Every state a round reaches is written there, so a
broken receipt is named instead of being lumped together with a round that has
not come back. The legacy answer of every function stays the same; the ledger
only accounts for it. The ledger module is optional: a tool set copied without
it still runs the workflow, only the accounting is missing.
"""
from contextlib import nullcontext
from pathlib import Path
import csv
import hashlib
import importlib.util
import re
import subprocess

CAP = 3
LOOKUPS = 2


def _ledger_module():
    """Load the quota ledger that sits next to this file.

    It is loaded by path as well, so a tool set that was copied without the
    ledger file keeps working. Only the accounting is missing there.
    """
    try:
        import consult_budget
        return consult_budget
    except ImportError:
        path = Path(__file__).with_name("consult_budget.py")
        if not path.is_file():
            return None
        spec = importlib.util.spec_from_file_location("consult_budget", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


budget = _ledger_module()
if budget is not None:
    CheckedMiss = budget.CheckedMiss
else:
    class CheckedMiss(dict):
        """Offline receipt type when the optional quota module is absent."""


def key(data):
    return hashlib.sha256(data).hexdigest()


def atom(path, text):
    with path.open("x", encoding="utf8", newline="") as out:
        out.write(text)


def home(root, identity):
    # The common Git area follows linked checkouts. Outputs, model and caller are not budget keys.
    p = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       text=True, capture_output=True)
    if p.returncode:
        raise ValueError("NO_SHARED_LEDGER")
    directory = Path(p.stdout.strip()) / "wf001-consult" / identity
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def info(folder):
    with (folder / "consult.tsv").open(encoding="utf8") as src:
        return next(csv.DictReader(src, delimiter="\t"))


def state_of(name):
    """The receipt state name of the quota ledger."""
    return getattr(budget, name, name) if budget is not None else name


def ledger_row(directory, identity, round, *, state=None, legacy=None, **kw):
    """Write the receipt state of one round.

    The legacy answer of the caller stays the return value. The ledger only
    names the state, so a caller and its tests do not change. A missing ledger
    module writes nothing.
    """
    if budget is None:
        return
    if state is None:
        state = budget.classify(legacy or "UNCLASSIFIED")
    kw.setdefault("reason", legacy or state)
    budget.record(directory, decision_key=identity, round=round, state=state, **kw)


def impact_of(folder, why):
    """Which trade-off would this request change? Unstated is filed as such."""
    if budget is None:
        return "UNSTATED"
    return budget.decision_impact(folder, why)[0]


def receipt_problem(exc):
    if isinstance(exc, ImportError):
        return "TOOL_UNAVAILABLE"
    if isinstance(exc, OSError) or str(exc) in {
            "NO_ORIGINAL", "MISSING_ORIGINAL", "INVALID_LIBRARY_SOURCE", "MISSING_RECEIPT"}:
        return "NO_ORIGINAL"
    return "SUMMARY_DRIFT"


def _returned(state, answered):
    """Whether a verified round may be followed up.

    `answered` says the round produced a valid evidence row. A complete
    receipt can also carry no answer (real search without a hit, no lookup,
    no library, no safe query, new material only, unstructured, closed
    channel); those still returned and may be followed up only with --why.
    Pending, damaged, tool-failure and unclassified rounds are not returns.
    """
    if answered:
        return True
    if budget is not None:
        return state in getattr(budget, "RETURNED_STATES", ())
    return state in ("ANSWERED", "SEARCHED_NO_NEW", "NO_LOOKUP", "NO_LIBRARY",
                     "NO_SAFE_QUERY", "NEW_MATERIAL_ONLY", "UNSTRUCTURED", "USER_DISABLED")


def _state_without_ledger(results):
    """Name a round's receipt state when the optional ledger module is absent."""
    mapping = {"PASSAGE": "ANSWERED", "TEXT": "ANSWERED", "LEAD": "ANSWERED",
               "OPINION": "ANSWERED", "PROFILE": "ANSWERED", "USER_DISABLED": "USER_DISABLED",
               "LOOKUP_LIMIT": "QUOTA_EXHAUSTED", "NO_LOOKUP": "NO_LOOKUP",
               "NO_LIBRARY": "NO_LIBRARY", "NO_SAFE_QUERY": "NO_SAFE_QUERY",
               "NEW_MATERIAL_ONLY": "NEW_MATERIAL_ONLY", "UNSTRUCTURED": "UNSTRUCTURED"}
    order = ("NO_ORIGINAL", "SUMMARY_DRIFT", "TOOL_UNAVAILABLE", "USER_DISABLED", "QUOTA_EXHAUSTED",
             "ANSWERED", "SEARCHED_NO_NEW", "NO_SAFE_QUERY", "NO_LIBRARY",
             "UNSTRUCTURED", "NEW_MATERIAL_ONLY", "NO_LOOKUP", "UNCLASSIFIED")
    names = []
    for row in results:
        status = str(row.get("status") or "")
        method = str(row.get("method") or "")
        if status == "NO_MATCH":
            if isinstance(row, CheckedMiss) and method in ("local", "public"):
                names.append("SEARCHED_NO_NEW")
            else:
                names.append("NO_ORIGINAL")
        elif status in mapping:
            names.append(mapping[status])
        elif status == "BLOCKED":
            if method == "local":
                names.append("NO_ORIGINAL")
            elif method in ("model", "public", "original"):
                names.append("TOOL_UNAVAILABLE")
            else:
                names.append("UNCLASSIFIED")
        else:
            names.append("UNCLASSIFIED")
    return next((name for name in order if name in names), "UNCLASSIFIED")


def previous_return(directory, i):
    """Verify the last round before charging a follow-up.

    An automatic opinion is a copy of one result, never a fallback for the
    worker's damaged manifest or an unavailable original. A pre-worker manual
    reply follows the separate opinion-only protocol, including legacy cases.
    """
    subject, _, location = (directory / f"r{i}.tsv").read_text().rstrip("\n").split("\t")
    if subject.startswith("side-"):
        try:
            raw, stamp = _side_bytes(directory, i)
            return True, "ANSWERED", key(raw), stamp
        except FileNotFoundError:
            row = _side_row(directory, i, subject)
            state = "AWAITING_PREVIOUS" if row["summary_sha"] == "-" else "NO_ORIGINAL"
            return False, state, "-", "-"
        except ValueError:
            return False, "SUMMARY_DRIFT", "-", "-"
    folder = Path(location)
    opinion = folder / f"opinion-{i}.md"
    reply = directory / f"r{i}.reply"
    receipt = directory / f"r{i}.returned"
    indexed = directory / f"r{i}.research"
    early = directory / f"r{i}.opinion-first"
    out = folder / f"research-{i}"
    excerpt = summary = "-"
    try:
        if indexed.is_file() or receipt.is_file():
            summary = indexed.read_text()
            if summary != key((out / "receipt.sha256").read_bytes()):
                return False, "SUMMARY_DRIFT", excerpt, summary
            if early.exists():
                return False, "SUMMARY_DRIFT", excerpt, summary
            import research_actions as worker
            pin = (folder / "first.pin").read_text().strip()
            results = worker.verified_results(folder, i, directory, pin)
            excerpt = key((out / "results.tsv").read_bytes())
            originals = set()
            for row in results:
                worker.verify_item(row, folder, i, directory, originals)
            valid = any(row["status"] in worker.KINDS for row in results)
            if budget is None:
                state = _state_without_ledger(results)
            else:
                state = budget.round_state(budget.result_state(row) for row in results)
            return valid, state, excerpt, summary
        if (directory / f"r{i}.attempt").exists() or out.exists():
            return False, "NO_ORIGINAL" if reply.exists() else "AWAITING_PREVIOUS", "-", "-"
        if reply.is_file():
            summary = reply.read_text()
            excerpt = key(opinion.read_bytes())
            if summary != excerpt or opinion.is_symlink() or reply.is_symlink():
                return False, "SUMMARY_DRIFT", excerpt, summary
            if early.exists() or ((folder / "first.pin").exists() and (folder / "worker.sha256").exists()):
                import research_actions as worker
                pin = (folder / "first.pin").read_text().strip()
                worker.verified_results(folder, i, directory, pin)
            return True, "ANSWERED", excerpt, summary
    except (ImportError, OSError, ValueError, IndexError, KeyError, csv.Error) as exc:
        return False, receipt_problem(exc), excerpt, summary
    return False, "AWAITING_PREVIOUS", "-", "-"


def reservation(directory):
    """Lock only local reservations. No provider call runs under the lock."""
    return budget.locked(directory, ".round.lock") if budget is not None else nullcontext()


def used_lookups(directory, i):
    """How many registered lookups this round already holds."""
    return len(list(Path(directory).glob(f"r{i}.lookup*")))


def claim(root, folder, identity, subject, version, why, *, changed=False, preflight=None):
    if subject.startswith("side-"):
        raise ValueError("SIDE_RESERVATION_ONLY")
    directory = home(root, identity)
    with reservation(directory):
        if budget is not None:
            budget.check_slots(directory)
        return _claim(directory, folder, identity, subject, version, why, changed, preflight)


def _owns_previous(directory, i, folder, version):
    subject, prior_version, owner = (directory / f"r{i}.tsv").read_text().rstrip("\n").split("\t")
    expected = _side_path(folder, subject[5:]) if subject.startswith("side-") else folder.resolve()
    return subject, prior_version == version and owner == str(expected)


def _prior_row(directory, i):
    """Read the ledger row of one round, if the ledger module is present."""
    if budget is None:
        return None
    for row in budget.read(directory):
        if row["round"] == str(i):
            return row
    return None


def _same_state(row, state, excerpt, summary):
    """Whether the recorded row already names this verified state unchanged."""
    if row is None or row["state"] != state:
        return False
    for name, value in (("excerpt_sha", excerpt), ("summary_sha", summary)):
        if value != "-" and row[name] != value:
            return False
    return True


def _receipt_gate(directory, identity, i, folder, version, subject, *, side=False):
    """Ownership and previous-receipt integrity before a claim reaches `changed`.

    Returns ((refusal_state, round, ""), None) when round i must not open, or
    (None, (before_subject, state, excerpt, summary)) when the previous
    receipt is complete and verified.
    """
    before, owns = _owns_previous(directory, i - 1, folder, version)
    if (side or subject.startswith(("issue-", "evidence-"))) and not owns:
        return ("NOT_ROUND_OWNER", i - 1, ""), None
    answered, state, excerpt, summary = previous_return(directory, i - 1)
    if not _returned(state, answered):
        prior = _prior_row(directory, i - 1)
        # A failed follow-up does not undo a lookup refusal while the worker
        # is still pending. A later actual reply may complete the round.
        if state == "AWAITING_PREVIOUS" and prior and prior["state"] == "QUOTA_EXHAUSTED":
            return ("AWAIT_PREVIOUS", i - 1, ""), None
        if not _same_state(prior, state, excerpt, summary):
            ledger_row(directory, identity, i - 1, state=state, legacy="AWAIT_PREVIOUS",
                       subject=before, excerpt_sha=excerpt, summary_sha=summary)
        return ("AWAIT_PREVIOUS", i - 1, ""), None
    return None, (before, state, excerpt, summary)


def _claim_gate(directory, folder, identity, subject, version):
    """Receipt-first gate for a follow-up request before request-level refusals.

    Returns a refusal tuple (state, round, "") or None. A marker that would let
    _claim answer REUSE is left to the claim; a missing marker is checked
    through the same ownership and previous-receipt gate; a full quota is
    answered here.
    """
    for i in range(1, CAP + 1):
        marker = directory / f"r{i}.tsv"
        if not marker.exists():
            if i == 1:
                return None
            refused, _ = _receipt_gate(directory, identity, i, folder, version, subject)
            return refused
        old, previous, _ = marker.read_text().rstrip("\n").split("\t")
        if previous == version and (old == subject or
                (old.startswith("input-") and subject.startswith("input-"))):
            return None
    ledger_row(directory, identity, CAP, state=state_of("QUOTA_EXHAUSTED"),
               legacy="ROUND_LIMIT")
    return ("ROUND_LIMIT", CAP, "")


def _more_subject(args):
    """The subject this follow-up would claim, for the gate before refusals."""
    if getattr(args, "evidence", None) is not None:
        path = args.evidence
        try:
            if path.is_file() and path.stat().st_size <= 4*1024*1024:
                return "evidence-" + key(path.read_bytes())
        except OSError:
            pass
        return "evidence-"
    return "issue-" + str(getattr(args, "issue", "") or "")


def _claim(directory, folder, identity, subject, version, why, changed, preflight, *, side=False):
    for i in range(1, CAP + 1):
        marker = directory / f"r{i}.tsv"
        if not marker.exists() and i > 1:
            # Ownership, then the integrity of the previous receipt, then the
            # stated reason, then the remaining quota (the loop bound). A
            # round that has not returned (or whose receipt is missing or
            # drifted) names its own state and must never be rewritten as
            # NO_NEW_BASIS by a request that merely lacks --why.
            refused, prior = _receipt_gate(directory, identity, i, folder, version, subject, side=side)
            if refused:
                return refused
            before, state, excerpt, summary = prior
            # The previous round returned and verified. A follow-up still has
            # to state the material change that makes another question
            # worthwhile; without --why the refusal opens no round and does
            # not touch the previous round's row or spend a slot.
            if not changed:
                if not _same_state(_prior_row(directory, i - 1), state, excerpt, summary):
                    ledger_row(directory, identity, i - 1, state=state,
                               legacy="NO_NEW_BASIS_REQUEST", subject=before,
                               excerpt_sha=excerpt, summary_sha=summary)
                return "NO_NEW_BASIS_REQUEST", i - 1, ""
            # Check new material only after reuse, previous replies and cap.
            # An unsupported input must not reserve a question that cannot return.
            if preflight is not None:
                preflight()
            ledger_row(directory, identity, i - 1, state=state, legacy="PREVIOUS_VERIFIED",
                       subject=before, excerpt_sha=excerpt, summary_sha=summary)
        try:
            location = _side_path(folder, subject[5:]) if side else folder.resolve()
            atom(marker, f"{subject}\t{version}\t{location}\n")
        except FileExistsError:
            old, previous, path = marker.read_text().rstrip("\n").split("\t")
            if side and old == subject and previous != version:
                return "NOT_ROUND_OWNER", i, ""
            if previous == version and (old == subject or
                    (old.startswith("input-") and subject.startswith("input-"))):
                # The same question is asked again. It keeps the round it had,
                # so the quota of the decision does not grow. A reuse opens no
                # round and changes no receipt, so the shared ledger of the
                # decision stays byte for byte the same.
                return "REUSE", i, path
            continue
        if side:
            ledger_row(directory, identity, i, state="AWAITING_PREVIOUS",
                       legacy="SIDE_REQUESTED", subject=subject, decision_impact=subject[5:])
            return "REQUESTED", i, str(location)
        # Keep source material and untrusted opinions in the case. The ledger only indexes them.
        atom(folder / f"question-{i}.md",
             f"# 补充意见 {i}/{CAP}\n\n问题或变化　{why}\n\n"
             f"先读当轮原始输入 case/main.md，标明假设和遗漏，再对照已有结论。只查本轮问题。"
             f"最多 {LOOKUPS} 次有记录的资料查询。提交来源与原文位置、相反证据、影响范围及建议。"
             "原始资料仅在本地审阅。未经主线核实不写入工程结论。没有可改变决定的新证据即停止。\n")
        ledger_row(directory, identity, i, state=state_of("AWAITING_PREVIOUS"),
                   legacy="REQUESTED", subject=subject,
                   decision_impact=impact_of(folder, why))
        return "REQUESTED", i, str(folder.resolve())
    # The refused question opens no round. The last round keeps its own
    # subject; only the refusal is filed.
    ledger_row(directory, identity, CAP, state=state_of("QUOTA_EXHAUSTED"),
               legacy="ROUND_LIMIT")
    return "ROUND_LIMIT", CAP, ""


def _side_path(folder, ticket):
    """A diagnostic owns a sibling of the sealed run, never a normal research folder."""
    if not isinstance(ticket, str) or not re.fullmatch("[0-9a-f]{64}", ticket):
        raise ValueError("INVALID_SIDE_TICKET")
    base = Path(folder).resolve()
    return base.with_name(base.name + "-side") / ticket


def _side_config(folder, ticket):
    from engineering_workflow import manifest, user_stops
    _side_path(folder, ticket)
    cfg = info(folder)
    if cfg["mode"] == "off" or cfg["state"] == "OFF":
        return None
    text = (folder / "request.md").read_text(encoding="utf-8")
    if user_stops(text) or user_stops(text, "model"):
        return None
    if (cfg["mode"] != "auto" or
            any(not re.fullmatch("[a-zA-Z0-9_-]+", cfg[k]) for k in ("key", "version"))):
        raise ValueError("INVALID_SIDE_DECISION")
    start = folder / "start.sha256"
    if start.exists() and start.read_text() != manifest(folder):
        raise ValueError("PRIOR_INPUT_DRIFT")
    return cfg


def side_status(root, folder, ticket):
    """Read a diagnostic without creating a lock, reserving a round or calling a provider.

    NEW is a snapshot, not permission to run. Only reserve_side may grant a new round.
    A pending reservation does not authorize a second launch.
    """
    folder = Path(folder)
    cfg = _side_config(folder, ticket)
    if not cfg:
        return "USER_DISABLED", 0
    if budget is None:
        return "TOOL_UNAVAILABLE", 0
    directory = budget.resolve(root, cfg["key"])
    lock = directory / ".round.lock"
    if lock.exists():
        try:
            import fcntl
        except ImportError:
            pass  # On Windows the authoritative writer still locks and rechecks.
        else:
            with lock.open("rb") as src:
                fcntl.flock(src.fileno(), fcntl.LOCK_SH)
                return _side_snapshot(directory, folder, cfg, ticket)
    return _side_snapshot(directory, folder, cfg, ticket)


def _side_snapshot(directory, folder, cfg, ticket):
    budget.check_slots(directory)
    for i in range(1, CAP + 1):
        marker = directory / f"r{i}.tsv"
        if not marker.exists():
            if i > 1:
                if not _owns_previous(directory, i - 1, folder, cfg["version"])[1]:
                    return "NOT_ROUND_OWNER", i - 1
                if not previous_return(directory, i - 1)[0]:
                    return "AWAIT_PREVIOUS", i - 1
            return "NEW", 0
        subject, version, _ = marker.read_text().rstrip("\n").split("\t")
        if subject != "side-" + ticket:
            continue
        if version != cfg["version"]:
            return "NOT_ROUND_OWNER", i
        try:
            _, row = _side_slot(directory, i, cfg, folder, ticket, writing=False)
            if row["summary_sha"] == "-" and row["excerpt_sha"] == "-":
                return "PENDING", i
            _side_bytes(directory, i)
        except (OSError, ValueError) as exc:
            return receipt_problem(exc), i
        return "REUSE", i
    return "ROUND_LIMIT", CAP


def reserve_side(root, folder, ticket):
    """Reserve one diagnostic in the same decision quota, with no execution side effect."""
    folder = Path(folder)
    cfg = _side_config(folder, ticket)
    if not cfg:
        return "USER_DISABLED", 0
    if budget is None:
        return "TOOL_UNAVAILABLE", 0
    directory = home(root, cfg["key"])
    with reservation(directory):
        budget.check_slots(directory)
        status, i, _ = _claim(directory, folder, cfg["key"], "side-" + ticket,
                              cfg["version"], "", True, None, side=True)
        return status, i


def _side_row(directory, i, subject):
    if budget is None:
        raise ValueError("TOOL_UNAVAILABLE")
    rows = [r for r in budget.read(directory) if r["round"] == str(i) and r["subject"] == subject]
    if len(rows) != 1:
        raise ValueError("MISSING_SIDE_RESERVATION")
    return rows[0]


def _side_slot(directory, i, cfg, folder, ticket, *, writing):
    if type(i) is not int or not 1 <= i <= CAP:
        raise ValueError("ROUND_OUT_OF_RANGE")
    marker = directory / f"r{i}.tsv"
    subject, version, name = marker.read_text().rstrip("\n").split("\t")
    location = Path(name)
    if (marker.is_symlink() or subject != "side-" + ticket or version != cfg["version"]
            or location.name != ticket or location.resolve() != location
            or (writing and location != _side_path(folder, ticket))):
        raise ValueError("NOT_ROUND_OWNER")
    return location, _side_row(directory, i, subject)


def _side_stamp(directory, i, raw):
    marker = (directory / f"r{i}.tsv").read_bytes()
    return key(f"{directory.name}\n{i}\n".encode() + marker + raw)


def _side_bytes(directory, i):
    marker = directory / f"r{i}.tsv"
    subject, _, name = marker.read_text().rstrip("\n").split("\t")
    row = _side_row(directory, i, subject)
    source = Path(name) / "diagnosis.md"
    receipt = directory / f"r{i}.side"
    if (marker.is_symlink() or receipt.is_symlink() or source.resolve() != source
            or not re.fullmatch("side-[0-9a-f]{64}", subject) or source.parent.name != subject[5:]):
        raise ValueError("SIDE_BINDING_DRIFT")
    stamp = receipt.read_text()
    raw = source.read_bytes()
    if (not raw.strip() or key(raw) != row["excerpt_sha"]
            or not (stamp == row["summary_sha"] == _side_stamp(directory, i, raw))):
        raise ValueError("SIDE_REPORT_DRIFT")
    return raw, stamp


def record_side(root, folder, ticket, i, report):
    """Keep exact diagnostic bytes and a decision/round-bound pin. No engineering vote."""
    folder, report = Path(folder), Path(report)
    cfg = _side_config(folder, ticket)
    if not cfg or budget is None:
        raise ValueError("USER_DISABLED" if not cfg else "TOOL_UNAVAILABLE")
    if not report.is_file() or report.is_symlink():
        raise ValueError("MISSING_SIDE_REPORT")
    raw = report.read_bytes()
    if not raw.decode("utf-8-sig").strip() or b"\0" in raw:
        raise ValueError("EMPTY_ADVICE")
    directory = budget.resolve(root, cfg["key"])
    with reservation(directory):
        budget.check_slots(directory)
        location, row = _side_slot(directory, i, cfg, folder, ticket, writing=True)
        stamp = _side_stamp(directory, i, raw)
        if row["summary_sha"] not in ("-", stamp):
            raise ValueError("SIDE_REPORT_CONFLICT")
        location.mkdir(parents=True, exist_ok=True)
        source, receipt = location / "diagnosis.md", directory / f"r{i}.side"
        if source.is_symlink() or receipt.is_symlink():
            raise ValueError("SIDE_BINDING_DRIFT")
        if not source.exists():
            with source.open("xb") as dest:
                dest.write(raw)
        if source.read_bytes() != raw:
            raise ValueError("SIDE_REPORT_CONFLICT")
        if not receipt.exists():
            atom(receipt, stamp)
        if receipt.read_text() != stamp:
            raise ValueError("SIDE_BINDING_DRIFT")
        ledger_row(directory, cfg["key"], i, state="ANSWERED", legacy="SIDE_RECORDED",
                   excerpt_sha=key(raw), summary_sha=stamp)
        return key(_side_bytes(directory, i)[0])


def read_side(root, folder, ticket, i):
    """Read the diagnostic for this exact decision, input version, ticket and round."""
    folder = Path(folder)
    cfg = _side_config(folder, ticket)
    if not cfg or budget is None:
        raise ValueError("USER_DISABLED" if not cfg else "TOOL_UNAVAILABLE")
    directory = budget.resolve(root, cfg["key"])
    budget.check_slots(directory)
    _side_slot(directory, i, cfg, folder, ticket, writing=False)
    return _side_bytes(directory, i)[0]


def operation(root, folder, args, *, check_evidence=None):
    """Record one WF-001 operation. Local ledger work only: no provider or model call.

    `lookup` books one bounded lookup slot for the round (LOOKUP_RESERVED or
    REUSE_LOOKUP) and never runs a search itself. The authorised search entry
    consumes LOOKUP_RESERVED, verifies the original and writes the receipt;
    a booking or reuse alone is never SEARCHED_NO_NEW.
    """
    cfg = info(folder)
    if cfg["mode"] != "auto" or cfg["state"] != "REQUESTED":
        # A disabled or reusing run owns no round. Do not change another
        # folder's receipt or create a fictitious round zero.
        return "NOT_CONSULTED"
    directory = home(root, cfg["key"])
    if args.command == "more":
        # The previous receipt and quota are checked before any request-level
        # refusal: a pending round is reported as waiting even when this
        # request also lacks --why, empty evidence or a trade-off.
        subject = _more_subject(args)
        gate = _claim_gate(directory, folder, cfg["key"], subject, cfg["version"])
        if gate is not None:
            return f"{gate[0]} {gate[1]}"
        reason = args.why.strip()
        if not reason:
            # A missing --why is an unstated request, not a receipt of the
            # round. It opens no slot and leaves the round row untouched.
            return "NO_NEW_BASIS_REQUEST"
        if args.evidence:
            if not args.evidence.is_file() or args.evidence.stat().st_size > 4*1024*1024:
                return "EVIDENCE_UNAVAILABLE_OR_OVERSIZE"
            body = args.evidence.read_bytes()
            evidence = key(body)
            if not body.strip():
                return "EMPTY_EVIDENCE"
            if (evidence in (folder / "case/main.md").read_text()
                    or body.strip() in (folder / "case/main.md").read_bytes()):
                return "EVIDENCE_UNCHANGED"
            subject = "evidence-" + evidence
            reason = f"{args.evidence.name}  {evidence}\n{reason}"
        else:
            # Only a gap that can change a trade-off earns another round. A
            # case that records no trade-off at all cannot be continued.
            if budget is not None and not budget.tradeoff_ids(folder):
                return "NO_TRADEOFF_RECORDED"
            # Reuse only open issues from a frozen proposal.
            flagged = folder / "case/tasks.tsv"
            manifest = folder / "case/first.sha256"
            if not (folder/"first.pin").exists() or key(manifest.read_bytes()) != (folder/"first.pin").read_text().strip():
                return "NO_FROZEN_ISSUE"
            if f"{key(flagged.read_bytes())}  tasks.tsv" not in manifest.read_text().splitlines():
                return "UNVERIFIED_ISSUE"
            with flagged.open() as f:
                tasks = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
            if args.issue not in tasks:
                return "UNKNOWN_ISSUE"
            final = folder / "case/update.tsv"
            if final.exists():
                with final.open() as f:
                    pending = {r["id"] for r in csv.DictReader(f, delimiter="\t") if r["action"] == "open"}
                if args.issue not in pending:
                    return "RESOLVED"
            subject = "issue-" + args.issue
            reason = args.issue + "　" + reason
        preflight = (lambda: check_evidence(body)) if args.evidence and check_evidence else None
        state, number, _ = claim(root, folder, cfg["key"], subject, cfg["version"], reason,
                                 changed=True, preflight=preflight)
        return f"{state} {number}"
    with reservation(directory):
        if budget is not None:
            budget.check_slots(directory)
        return _lookup_or_reply(directory, folder, args, cfg)


def _lookup_or_reply(directory, folder, args, cfg):
    i = args.round
    if not 1 <= i <= CAP:
        raise ValueError("ROUND_OUT_OF_RANGE")
    marker = directory / f"r{i}.tsv"
    subject, version, owner = marker.read_text().rstrip("\n").split("\t")
    if subject.startswith("side-") or owner != str(folder.resolve()) or version != cfg["version"]:
        raise ValueError("NOT_ROUND_OWNER")
    replied = directory / f"r{i}.reply"
    if replied.exists():
        return "ROUND_CLOSED"
    sealed = (directory / f"r{i}.research", directory / f"r{i}.returned",
              directory / f"r{i}.opinion-first")
    if args.command == "lookup" and any(path.exists() for path in sealed):
        return "ROUND_CLOSED"
    if args.command == "lookup":
        # Booking only: record one bounded lookup ticket for this round. No
        # network, model or external search runs here; the authorised search
        # entry consumes LOOKUP_RESERVED and must verify originals and write
        # the result receipt itself. A reservation or REUSE_LOOKUP alone is
        # not a search receipt and never becomes SEARCHED_NO_NEW.
        query = " ".join(args.query.casefold().split())
        if not query:
            return "EMPTY_QUERY"
        for j in range(1, LOOKUPS + 1):
            slot = directory / f"r{i}.lookup{j}"
            stamp = key(query.encode())
            try:
                atom(slot, stamp)
            except FileExistsError:
                if slot.read_text() == stamp:
                    # Reuse of a reservation does not prove any source was found.
                    return "REUSE_LOOKUP"
                continue
            atom(folder / f"lookup-{i}-{j}.txt", query + "\n")
            ledger_row(directory, cfg["key"], i, legacy="LOOKUP_RESERVED", booking=True,
                       lookup_used=used_lookups(directory, i))
            return f"LOOKUP_RESERVED {j}/{LOOKUPS}"
        ledger_row(directory, cfg["key"], i, legacy="LOOKUP_LIMIT", booking=True,
                   lookup_used=used_lookups(directory, i))
        return "LOOKUP_LIMIT"
    note = args.opinion.read_text()
    if not note.strip():
        raise ValueError("EMPTY_ADVICE")
    text = f"来源　{args.author}。仅为第二意见，未裁决。\n\n{note}"
    atom(folder / f"opinion-{i}.md", text)
    atom(replied, key(text.encode()))
    if not (directory / f"r{i}.attempt").exists():
        # A worker accounts for the whole result set, including blocked channels.
        digest = key(text.encode())
        ledger_row(directory, cfg["key"], i, legacy="OPINION_RECORDED",
                   excerpt_sha=digest, summary_sha=digest)
    return "OPINION_RECORDED"
