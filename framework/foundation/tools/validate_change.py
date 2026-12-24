"""Dependency and change-impact tracing for rd-foundation graphs.

No CAD or source file is modified. A parameter change is simulated on an
in-memory copy; the report only identifies objects needing review.
"""
import argparse
import copy
import csv
import sys
from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_schema import load_graph


def dependencies(nodes):
    by_id = {node["id"]: node for node in nodes}
    upstream = {key: set() for key in by_id}
    views = defaultdict(set)
    shared_views = defaultdict(set)
    occurrences = defaultdict(set)
    assembly_members = defaultdict(set)

    def drawing_key(node):
        files = tuple(
            by_id.get(node[field], {}).get("sha256") or ("missing", node[field])
            for field in ("native", "pdf")
        )
        return node["drawing"], node["revision"], files

    for key, node in by_id.items():
        if node["kind"] == "DrawingLink":
            views[node["config"], node["drawing"]].add(key)
            shared_views[drawing_key(node)].add(key)
        elif node["kind"] == "AssemblyOccurrence":
            occurrences[node["config"], node["target"]].add(key)
            assembly_members[node["config"]].add(key)

    for key, node in by_id.items():
        kind = node["kind"]
        config = node["config"]
        sources = upstream[key]
        sources.update(node["depends"])
        sources.update(node["evidence"])
        for field in ("product", "model", "target", "assembly", "native", "pdf", "drawing_link", "layout_asset"):
            if field in node:
                sources.add(node[field])
        sources.update(use["parameter"] for use in node.get("uses", ()))

        if kind == "Issue":
            sources.update(node.get("review_sources", ()))
            for target in node["affected"]:
                if target in upstream:
                    upstream[target].add(key)
        elif kind == "Parameter":
            target = node["target"]
            if by_id.get(target, {}).get("kind") == "PartRevision":
                upstream[target].add(key)
        elif kind == "DrawingLink":
            sources.update(views[config, node["drawing"]])
            sources.update(shared_views[drawing_key(node)])
            for ref in node["references"]:
                sources.update(views.get((config, ref["drawing"]), ()))
        elif kind in ("PartRevision", "AssemblyOccurrence", "BOMRow"):
            if kind == "BOMRow":
                sources.update(occurrences.get((config, node["target"]), ()))
            elif kind == "PartRevision" and node.get("role") == "assembly_root":
                sources.update(assembly_members.get(config, ()))
            if by_id.get(config, {}).get("kind") == "Configuration":
                upstream[config].add(key)

    for key, sources in upstream.items():
        sources.discard(key)
    return upstream


def impact(old_nodes, new_nodes, changed=()):
    old = {node["id"]: node for node in old_nodes}
    new = {node["id"]: node for node in new_nodes}
    seeds = {changed} if isinstance(changed, str) else set(changed)
    seeds.update(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))
    consumers = defaultdict(set)
    for snapshot in (old, new):
        for key, upstream in dependencies(snapshot.values()).items():
            for source in upstream:
                consumers[source].add(key)
        for key, node in snapshot.items():
            config = node["config"]
            parent = snapshot.get(config)
            if not parent or parent["kind"] != "Configuration" or key == config:
                continue
            if parent["product"] in seeds or any(
                old.get(config, {}).get(field) != new.get(config, {}).get(field)
                for field in ("product", "scope", "state")
            ):
                consumers[config].add(key)

    paths = {key: [key] for key in sorted(seeds)}
    queue = deque(paths)
    while queue:
        source = queue.popleft()
        for key in sorted(consumers.get(source, ())):
            if key not in paths:
                paths[key] = paths[source] + [key]
                queue.append(key)
    return paths


def apply_param_changes(graph, changes):
    updated = copy.deepcopy(graph)
    index = {node["id"]: node for node in updated["nodes"]}
    for item in changes:
        if "=" not in item:
            raise ValueError(f"BAD_PARAM_CHANGE {item}")
        pid, value = item.split("=", 1)
        node = index.get(pid)
        if not node or node["kind"] != "Parameter":
            raise ValueError(f"UNKNOWN_PARAMETER {pid}")
        try:
            Decimal(value)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"BAD_PARAM_VALUE {item}") from exc
        node["value"] = value
    return updated


def write_report(paths, old_nodes, new_nodes, out_path, explicit_changed=()):
    old = {node["id"]: node for node in old_nodes}
    new = {node["id"]: node for node in new_nodes}
    changed = {key for key in old.keys() | new.keys() if old.get(key) != new.get(key)} | set(explicit_changed)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["id", "present", "changed", "path"])
        for key in sorted(paths):
            writer.writerow([key, int(key in new), int(key in changed), " → ".join(paths[key])])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph")
    parser.add_argument("--changed", action="append", default=[])
    parser.add_argument("--param-change", action="append", default=[], metavar="ID=VALUE")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        graph = load_graph(args.graph)
        new_graph = apply_param_changes(graph, args.param_change) if args.param_change else copy.deepcopy(graph)
        known = {node["id"] for node in graph["nodes"]} | {node["id"] for node in new_graph["nodes"]}
        unknown = set(args.changed) - known
        if unknown:
            raise ValueError("UNKNOWN_CHANGED " + ",".join(sorted(unknown)))
        if not args.changed and not args.param_change:
            raise ValueError("NO_CHANGE_SOURCE")
        paths = impact(graph["nodes"], new_graph["nodes"], args.changed)
    except ValueError as exc:
        print(f"INPUT_ERROR {exc}", file=sys.stderr)
        return 2
    if args.out:
        write_report(paths, graph["nodes"], new_graph["nodes"], Path(args.out), args.changed)
    seeds = sorted(key for key in paths if len(paths[key]) == 1)
    print(f"CHANGE_IMPACT seeds={len(seeds)} affected={len(paths)}")
    for key in seeds:
        print("SEED", key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
