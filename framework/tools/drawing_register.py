"""Read-only drawing register built from configuration-graph.json DrawingLink nodes.

Internal audit aid only: NO_TRANSFER. This is not a PDM, writes no CAD or
baseline, and certifies no review, sign-off or release.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

SHA256 = re.compile(r"[0-9a-f]{64}")
HISTORY_FILE = "drawing-history.tsv"
HISTORY_FIELDS = ("drawing", "older", "newer", "evidence")
NOTE = "内部图纸登记册（只读）；不是 PDM，不认证签审或放行。NO_TRANSFER。"

REGISTER_FIELDS = (
    "drawing", "current_revision", "revisions", "configurations", "states",
    "targets", "model_sha256", "native_sha256", "pdf_sha256", "records",
    "views", "outbound", "inbound", "history", "issues", "status",
)
RECORD_FIELDS = (
    "id", "drawing", "revision", "view", "config", "state", "target",
    "model_sha256", "native", "native_sha256", "pdf", "pdf_sha256",
    "references", "uses", "evidence", "status", "reference_checks",
)
ISSUE_FIELDS = ("code", "drawing", "revision", "node", "detail")
OUTPUT_FILES = ("records.tsv", "register.tsv", "issues.tsv", "register.json")


def _drawing_key(value):
    return unicodedata.normalize("NFC", value).casefold()


def _sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_rel(root, text):
    if not isinstance(text, str) or not text or any(c in text for c in "\n\r\t\x00"):
        return None, "unsafe or empty path"
    rel = Path(text)
    if rel.is_absolute() or ".." in rel.parts:
        return None, "unsafe path"
    try:
        path = (root / rel).resolve(strict=True)
        path.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return None, "file not found"
    return (path, "") if path.is_file() else (None, "file not found")


def load_graph(path):
    path = Path(path)
    raw = path.read_bytes()
    try:
        graph = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"INVALID_GRAPH_JSON {path}: {exc}") from exc
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        raise ValueError(f"INVALID_GRAPH {path}: nodes list missing")
    return graph, hashlib.sha256(raw).hexdigest()


class _Issues:
    def __init__(self):
        self.items = []
        self._seen = set()

    def add(self, code, drawing="", revision="", node="", detail=""):
        row = (code, str(drawing or ""), str(revision or ""), str(node or ""), str(detail or ""))
        if row in self._seen:
            return
        self._seen.add(row)
        self.items.append(dict(zip(ISSUE_FIELDS, row)))

    def sorted(self):
        return sorted(self.items, key=lambda r: tuple(r[k] for k in ("drawing", "revision", "node", "code", "detail")))


def _valid_digest(value):
    return isinstance(value, str) and bool(SHA256.fullmatch(value))


def _resolve_role_digest(role, ref, node_id, drawing, revision, evidence, root, issues, cache):
    if not isinstance(ref, str) or not ref.strip():
        issues.add("MISSING_DIGEST", drawing, revision, node_id, f"{role} reference missing")
        return ""
    entry = evidence.get(ref)
    if entry is not None:
        digest = entry.get("sha256")
        if not isinstance(digest, str) or not digest:
            issues.add("MISSING_DIGEST", drawing, revision, node_id, f"{role} Evidence {ref} has no sha256")
            return ""
        if not SHA256.fullmatch(digest):
            issues.add("INVALID_DIGEST", drawing, revision, node_id, f"{role} Evidence {ref} sha256={digest!r}")
            return ""
        if root is not None:
            path, reason = _safe_rel(root, entry.get("path"))
            if path is None:
                code = "UNSAFE_EVIDENCE_PATH" if reason == "unsafe path" else "FILE_MISSING"
                issues.add(code, drawing, revision, node_id,
                           f"{role} Evidence {ref} path={entry.get('path')!r}: {reason}")
            else:
                actual = cache.get(path)
                if actual is None:
                    actual = _sha256_file(path)
                    cache[path] = actual
                if actual != digest:
                    issues.add("FILE_SHA256_MISMATCH", drawing, revision, node_id,
                               f"{role} {entry.get('path')} expected {digest} actual {actual}")
        return digest
    if root is None:
        issues.add("MISSING_DIGEST", drawing, revision, node_id,
                   f"{role} {ref!r} is not an Evidence node and no root was given")
        return ""
    path, reason = _safe_rel(root, ref)
    if path is None:
        issues.add("MISSING_DIGEST", drawing, revision, node_id,
                   f"{role} {ref!r} cannot be read under root: {reason}")
        return ""
    actual = cache.get(path)
    if actual is None:
        actual = _sha256_file(path)
        cache[path] = actual
    return actual


def _normalize_references(raw, node_id, drawing, revision, issues):
    if raw is None:
        return []
    if not isinstance(raw, list):
        issues.add("INVALID_REFERENCE", drawing, revision, node_id, "references is not a list")
        return []
    result = []
    for item in raw:
        if not isinstance(item, dict):
            issues.add("INVALID_REFERENCE", drawing, revision, node_id, f"reference is not an object: {item!r}")
            continue
        target_drawing = item.get("drawing")
        target_revision = item.get("revision")
        if (not isinstance(target_drawing, str) or not target_drawing.strip()
                or not isinstance(target_revision, str) or not target_revision.strip()):
            issues.add("INVALID_REFERENCE", drawing, revision, node_id,
                       f"reference missing drawing/revision: {item!r}")
            continue
        result.append({"drawing": target_drawing, "revision": target_revision})
    return result


def _load_history(path, groups, evidence, issues):
    histories = {
        key: {"state": "UNKNOWN", "order": [], "edges": [], "evidence": []}
        for key in groups
    }
    if path is None:
        return histories
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="\t", strict=True)
            if tuple(reader.fieldnames or ()) != HISTORY_FIELDS:
                issues.add("INVALID_HISTORY", "", "", "",
                           f"{path}: expected header {'/'.join(HISTORY_FIELDS)}")
                return histories
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        issues.add("INVALID_HISTORY", "", "", "", f"{path}: {exc}")
        return histories
    raw_edges = defaultdict(list)
    for line, row in enumerate(rows, start=2):
        if (None in row or any(not isinstance(v, str) or not v or v != v.strip()
                               for v in row.values())):
            issues.add("INVALID_HISTORY", "", "", "", f"{path}:{line}: empty or malformed row")
            continue
        drawing, older, newer, evidence_id = (row[k] for k in HISTORY_FIELDS)
        key = _drawing_key(drawing)
        if key not in groups:
            issues.add("INVALID_HISTORY", drawing, newer, evidence_id,
                       f"{path}:{line}: drawing {drawing!r} is not registered")
            continue
        if older == newer:
            issues.add("INVALID_HISTORY", drawing, newer, evidence_id,
                       f"{path}:{line}: older equals newer ({older})")
            continue
        evidence_entry = evidence.get(evidence_id)
        if (evidence_entry is None or not _valid_digest(evidence_entry.get("sha256"))
                or not isinstance(evidence_entry.get("path"), str)
                or not evidence_entry.get("path")):
            issues.add("INVALID_HISTORY", drawing, newer, evidence_id,
                       f"{path}:{line}: evidence {evidence_id!r} is not a valid registered Evidence node")
            continue
        raw_edges[key].append((older, newer, evidence_id))
    for key, edges in raw_edges.items():
        label = groups[key]["label"]
        following = defaultdict(set)
        preceding = defaultdict(set)
        nodes = set()
        for older, newer, _ in edges:
            following[older].add(newer)
            preceding[newer].add(older)
            nodes.update((older, newer))
        conflict = any(len(v) > 1 for v in following.values()) or any(len(v) > 1 for v in preceding.values())
        starts = [n for n in nodes if not preceding[n]]
        ends = [n for n in nodes if not following[n]]
        if len(starts) != 1 or len(ends) != 1:
            conflict = True
        visited, stack = set(), set()

        def visit(node):
            nonlocal conflict
            if node in stack:
                conflict = True
                return
            if node in visited:
                return
            visited.add(node)
            stack.add(node)
            for nxt in following[node]:
                visit(nxt)
            stack.remove(node)

        if not conflict:
            for node in nodes:
                visit(node)
            if len(visited) != len(nodes):
                conflict = True
        evidence_list = sorted({e for _, _, e in edges})
        if conflict:
            issues.add("HISTORY_CONFLICT", label, "", "",
                       "history edges do not form one chain: "
                       + "; ".join(f"{o}->{n}" for o, n, _ in sorted(edges)))
            histories[key] = {
                "state": "CONFLICT",
                "order": sorted(nodes),
                "edges": [{"older": o, "newer": n, "evidence": e} for o, n, e in sorted(edges)],
                "evidence": evidence_list,
            }
            continue
        order = []
        current = starts[0]
        while True:
            order.append(current)
            if not following[current]:
                break
            current = next(iter(following[current]))
        by_pair = defaultdict(list)
        for o, n, e in edges:
            by_pair[(o, n)].append(e)
        chain_edges = [
            {"older": o, "newer": n, "evidence": ";".join(sorted(by_pair[(o, n)]))}
            for o, n in zip(order, order[1:])
        ]
        histories[key] = {
            "state": "REGISTERED",
            "order": order,
            "edges": chain_edges,
            "evidence": evidence_list,
        }
    return histories


def _history_text(history):
    if history["state"] == "REGISTERED":
        return "->".join(history["order"])
    if history["state"] == "CONFLICT":
        return "CONFLICT"
    return "UNKNOWN"


def build_register(graph, *, graph_path=None, graph_sha256=None, root=None, history_path=None):
    """Build the register and its blocking issues from one configuration graph."""
    graph_path = Path(graph_path) if graph_path is not None else None
    root_arg = root
    root = Path(root).resolve() if root is not None else None
    if root is not None and not root.is_dir():
        raise ValueError(f"INVALID_ROOT {root_arg}")
    if history_path is not None and not Path(history_path).is_file():
        raise ValueError(f"MISSING_HISTORY_FILE {history_path}")
    history_file = Path(history_path) if history_path is not None else None
    if history_file is None and graph_path is not None:
        candidate = graph_path.parent / HISTORY_FILE
        if candidate.is_file():
            history_file = candidate

    issues = _Issues()
    nodes = graph.get("nodes")
    if not isinstance(nodes, list):
        nodes = []
    evidence = {}
    for node in nodes:
        if isinstance(node, dict) and node.get("kind") == "Evidence":
            node_id = node.get("id")
            if isinstance(node_id, str) and node_id:
                evidence[node_id] = node

    records = []
    grouped = []
    seen_ids = set()
    digest_cache = {}
    for node in nodes:
        if not isinstance(node, dict) or node.get("kind") != "DrawingLink":
            continue
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        drawing = node.get("drawing") if isinstance(node.get("drawing"), str) else ""
        revision = node.get("revision") if isinstance(node.get("revision"), str) else ""
        view = node.get("view") if isinstance(node.get("view"), str) else ""
        config = node.get("config") if isinstance(node.get("config"), str) else ""
        state = node.get("state") if isinstance(node.get("state"), str) else ""
        target = node.get("target") if isinstance(node.get("target"), str) else ""
        status = node.get("status") if isinstance(node.get("status"), str) else ""

        if not node_id:
            issues.add("MISSING_FIELD", drawing, revision, "", "id missing")
        elif node_id in seen_ids:
            issues.add("DUPLICATE_NODE_ID", drawing, revision, node_id, "duplicate DrawingLink id")
        seen_ids.add(node_id)
        for field, value in (("drawing", drawing), ("revision", revision), ("view", view),
                             ("config", config), ("state", state), ("target", target),
                             ("status", status)):
            if not value.strip():
                issues.add("MISSING_FIELD", drawing, revision, node_id, f"{field} missing")

        model = node.get("model_sha256")
        model_text = model if isinstance(model, str) else ""
        if not model_text:
            issues.add("MISSING_DIGEST", drawing, revision, node_id, "model_sha256 missing")
        elif not SHA256.fullmatch(model_text):
            issues.add("INVALID_DIGEST", drawing, revision, node_id, f"model_sha256={model_text!r}")

        native = node.get("native") if isinstance(node.get("native"), str) else ""
        pdf = node.get("pdf") if isinstance(node.get("pdf"), str) else ""
        native_sha = _resolve_role_digest("native", native, node_id, drawing, revision,
                                          evidence, root, issues, digest_cache)
        pdf_sha = _resolve_role_digest("pdf", pdf, node_id, drawing, revision,
                                       evidence, root, issues, digest_cache)
        references = _normalize_references(node.get("references", []), node_id,
                                           drawing, revision, issues)
        uses = node.get("uses", [])
        if not isinstance(uses, list):
            issues.add("INVALID_FIELD", drawing, revision, node_id, "uses is not a list")
            uses = []
        evidence_ids = node.get("evidence", [])
        if not isinstance(evidence_ids, list):
            issues.add("INVALID_FIELD", drawing, revision, node_id, "evidence is not a list")
            evidence_ids = []

        record = {
            "id": node_id,
            "drawing": drawing,
            "revision": revision,
            "view": view,
            "config": config,
            "state": state,
            "target": target,
            "model_sha256": model_text,
            "native": native,
            "native_sha256": native_sha,
            "pdf": pdf,
            "pdf_sha256": pdf_sha,
            "references": references,
            "uses": uses,
            "evidence": evidence_ids,
            "status": status,
            "reference_checks": [],
        }
        records.append(record)
        if drawing.strip():
            grouped.append((_drawing_key(drawing), drawing, record))

    groups = {}
    for key, label, record in grouped:
        if key not in groups:
            groups[key] = {"labels": set(), "records": []}
        groups[key]["labels"].add(label)
        groups[key]["records"].append(record)
    for key, group in groups.items():
        labels = sorted(group["labels"])
        group["label"] = labels[0]
        if len(labels) > 1:
            issues.add("DRAWING_NAME_CONFLICT", labels[0], "", "",
                       "drawing labels collide after normalization: " + ", ".join(labels))

    histories = _load_history(history_file, groups, evidence, issues)

    for key, group in groups.items():
        label = group["label"]
        recs = group["records"]
        revisions = sorted({r["revision"] for r in recs if r["revision"]})
        group["revisions"] = revisions
        history = histories[key]
        group["history"] = history
        current = None
        if history["state"] == "REGISTERED":
            newest = history["order"][-1]
            if len(revisions) == 1:
                current = revisions[0]
                if newest != revisions[0]:
                    issues.add("HISTORY_CONFLICT", label, revisions[0], "",
                               f"history newest {newest} is not the registered revision {revisions[0]}")
            elif len(revisions) > 1:
                if newest in revisions:
                    current = newest
                else:
                    issues.add("AMBIGUOUS_CURRENT_REVISION", label, "", "",
                               f"registered revisions {','.join(revisions)}; "
                               f"history newest {newest} is not registered")
        elif history["state"] == "CONFLICT":
            if len(revisions) == 1:
                current = revisions[0]
            elif len(revisions) > 1:
                issues.add("AMBIGUOUS_CURRENT_REVISION", label, "", "",
                           f"registered revisions {','.join(revisions)} with conflicting history")
        else:
            if len(revisions) == 1:
                current = revisions[0]
            elif len(revisions) > 1:
                issues.add("AMBIGUOUS_CURRENT_REVISION", label, "", "",
                           f"registered revisions {','.join(revisions)} without supersession evidence")
        group["current"] = current

        revision_details = []
        for rev in revisions:
            rev_recs = [r for r in recs if r["revision"] == rev]
            native_values = sorted({r["native_sha256"] for r in rev_recs
                                    if _valid_digest(r["native_sha256"])})
            pdf_values = sorted({r["pdf_sha256"] for r in rev_recs
                                 if _valid_digest(r["pdf_sha256"])})
            model_values = sorted({r["model_sha256"] for r in rev_recs
                                   if _valid_digest(r["model_sha256"])})
            if len(native_values) > 1:
                issues.add("DRAWING_REVISION_CONFLICT", label, rev, "",
                           "native_sha256 differs: " + ", ".join(native_values))
            if len(pdf_values) > 1:
                issues.add("DRAWING_REVISION_CONFLICT", label, rev, "",
                           "pdf_sha256 differs: " + ", ".join(pdf_values))
            revision_details.append({
                "revision": rev,
                "native_sha256": native_values[0] if len(native_values) == 1 else "",
                "native_sha256s": native_values,
                "pdf_sha256": pdf_values[0] if len(pdf_values) == 1 else "",
                "pdf_sha256s": pdf_values,
                "model_sha256": model_values,
                "configurations": sorted({r["config"] for r in rev_recs if r["config"]}),
                "states": sorted({r["state"] for r in rev_recs if r["state"]}),
                "targets": sorted({r["target"] for r in rev_recs if r["target"]}),
                "views": sorted({r["view"] for r in rev_recs if r["view"]}),
                "records": len(rev_recs),
            })
        group["revision_details"] = revision_details

        seen_views = {}
        for record in recs:
            view_key = (_drawing_key(record["config"]), record["revision"],
                        _drawing_key(record["view"]))
            if view_key in seen_views:
                issues.add("DUPLICATE_VIEW", label, record["revision"], record["id"],
                           f"duplicate view {record['config']}/{record['view']} "
                           f"also at {seen_views[view_key]}")
            else:
                seen_views[view_key] = record["id"]
        config_revisions = defaultdict(set)
        for record in recs:
            if record["config"]:
                config_revisions[record["config"]].add(record["revision"])
        for config, revisions_in_config in config_revisions.items():
            if len(revisions_in_config) > 1:
                issues.add("CONFIG_MIXED_REVISION", label, "", "",
                           f"configuration {config} registers multiple revisions "
                           f"{','.join(sorted(revisions_in_config))}")

    outbound_by_key = {key: [] for key in groups}
    inbound_by_key = {key: [] for key in groups}
    reference_count = 0
    status_counts = Counter()
    for key, group in groups.items():
        for record in group["records"]:
            record_checks = []
            for ref in record["references"]:
                reference_count += 1
                target_key = _drawing_key(ref["drawing"])
                target = groups.get(target_key)
                entry = {
                    "source_node": record["id"],
                    "source_drawing": record["drawing"],
                    "source_revision": record["revision"],
                    "source_view": record["view"],
                    "source_config": record["config"],
                    "drawing": ref["drawing"],
                    "revision": ref["revision"],
                    "status": "",
                    "expected_revision": "",
                }
                if target is None:
                    entry["status"] = "DANGLING"
                    issues.add("DANGLING_REFERENCE", record["drawing"], record["revision"], record["id"],
                               f"references unregistered drawing {ref['drawing']} {ref['revision']}")
                elif target["current"] is None:
                    entry["status"] = "UNKNOWN"
                    issues.add("UNVERIFIED_REFERENCE", record["drawing"], record["revision"], record["id"],
                               f"references {ref['drawing']} {ref['revision']}; current revision unknown")
                elif ref["revision"] != target["current"]:
                    entry["status"] = "STALE"
                    entry["expected_revision"] = target["current"]
                    issues.add("STALE_REFERENCE", record["drawing"], record["revision"], record["id"],
                               f"references {ref['drawing']} {ref['revision']}; current {target['current']}")
                else:
                    entry["status"] = "OK"
                    entry["expected_revision"] = target["current"]
                status_counts[entry["status"]] += 1
                record_checks.append(f"{ref['drawing']}@{ref['revision']}[{entry['status']}]")
                outbound_by_key[key].append(entry)
                if target is not None:
                    inbound_by_key[target_key].append(dict(entry))
            record["reference_checks"] = record_checks

    records.sort(key=lambda r: (r["drawing"], r["revision"], r["config"], r["view"], r["id"]))
    all_issues = issues.sorted()

    def entry_sort(entry):
        return (entry["source_drawing"], entry["source_revision"], entry["source_view"],
                entry["source_config"], entry["drawing"], entry["revision"], entry["status"])

    drawings = []
    for key in sorted(groups, key=lambda k: (groups[k]["label"], k)):
        group = groups[key]
        label = group["label"]
        recs = sorted(group["records"],
                      key=lambda r: (r["revision"], r["config"], r["view"], r["id"]))
        current = group["current"]
        details = group["revision_details"]
        if current is not None:
            current_detail = next((d for d in details if d["revision"] == current), None)
            model_shas = current_detail["model_sha256"] if current_detail else []
            native_sha = current_detail["native_sha256"] if current_detail else ""
            pdf_sha = current_detail["pdf_sha256"] if current_detail else ""
        else:
            model_shas = sorted({r["model_sha256"] for r in recs if _valid_digest(r["model_sha256"])})
            native_sha = ""
            pdf_sha = ""
        own_issues = [i for i in all_issues
                      if i["drawing"] and _drawing_key(i["drawing"]) == key]
        inbound = sorted(inbound_by_key[key], key=entry_sort)
        outbound = sorted(outbound_by_key[key], key=entry_sort)
        touched = bool(own_issues) or any(x["status"] != "OK" for x in inbound)
        drawings.append({
            "drawing": label,
            "current_revision": current if current is not None else "UNKNOWN",
            "revisions": group["revisions"],
            "configurations": sorted({r["config"] for r in recs if r["config"]}),
            "states": sorted({r["state"] for r in recs if r["state"]}),
            "targets": sorted({r["target"] for r in recs if r["target"]}),
            "model_sha256": model_shas,
            "native_sha256": native_sha,
            "pdf_sha256": pdf_sha,
            "records": len(recs),
            "views": recs,
            "revision_details": details,
            "outbound": outbound,
            "inbound": inbound,
            "history": group["history"],
            "issues": own_issues,
            "status": "BLOCKED" if touched else "OK",
        })

    summary = {
        "drawings": len(drawings),
        "records": len(records),
        "references": reference_count,
        "ok_references": status_counts["OK"],
        "stale_references": status_counts["STALE"],
        "dangling_references": status_counts["DANGLING"],
        "unknown_references": status_counts["UNKNOWN"],
        "issues": len(all_issues),
        "blocking": bool(all_issues),
    }
    return {
        "version": 1,
        "kind": "drawing-register",
        "note": NOTE,
        "source": {
            "graph_revision": graph.get("revision", "") if isinstance(graph.get("revision"), str) else "",
            "graph_path": str(graph_path) if graph_path is not None else "",
            "graph_sha256": graph_sha256 or "",
            "root": str(root_arg) if root_arg is not None else "",
            "history_file": str(history_file) if history_file is not None else "",
            "nodes": len(nodes),
            "drawing_links": len(records),
            "drawings": len(drawings),
        },
        "summary": summary,
        "records": records,
        "drawings": drawings,
        "issues": all_issues,
        "blocking": bool(all_issues),
    }


def register_from_path(graph_path, *, root=None, history_path=None):
    graph, digest = load_graph(graph_path)
    return build_register(graph, graph_path=graph_path, graph_sha256=digest,
                          root=root, history_path=history_path)


def _cell(value):
    if value is None:
        return ""
    return str(value).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _write_tsv(path, fields, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        for row in rows:
            writer.writerow([_cell(row.get(field, "")) for field in fields])


def _format_uses(uses):
    parts = []
    for use in uses:
        if isinstance(use, dict):
            parts.append("|".join(_cell(use.get(k, "")) for k in
                                  ("parameter", "state", "unit", "datum", "value")))
        else:
            parts.append(_cell(use))
    return ";".join(parts)


def _format_outbound(entries):
    counts = Counter((e["drawing"], e["revision"], e["status"]) for e in entries)
    parts = []
    for (drawing, revision, status), count in sorted(counts.items()):
        token = f"{drawing}@{revision}[{status}]"
        parts.append(f"{token}x{count}" if count > 1 else token)
    return ";".join(parts)


def _format_inbound(entries):
    counts = Counter(
        (e["source_drawing"], e["source_config"], e["source_view"],
         e["source_revision"], e["revision"], e["status"])
        for e in entries
    )
    parts = []
    for (source_drawing, config, view, source_revision, revision, status), count in sorted(counts.items()):
        config_text = f"({config})" if config else ""
        token = f"{source_drawing}{config_text}/{view}@{source_revision}->{revision}[{status}]"
        parts.append(f"{token}x{count}" if count > 1 else token)
    return ";".join(parts)


def _digest_cells(drawing):
    if drawing["current_revision"] != "UNKNOWN":
        return drawing["native_sha256"], drawing["pdf_sha256"]
    native = ";".join(
        f"{d['revision']}={d['native_sha256'] or 'CONFLICT'}"
        for d in drawing["revision_details"]
    )
    pdf = ";".join(
        f"{d['revision']}={d['pdf_sha256'] or 'CONFLICT'}"
        for d in drawing["revision_details"]
    )
    return native, pdf


def write_register(register, out_dir):
    """Write register TSV/JSON and the check issue list to a new directory."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=False)

    record_rows = []
    for record in register["records"]:
        row = dict(record)
        row["references"] = ";".join(f"{r['drawing']}@{r['revision']}"
                                     for r in record["references"])
        row["uses"] = _format_uses(record["uses"])
        row["evidence"] = ";".join(_cell(e) for e in record["evidence"])
        row["reference_checks"] = ";".join(record["reference_checks"])
        record_rows.append(row)
    _write_tsv(out / "records.tsv", RECORD_FIELDS, record_rows)

    register_rows = []
    for drawing in register["drawings"]:
        native_sha, pdf_sha = _digest_cells(drawing)
        views = sorted({f"{r['revision']}:{r['config']}:{r['view']}" for r in drawing["views"]})
        register_rows.append({
            "drawing": drawing["drawing"],
            "current_revision": drawing["current_revision"],
            "revisions": ";".join(drawing["revisions"]),
            "configurations": ";".join(drawing["configurations"]),
            "states": ";".join(drawing["states"]),
            "targets": ";".join(drawing["targets"]),
            "model_sha256": ";".join(drawing["model_sha256"]),
            "native_sha256": native_sha,
            "pdf_sha256": pdf_sha,
            "records": drawing["records"],
            "views": ";".join(views),
            "outbound": _format_outbound(drawing["outbound"]),
            "inbound": _format_inbound(drawing["inbound"]),
            "history": _history_text(drawing["history"]),
            "issues": len(drawing["issues"]),
            "status": drawing["status"],
        })
    _write_tsv(out / "register.tsv", REGISTER_FIELDS, register_rows)
    _write_tsv(out / "issues.tsv", ISSUE_FIELDS, register["issues"])
    (out / "register.json").write_text(
        json.dumps(register, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return out


def _summary_line(register, prefix="DRAWING_REGISTER"):
    summary = register["summary"]
    return (
        f"{prefix} drawings={summary['drawings']} records={summary['records']} "
        f"references={summary['references']} ok={summary['ok_references']} "
        f"stale={summary['stale_references']} dangling={summary['dangling_references']} "
        f"unknown={summary['unknown_references']} issues={summary['issues']} "
        f"blocking={'YES' if register['blocking'] else 'NO'} NO_TRANSFER"
    )


def _print_issues(register):
    for issue in register["issues"]:
        print("\t".join(issue[field] for field in ISSUE_FIELDS))


def _print_drawing(drawing, as_json=False):
    if as_json:
        print(json.dumps(drawing, ensure_ascii=False, indent=2))
        return
    print(f"DRAWING {drawing['drawing']}")
    print(f"current_revision: {drawing['current_revision']}")
    print(f"revisions: {';'.join(drawing['revisions']) or '-'}")
    print(f"configurations: {';'.join(drawing['configurations']) or '-'}")
    print(f"states: {';'.join(drawing['states']) or '-'}")
    print(f"targets: {';'.join(drawing['targets']) or '-'}")
    print(f"model_sha256: {';'.join(drawing['model_sha256']) or '-'}")
    native_sha, pdf_sha = _digest_cells(drawing)
    print(f"native_sha256: {native_sha or '-'}")
    print(f"pdf_sha256: {pdf_sha or '-'}")
    print(f"history: {_history_text(drawing['history'])}")
    print(f"views: {len(drawing['views'])}")
    for record in drawing["views"]:
        refs = ";".join(f"{r['drawing']}@{r['revision']}" for r in record["references"]) or "-"
        print(f"  {record['revision']} {record['config']} {record['view']} "
              f"[{record['status']}] target={record['target']} state={record['state']} "
              f"id={record['id']} refs={refs}")
    outbound = _format_outbound(drawing["outbound"]) or "(none)"
    print(f"outbound: {outbound}")
    inbound_lines = sorted({f"{e['source_drawing']}({e['source_config']})/{e['source_view']}"
                            f"@{e['source_revision']}->{e['revision']}[{e['status']}]"
                            for e in drawing["inbound"]})
    print(f"inbound: {'; '.join(inbound_lines) if inbound_lines else '(none)'}")
    print(f"issues: {len(drawing['issues'])}")
    for issue in drawing["issues"]:
        print(f"  {issue['code']}\t{issue['revision']}\t{issue['node']}\t{issue['detail']}")
    print(f"status: {drawing['status']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only drawing register (NO_TRANSFER).")
    parser.add_argument("graph", type=Path, help="configuration-graph.json")
    parser.add_argument("out", type=Path, nargs="?", help="new output directory for TSV/JSON export")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--check", action="store_true", help="run stale/dangling reference checks")
    operation.add_argument("--drawing", metavar="ID", help="print one drawing number record")
    parser.add_argument("--root", type=Path, help="workspace root for verifying Evidence file digests")
    parser.add_argument("--history", type=Path, help="optional drawing-history.tsv supersession evidence")
    parser.add_argument("--json", action="store_true", help="with --drawing, print the drawing as JSON")
    args = parser.parse_args(argv)
    if args.check and args.out is not None:
        parser.error("out_dir cannot be used with --check")
    if args.drawing is not None and args.out is not None:
        parser.error("out_dir cannot be used with --drawing")
    if args.json and args.drawing is None:
        parser.error("--json requires --drawing")
    if not args.check and args.drawing is None and args.out is None:
        parser.error("out_dir is required unless --check or --drawing is given")
    try:
        register = register_from_path(args.graph, root=args.root, history_path=args.history)
    except (OSError, ValueError) as exc:
        print(f"DRAWING_REGISTER_ERROR {exc} NO_TRANSFER", file=sys.stderr)
        return 2
    if args.drawing is not None:
        key = _drawing_key(args.drawing)
        drawing = next((d for d in register["drawings"] if _drawing_key(d["drawing"]) == key), None)
        if drawing is None:
            print(f"UNKNOWN_DRAWING {args.drawing} NO_TRANSFER", file=sys.stderr)
            return 2
        _print_drawing(drawing, as_json=args.json)
        return 0
    if args.check:
        print(_summary_line(register, "DRAWING_REGISTER_CHECK"))
        _print_issues(register)
        return 2 if register["blocking"] else 0
    try:
        out = write_register(register, args.out)
    except (OSError, ValueError) as exc:
        print(f"DRAWING_REGISTER_ERROR {exc} NO_TRANSFER", file=sys.stderr)
        return 2
    print(_summary_line(register, "DRAWING_REGISTER_EXPORT"))
    _print_issues(register)
    print(f"output: {out}")
    return 2 if register["blocking"] else 0


if __name__ == "__main__":
    sys.exit(main())
