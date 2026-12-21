"""Recover operation-level observations before edits to a copied CAM document.

This accepts only the BEFORE_BATCH receipt format. The caller pins both files
and supplies an ordered plan from a separate source. A native trajectory does
not prove correct stock, tool assembly, safe motion or machining acceptance.
"""
from ast import literal_eval
from hashlib import sha256
from math import isfinite
import re


def _check(value, reason):
    if not value:
        raise ValueError("CAM_TURN_" + reason)


def _verified(file, signature):
    _check(file.is_file() and not file.is_symlink(), "FILE")
    data = file.read_bytes()
    _check(sha256(data).hexdigest() == signature, "DIGEST")
    return data


def read_saved_turn_paths(log, model, *, log_sha, model_sha, database, code, machine,
                          plan, station, geometry, holder, orientation):
    """Read one uniform-tool pass group. plan lists (feature, kind, range_id)."""
    _verified(model, model_sha)
    rows = _verified(log, log_sha).decode("utf-8-sig").splitlines()
    _check(plan and len(set(plan)) == len(plan) and geometry, "PLAN")
    _check(rows[-2:] == ["UNIT_END CAM", "END"] and not any(
        s.startswith(("Traceback", "TOOL_UNREAD", "OP_ABNORMAL", "ERROR", "UNRESOLVED"))
        for s in rows), "INCOMPLETE")

    def indices(tag):
        return [i for i, line in enumerate(rows) if line.startswith(tag + " ")]

    def unique(tag, value):
        hits = indices(tag)
        _check(len(hits) == 1 and rows[hits[0]] == tag + " " + value, tag)
        return hits[0]

    origin = unique("COPY", f"{code} {model.name} {model_sha}")
    machine_at = unique("REOPEN_MACHINE", "3 ICWTurnMachine " + machine)
    closing = indices("RECHECK")
    _check(len(closing) == 1 and re.fullmatch(
        re.escape(f"RECHECK {code} {model_sha} experimental ") + "[a-f0-9]{64}",
        rows[closing[0]]), "SOURCE")
    pins = indices("DB_PIN")
    _check(len(pins) >= 2 and re.fullmatch("[a-f0-9]{64}", database) and
           all(rows[i] == "DB_PIN " + database for i in pins) and
           all(rows[i] == "DB_TX []" for i in indices("DB_TX")), "DATABASE")
    reads = indices("BEFORE_BATCH")
    _check(len(reads) == len(plan) and origin < pins[0] < machine_at < reads[0]
           <= reads[-1] < closing[0] < pins[-1], "ORDER")
    operations = [i for i in indices("OP_STATE") if i <= reads[-1]]
    _check(len(operations) == len(plan) and machine_at < operations[0]
           and operations[-1] < reads[0], "COVERAGE")
    _check(not any(s.startswith(("REQUEST_", "ISOLATE ", "SAVE_", "GENERATE_"))
                   for s in rows[:reads[-1]+1]), "CHANGED_BEFORE_READ")
    observed = []
    for n, ((feature, kind, rule), op, read) in enumerate(zip(plan, operations, reads)):
        match = re.fullmatch(r"BEFORE_BATCH (\d+) (True|False) (\[[^\]]*\]) (\[[^\]]*\])",
                             rows[read])
        _check(match and int(match[1]) == n, "INDEX")
        _check(rows[op].endswith(f" {((feature,), kind, rule)!r} False {match[2]}"), "LINK")
        tool = rows[read-7:read]
        _check(len(tool) == 7 and tool[0] == f"BOUND_TOOL ICWTurnTool {station:.1f} 1"
               and tool[1] == tool[5] == f"NEW_TOOL ICWTurnTool 1 {station:.1f}"
               and tool[2] == tool[6] == f"HOLDER_TYPE {holder}"
               and tool[3].startswith("TOOL_MATCH ") and tool[4].startswith("OTHER ")
               and tuple(map(float, tool[3].split()[1:])) == (station, *geometry)
               and int(tool[4].split()[-1]) == orientation, "TOOL")
        counts, lengths = literal_eval(match[3]), literal_eval(match[4])
        _check(isinstance(counts, list) and all(type(x) is int and x > 0 for x in counts)
               and len(lengths) == 3 and all(type(x) in (float, int) and isfinite(x)
               and x >= 0 for x in lengths), "VALUES")
        reported = match[2] == "True"
        _check((reported and counts and lengths[2] >= max(lengths[:2]) and lengths[0] > 0)
               or (not reported and not counts and not any(lengths)), "CONFLICT")
        observed.append((feature, kind, sum(counts), lengths[2], read + 1, "NO_TRANSFER"))
    return observed
