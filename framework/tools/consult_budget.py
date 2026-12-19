"""Consult quota and receipt ledger for WF-001.

The quota belongs to a decision, not to a revision, a folder or a model.
next_action builds its action key from the input digest, so the action key
changes whenever the input changes. Using that key as a quota key would start a
new quota on every revision. The quota key here is therefore built from the
decision key and the criterion version only:

    budget_key = digest(criteria | decision_key)

A folder path, a file time, a model fingerprint and the action key are not part
of it. Moving a run to another checkout keeps the quota, because the ledger
lives in the shared Git common area next to the round markers (r1.tsv).

Known boundary: the ledger follows the Git common directory. Moving the whole
repository into a new Git directory loses the history of the quota. That is a
known limit of the shared design, not a solved problem.

The ledger holds one row per round. The row names the current receipt state of
that round; the history column keeps the sequence of states, so a repeated
event never invents a round and never hides an earlier state.
"""
import csv
import hashlib
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import subprocess

# The criterion version of the quota rule. It changes only when the rule
# changes, never because an input or a model changed.
CRITERIA = "consult-budget-v1"

# The receipt states. The six named by the plan, plus one for a valid return.
NO_ORIGINAL = "NO_ORIGINAL"
SUMMARY_DRIFT = "SUMMARY_DRIFT"
AWAITING_PREVIOUS = "AWAITING_PREVIOUS"
NO_NEW_BASIS = "NO_NEW_BASIS"
USER_DISABLED = "USER_DISABLED"
TOOL_UNAVAILABLE = "TOOL_UNAVAILABLE"
ANSWERED = "ANSWERED"
# A refused quota is not a receipt state. It is kept apart on purpose.
QUOTA_EXHAUSTED = "QUOTA_EXHAUSTED"

RECEIPT_STATES = (NO_ORIGINAL, SUMMARY_DRIFT, AWAITING_PREVIOUS, NO_NEW_BASIS,
                   USER_DISABLED, TOOL_UNAVAILABLE, ANSWERED)
STATES = RECEIPT_STATES + (QUOTA_EXHAUSTED,)

# Every legacy answer of research_consult and research_actions maps onto one
# state of this enum. The legacy string itself stays the return value of the
# caller, so the callers and the old tests do not change.
LEGACY = {
    "REQUESTED": AWAITING_PREVIOUS,
    "REUSE": AWAITING_PREVIOUS,
    "NO_NEW_BASIS": NO_NEW_BASIS,
    "AWAIT_PREVIOUS": AWAITING_PREVIOUS,
    "ROUND_LIMIT": QUOTA_EXHAUSTED,
    "LOOKUP_LIMIT": QUOTA_EXHAUSTED,
    "NOT_CONSULTED": NO_NEW_BASIS,
    "EVIDENCE_UNAVAILABLE_OR_OVERSIZE": TOOL_UNAVAILABLE,
    "NO_FROZEN_ISSUE": NO_NEW_BASIS,
    "UNVERIFIED_ISSUE": NO_ORIGINAL,
    "UNKNOWN_ISSUE": NO_NEW_BASIS,
    "RESOLVED": NO_NEW_BASIS,
    "ROUND_OUT_OF_RANGE": QUOTA_EXHAUSTED,
    "NOT_ROUND_OWNER": QUOTA_EXHAUSTED,
    "ROUND_CLOSED": AWAITING_PREVIOUS,
    "EMPTY_QUERY": NO_NEW_BASIS,
    "REUSE_LOOKUP": AWAITING_PREVIOUS,
    "LOOKUP_RESERVED": AWAITING_PREVIOUS,
    "EMPTY_ADVICE": NO_ORIGINAL,
    "OPINION_RECORDED": ANSWERED,
}

# The state of one row of a research results table.
RESULT_STATES = {
    "USER_DISABLED": USER_DISABLED,
    "PASSAGE": ANSWERED, "TEXT": ANSWERED, "LEAD": ANSWERED,
    "OPINION": ANSWERED, "PROFILE": ANSWERED,
    "NO_MATCH": NO_NEW_BASIS, "NO_LOOKUP": NO_NEW_BASIS, "NO_LIBRARY": NO_NEW_BASIS,
    "NO_SAFE_QUERY": NO_NEW_BASIS, "NEW_MATERIAL_ONLY": NO_NEW_BASIS,
    "UNSTRUCTURED": NO_NEW_BASIS,
}
# A blocked row: the tool was not usable, or a local original was not usable.
BLOCKED_TOOL = {"model", "public", "original"}
BLOCKED_SOURCE = {"local"}

# The order decides which state names the round when several rows disagree.
# A broken or missing source outranks a blocked tool, a blocked tool outranks
# a closed channel, and a closed channel outranks a valid return: a round that
# could not be completed is never filed as a finished one.
ROUND_ORDER = (NO_ORIGINAL, SUMMARY_DRIFT, TOOL_UNAVAILABLE, USER_DISABLED,
               ANSWERED, NO_NEW_BASIS)

HEADER = ("decision_key\tcriteria\tround\tlookup_used\tstate\texcerpt_sha\t"
          "summary_sha\tsubject\treason\tdecision_impact\twhen\thistory")
FIELDS = HEADER.split("\t")
LEDGER = "consult-budget.tsv"


def digest(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def budget_key(decision_key, criteria=CRITERIA):
    """The quota key of one decision.

    It is built from the decision key and the criterion version only. The
    action key of next_action carries the input digest and changes with every
    revision; it is never part of this key, otherwise a new revision would
    silently start a new quota.
    """
    return digest(f"{criteria}|{decision_key}")


def resolve(root, identity):
    """The ledger directory of one decision. Read only, nothing is created."""
    p = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       text=True, capture_output=True)
    if p.returncode:
        raise ValueError("NO_SHARED_LEDGER")
    return Path(p.stdout.strip()) / "wf001-consult" / identity


def ensure(root, identity):
    """The ledger directory of one decision, created when it is missing."""
    directory = resolve(root, identity)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _rows(path):
    """Read a TSV table. A missing or broken file yields no rows."""
    path = Path(path)
    if not path.is_file():
        return []
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter="\t", strict=True))
    except (OSError, csv.Error, UnicodeError):
        return []


def read(directory):
    """A damaged ledger is not a new decision. Do not rewrite it as an empty file."""
    path = Path(directory) / LEDGER
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter="\t", strict=True)
            rows = list(reader)
        if (reader.fieldnames != FIELDS or
                any(None in row or None in row.values() or not row["round"].isdigit()
                    or row["state"] not in STATES or not row["lookup_used"].isdigit()
                    or row["decision_key"] != path.parent.name for row in rows)
                or len({row["round"] for row in rows}) != len(rows)):
            raise ValueError
        return sorted(rows, key=lambda row: int(row["round"]))
    except (csv.Error, ValueError) as exc:
        raise ValueError("INVALID_CONSULT_LEDGER") from exc


@contextmanager
def locked(directory, name):
    """Serialize the whole read/modify/replace across processes and worktrees.

    Keep the lock on a stable file separate from the atomically replaced TSV.
    The slot lock may take the accounting lock, never the reverse.
    """
    with (Path(directory) / name).open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def write(directory, rows):
    """Write the ledger. The file is replaced whole, never half written."""
    path = Path(directory) / LEDGER
    body = HEADER + "\n" + "".join(
        "\t".join(str(row.get(field, "-")).replace("\t", " ").replace("\n", " ")
                   for field in FIELDS) + "\n"
        for row in rows)
    tmp = path.parent / (LEDGER + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)


def classify(legacy):
    """The state of a legacy answer. An unknown answer files no claim."""
    return LEGACY.get(str(legacy), NO_NEW_BASIS)


def result_state(row):
    """The state of one row of a research results table."""
    status = str(row.get("status") or "")
    method = str(row.get("method") or "")
    if status in RESULT_STATES:
        return RESULT_STATES[status]
    if status == "BLOCKED":
        if method in BLOCKED_TOOL:
            return TOOL_UNAVAILABLE
        if method in BLOCKED_SOURCE:
            return NO_ORIGINAL
        return NO_NEW_BASIS
    return NO_NEW_BASIS


def round_state(states):
    """The state that names a round whose rows disagree."""
    names = [str(state) for state in states if state]
    if not names:
        return AWAITING_PREVIOUS
    for name in ROUND_ORDER:
        if name in names:
            return name
    return NO_NEW_BASIS


def record(directory, **event):
    with locked(directory, ".budget.lock"):
        return _record(directory, **event)


def _record(directory, *, decision_key, round, state, reason="-", subject="-",
           excerpt_sha="-", summary_sha="-", decision_impact="UNSTATED",
           lookup_used=None, when=None, reverified=False):
    """Name the receipt state of one round.

    The row of a round is written once and updated afterwards; the history
    column keeps every state the round has been in. A repeated event never
    adds a round and never hides an earlier state.
    """
    rows = read(directory)
    number = str(round)
    current = next((row for row in rows if row.get("round") == number), None)
    if reverified and (current is None or current["state"] not in (NO_ORIGINAL, SUMMARY_DRIFT)
                       or current["state"] == state):
        return current
    if current is None:
        current = {field: "-" for field in FIELDS}
        current["decision_key"] = str(decision_key or "-")
        current["criteria"] = CRITERIA
        current["round"] = number
        current["history"] = ""
        current["lookup_used"] = "0"
        current["excerpt_sha"] = "-"
        current["summary_sha"] = "-"
        current["subject"] = "-"
        current["decision_impact"] = str(decision_impact or "UNSTATED")
    before = dict(current)
    state = str(state or NO_NEW_BASIS)
    history = [item for item in str(current.get("history") or "").split(">") if item]
    if not history or state != history[-1]:
        history.append(state)
    current["state"] = state
    current["history"] = ">".join(history)
    for name, given in (("reason", reason), ("subject", subject),
                      ("excerpt_sha", excerpt_sha), ("summary_sha", summary_sha)):
        value = str(given or "-")
        if value != "-" or current[name] == "-":
            current[name] = value
    impact = str(decision_impact or "")
    if impact not in ("", "-", "UNSTATED") and current["decision_impact"] in ("-", "UNSTATED"):
        current["decision_impact"] = impact
    if lookup_used is not None:
        current["lookup_used"] = str(max(int(current["lookup_used"]), lookup_used))
    if any(current[field] != before[field] for field in FIELDS if field != "when"):
        # The file is only written when the row really changed. A repeated
        # event must not touch the shared ledger of a decision.
        current["when"] = when or datetime.now(timezone.utc).isoformat()
        rows = [row for row in rows if row.get("round") != number] + [current]
        rows.sort(key=lambda row: int(row.get("round") or 0))
        write(directory, rows)
    return current


def tradeoff_ids(folder):
    """The identifiers of the trade-offs this case knows about.

    The identifiers come from the sealed question list and from the decision
    projection. They name the trade-off a further question could change.
    """
    folder = Path(folder)
    case = folder / "case"
    ids = set()
    tasks = case / "tasks.tsv"
    for row in _rows(tasks):
        value = str(row.get("id") or "").strip()
        if value:
            ids.add(value)
    for path in (folder / "decision-first.tsv", case / "decision-first.tsv"):
        for row in _rows(path):
            for name in ("node", "probe"):
                value = str(row.get(name) or "").strip()
                if value:
                    ids.add(value)
    return ids


def mentions(text, identifier):
    """Whether the text names the identifier on its own."""
    if not identifier:
        return False
    text = str(text or "")
    start = 0
    while True:
        index = text.find(identifier, start)
        if index < 0:
            return False
        before = text[index - 1] if index else ""
        after = text[index + len(identifier)] if index + len(identifier) < len(text) else ""
        if not (before.isalnum() and before.isascii()) and not (after.isalnum() and after.isascii()):
            return True
        start = index + 1


def decision_impact(folder, reason):
    """Which trade-off would this request change?

    A request that names a known trade-off is credited with it. A request that
    names none is not refused, it is filed as UNSTATED so the ledger shows
    that the reason was never tied to a decision.
    """
    ids = tradeoff_ids(folder)
    if not ids:
        return "UNSTATED", ids
    for identifier in sorted(ids, key=len, reverse=True):
        if mentions(reason, identifier):
            return identifier, ids
    return "UNSTATED", ids


def count_lookups(directory, round):
    """How many registered lookups this round already holds."""
    return len(list(Path(directory).glob(f"r{round}.lookup*")))


def check_slots(directory):
    """A lost marker cannot silently reopen a slot the ledger already charged."""
    for row in read(directory):
        number = int(row["round"])
        if not number:  # Older ledgers could have an unused disabled entry.
            continue
        if not (directory / f"r{number}.tsv").is_file() or any(
                not (directory / f"r{number}.lookup{i}").is_file()
                for i in range(1, int(row["lookup_used"]) + 1)):
            raise ValueError("MISSING_CONSULT_SLOT")


def limits(root, identity, *, cap=3, lookups=2):
    """The remaining quota of one decision. Read only.

    The caller may hand this to next_action.plan_next as its limits argument.
    The quota key is the decision key; the action key is never consulted.

    consult.tsv identifies the starting round only. Later rounds and lookup
    slots must be read from the shared decision history.
    """
    out = {"budget_key": budget_key(identity), "criteria": CRITERIA, "rounds_used": 0,
           "rounds_left": 0, "lookups_left": 0, "state": "NO_LEDGER"}
    try:
        directory = resolve(root, identity)
    except ValueError:
        return out
    rounds = 0
    for i in range(1, cap + 1):
        if (directory / f"r{i}.tsv").is_file():
            rounds = i
    rows = read(directory)
    used = 0
    if rows:
        rounds = max(rounds, int(rows[-1]["round"]))
        if int(rows[-1]["round"]) == rounds:
            out["state"] = rows[-1]["state"]
            used = int(rows[-1]["lookup_used"])
    used = max(used, count_lookups(directory, rounds))
    out["rounds_used"] = rounds
    out["rounds_left"] = max(0, cap - rounds)
    out["lookups_left"] = max(0, lookups - used)
    return out
