"""Identity, SHA, reference and same-name/different-SHA checks."""
import argparse
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path
from unicodedata import normalize

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_schema import CONFIG_SCOPED, load_graph


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _name(text):
    return normalize("NFC", text).casefold()


def check(graph, root):
    errors = []
    warnings = []
    root = Path(root).resolve()
    nodes = {node["id"]: node for node in graph["nodes"]}
    evidence = {nid: n for nid, n in nodes.items() if n["kind"] == "Evidence"}
    configs = {nid: n for nid, n in nodes.items() if n["kind"] == "Configuration"}

    verified = {}
    by_path = {}
    for eid, ev in evidence.items():
        rel = Path(ev["path"])
        if rel.is_absolute() or ".." in rel.parts:
            errors.append(f"EVIDENCE_PATH_UNSAFE {eid} {ev['path']}")
            continue
        full = (root / rel).resolve()
        if not full.is_relative_to(root):
            errors.append(f"EVIDENCE_PATH_OUTSIDE_ROOT {eid} {ev['path']}")
            continue
        if not full.is_file():
            errors.append(f"EVIDENCE_MISSING {eid} {ev['path']}")
            continue
        digest = sha256_file(full)
        if digest != ev["sha256"]:
            errors.append(f"EVIDENCE_SHA256 {eid} expected={ev['sha256'][:12]} actual={digest[:12]}")
        else:
            verified[eid] = digest
        previous = by_path.get(ev["path"])
        if previous and previous[1] != ev["sha256"]:
            errors.append(f"DUPLICATE_PATH_DIFF_SHA {previous[0]} {eid} {ev['path']}")
        by_path[ev["path"]] = (eid, ev["sha256"])

    def ref(node, field, value, kind=None, same_config=False):
        other = nodes.get(value)
        if other is None:
            errors.append(f"MISSING_REFERENCE {node['id']} {field}={value}")
            return None
        if other is node:
            errors.append(f"SELF_REFERENCE {node['id']} {field}")
            return None
        if kind and other["kind"] != kind:
            errors.append(f"REFERENCE_KIND {node['id']} {field}={value} expected={kind}")
            return None
        if same_config and node.get("config") and other.get("config") and other["config"] != node["config"]:
            errors.append(f"REFERENCE_CONFIG {node['id']} {field}={value}")
            return None
        return other

    for node in nodes.values():
        if node["kind"] in CONFIG_SCOPED and node["config"] not in configs:
            errors.append(f"INVALID_CONFIG {node['id']} {node['config']}")
        if node["kind"] in {"Rule", "DrawingTemplate"} and node["config"] and node["config"] not in configs:
            errors.append(f"INVALID_CONFIG {node['id']} {node['config']}")
        for eid in node["evidence"]:
            ref(node, "evidence", eid, "Evidence")
        for dep in node["depends"]:
            ref(node, "depends", dep)

    for cfg in configs.values():
        ref(cfg, "product", cfg["product"], "Product")

    part_model_sha = {}
    seen_parts = {}
    for node in nodes.values():
        if node["kind"] != "PartRevision":
            continue
        ev = ref(node, "model", node["model"], "Evidence")
        if ev:
            part_model_sha[node["id"]] = ev["sha256"]
        key = (node["config"], _name(node["part"]), node["revision"], node["state"])
        if key in seen_parts:
            errors.append(f"DUPLICATE_PART_REVISION {seen_parts[key]} {node['id']}")
        seen_parts[key] = node["id"]

    occurrence_names = {}
    for node in nodes.values():
        if node["kind"] != "AssemblyOccurrence":
            continue
        part = ref(node, "target", node["target"], "PartRevision", same_config=True)
        if part:
            if node["state"] != part["state"]:
                errors.append(f"TARGET_STATE {node['id']} {part['id']}")
            if node["model_sha256"] != part_model_sha.get(part["id"]):
                errors.append(f"TARGET_MODEL_SHA256 {node['id']} {part['id']}")
        ref(node, "assembly", node["assembly"], "Evidence")
        key = (node["config"], _name(node["occurrence"]))
        if key in occurrence_names:
            errors.append(f"DUPLICATE_OCCURRENCE {occurrence_names[key]} {node['id']}")
        occurrence_names[key] = node["id"]

    drawings = defaultdict(list)
    seen_views = set()
    for node in nodes.values():
        if node["kind"] != "DrawingLink":
            continue
        part = ref(node, "target", node["target"], "PartRevision", same_config=True)
        if part:
            if node["state"] != part["state"]:
                errors.append(f"TARGET_STATE {node['id']} {part['id']}")
            if node["model_sha256"] != part_model_sha.get(part["id"]):
                errors.append(f"TARGET_MODEL_SHA256 {node['id']} {part['id']}")
        ref(node, "native", node["native"], "Evidence")
        ref(node, "pdf", node["pdf"], "Evidence")
        drawings[(node["config"], node["drawing"], node["revision"])].append(node["id"])
        view_key = (node["config"], node["drawing"], node["revision"], _name(node["view"]))
        if view_key in seen_views:
            errors.append(f"DUPLICATE_VIEW {node['id']}")
        seen_views.add(view_key)

    for node in nodes.values():
        if node["kind"] != "DrawingLink":
            continue
        for item in node["references"]:
            key = (node["config"], item["drawing"], item["revision"])
            if key not in drawings:
                errors.append(f"DRAWING_REFERENCE_MISSING {node['id']} {item['drawing']}:{item['revision']}")

    for node in nodes.values():
        if node["kind"] == "BOMRow":
            part = ref(node, "target", node["target"], "PartRevision", same_config=True)
            if part:
                if node["state"] != part["state"]:
                    errors.append(f"TARGET_STATE {node['id']} {part['id']}")
                if node["model_sha256"] != part_model_sha.get(part["id"]):
                    errors.append(f"TARGET_MODEL_SHA256 {node['id']} {part['id']}")
        elif node["kind"] == "ProcessInspectionLink":
            part = ref(node, "target", node["target"], "PartRevision", same_config=True)
            if part:
                if node["state"] != part["state"]:
                    errors.append(f"TARGET_STATE {node['id']} {part['id']}")
                if node["model_sha256"] != part_model_sha.get(part["id"]):
                    errors.append(f"TARGET_MODEL_SHA256 {node['id']} {part['id']}")
            drawing = ref(node, "drawing_link", node["drawing_link"], "DrawingLink", same_config=True)
            if drawing and any(node[k] != drawing[k] for k in ("target", "state", "model_sha256")):
                errors.append(f"PROCESS_DRAWING_MISMATCH {node['id']} {drawing['id']}")
        elif node["kind"] == "Parameter":
            part = ref(node, "target", node["target"], "PartRevision", same_config=True)
            if part and node["state"] != part["state"]:
                errors.append(f"TARGET_STATE {node['id']} {part['id']}")
        elif node["kind"] == "Issue":
            for affected in node["affected"]:
                ref(node, "affected", affected)
            for source in node.get("review_sources", []):
                ref(node, "review_sources", source, "Parameter")
        elif node["kind"] == "DrawingTemplate":
            ref(node, "product", node["product"], "Product")
            ev = ref(node, "layout_asset", node["layout_asset"], "Evidence")
            if ev and ev["sha256"] != node["sample_sha256"]:
                errors.append(f"TEMPLATE_SAMPLE_SHA_MISMATCH {node['id']}")

    bound = defaultdict(lambda: defaultdict(set))
    for node in nodes.values():
        if node["kind"] == "PartRevision":
            ev = evidence.get(node["model"])
            if ev:
                bound[node["config"]][_name(Path(ev["path"]).name)].add(ev["sha256"])
        elif node["kind"] == "AssemblyOccurrence":
            ev = evidence.get(node["assembly"])
            if ev:
                bound[node["config"]][_name(Path(ev["path"]).name)].add(ev["sha256"])
        elif node["kind"] == "DrawingLink":
            for field in ("native", "pdf"):
                ev = evidence.get(node[field])
                if ev:
                    bound[node["config"]][_name(Path(ev["path"]).name)].add(ev["sha256"])
    for cfg, names in bound.items():
        for name, shas in names.items():
            if len(shas) > 1:
                errors.append(f"SAME_NAME_DIFF_SHA {cfg} {name} {','.join(sorted(shas))}")

    counts = Counter(node["status"] for node in nodes.values())
    if counts.get("HOLD") or counts.get("UNKNOWN") or counts.get("ASSUMED"):
        warnings.append(
            "STATUS_COUNTS "
            + " ".join(f"{key}={counts[key]}" for key in sorted(counts) if key in {"HOLD", "UNKNOWN", "ASSUMED"})
        )
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph")
    parser.add_argument("--root", default=".", help="evidence root directory; default current directory")
    args = parser.parse_args(argv)
    try:
        graph = load_graph(args.graph)
    except ValueError as exc:
        print(f"INPUT_ERROR {exc}", file=sys.stderr)
        return 2
    errors, warnings = check(graph, args.root)
    for warning in warnings:
        print("WARN", warning)
    for error in errors:
        print("ERROR", error)
    print(f"IDENTITY {'FAIL' if errors else 'OK'} errors={len(errors)} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
