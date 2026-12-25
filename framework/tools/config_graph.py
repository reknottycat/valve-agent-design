"""Offline configuration audit. No CAD writes, inferred approvals or baseline updates."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

import config_completeness
import config_identity
import config_impact
import config_schema
import config_semantics
import revision_links

PLACEHOLDER = {"unknown", "hold", "stale", "tbd", "?", "-", "待定", "待核", "未知", "未核"}
GRAPH = "configuration-graph.json"
PLAN = "configuration-plan.tsv"
PIN = "configuration.pin"
FIELDS = ("revision", "id", "kind", "config", "target", "state", "unit", "digest")
MODULES = ("engineering_workflow.py", "config_graph.py", "config_identity.py", "config_completeness.py",
           "config_semantics.py", "config_impact.py", "config_schema.py",
           "configuration-graph.schema.json", "revision_links.py")


def fingerprint(node):
    """Stable, byte-exact record identity independent of dictionary key order."""
    return sha256(json.dumps(node, ensure_ascii=False, sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


def _check_plan(graph, path):
    # A controlled demand list must predate the observations being tested. Never
    # create or refresh one here, especially on a missing-record failure.
    index = {n["id"]: n for n in graph["nodes"]}
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t", strict=True)
        if tuple(rows.fieldnames or ()) != FIELDS:
            raise ValueError("INVALID_CONFIGURATION_PLAN_HEADER")
        for row in rows:
            key = row["id"]
            if (None in row or None in row.values() or not key or key in seen or
                    row["revision"] != graph["revision"] or
                    not re.fullmatch("[0-9a-f]{64}", row["digest"])):
                raise ValueError(f"INVALID_CONFIGURATION_PLAN_ROW {rows.line_num}")
            seen.add(key)
            node = index.get(key)
            if node is None:
                yield "MISSING_PLANNED_NODE", key, row["kind"]
                continue
            for field in FIELDS[2:-1]:
                if node.get(field, "") != row[field]:
                    yield "PLAN_BINDING", key, f"{field} expected {row[field]!r}"
            if fingerprint(node) != row["digest"]:
                yield "PLAN_DRIFT", key, "content changed"
    if not seen:
        raise ValueError("EMPTY_CONFIGURATION_PLAN")
    for key in index.keys() - seen:
        yield "UNPLANNED_NODE", key, index[key]["kind"]


def evaluate(graph, root, previous=None, *, changed=(), controlled=()):
    config_schema.validate(graph)
    if graph["revision"].casefold() in PLACEHOLDER:
        raise ValueError("UNKNOWN_CONFIGURATION_REVISION")
    nodes = graph["nodes"]
    if previous is not None:
        config_schema.validate(previous)
    old = previous["nodes"] if previous is not None else nodes
    known = {n["id"] for n in [*nodes, *old]}
    if set(changed) - known:
        raise ValueError("UNKNOWN_CHANGE_SOURCE")
    issues = set(controlled)

    def emit(code, key, detail):
        issues.add((code, key, detail))

    index = {n["id"]: n for n in nodes}
    for module in (config_identity, config_completeness, config_semantics):
        module.check(nodes, Path(root), emit)
    for node in nodes:
        key = node["id"]
        if node["status"] not in {"DERIVED", "CONFIRMED"}:
            emit("SOURCE_BLOCKED", key, node["status"])
        for record in [node, *node.get("references", []), *node.get("uses", [])]:
            for field in ("state", "material", "unit", "count_unit", "revision", "drawing",
                          "datum", "feature", "inspection", "process", "part", "quantity"):
                if str(record.get(field, "")).casefold() in PLACEHOLDER:
                    emit("UNRESOLVED_FIELD", key, field)
        cfg = index.get(node["config"], {})
        if node["kind"] == "Issue":
            for source in node.get("review_sources", []):
                src = index.get(source, {})
                source_product = index.get(src.get("config"), {}).get("product")
                if src.get("kind") != "Parameter" or not source_product or source_product != cfg.get("product"):
                    emit("INVALID_REVIEW_SOURCE", key, source)
        if node["kind"] == "PartRevision":
            state = node["state"].casefold()
            scope = cfg.get("state", "").casefold()
            if (cfg.get("scope") == "assembly" and state in {"free", "自由态"}) or (
                    state in {"trial", "pre_hole", "envelope", "试装", "预孔", "包络"} and scope not in {"trial", "pre_hole", "试装", "预孔"}):
                emit("INCOMPATIBLE_CONFIGURATION_STATE", key, state + " / " + scope)
        if node["kind"] == "Issue" and node["status"] in {"CONFIRMED", "DERIVED"}:
            # No self-issued clearance by changing a status label.
            # V1 has no independent reviewer/signature provider. A historical
            # disposition belongs outside the live issue set, on the next reviewed plan.
            emit("ISSUE_DISPOSITION_UNVERIFIED", key, "active issue requires independent review")
    stale = config_impact.impact(old, nodes, changed)
    blocks = config_impact.impact(nodes, nodes, {key for _, key, _ in issues})
    for key, path in blocks.items():
        stale.setdefault(key, path)
    return sorted(issues), stale


def _table(path, fields, data):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(data)


def _report(out, snapshot, issues, stale, blocked, pins):
    out.mkdir(parents=True, exist_ok=False)
    nodes = {n["id"]: n for n in snapshot["nodes"]}
    sources = config_impact.dependencies(nodes.values())
    _table(out / "issues.tsv", ("code", "id", "detail"), issues)
    _table(out / "status.tsv", ("id", "kind", "config", "source", "effective", "transfer"),
           ((key, n["kind"], n["config"], n["status"],
             "STALE" if key in stale else ("BLOCKED" if key in blocked else n["status"]), "NO_TRANSFER")
            for key, n in sorted(nodes.items())))
    _table(out / "dependencies.tsv", ("source", "consumer"),
           ((source, key) for key in sorted(sources) for source in sorted(sources[key])))
    _table(out / "impact.tsv", ("id", "present", "origin", "path"),
           ((key, int(key in nodes), stale[key][0], " → ".join(stale[key])) for key in sorted(stale)))
    _table(out / "blocked.tsv", ("id", "origin", "path"),
           ((key, blocked[key][0], " → ".join(blocked[key])) for key in sorted(blocked)))
    _table(out / "pins.tsv", ("source", "sha256"), sorted(pins.items()))


def _pins(folder, previous=None):
    home = Path(__file__).parent
    pins = {name: revision_links.sha(home / name) for name in MODULES}
    for name in (PLAN, GRAPH):
        file = folder / name
        if file.is_symlink() or not file.is_file():
            raise ValueError(f"NEED_CONFIGURATION_INPUT {name}")
        pins[name] = revision_links.sha(file)
    if previous:
        pins["previous"] = revision_links.sha(previous)
    return pins


INDEX = Path("coordination/handoffs/WF-001/configuration-index.tsv")
INDEX_FIELDS = ("register", "folder", "revision", "graph_sha256", "plan_sha256")


def registered(paths):
    """Resolve a detached binding using explicit project rows, never latest-file order."""
    paths = {Path(p).resolve() for p in paths}
    roots = {root for p in paths for root in p.parents if (root / INDEX).exists()}
    matches = set()
    for root in roots:
        with revision_links.file(root, INDEX.as_posix()).open(encoding="utf-8-sig", newline="") as f:
            data = csv.DictReader(f, delimiter="\t", strict=True)
            if tuple(data.fieldnames or ()) != INDEX_FIELDS:
                raise ValueError("INVALID_CONFIGURATION_INDEX")
            for row in data:
                if None in row or not all(row.values()):
                    raise ValueError("INVALID_CONFIGURATION_INDEX_ROW")
                dirs = (root / row["register"], root / row["folder"])
                if not any(p.is_relative_to(d) for p in paths for d in dirs):
                    continue
                for field, path in zip(("register", "folder"), dirs):
                    if (not path.is_relative_to(root) or path == root or
                            path.resolve() != path or path.relative_to(root).as_posix() != row[field]):
                        raise ValueError("UNSAFE_CONFIGURATION_INDEX")
                for name, column in ((GRAPH, "graph_sha256"), (PLAN, "plan_sha256")):
                    if revision_links.sha(revision_links.file(dirs[1], name)) != row[column]:
                        raise ValueError("CONFIGURATION_INDEX_DRIFT " + name)
                matches.add((root, *dirs, row["revision"]))
    if len(matches) > 1:
        raise ValueError("AMBIGUOUS_CONFIGURATION")
    return next(iter(matches), None)


def audit(folder, revision=None, *, root=None, previous=None, changed=(), out=None):
    folder = Path(folder).resolve()
    binding = registered([folder])
    if binding:
        project, register, active, rev = binding
        if folder != active or (root and Path(root).resolve() != project) or (revision and revision != rev):
            raise ValueError("CONFIGURATION_INDEX_MISMATCH")
        revision, root = rev, project
        require_register(folder, root, register)
    root = Path(root or folder).resolve()
    if any(c in str(root) + str(folder) for c in "\n\t\r"):
        raise ValueError("INVALID_CONFIGURATION_LOCATION")
    pins = _pins(folder, previous)
    graph = config_schema.load(folder / GRAPH)
    if revision is not None and revision != graph["revision"]:
        raise ValueError("CONFIGURATION_REVISION_MISMATCH")
    old = config_schema.load(previous) if previous else None
    issues, blocked = evaluate(graph, root, old, changed=changed,
                             controlled=_check_plan(graph, folder / PLAN))
    if _pins(folder, previous) != pins or registered([folder]) != binding:
        raise ValueError("CONFIGURATION_CHANGED_DURING_AUDIT")
    drift = {"DRAWING_REFERENCE_REVISION", "EVIDENCE_PATH", "EVIDENCE_SHA256",
             "TARGET_MODEL_SHA256", "TARGET_STATE", "FILE_NAME_CONFLICT", "SOURCE_STALE",
             "MISSING_PLANNED_NODE", "UNPLANNED_NODE", "PLAN_BINDING", "PLAN_DRIFT"}
    seeds = set(changed) | {key for code, key, _ in issues if code in drift}
    seeds.update(n["id"] for n in graph["nodes"] if n["status"] == "STALE")
    stale = config_impact.impact((old or graph)["nodes"], graph["nodes"], seeds)
    current = {n["id"] for n in graph["nodes"]}
    blocked = {key: path for key, path in blocked.items() if key in current}
    for key, path in stale.items():
        if key in current:
            blocked.setdefault(key, path)
    if out:
        _report(out, graph, issues, stale, blocked, pins)
    print("CONFIGURATION_CHECK", graph["revision"], "OBJECTS", len(graph["nodes"]),
          "ISSUES", len(issues), "STALE", len(stale), "NO_TRANSFER")
    if issues or stale:
        why = " ".join(sorted({code for code, _, _ in issues})) or "REVIEW_CHANGES"
        raise ValueError("CONFIGURATION_BLOCKED " + why)
    pins.pop("previous", None)
    return "\t".join((str(folder), str(root), fingerprint(pins))) + "\n"


def present(folder):
    return any((folder / n).exists() or (folder / n).is_symlink() for n in (GRAPH, PLAN))


def intake(inputs, previous=None, root=None):
    locations = set()
    binding = registered(inputs)
    if binding:
        project, _, active, _ = binding
        if root and Path(root).resolve() != project:
            raise ValueError("CONFIGURATION_INDEX_MISMATCH")
        root = project
        locations.add(active)
    for path in inputs:
        if path.name in {GRAPH, PLAN} and path.is_symlink():
            raise ValueError("SYMLINK_CONFIGURATION_INPUT")
        parent = path.parent.resolve()
        if path.name in {GRAPH, PLAN}:
            locations.add(parent)
        else:
            locations.update(d for d in (parent, parent.parent) if present(d))
    prior = previous and (previous / PIN).exists()
    if previous and not prior and (previous / "start.sha256").is_file():
        if any(row.endswith("  " + PIN) for row in (previous / "start.sha256").read_text().splitlines()):
            raise ValueError("CONFIGURATION_PIN_MISSING")
    if not locations and not prior and root is None:
        return None
    if len(locations) != 1:
        raise ValueError("NEED_ONE_CONTROLLED_CONFIGURATION")
    folder = locations.pop()
    base = Path(root or folder).resolve()
    old = None
    if prior:
        recheck(previous)
        old = _read_pin(previous)[0] / GRAPH
    register = config_schema.load(folder / GRAPH)
    evidence = {(base / n["path"]).resolve() for n in register["nodes"] if n["kind"] == "Evidence"}
    cad = set(config_identity._SUFFIX_ROLE) | {".step", ".stp", ".igs", ".iges"}
    for path in inputs:
        if path.name in {GRAPH, PLAN}:
            continue
        # Do not turn an unrelated text brief into an engineering artifact.
        local = path.resolve().is_relative_to(folder) or path.resolve().is_relative_to(base)
        if path.suffix.lower() in cad or (local and path.suffix.lower() in {".tsv", ".csv", ".json", ".xlsx"}):
            if path.is_symlink() or path.resolve() not in evidence:
                raise ValueError("UNBOUND_CONFIGURATION_INPUT " + path.name)
    return audit(folder, root=base, previous=old)


def _read_pin(folder):
    pin = folder / PIN
    if pin.is_symlink():
        raise ValueError("INVALID_CONFIGURATION_PIN")
    base, root, expected = pin.read_text(encoding="utf-8").rstrip("\n").split("\t")
    path = Path(base)
    if path.resolve() != path or Path(root).resolve() != Path(root) or fingerprint(_pins(path)) != expected:
        raise ValueError("CONFIGURATION_PIN_DRIFT")
    return path, Path(root)


def recheck(folder):
    path, root = _read_pin(folder)
    if audit(path, root=root) != (folder / PIN).read_text(encoding="utf-8"):
        raise ValueError("CONFIGURATION_PIN_DRIFT")


def require_register(folder, root, register):
    """A detached configuration may not certify another directory of the same revision."""
    graph = config_schema.load(folder / GRAPH)
    paths = {(root / n["path"]).resolve() for n in graph["nodes"] if n["kind"] == "Evidence"}
    for name in (revision_links.PLAN, revision_links.REFS):
        if (register / name).resolve() not in paths:
            raise ValueError("UNBOUND_REVISION_REGISTER " + name)

def check_revision(folder, revision, *, configuration=None, evidence_root=None, root=None):
    """Enforce registered scope even for callers using the old source path."""
    binding = registered([folder])
    if binding:
        project, register, target, rev = binding
        if (folder.resolve() != register or revision != rev or
                (root and root.resolve() != register) or
                (configuration and configuration.resolve() != target) or
                (evidence_root and evidence_root.resolve() != project)):
            raise ValueError("CONFIGURATION_INDEX_MISMATCH")
        configuration, evidence_root = target, project
    if not (configuration or evidence_root or present(folder)):
        print("CONFIGURATION_UNVERIFIED NO_TRANSFER")
        return
    base = configuration or folder
    if present(folder) and base.resolve() != folder.resolve():
        raise ValueError("AMBIGUOUS_CONFIGURATION")
    evidence_root = evidence_root or root or base
    if configuration:
        require_register(base, evidence_root, folder)
    audit(base, revision, root=evidence_root)
