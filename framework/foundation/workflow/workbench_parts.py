"""Read-only, project/config-scoped graph + BOM projection. No engineering approval."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))
import bom_view
import config_graph
import config_impact
import config_schema
import revision_links

MAX_METADATA = 8 * 1024 * 1024
MAX_PREVIEW = 8 * 1024 * 1024
MAX_HASH_BYTES = 64 * 1024 * 1024  # total per projection, bounded on refresh
SHA = re.compile(r"[a-f0-9]{64}")


def text(value):
    """Bounded display metadata: no raw paths, credentials, or links."""
    if not isinstance(value, str) or not value or len(value) > 160:
        return None
    if any(ord(c) < 32 for c in value) or any(t in value for t in ("/", "\\", "://", "@")):
        return None
    if re.search(r"(?i)(?:sk-|ghp_|github_pat_|BEGIN PRIVATE KEY)", value):
        return None
    return value


def digest(value):
    return value if isinstance(value, str) and SHA.fullmatch(value) else None


def read_metadata(path):
    path = Path(path)
    if path.stat().st_size > MAX_METADATA:
        raise ValueError("PARTS_METADATA_TOO_LARGE")
    with path.open("rb") as stream:
        raw = stream.read(MAX_METADATA + 1)
    if len(raw) > MAX_METADATA:
        raise ValueError("PARTS_METADATA_TOO_LARGE")
    return (json.loads(raw.decode("utf-8"), object_pairs_hook=config_schema._unique_object,
                       parse_constant=config_schema._invalid_constant), sha256(raw).hexdigest())


def read_json(path):
    return read_metadata(path)[0]


def _require_fields(obj, fields):
    if not isinstance(obj, dict) or set(obj) != set(fields):
        raise ValueError("STANDARD_BINDING_FIELDS")


def _safe_fields(obj, keys):
    if not all(text(obj.get(k)) for k in keys):
        raise ValueError("STANDARD_BINDING_TEXT")


def validate_bindings(raw):
    """Typed declarations, not authority to mark a standard or human review passed."""
    _require_fields(raw, ("schema", "product_id", "configuration_id", "graph_revision", "bindings"))
    if raw["schema"] != "part-standard-binding/1" or not isinstance(raw["bindings"], list):
        raise ValueError("STANDARD_BINDING_SCHEMA")
    _safe_fields(raw, ("product_id", "configuration_id", "graph_revision"))
    ids = set()
    for b in raw["bindings"]:
        _require_fields(b, ("binding_id", "part_id", "part_revision", "model_sha256", "standard",
                            "applicability", "verification", "human_review"))
        _safe_fields(b, ("binding_id", "part_id", "part_revision"))
        if b["binding_id"] in ids or not digest(b["model_sha256"]):
            raise ValueError("STANDARD_BINDING_IDENTITY")
        ids.add(b["binding_id"])
        st = b["standard"]
        _require_fields(st, ("code", "edition", "clause", "locator", "source_evidence_id",
                             "source_sha256", "validity", "valid_until"))
        _safe_fields(st, ("code", "edition", "clause", "locator", "source_evidence_id"))
        if not digest(st["source_sha256"]) or st["validity"] not in ("CURRENT_DECLARED", "EXPIRED", "UNKNOWN"):
            raise ValueError("STANDARD_BINDING_SOURCE")
        if st["valid_until"] is not None:
            if not isinstance(st["valid_until"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", st["valid_until"]):
                raise ValueError("STANDARD_BINDING_DATE")
            date.fromisoformat(st["valid_until"])
        app = b["applicability"]
        _require_fields(app, ("status", "conditions"))
        if app["status"] not in ("APPLICABLE_DECLARED", "NOT_APPLICABLE_DECLARED", "UNKNOWN") or not isinstance(app["conditions"], list):
            raise ValueError("STANDARD_BINDING_APPLICABILITY")
        for cond in app["conditions"]:
            _require_fields(cond, ("property", "operator", "value", "unit"))
            _safe_fields(cond, ("property", "value"))
            if cond["operator"] not in ("EQ", "NE", "GT", "GE", "LT", "LE", "IN") or (cond["unit"] is not None and not text(cond["unit"])):
                raise ValueError("STANDARD_BINDING_CONDITION")
        ver = b["verification"]
        if ver is not None:
            _require_fields(ver, ("artifact_id", "run_id", "sha256", "result"))
            _safe_fields(ver, ("artifact_id", "run_id"))
            if not digest(ver["sha256"]) or ver["result"] not in ("PASS_DECLARED", "FAIL_DECLARED", "UNKNOWN"):
                raise ValueError("STANDARD_BINDING_VERIFICATION")
        # No signature provider exists here. Preserve only declaration status,
        # never accept APPROVED, SIGNED or any asserted reviewer identity.
        if b["human_review"] not in ("NOT_REVIEWED", "REVIEW_REQUESTED", "UNKNOWN"):
            raise ValueError("STANDARD_BINDING_HUMAN_REVIEW")
    return raw


def unknown(reason="CONFIGURATION_NOT_SELECTED"):
    return {"schema": "workbench-parts/1", "status": "HOLD", "reason": reason,
            "configuration_id": None, "product_id": None, "graph_revision": None,
            "graph_sha256": None, "parts": [], "bom": [], "transfer": "NO_TRANSFER"}


def _preview_key(graph_sha, plan_sha, bindings_sha, project, product, cfg, drawing, pdf_sha):
    return sha256(json.dumps([graph_sha, plan_sha, bindings_sha, project, product, cfg, drawing, pdf_sha], separators=(",", ":")).encode()).hexdigest()


def read_pdf_preview(folder, product_id, configuration_id, token, *, evidence_root=None, bindings_path=None, ledger_snapshot=None, as_of=None):
    """Explicitly opted-in same-host preview, exact graph/drawing/model/hash binding.
    Not a renderer or independent CAD review; only return actual small PDF bytes.
    """
    if not digest(token):
        raise ValueError("PREVIEW_TOKEN")
    ledger_snapshot = ledger_snapshot or {"stages": [], "unmapped_tasks": []}
    # Reuse the same projection contract as the UI, including typed binding
    # source hash checks and dependency invalidation. An old token cannot
    # outlive removal by the current projection.
    def current_candidate():
        view = project_parts(folder, product_id, configuration_id, ledger_snapshot,
                             evidence_root=evidence_root, bindings_path=bindings_path,
                             as_of=as_of, enable_pdf_preview=True)
        for part in view["parts"]:
            for drawing in part["drawings"]:
                if drawing.get("preview_token") == token:
                    return view["graph_sha256"], drawing["id"]
        raise ValueError("PREVIEW_REVOKED")
    authorized_graph, authorized_drawing = current_candidate()
    folder = Path(folder).resolve(strict=True)
    root = Path(evidence_root or folder).resolve(strict=True)
    graph_path = folder / config_graph.GRAPH
    graph, graph_sha = read_metadata(graph_path)
    if graph_sha != authorized_graph:
        raise ValueError("PREVIEW_GRAPH_STALE")
    config_schema.validate(graph)
    index = {n["id"]: n for n in graph["nodes"]}
    cfg = index.get(configuration_id, {})
    if cfg.get("kind") != "Configuration" or cfg.get("product") != product_id:
        raise ValueError("PREVIEW_SCOPE")
    for d in graph["nodes"]:
        if d["kind"] != "DrawingLink" or d["config"] != configuration_id:
            continue
        ev, part = index.get(d["pdf"], {}), index.get(d["target"], {})
        model = index.get(part.get("model"), {})
        if ev.get("kind") != "Evidence" or part.get("config") != configuration_id or part.get("kind") != "PartRevision" or model.get("kind") != "Evidence":
            continue
        if d["state"] != part["state"] or d["model_sha256"] != model.get("sha256"):
            continue
        if d["id"] != authorized_drawing:
            continue
        plan = folder / config_graph.PLAN
        if not plan.is_file() or list(config_graph._check_plan(graph, plan)):
            raise ValueError("PREVIEW_PLAN_HOLD")
        model_path = revision_links.file(root, model["path"])
        if model_path.stat().st_size > MAX_HASH_BYTES or revision_links.sha(model_path) != model["sha256"]:
            raise ValueError("PREVIEW_MODEL_STALE")
        path = revision_links.file(root, ev["path"])
        if path.suffix.casefold() != ".pdf" or path.stat().st_size > MAX_PREVIEW:
            raise ValueError("PREVIEW_TYPE_OR_LIMIT")
        before = path.stat()
        with path.open("rb") as stream:
            body = stream.read(MAX_PREVIEW+1)
        after = path.stat()
        if len(body) > MAX_PREVIEW or not body.startswith(b"%PDF-") or sha256(body).hexdigest() != ev["sha256"] or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns) or path.resolve()!=path:
            raise ValueError("PREVIEW_HASH_STALE")
        if revision_links.sha(graph_path) != graph_sha:
            raise ValueError("PREVIEW_GRAPH_STALE")
        # A standard source or declaration may change while PDF bytes are read.
        # Fail closed if the exact current candidate disappeared meanwhile.
        if current_candidate() != (authorized_graph, authorized_drawing):
            raise ValueError("PREVIEW_REVOKED")
        return body
    raise ValueError("PREVIEW_NOT_FOUND")


def project_parts(folder, product_id, configuration_id, ledger_snapshot, *,
                  evidence_root=None, bindings_path=None, as_of=None, enable_pdf_preview=False):
    """Explicit local config selection. No discovery, no mutation or broad filesystem traversal."""
    folder = Path(folder).resolve(strict=True)
    root = Path(evidence_root or folder).resolve(strict=True)
    graph_path = folder / config_graph.GRAPH
    plan_path = folder / config_graph.PLAN
    graph, graph_sha = read_metadata(graph_path)
    config_schema.validate(graph)
    # Check controlled-plan node fingerprints; a stale plan is not refreshed here.
    plan_sha = revision_links.sha(plan_path) if plan_path.is_file() else None
    plan_issues = list(config_graph._check_plan(graph, plan_path)) if plan_sha else [("CONFIGURATION_PLAN_MISSING", configuration_id, "missing")]
    index = {n["id"]: n for n in graph["nodes"]}
    cfg = index.get(configuration_id)
    if not cfg or cfg["kind"] != "Configuration" or cfg["product"] != product_id or index.get(product_id, {}).get("kind") != "Product":
        raise ValueError("CONFIGURATION_PRODUCT_MISMATCH")
    if not all(text(v) for v in (product_id, configuration_id, graph["revision"])):
        raise ValueError("PARTS_UNSAFE_ID")
    selected = [n for n in graph["nodes"] if n["config"] == configuration_id]
    parts = [n for n in selected if n["kind"] == "PartRevision"]
    linked = {p["id"]: [n for n in selected if n.get("target") == p["id"]] for p in parts}
    if not all(text(p["id"]) for p in parts):
        raise ValueError("PARTS_UNSAFE_ID")
    # Explicitly selected evidence only. Registry's safe file resolver rejects
    # symlink/path escape. Budget keeps large engineering assets off the SSE hot path.
    cached, used = {}, 0
    def asset(eid):
        nonlocal used
        ev = index.get(eid, {})
        if ev.get("kind") != "Evidence":
            return {"evidence_id": text(eid), "sha256": None, "locator": None, "status": "HOLD_MISSING"}
        if eid not in cached:
            status = "HOLD_MISSING"
            pdf_supported = False
            try:
                path = revision_links.file(root, ev["path"])
                before = path.stat()
                if before.st_size + used > MAX_HASH_BYTES:
                    status = "HOLD_HASH_BUDGET"
                else:
                    used += before.st_size
                    actual = revision_links.sha(path)
                    after = path.stat()
                    identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
                    status = ("HASH_MATCH" if actual == ev["sha256"] else "STALE_HASH_MISMATCH") if identity(before) == identity(after) and path.resolve() == path else "STALE_CHANGED_DURING_READ"
                    if status == "HASH_MATCH" and path.suffix.casefold()==".pdf" and before.st_size<=MAX_PREVIEW:
                        with path.open("rb") as stream:
                            pdf_supported = stream.read(5)==b"%PDF-"
            except (OSError, ValueError, RuntimeError):
                pass
            cached[eid] = {"evidence_id": text(eid), "sha256": digest(ev.get("sha256")),
                           "locator": text(ev.get("locator")), "status": status, "pdf_supported": pdf_supported}
        return cached[eid]
    bom = bom_view.evaluate(graph)
    bindings = []
    binding_reason = "STANDARD_BINDINGS_MISSING"
    bindings_sha = None
    if bindings_path:
        raw, bindings_sha = read_metadata(bindings_path)
        raw = validate_bindings(raw)
        if raw["product_id"] != product_id or raw["configuration_id"] != configuration_id:
            raise ValueError("STANDARD_BINDING_CONFIGURATION_MISMATCH")
        bindings = raw["bindings"]
        binding_reason = "TYPED_DECLARATIONS_ONLY" if raw["graph_revision"] == graph["revision"] else "STALE_GRAPH_REVISION"
        if any(b["part_id"] not in linked for b in bindings):
            raise ValueError("STANDARD_BINDING_PART_MISMATCH")
    task_refs = { (t.get("run_id"), e.get("artifact_id"), e.get("sha256"))
                  for t in [*(t for s in ledger_snapshot["stages"] for t in s["tasks"]), *ledger_snapshot["unmapped_tasks"]]
                  for e in t.get("evidence", []) if e.get("run_id") == t.get("run_id")}
    today = date.fromisoformat(as_of) if as_of else date.today()
    stale_seeds = {key for _,key,_ in plan_issues}
    projected = []
    for p in parts:
        pid = p["id"]
        model = asset(p["model"])
        links = linked[pid]
        authored_evidence = set(p["evidence"])
        for n in links:
            authored_evidence.update(n["evidence"])
        drawing_rows = []
        for n in links:
            if n["kind"] != "DrawingLink":
                continue
            native, pdf = asset(n["native"]), asset(n["pdf"])
            exact = n["model_sha256"] == model["sha256"] and n["state"] == p["state"]
            if not exact:
                stale_seeds.add(n["id"])
            drawing_rows.append({"id": text(n["id"]), "drawing": text(n["drawing"]),
                                 "revision": text(n["revision"]), "view": text(n["view"]),
                                 "state": text(n["state"]), "model_binding": "MATCH_DECLARED" if exact else "STALE",
                                 "native": native, "pdf": pdf, "preview": "CANDIDATE_PDF" if (enable_pdf_preview and exact and not plan_issues and model["status"]=="HASH_MATCH" and pdf["status"]=="HASH_MATCH" and pdf.get("pdf_supported")) else "NOT_PROVIDED",
                                 "preview_token": _preview_key(graph_sha, plan_sha, bindings_sha, ledger_snapshot.get("project_id"), product_id, configuration_id, n["id"], pdf["sha256"]) if (enable_pdf_preview and exact and not plan_issues and model["status"]=="HASH_MATCH" and pdf["status"]=="HASH_MATCH" and pdf.get("pdf_supported")) else None,
                                 "source_status": n["status"]})
        std_rows = []
        for b in bindings:
            if b["part_id"] != pid:
                continue
            st, ver, app = b["standard"], b["verification"], b["applicability"]
            reasons = []
            if binding_reason == "STALE_GRAPH_REVISION" or b["part_revision"] != p["revision"] or b["model_sha256"] != model["sha256"]:
                reasons.append("STALE_PART_OR_GRAPH_VERSION")
            source = asset(st["source_evidence_id"]) if st["source_evidence_id"] in authored_evidence else {"status": "HOLD_UNBOUND_SOURCE", "sha256": None}
            if source["sha256"] != st["source_sha256"] or source["status"] != "HASH_MATCH":
                reasons.append("HOLD_STANDARD_SOURCE")
                if source["status"].startswith("STALE") or source["status"] == "HOLD_MISSING" or source["sha256"] is not None and source["sha256"] != st["source_sha256"]:
                    reasons.append("STALE_STANDARD_SOURCE")
                    stale_seeds.add(pid)
            if st["validity"] != "CURRENT_DECLARED" or (st["valid_until"] and date.fromisoformat(st["valid_until"]) < today):
                reasons.append("HOLD_STANDARD_VALIDITY")
            if app["status"] != "APPLICABLE_DECLARED" or not app["conditions"]:
                reasons.append("HOLD_APPLICABILITY")
            ledger_match = bool(ver and (ver["run_id"], ver["artifact_id"], ver["sha256"]) in task_refs)
            if not ledger_match or ver["result"] != "PASS_DECLARED":
                reasons.append("HOLD_VERIFICATION")
            if model["status"] != "HASH_MATCH":
                reasons.append("HOLD_MODEL_IDENTITY")
            if any(r.startswith("STALE") for r in reasons):
                stale_seeds.add(pid)
            # Even every declared binding matching does not prove applicability or
            # validate reviewer authority. Explicitly separate all three states.
            std_rows.append({"binding_id": b["binding_id"], "standard": st, "applicability": app,
                             "verification": ver, "ledger_artifact_match": ledger_match,
                             "source_status": source["status"], "reference_status": "BOUND_DECLARATION" if not any(r in reasons for r in ("STALE_PART_OR_GRAPH_VERSION","HOLD_STANDARD_SOURCE","STALE_STANDARD_SOURCE","HOLD_MODEL_IDENTITY")) else "HOLD",
                             "compliance_status": "HOLD_INDEPENDENT_VERIFICATION_REQUIRED",
                             "human_review": b["human_review"], "signature_status": "UNVERIFIED",
                             "reasons": reasons, "transfer": "NO_TRANSFER"})
        if model["status"].startswith("STALE"):
            stale_seeds.add(pid)
        if any(row["native"]["status"].startswith("STALE") or row["pdf"]["status"].startswith("STALE") for row in drawing_rows):
            stale_seeds.update(row["id"] for row in drawing_rows if row["id"])
        issue_ids = [text(n["id"]) for n in selected if n["kind"] == "Issue" and (pid in n["affected"] or any(x["id"] in n["affected"] for x in links))]
        projected.append({"id": pid, "part": text(p["part"]), "revision": text(p["revision"]),
                          "state": text(p["state"]), "role": p.get("role"), "source_status": p["status"],
                          "model": model, "drawings": drawing_rows, "standards": std_rows,
                          "occurrences": [{"id":text(n["id"]), "occurrence":text(n["occurrence"]),
                                           "assembly_evidence_id":text(n["assembly"]), "qty":n["quantity"],
                                           "state":text(n["state"]), "model_binding":"MATCH_DECLARED" if n["model_sha256"]==model["sha256"] and n["state"]==p["state"] else "STALE"}
                                          for n in links if n["kind"]=="AssemblyOccurrence"],
                          "standards_status": binding_reason if not std_rows else "DECLARATIONS_ONLY",
                          "process_inspection_ids": [text(n["id"]) for n in links if n["kind"] == "ProcessInspectionLink"],
                          "issue_ids": issue_ids, "verification_status": "HOLD_INDEPENDENT_VERIFICATION_REQUIRED",
                          "review_status": "HOLD_SIGNATURE_UNVERIFIED", "preview": "NOT_PROVIDED"})
    # Existing dependency impact traversal, no self-issued disposition.
    stale = config_impact.impact(graph["nodes"], graph["nodes"], stale_seeds)
    for p in projected:
        p["impact"] = "STALE" if p["id"] in stale else "HOLD"
        for d in p["drawings"]:
            d["impact"] = "STALE" if d["id"] in stale or p["impact"]=="STALE" else "HOLD"
            if d["impact"] == "STALE":
                d["preview"], d["preview_token"] = "NOT_PROVIDED", None
    rows = [{"part_id": text(r["part"]), "qty": r["qty"], "unit": text(r["unit"]),
             "state": text(r["state"]), "status": r["status"], "model_sha256": digest(r["model_sha256"]),
             "impact": "STALE" if r["part"] in stale or r.get("bom_row_id") in stale or any(x in stale for x in r.get("occurrence_ids", ())) else "HOLD"}
            for r in bom["rows"] if r["config"] == configuration_id]
    if revision_links.sha(graph_path) != graph_sha or (plan_sha and revision_links.sha(plan_path) != plan_sha) or (bindings_sha and revision_links.sha(Path(bindings_path)) != bindings_sha):
        raise ValueError("CONFIGURATION_CHANGED_DURING_PROJECTION")
    return {"schema": "workbench-parts/1", "status": "HOLD", "reason": "READ_ONLY_NO_TRANSFER",
            "product_id": product_id, "configuration_id": configuration_id,
            "graph_revision": graph["revision"], "graph_sha256": graph_sha,
            "plan_sha256": plan_sha, "configuration_scope": cfg["scope"],
            "configuration_state": text(cfg["state"]), "configuration_impact": "STALE" if configuration_id in stale else "HOLD", "selection_scope": "EXPLICIT_LOCAL_SELECTION_NOT_PROJECT_BOUND", "parts": projected, "bom": rows,
            "plan_issue_codes": sorted({x[0] for x in plan_issues}),
            "binding_status": binding_reason, "bindings_sha256": bindings_sha, "transfer": "NO_TRANSFER"}
