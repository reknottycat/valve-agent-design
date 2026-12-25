"""Separate design exploration from evidence for verification. Never run a solver or release."""
import csv
import hashlib
import io
import math
import re
import sys
from pathlib import Path

PLAN = "simulation-plan.tsv"
VALUES = "simulation-inputs.tsv"
SCOPE = "simulation-scope.tsv"
FIELDS = ("branch", "revision", "condition", "parameter", "unit")
NEEDS = FIELDS + ("required_for",)
DATA = FIELDS + ("kind", "lower", "upper", "source", "sha256", "anchor", "rationale")
SCOPE_FIELDS = ("branch", "revision", "condition", "conclusion", "parameter", "unit", "role")
SCOPE_ROLES = {"design", "post_solve"}
POST_SOLVE = {"solid_nodes_Q", "energy_balance", "energy_balance_error",
              "global_energy_balance", "energy_closure", "energy_closure_residual",
              "energy_residual", "energy_conservation", "heat_balance", "heat_closure"}
KINDS = {"REQUIREMENT", "DESIGN", "RANGE", "MEASURED", "UNKNOWN"}
BRIEF = ("仿真前按分支列输入：simulation-plan.tsv 只列求解前输入，区分设计候选/假设"
         "（DESIGN/RANGE/REQUIREMENT）与实物实证（MEASURED）；design 与 physical 须用不同参数名，"
         "S05 单胞占位不能冒充整阀输入。整阀分支必须附 simulation-scope.tsv 声明受影响结论的设计"
         "输入覆盖，coverage=absent 不能当作已覆盖；role=post_solve 只用于不在 plan 的参数，"
         "plan 内已有行不得改判。solid_nodes_Q、能量闭合等内置名只兼容 required_for=physical 的"
         "旧卷行；design 行命中须改名或在清单显式 role=design。随两表冻结后运行 simulation-check；"
         "用 simulation-status 同看设计试算、实物实证与 coverage 两行。物理 MEASURED 要求不放松，"
         "physical BLOCKED 不是总判定。无依据先反算边界，不填默认实测值，不向验收传值。"
         "见 docs/research-boundary.md。\n")


def is_post_solve(parameter):
    return parameter in POST_SOLVE


def table(data, fields):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t", strict=True)
    if tuple(reader.fieldnames or ()) != fields:
        raise ValueError("SIMULATION_COLUMNS")
    records = {}
    for row in reader:
        if None in row or None in row.values() or any(not row[k].strip() for k in FIELDS):
            raise ValueError("SIMULATION_ROW")
        key = row["branch"], row["parameter"]
        if key in records or any(not re.fullmatch(r"[\w.-]+", x) for x in key):
            raise ValueError("SIMULATION_DUPLICATE_OR_BAD_KEY")
        records[key] = row
    return records


def scope_table(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t", strict=True)
    if tuple(reader.fieldnames or ()) != SCOPE_FIELDS:
        raise ValueError("SIMULATION_SCOPE_COLUMNS")
    records = {}
    for row in reader:
        if None in row or None in row.values() or any(not row[k].strip() for k in SCOPE_FIELDS):
            raise ValueError("SIMULATION_SCOPE_ROW")
        if row["role"] not in SCOPE_ROLES:
            raise ValueError("SIMULATION_SCOPE_ROLE")
        key = row["branch"], row["conclusion"].strip(), row["parameter"]
        if key in records or any(not re.fullmatch(r"[\w.-]+", x) for x in (key[0], key[2])):
            raise ValueError("SIMULATION_SCOPE_DUPLICATE_OR_BAD_KEY")
        records[key] = row
    if not records:
        raise ValueError("SIMULATION_SCOPE_EMPTY")
    return records


def parse(plan, values):
    needs, data = table(plan, NEEDS), table(values, DATA)
    if not needs or data.keys() - needs.keys():
        raise ValueError("SIMULATION_SCOPE_MISMATCH")
    if any(x["required_for"] not in {"design", "physical"} for x in needs.values()):
        raise ValueError("SIMULATION_PURPOSE")
    for branch in {k[0] for k in needs}:
        group = [(k, v) for k, v in needs.items() if k[0] == branch]
        if len({(r["revision"], r["condition"]) for _, r in group}) != 1:
            raise ValueError("SIMULATION_MIXED_CONFIGURATION")
        if not any(r["required_for"] == "design" for _, r in group):
            raise ValueError("SIMULATION_NO_DESIGN_BASIS")
    return needs, data


def attach(folder, inputs, put):
    for name in (PLAN, VALUES):
        paths = [p for p in inputs if p.name == name]
        if len(paths) != 1 or paths[0].is_symlink():
            raise ValueError("NEED_ONE_" + name)
        put(folder / name, paths[0].read_bytes())
    scope_paths = [p for p in inputs if p.name == SCOPE]
    if len(scope_paths) > 1 or any(p.is_symlink() for p in scope_paths):
        raise ValueError("NEED_ONE_" + SCOPE)
    if scope_paths:
        put(folder / SCOPE, scope_paths[0].read_bytes())
    parse((folder / PLAN).read_bytes(), (folder / VALUES).read_bytes())
    if scope_paths:
        scope_table((folder / SCOPE).read_bytes())
    put(folder / "simulation.sha256", hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


def problem(need, row, root):
    if row is None:
        return "MISSING"
    if any(row[f] != need[f] for f in FIELDS):
        return "BASIS_MISMATCH"
    kind = row["kind"]
    if kind not in KINDS or kind == "UNKNOWN":
        return "UNSUPPORTED"
    if not row["rationale"].strip() or not row["anchor"].strip():
        return "NO_BASIS"
    try:
        lo, hi = float(row["lower"]), float(row["upper"])
    except ValueError:
        return "NOT_NUMERIC"
    if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
        return "INVALID_LIMITS"
    if (kind == "RANGE") != (lo < hi):
        return "POINT_OR_RANGE_MISMATCH"
    path = root / row["source"]
    try:
        if (Path(row["source"]).is_absolute() or path.resolve() != path or
                not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > 16777216):
            return "UNSAFE_SOURCE"
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            return "SOURCE_DRIFT"
        if row["anchor"] not in raw.decode("utf-8-sig"):
            return "ANCHOR_MISSING"
    except (OSError, RuntimeError, UnicodeError, ValueError):
        return "UNREADABLE_SOURCE"
    return None


def _coverage(scope, needs, data, branch):
    rows = [r for r in scope.values() if r["branch"] == branch]
    if not rows:
        return {}, {}, set(), set(), False
    plan_rows = {k: v for k, v in needs.items() if k[0] == branch}
    contexts = {(v["revision"], v["condition"]) for v in plan_rows.values()}
    if len(contexts) != 1:
        raise ValueError("SIMULATION_MIXED_CONFIGURATION")
    expected_revision, expected_condition = next(iter(contexts))
    errors, roles, declared_design, conflicts = {}, {}, set(), set()
    for row in rows:
        param = row["parameter"]
        previous = roles.get(param)
        if previous is not None and previous != row["role"]:
            raise ValueError("SIMULATION_SCOPE_ROLE")
        roles[param] = row["role"]
        if row["revision"] != expected_revision or row["condition"] != expected_condition:
            errors.setdefault(param, "DESIGN_COVERAGE_MISMATCH")
            continue
        need = plan_rows.get((branch, param))
        if row["role"] == "post_solve":
            if need is not None:
                conflicts.add(param)
                errors.setdefault(param, "DESIGN_COVERAGE_POST_SOLVE_IN_PLAN")
            continue
        if need is None:
            errors.setdefault(param, "DESIGN_COVERAGE_PLAN_MISSING")
            continue
        if need["required_for"] != "design":
            errors.setdefault(param, "DESIGN_COVERAGE_NOT_DESIGN")
            continue
        if need["unit"] != row["unit"]:
            errors.setdefault(param, "DESIGN_COVERAGE_MISMATCH")
            continue
        declared_design.add(param)
        value = data.get((branch, param))
        if value is None:
            errors.setdefault(param, "DESIGN_COVERAGE_VALUES_MISSING")
        elif value["unit"] != row["unit"]:
            errors.setdefault(param, "DESIGN_COVERAGE_MISMATCH")
    return errors, roles, declared_design, conflicts, True


def _post_solve_items(selected, data, root, post_solve_keys, manifest_post_solve):
    items, gaps, seen = [], [], set()
    for key, need in selected.items():
        if key not in post_solve_keys:
            continue
        param = key[1]
        seen.add(param)
        row = data.get(key)
        if row is None or row["kind"] == "UNKNOWN":
            items.append(param + "=PENDING")
            continue
        err = problem(need, row, root)
        if err == "MISSING":
            items.append(param + "=PENDING")
        elif err:
            items.append(param + "=" + err)
            gaps.append(param + "=" + err)
        elif row["kind"] == "MEASURED":
            items.append(param + "=MEASURED")
        else:
            items.append(param + "=PENDING")
    for param in manifest_post_solve:
        if param not in seen:
            items.append(param + "=PENDING")
    return items, gaps


def assess(folder, root, branch, revision, purpose):
    if purpose not in {"design", "physical"}:
        raise ValueError("SIMULATION_PURPOSE")
    if any((folder / n).is_symlink() for n in (PLAN, VALUES, SCOPE, "simulation.sha256")):
        raise ValueError("SIMULATION_LINK")
    if (folder / "simulation.sha256").read_text() != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise ValueError("SIMULATION_TOOL_DRIFT")
    needs, data = parse((folder / PLAN).read_bytes(), (folder / VALUES).read_bytes())
    scope_path = folder / SCOPE
    scope = scope_table(scope_path.read_bytes()) if scope_path.exists() else {}
    selected = {k: v for k, v in needs.items() if k[0] == branch}
    if not selected or any(v["revision"] != revision for v in selected.values()):
        raise ValueError("SIMULATION_BRANCH_OR_VERSION")
    coverage, roles, declared_design, conflicts, coverage_declared = _coverage(
        scope, needs, data, branch)
    plan_rows = {k: v for k, v in needs.items() if k[0] == branch}
    legacy_post_solve = {k for k, n in selected.items()
                         if n["required_for"] == "physical" and is_post_solve(k[1])}
    manifest_post_solve = [p for p, role in roles.items()
                           if role == "post_solve" and (branch, p) not in plan_rows]
    if not any(n["required_for"] == "design" for k, n in selected.items()):
        raise ValueError("SIMULATION_NO_DESIGN_BASIS")
    post_solve, post_gaps = _post_solve_items(
        selected, data, root.resolve(), legacy_post_solve, manifest_post_solve)
    gaps, deferred, bounded = [], [], []
    added_coverage = set()
    for key, need in selected.items():
        if key in legacy_post_solve:
            continue
        param = key[1]
        row = data.get(key)
        reserved = (need["required_for"] == "design" and is_post_solve(param)
                    and param not in declared_design)
        err = problem(need, row, root.resolve())
        if not err and need["required_for"] == "physical" and row["kind"] != "MEASURED":
            err = "MEASUREMENT_REQUIRED"
        if not err and purpose == "physical" and row["kind"] == "RANGE":
            err = "ASSUMPTION_NOT_EVIDENCE"
        coverage_hit = purpose == "design" and param in coverage
        if coverage_hit:
            added_coverage.add(param)
            if not reserved:
                err = coverage[param]
        if reserved:
            err = "POST_SOLVE_NAME_RENAME_OR_DECLARE"
        if err:
            if coverage_hit and not reserved:
                gaps.append(param + "=" + err)
            elif purpose == "design" and need["required_for"] == "physical" and not reserved:
                deferred.append(param + "=" + err)
            else:
                gaps.append(param + "=" + err)
        elif row["kind"] in {"DESIGN", "RANGE"}:
            bounded.append(param)
    if purpose == "design":
        for param, err in coverage.items():
            if param not in added_coverage:
                gaps.append(param + "=" + err)
    for gap in post_gaps:
        if gap not in gaps:
            gaps.append(gap)
    if purpose == "physical" and not any(
            n["required_for"] == "physical" and k not in legacy_post_solve
            for k, n in selected.items()):
        gaps.append("NO_PHYSICAL_PLAN")
    coverage_status = ("conflict" if conflicts else
                       "incomplete" if coverage else
                       "declared" if coverage_declared else "absent")
    status = "BLOCKED" if gaps else ("DESIGN_ONLY" if purpose == "design" else "EVIDENCE_REVIEW_ONLY")
    return {"purpose": purpose, "branch": branch, "revision": revision, "status": status,
            "gaps": gaps, "deferred": deferred, "conditional": bounded,
            "coverage": coverage_status, "post_solve": post_solve,
            "boundary": "HOLD NO_TRANSFER",
            "exit": 2 if gaps else 0}


def evaluate(folder, root, branch, revision, purpose):
    result = assess(folder, root, branch, revision, purpose)
    print(branch, revision, result["status"], "gaps=" + ",".join(result["gaps"]),
          "deferred=" + ",".join(result["deferred"]),
          "conditional=" + ",".join(result["conditional"]), "HOLD NO_TRANSFER")
    if result["post_solve"]:
        print("POST_SOLVE", branch, revision, "items=" + ",".join(result["post_solve"]),
              "HOLD NO_TRANSFER")
    return result["exit"]


def dual(folder, root, branch, revision):
    """Read-only two-row view; exit reflects the design gate only, not physical status."""
    results = [assess(folder, root, branch, revision, purpose)
               for purpose in ("design", "physical")]
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("purpose", "branch", "revision", "status", "gaps", "deferred",
                     "conditional", "coverage", "post_solve", "boundary"))
    for result in results:
        writer.writerow((result["purpose"], result["branch"], result["revision"],
                         result["status"], ",".join(result["gaps"]),
                         ",".join(result["deferred"]), ",".join(result["conditional"]),
                         result["coverage"], ",".join(result["post_solve"]),
                         result["boundary"]))
    return 2 if results[0]["status"] == "BLOCKED" else 0
