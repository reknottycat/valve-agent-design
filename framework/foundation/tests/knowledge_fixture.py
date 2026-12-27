"""Temporary public-format evidence for tests. No signing identities or production registrations."""
import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import execution_evidence as ev
import knowledge_schema as ks
import knowledge_acceptance as acceptance
import promotion as promo
import task_ledger as tl


def patch_for(root, proposal):
    changes, entities = {}, {}
    for plan, item in zip(proposal["items"], proposal["delta"]["items"]):
        key = item["canonical_key"]
        entities[key] = "Port"
        entities["term.target"] = "Connector"
        citations = []
        for src in item["sources"]:
            citation = {k: src[k] for k in ("source_id", "version", "locator")}
            citation["quote"] = (root / src["evidence_path"]).read_text().rstrip("\n")
            citations.append(citation)
        changes[item["id"]] = dict(op=plan["computed_action"], base_digest=plan["base_digest"],
            subject=key, predicate="MAPS_TO", object="term.target", scope=item["scope"],
            citations=citations, counterevidence="Check excluded series and page break", depends_on={})
    return dict(schema="ontology-patch/1", delta_sha256=proposal["delta_sha256"],
                researcher="researcher", owner=proposal["proposed_by"], entities=entities,
                changes=changes, reopen=[])


def finish(root, proposal, patch, stage="DONE"):
    folder = root / proposal["review"]["review_ref"]
    folder.mkdir(exist_ok=True)
    (folder / "ontology-patch.json").write_text(json.dumps(patch))
    ledger = tl.connect(root / "tasks.sqlite")
    try:
        task = proposal["source_task"]
        iteration = proposal["iteration_id"]
        if not tl.load_events(ledger):
            tl.create_project(ledger, "SIM")
            tl.create_iteration(ledger, "SIM", iteration)
            tl.activate_iteration(ledger, iteration)
        if not tl.load_events(ledger, task_id=task):
            tl.create_task(ledger, "SIM", iteration, task, "Test", "REQ", initial_state="READY")
        elif tl.project(ledger, "SIM")["tasks"][0]["state"] != "READY":
            tl.set_task_state(ledger, task, "READY")
        tl.start_run(ledger, task, "KNOWLEDGE_WORKER", "fixture", run_id=proposal["source_run"])
        if stage != "OPEN":
            tl.finish_run(ledger, task, proposal["source_run"], "FAIL" if stage == "FAIL" else "SUCCESS",
                          receipt_sha=ks.sha256_text(ks.canonical_json(patch)))
            if stage == "DONE":
                tl.set_task_state(ledger, task, "DONE", "fixture")
    finally:
        ledger.close()


def findings(root, conn, proposal):
    binding = promo.review_binding(conn, proposal["proposal_id"], root)
    review = proposal["review"]
    human = review["reviewer"] if review["reviewer_role"] == "HUMAN_APPROVER" else "-"
    reviewer = review["reviewer"] if human == "-" else "independent-reviewer"
    rows = [acceptance.REVIEW.split()]
    for item in proposal["delta"]["items"]:
        rows.append([item["id"], binding["binding_sha"], reviewer, human, "ACCEPT", item["claim"],
                     item["scope"], "Fixture: checked exceptions and units", "Fixture: ruled out older revision"])
    path = root / review["review_ref"] / "kb-review.tsv"
    path.write_text("".join("\t".join(row) + "\n" for row in rows))
    return path


def site(path, proposal):
    """Stub only the external registrar and signature checks, never item or run checks."""
    people = {name: dict(role=role, name=name, public_key="fixture-" + name) for name, role in [
        ("researcher", "engineer"), ("worker-agent", "engineer"),
        ("human-approver", "approver"), ("independent-reviewer", "reviewer")]}
    tickets = {"fixture": dict(id="fixture", kind="KB", subject=proposal["source_task"],
                               project="SIM", plan_sha=ks.sha256_file(path))}
    return mock.patch.multiple(ev, policy=lambda name, fields: tickets if name == "active.tsv" else people,
                                verify_signature=mock.DEFAULT)


def ready(root, conn, proposal_id):
    proposal = promo.project_internal(conn)["proposals"][proposal_id]
    finish(root, proposal, patch_for(root, proposal))
    return site(findings(root, conn, proposal), proposal)
