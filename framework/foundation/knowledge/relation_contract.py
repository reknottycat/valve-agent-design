"""Versioned project predicates. The existing knowledge ledger owns their lifecycle."""
import re

DELTA = "rd-foundation-knowledge-delta/0.2"
STORE = "rd-foundation-knowledge-store/0.2"
PATCH = "ontology-patch/2"
BUILTINS = ("IS_A", "PART_OF", "MAPS_TO", "APPLIES_TO", "DEPENDS_ON")
TRIPLE = ("subject", "predicate", "object")
RESERVED = "predicate."
META = "ontology.predicate"


def require(ok, code):
    if not ok:
        raise ValueError(code)


def valid_text(value):
    return (isinstance(value, str) and value == value.strip()
            and value.casefold() not in ("", "unknown", "-", "?", "待核"))


def validate_term(key, term, key_pattern):
    require(isinstance(term, dict) and isinstance(key, str) and key_pattern.fullmatch(key),
            "BAD_ONTOLOGY")
    common = {"kind", "subject_type", "object_type"}
    for field in common:
        require(valid_text(term.get(field)), "BAD_ONTOLOGY_TYPE")
    if term["kind"] == "definition":
        require(set(term) == common | {"meaning", "counterexample"} and key.startswith(RESERVED),
                "BAD_PREDICATE_DEFINITION")
        a, b = term["meaning"], term["counterexample"]
        require(valid_text(a) and valid_text(b) and a.casefold() != b.casefold(),
                "BAD_PREDICATE_EXAMPLE")
        return
    require(term["kind"] == "assertion" and not key.startswith(RESERVED)
            and set(term) == common | set(TRIPLE) | {"definition_ref"}, "BAD_ASSERTION")
    require(all(isinstance(term[k], str) and key_pattern.fullmatch(term[k]) for k in TRIPLE)
            and term["subject"] != term["object"] and term["predicate"].startswith(RESERVED),
            "BAD_ASSERTION_IDS")
    ref = term["definition_ref"]
    require(isinstance(ref, dict) and set(ref) == {"version", "digest"}
            and type(ref["version"]) is int and ref["version"] > 0
            and isinstance(ref["digest"], str) and re.fullmatch("[0-9a-f]{64}", ref["digest"]),
            "BAD_DEFINITION_REF")


def bindings(term):
    return ((term[k], term[k + "_type"]) for k in ("subject", "object"))


def check_change(item, change, entities, state):
    key = item["canonical_key"]
    term = item.get("ontology")
    old = state["items"].get(key, {}).get("ontology")
    if old:
        require(term and term["kind"] == old["kind"], "PATCH_ONTOLOGY_DOWNGRADE")
    if term is None:
        require(change["predicate"] in BUILTINS, "PATCH_RELATION")
        return
    triple = tuple(change[k] for k in TRIPLE)
    withdrawal = change["op"] == "WITHDRAW"
    if withdrawal:
        require(old and old == term, "PATCH_WITHDRAW_SEMANTICS")
    if term["kind"] == "definition":
        require(triple == (key, "IS_A", META) and entities[key] == "Predicate"
                and entities[META] == "Class", "PATCH_DEFINITION_TARGET")
        return
    require(triple == tuple(term[k] for k in TRIPLE), "PATCH_ASSERTION_TARGET")
    require(all(entities[k] == t for k, t in bindings(term)), "PATCH_ENTITY_TYPE")
    if withdrawal:
        return
    name = term["predicate"]
    definition = state["items"].get(name, {}).get("ontology", {})
    require(definition.get("kind") == "definition", "PATCH_UNREGISTERED_PREDICATE")
    require(all(definition[k] == term[k] for k in ("subject_type", "object_type")),
            "PATCH_PREDICATE_DIRECTION")
    require(change["depends_on"].get(name) == term["definition_ref"], "PATCH_DEFINITION_REF")


def check_entity_types(state, items, changes, blocked):
    """A live entity has one declared type across all usable typed assertions."""
    types = {}

    def add(term):
        if term and term["kind"] == "assertion":
            for key, typ in bindings(term):
                require(types.setdefault(key, typ) == typ, "PATCH_TYPE_CONFLICT")

    for key, record in state["items"].items():
        if key not in changes and key not in blocked:
            add(record.get("ontology"))
    for item in items:
        if changes[item["canonical_key"]]["op"] != "WITHDRAW":
            add(item.get("ontology"))
