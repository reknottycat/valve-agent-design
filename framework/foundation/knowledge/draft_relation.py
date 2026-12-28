"""Read a research candidate and emit a review draft. Never write a delta or a ledger."""
import argparse
import json
import sys
from datetime import datetime, timezone
from graphlib import TopologicalSorter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import knowledge_schema as ks
import relation_contract as rc
from relation_contract import require


def draft(graph, claim_id, predicate_key, subject_id, object_id, store=None):
    claim = graph["claims"][claim_id]
    require(claim["status"] == "CANDIDATE" and claim["kind"] in ("input", "derived"),
            "HOLD_CANDIDATE_REQUIRED")
    todo, parents = [claim_id], {}
    while todo:
        key = todo.pop()
        if key in parents:
            continue
        row = graph["claims"][key]
        links = row["upstream"]
        require(row["status"] == "CANDIDATE" and isinstance(links, list)
                and row["kind"] == ("derived" if links else "input"), "HOLD_UPSTREAM")
        parents[key] = links
        todo.extend(links)
    TopologicalSorter(parents).prepare()
    require(subject_id != object_id and claim["subject"] != claim["object"]
            and all(isinstance(k, str) and ks.CANONICAL_KEY_RE.fullmatch(k)
                    for k in (subject_id, object_id)), "BAD_ENTITY_MAPPING")
    name = claim["predicate"]
    spec = graph["predicates"][name]
    require(set(spec) == {"subject_type", "object_type", "meaning", "counterexample"},
            "HOLD_DEFINITION_FIELDS")
    definition = dict(kind="definition", **spec)
    rc.validate_term(predicate_key, definition, ks.CANONICAL_KEY_RE)
    for role in ("subject", "object"):
        require(graph["entities"][claim[role]] == spec[role + "_type"], "HOLD_TYPE")
    require(rc.valid_text(claim["scope"]) and claim["evidence"], "HOLD_SCOPE_OR_EVIDENCE")
    result = dict(status="REVIEW_DEFINITION", engineering_release=False,
                  claim_id=claim_id, original_claim=claim, predicate_key=predicate_key,
                  subject_id=subject_id, object_id=object_id, definition=definition)
    if store is None:
        return result
    require(store["schema"] in (ks.STORE_SCHEMA_ID, rc.STORE), "HOLD_STORE_VERSION")
    rows = [r for r in store["items"] if r["canonical_key"] == predicate_key]
    if not rows:
        return result
    require(store["schema"] == rc.STORE and len(rows) == 1, "HOLD_STORE_CONFLICT")
    record = rows[0]
    require(record["status"] == "ACTIVE" and record["test_only"] is False
            and record.get("ontology") == definition and record["digest"] == ks.item_digest(record),
            "HOLD_DEFINITION_MISMATCH")
    require(not record.get("recheck_after") or record["recheck_after"] > datetime.now(timezone.utc).date().isoformat(),
            "HOLD_EXPIRED_DEFINITION")
    ref = {k: record[k] for k in ("version", "digest")}
    term = dict(kind="assertion", subject=subject_id, predicate=predicate_key, object=object_id,
                subject_type=spec["subject_type"], object_type=spec["object_type"], definition_ref=ref)
    rc.validate_term("draft.assertion", term, ks.CANONICAL_KEY_RE)
    result.update(status="REVIEW_ASSERTION", ontology=term, definition_dependency={predicate_key: ref})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("graph", "claim", "predicate-key", "subject-id", "object-id"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--store")
    args = parser.parse_args()
    try:
        graph = ks.load_json(args.graph)
        store = ks.load_json(args.store) if args.store else None
        result = draft(graph, args.claim, args.predicate_key, args.subject_id, args.object_id, store)
    except (KeyError, ValueError, TypeError, AttributeError, OSError) as exc:
        print(json.dumps(dict(status="HOLD", reason=str(exc), engineering_release=False)))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
