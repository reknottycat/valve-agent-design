"""Draft and compare typed annotations of existing input slots. No promotion."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1] / "framework" / "foundation"))
from candidate import check, digest, names, read, require
from handoff import prepare
from engineering_semantics import UNKNOWN, domain, equivalent, evaluate, relation

SCHEMA = "engineering-inputs/1"


def draft(graph, records, pin, previous=None):
    bound = prepare(graph, records, pin)
    slots = {k: None for k, c in bound["claims"].items() if c["kind"] == "input"}
    if previous is not None:
        prior, sources, profile, expected = previous
        old_pin = digest(sources)
        values = load_slots(profile, prior, old_pin, expected)
        old = check(prepare(prior, sources, old_pin), sources)["fingerprints"]
        current = check(bound, records)["fingerprints"]
        stable = {k for k in slots if old.get(k) == current[k]
                  and bound["claims"][k]["status"] == "CANDIDATE"}
        for k in stable:
            val = values[k]
            if type(val) is dict and ("rule" not in val or
                    (names(val.get("axes")) and set(val["axes"]) <= stable)):
                slots[k] = deepcopy(val)
    return dict(schema=SCHEMA, graph=digest(graph), sources=pin, slots=slots)


def load_slots(profile, graph, pin, expected):
    require(digest(profile) == expected, "SEMANTIC_PIN")
    require(type(profile) is dict and set(profile) == {"schema", "graph", "sources", "slots"}
            and profile["schema"] == SCHEMA and profile["sources"] == pin
            and profile["graph"] == digest(graph), "STALE_SEMANTICS")
    slots = profile["slots"]
    keys = {k for k, c in graph["claims"].items() if c["kind"] == "input"}
    require(type(slots) is dict and slots.keys() == keys, "SLOT_COVERAGE")
    return slots


def _point_and_axes(view, slots, key, refs):
    graph = view["graph"]
    claims = graph["claims"]
    require(names(refs) and key not in refs and len(refs) <= 12, "AXIS_REFERENCES")
    users = view["children"].get(key, [])
    require(users and all(set(refs) <= set(claims[j]["upstream"]) for j in users),
            "UNDECLARED_CONDITION_INPUT")
    axes, context = {}, {}
    for ref in refs:
        c, slot = claims[ref], slots[ref]
        require(c["kind"] == "input" and c["status"] == "CANDIDATE" and
                type(slot) is dict and set(slot) == {"domain", "value"}, "UNRESOLVED_AXIS")
        axes[ref], context[ref] = slot["domain"], slot["value"]
    return axes, context


def _rule(old, new, left, right, key):
    x, y = left[key], right[key]
    require(names(x["axes"]) and names(y["axes"]) and set(x["axes"]) == set(y["axes"]),
            "AXES_CHANGED")
    a, p = _point_and_axes(old, left, key, x["axes"])
    b, q = _point_and_axes(new, right, key, y["axes"])
    for ref in a:
        c, d = [v["graph"]["claims"][ref] for v in (old, new)]
        require(domain(a[ref]) == domain(b[ref]) and c["subject"] == d["subject"]
                and c["predicate"] == d["predicate"] and c["evidence"].keys() == d["evidence"].keys()
                and old["graph"]["predicates"][c["predicate"]] == new["graph"]["predicates"][d["predicate"]],
                "AXIS_DEFINITION_CHANGED")
    same, witness = equivalent(a, x["rule"], y["rule"])
    before, after = evaluate(a, x["rule"], p), evaluate(b, y["rule"], q)
    return dict(kind="condition", equal=same, witness=witness, before=before, after=after,
                point_changed=UNKNOWN if UNKNOWN in (before, after) else before != after)


def compare_slot(old, new, left, right, key):
    try:
        x, y = left[key], right[key]
        require(type(x) is dict and type(y) is dict and x.keys() == y.keys(), "MISSING_OR_CHANGED_KIND")
        if set(x) == {"opaque"}:
            require(x["opaque"] is True and y["opaque"] is True, "OPAQUE_FLAG")
            return None
        if set(x) == {"axes", "rule"}:
            return _rule(old, new, left, right, key)
        require(set(x) == {"domain", "value"}, "SLOT_FIELDS")
        require(domain(x["domain"]) == domain(y["domain"]), "DOMAIN_CHANGED")
        same = relation(x["domain"], x["value"], y["value"])
        require(same != UNKNOWN, "UNRESOLVED_VALUE")
        return dict(kind="value", equal=same, before=x, after=y)
    except (KeyError, TypeError, ValueError) as exc:
        return dict(equal=UNKNOWN, error=str(exc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("graph", type=Path)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--reuse", nargs=4, metavar=("OLD_GRAPH", "OLD_RECORDS", "OLD_TYPES", "OLD_SHA"))
    args = parser.parse_args()
    previous = None
    if args.reuse:
        graph, records, profile, pin = args.reuse
        previous = (read(Path(graph)), read(Path(records)), read(Path(profile)), pin)
    print(json.dumps(draft(read(args.graph), read(args.records), args.pin, previous),
                     indent=2, ensure_ascii=False, sort_keys=True))
