"""Task-scoped, source-aligned ontology changes. No inference or external writes."""
import hashlib
import re
from pathlib import Path

import knowledge_schema as ks
import relation_contract as relations
from validate_change import impact


def require(ok, code):
    if not ok:
        raise ValueError(code)


def fields(value, names):
    require(isinstance(value, dict) and set(value) == set(names.split()), "PATCH_FIELDS")


def text(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() not in {"-", "UNKNOWN"}


def check_citations(root, item, citations):
    sources = item["sources"]
    if item["authority"] in {"STANDARD", "CONTRACT"}:
        originals = {"LOCAL_ORIGINAL"} if item["authority"] == "CONTRACT" else {"LOCAL_ORIGINAL", "OFFICIAL_TEXT"}
        require(any(s["source_type"] in originals for s in sources), "AUTHORITY_ORIGINAL_REQUIRED")
    require(isinstance(citations, list) and len(citations) == len(sources), "PATCH_COVERAGE")
    for source, citation in zip(sources, citations):
        fields(citation, "source_id version locator quote")
        require(all(citation[k] == source[k] for k in ("source_id", "version", "locator"))
                and source["version"].strip().upper() != "UNKNOWN", "PATCH_SOURCE")
        require(source["source_type"] not in {"OFFICIAL_CATALOG", "SECONDARY"}, "PRIMARY_SOURCE_REQUIRED")
        # v1 handles line-addressable originals only. Never treat OCR as a verified page image.
        match = re.fullmatch(r"L([1-9]\d*)(?:-L([1-9]\d*))?", source["locator"])
        require(match and text(citation["quote"]), "PATCH_LOCATOR")
        first, last = int(match[1]), int(match[2] or match[1])
        path = (root / source["evidence_path"]).resolve()
        require(path.is_relative_to(root), "PATCH_SOURCE_PATH")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == source["sha256"], "PATCH_SOURCE_CHANGED")
        lines = data.decode("utf-8").splitlines()
        require(first <= last <= len(lines) and "\n".join(lines[first-1:last]) == citation["quote"],
                "PATCH_QUOTE")


def dependents(edges, seeds):
    nodes = [{"id": key, "kind": "Rule", "config": "", "evidence": [],
              "depends": edge["depends_on"]} for key, edge in edges.items()]
    return set(impact(nodes, nodes, changed=seeds))


def unavailable(state, today):
    excluded = {k for k, record in state["items"].items()
                if record["status"] != "ACTIVE" or
                (record["recheck_after"] and record["recheck_after"] <= today.isoformat())}
    return dependents(state["edges"], excluded)


def validate(patch, proposal, state, root, today):
    """Recompute coverage, versions, relations and exact reopening set under the apply lock."""
    fields(patch, "schema delta_sha256 researcher owner entities changes reopen")
    typed = proposal["delta"].get("schema") == relations.DELTA
    expected = relations.PATCH if typed else "ontology-patch/1"
    require(patch["schema"] == expected and patch["delta_sha256"] == proposal["delta_sha256"],
            "PATCH_DELTA")
    require(text(patch["researcher"]) and patch["owner"] == proposal["proposed_by"], "PATCH_HANDOFF")
    entities, changes = patch["entities"], patch["changes"]
    require(isinstance(entities, dict) and all(ks.CANONICAL_KEY_RE.fullmatch(k) and text(v)
                                                for k, v in entities.items()), "PATCH_ENTITY")
    plans = {p["id"]: p for p in proposal["items"]}
    require(isinstance(changes, dict) and changes.keys() == plans.keys(), "PATCH_COVERAGE")
    require(proposal["delta"]["usage"].strip().upper() != "TEST_ONLY", "PATCH_TEST_ONLY")
    require(all(i["source_task"].split("-")[0] == proposal["project_id"] for i in state["items"].values()),
            "PATCH_PROJECT_MISMATCH")
    identities = {}
    new, withdrawn = {}, set()
    used = set()
    for item in proposal["delta"]["items"]:
        key, plan = item["canonical_key"], plans[item["id"]]
        change = changes[item["id"]]
        fields(change, "op base_digest subject predicate object scope citations counterevidence depends_on")
        op = change["op"]
        require(op in ("ADD", "SUPERSEDE", "WITHDRAW") and
                plan["computed_action"] == ("SUPERSEDE" if op == "WITHDRAW" else op)
                and change["base_digest"] == plan["base_digest"], "PATCH_VERSION")
        require(change["scope"] == item["scope"] and text(change["counterevidence"]), "PATCH_SCOPE")
        require(item["last_checked"] <= today.isoformat(), "PATCH_FUTURE_CHECK")
        check_citations(Path(root).resolve(), item, change["citations"])
        for source in item["sources"]:
            ref = (source["version"], source["sha256"])
            require(identities.setdefault(source["source_id"], ref) == ref, "PATCH_SOURCE_CONFLICT")
        pair = (change["subject"], change["object"])
        require(all(isinstance(k, str) and k in entities for k in pair) and pair[0] != pair[1],
                "PATCH_ORPHAN_OR_AMBIGUOUS")
        used.update(pair)
        deps = change["depends_on"]
        require(isinstance(deps, dict) and key not in deps, "PATCH_DEPENDENCY")
        require(typed == ("ontology" in item), "PATCH_ONTOLOGY_SCHEMA")
        if typed:
            relations.validate_term(key, item["ontology"], ks.CANONICAL_KEY_RE)
        relations.check_change(item, change, entities, state)
        if op == "WITHDRAW":
            prior = state["edges"].get(key)
            require(not deps and (not prior or all(prior[k] == change[k]
                    for k in ("subject", "predicate", "object", "scope"))), "PATCH_WITHDRAW_TARGET")
            withdrawn.add(key)
        elif change["predicate"] == "DEPENDS_ON":
            require(change["object"] in deps, "PATCH_DEPENDENCY")
        new[key] = change
    require(used == entities.keys(), "PATCH_ORPHAN_ENTITY")
    old = state["edges"]
    reopen = dependents(old, new) - new.keys()
    require(patch["reopen"] == sorted(reopen), "PATCH_IMPACT")
    blocked = unavailable(state, today) | reopen
    for change in new.values():
        for key, ref in change["depends_on"].items():
            # Accept only pre-existing stable upstreams. Review changed parents first.
            require(key in old and key not in new and key not in blocked
                    and isinstance(ref, dict) and type(ref.get("version")) is int
                    and ref == {k: state["items"][key][k] for k in ("version", "digest")},
                    "PATCH_STALE_DEPENDENCY")
    if typed:
        relations.check_entity_types(state, proposal["delta"]["items"], new, blocked)
    triples = set()
    for key, change in {**old, **new}.items():
        if key in withdrawn or change["op"] == "WITHDRAW":
            continue
        triple = tuple(change[k] for k in ("subject", "predicate", "object", "scope"))
        require(triple not in triples, "PATCH_DUPLICATE_RELATION")
        triples.add(triple)
