"""Precommit a decision-sensitive question, then expose only selected records.

The analyst and opponent use independent copies. The caller must own and pin
the receipts. No file text, label, formal check, or exit status is an engineering
verdict. Outputs are restricted to staged qualitative research.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_gate as gate
import interface_questions
from research_trace import table, require

CATALOG = "shelf\ttitle\tscope"
MAPPING = "shelf\tref"
PLAN = "id\tref\tsources\tpremise\tinspect\texpect\trival\tif_expected\tif_rival"
RESULT = "id\tfinding\tref\tanchor\treason"
EARLY = ("main.md", "first.tsv", "catalog.tsv", "plan.tsv")
FRESH = ("selected.md", "reading.tsv")
EMPTY = "L999 未调取补充记录。此为流程记录，不能充当观察或反证。\n"
COMPARISON = {"supports", "opposes"}
NO_COMPARISON = {"both", "neither", "unknown", "conflict"}
SHELF = re.compile(r"[a-z]{1,40}")


@dataclass(frozen=True)
class Request:
    label: str
    basis: str
    shelves: tuple[str, ...]
    premise: str
    inspect: str
    expect: str
    rival: str
    if_expected: str
    if_rival: str

    def target(self):
        return gate.TARGET + "\n" + "\t".join((self.label, self.basis, self.premise)) + "\n"


def inventory(text):
    entries = {}
    for key, title, scope in table(text, CATALOG):
        require(SHELF.fullmatch(key) and key != "none" and key not in entries, "BAD_SHELF")
        require(not re.search(r"L[0-9]{2,3}", title + scope), "LATE_KEY_IN_CATALOG")
        entries[key] = (title, scope)
    require(3 <= len(entries) <= 5, "NEED_DISTINCT_SOURCE_GROUPS")
    return entries


def records(text):
    rows = gate.facts(text, "L")
    require("L999" not in rows and list(rows.values()) == [s for s in text.splitlines() if s.strip()],
            "BAD_SEALED_EVIDENCE")
    return rows


def index(catalog, assignment, later):
    """Every record belongs to exactly one source. Never infer a mapping."""
    available = inventory(catalog)
    source = {}
    for shelf, ref in table(assignment, MAPPING):
        require(shelf in available and ref not in source, "BAD_SOURCE_PARTITION")
        source[ref] = shelf
    facts = records(later)
    require(set(source.values()) == set(available) and source.keys() == facts.keys(),
            "INCOMPLETE_SOURCE_PARTITION")
    return facts, source


def normalize(text):
    text = gate.REF.sub("", unicodedata.normalize("NFKC", text))
    return "".join(c for c in text.casefold() if c.isalpha())


def request(data):
    """Check the proposed test against a genuine upstream node of the choice."""
    early = gate.facts(data["main.md"], "E")
    label, basis, chosen, *fields = gate.one_row(data["plan.tsv"], PLAN)
    shelves = () if chosen == "none" else tuple(chosen.split(","))
    allowed = inventory(data["catalog.tsv"])
    require(len(set(shelves)) == len(shelves) <= 2 and set(shelves) <= allowed.keys(), "BAD_REQUEST")
    plan = Request(label, basis, shelves, *fields)
    gate.evaluate("target", {**data, "target.tsv": plan.target()})
    for text in fields:
        gate.qualitative(text, early, set())
        require(len(normalize(text)) >= 2, "EMPTY_PREDICTION")
    require(normalize(plan.expect) != normalize(plan.rival), "IDENTICAL_PREDICTIONS")
    require(normalize(plan.if_expected) != normalize(plan.if_rival), "IDENTICAL_RESPONSES")
    return plan


def select(data, allocation, later):
    plan = request(data)
    facts, links = index(data["catalog.tsv"], allocation, later)
    return "".join(line + "\n" for key, line in facts.items() if links[key] in plan.shelves) or EMPTY


def audit_delivery(prior, delivered, allocation, later):
    """Custodian-only. A signed but overbroad selection must still stop."""
    require(delivered == select(prior, allocation, later).encode(), "MISROUTED_OR_CHANGED_EVIDENCE")
    return {
        "allocation": sha256(allocation.encode()).hexdigest(),
        "all_records": sha256(later.encode()).hexdigest(),
        "delivered": sha256(delivered).hexdigest(),
    }


def observation(data, prior):
    require(set(prior) == set(EARLY) and set(data) == set(EARLY + FRESH)
            and all(data[name] == prior[name] for name in EARLY), "CHANGED_QUESTION_OR_CONTEXT")
    plan = request(prior)
    key, tag, ref, anchor, reason = gate.one_row(data["reading.tsv"], RESULT)
    require(plan.label == key and tag in COMPARISON | NO_COMPARISON, "WRONG_QUESTION_OR_TAG")
    packet = data["selected.md"]
    if not plan.shelves:
        require(packet == EMPTY and (tag, ref, anchor) == ("unknown", "L999", "-"),
                "MISSING_RECORD_IS_NOT_EVIDENCE")
        available = gate.facts(packet, "L")
    else:
        available = records(packet)
        require(ref in available, "OUTSIDE_SELECTION")
        literal = available[ref].split(" ", 1)[1]
        require(anchor == anchor.strip() and anchor in literal and
                len(normalize(anchor)) >= 2, "NO_LITERAL_WITNESS")
        gate.qualitative(anchor, {}, set())
    gate.qualitative(reason, gate.facts(prior["main.md"], "E") | available, set())
    status = "tested" if tag in COMPARISON else "untested"
    challenge = gate.CHALLENGE + "\n" + "\t".join((key, status, ref, reason)) + "\n"
    gate.evaluate("challenge", {**prior, "target.tsv": plan.target(),
                  "later.md": packet, "challenge.tsv": challenge})
    return challenge


def bound(folder, names, receipt=None, digest=None):
    """Reject extra context even when all originally present files still match."""
    if receipt is not None:
        raw = receipt.read_bytes()
        require(sha256(raw).hexdigest() == digest, "BAD_ROUTE_LOCK")
        allowed = {}
        for row in raw.decode("utf-8").splitlines():
            fp, sep, name = row.partition("  ")
            require(sep and re.fullmatch(r"[a-f0-9]{64}", fp) and name not in allowed, "BAD_ROUTE_RECEIPT")
            allowed[name] = fp
        require(set(allowed) == set(names), "UNEXPECTED_ROUTE_CONTEXT")
    result = {}
    for name in names:
        path = folder / name
        require(not path.is_symlink() and path.is_file(), "MISSING_ROUTE_INPUT")
        content = path.read_bytes()
        if receipt is not None:
            require(sha256(content).hexdigest() == allowed[name], "STALE_ROUTE_INPUT")
        result[name] = content.decode("utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--stage", choices=("plan", "read"), required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--review-scope", action="store_true",
                        help="Optional custodian questions about the sealed plan and selected catalogue.")
    for key in ("prior", "current"):
        parser.add_argument("--" + key, type=Path)
        parser.add_argument("--" + key + "-digest")
    args = parser.parse_args()
    notes = []
    try:
        require(not args.review_scope or (args.stage == "plan" and not args.check),
                "SCOPE_REQUIRES_SEALED_PLAN")
        require(not args.check or not (args.prior or args.prior_digest or args.current or args.current_digest),
                "CHECK_WITHOUT_RECEIPTS")
        require(args.check or (args.prior and args.prior_digest), "PIN_PRIOR")
        prior = bound(args.folder, EARLY, args.prior, args.prior_digest)
        if args.stage == "plan":
            require(not (args.current or args.current_digest), "EARLY_ONLY")
            require(not any((args.folder / f).exists() for f in (*FRESH, "later.md", "allocation.tsv")),
                    "FUTURE_VISIBLE")
            plan = request(prior)
            if args.review_scope:
                notes = interface_questions.scope(plan, inventory(prior["catalog.tsv"]))
        else:
            require(args.check or (args.current and args.current_digest), "PIN_CURRENT")
            data = bound(args.folder, EARLY + FRESH, args.current, args.current_digest)
            observation(data, prior)
    except (OSError, ValueError) as error:
        print("BLOCKED", error, file=sys.stderr)
        return 2
    print("FORMAT_ONLY. HOLD." if args.check else
          "TRACE_ONLY. NO_SEMANTIC_VERDICT. INDEPENDENT_REVIEW_REQUIRED. PRODUCT HOLD.")
    for note in notes:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
