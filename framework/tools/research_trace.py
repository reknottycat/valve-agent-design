"""Audit a staged engineering investigation without loading a known failure graph.

The analyst chooses the nodes, dependencies and options. Reopen downstream work
when an independent challenge or a changed premise invalidates earlier evidence.
This checks traceability, not truth. No numerical ports or product approvals.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import sys

FIRST = "id\tkind\tneeds\tanchor\tclaim"
CHALLENGE = "arm\tid\tanchor\tobjection"
UPDATE = "id\taction\tanchor\treason"
KINDS = {"base", "risk", "link", "check", "option", "pick"}
ACTIONS = {"keep", "verify", "change", "drop", "open"}
ID = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")
FILES = ("main.md", "first.tsv", "later.md", "challenge.tsv", "update.tsv")
STAGES = {"first": 2, "impact": 4, "update": 5}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read_files(folder, manifest, stage):
    """The independent custodian supplies the SHA256 list, never the author."""
    expected = {}
    for row in manifest.read_text(encoding="utf-8").splitlines():
        digest, sep, name = row.partition("  ")
        require(sep and re.fullmatch("[0-9a-f]{64}", digest) and name not in expected,
                "INVALID_MANIFEST")
        expected[name] = digest
    sources = {}
    for name in FILES[:STAGES[stage]]:
        raw = (folder / name).read_bytes()
        require(sha256(raw).hexdigest() == expected.get(name), "STALE_OR_MISSING " + name)
        sources[name] = raw.decode("utf-8")
    if "readings.tsv" in expected:
        require(stage!="first","PREMATURE_OBSERVATION")
        for name in ("trials.tsv","tasks.tsv","readings.tsv"):
            require(sha256((folder/name).read_bytes()).hexdigest()==expected.get(name),
                    "STALE_OR_MISSING "+name)
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from decision_review import review
        roots=set()
        review(folder.parent,stage,roots=roots,case=folder)
        sources["_observation_roots"]=roots
    if "assumptions.sha256" in expected:
        # Never consume unsealed claims, even if the independent packet was
        # omitted entirely. The original first-only replay never reads later files.
        for name in ("assumptions.sha256","conditions.tsv","tasks.tsv","trials.tsv",
                     *(("assessment.tsv","usage.tsv","readings.tsv") if stage!="first" else ())):
            path=folder/name
            require(not path.is_symlink() and path.is_file()==(name in expected)
                    and (name not in expected or sha256(path.read_bytes()).hexdigest()==expected[name]),
                    "STALE_OR_MISSING "+name)
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from assumption_audit import compare
        _,assumptions,_=compare(folder,stage)
        sources.setdefault("_observation_roots",set()).update(assumptions)
    return sources


def table(text, header):
    lines = text.splitlines()
    require(len(lines) > 1 and lines[0] == header, "BAD_HEADER_OR_EMPTY")
    for pos, line in enumerate(lines[1:], 2):
        columns = line.split("\t")
        require(len(columns) == len(header.split("\t")) and all(c.strip() for c in columns),
                "BAD_ROW " + str(pos))
        yield columns


def cited(fragment, *sources):
    """Require one literal span with intact word boundaries, not a claim of truth."""
    fragment = fragment.strip()
    if len("".join(fragment.split())) < 4 or not any(c.isalnum() for c in fragment):
        return False
    pattern = (r"(?<!\w)" if re.match(r"\w", fragment[0]) else "") + re.escape(fragment)
    if re.match(r"\w", fragment[-1]):
        pattern += r"(?!\w)"
    match = re.compile(pattern)
    return sum(1 for doc in sources for _ in match.finditer(doc)) == 1


def initial(raw, main):
    nodes, ancestors = {}, {}
    for key, kind, needs, anchor, _ in table(raw, FIRST):
        require(ID.fullmatch(key) and key not in nodes and kind in KINDS, "BAD_NODE " + key)
        parents = [] if needs == "-" else needs.split(",")
        require(len(set(parents)) == len(parents) and all(x in nodes for x in parents),
                "BAD_DEPENDENCY " + key)
        require((anchor == "-" and parents) or cited(anchor, main), "NO_INITIAL_ANCHOR " + key)
        nodes[key] = (kind, parents)
        ancestors[key] = set(parents).union(*(ancestors[x] for x in parents))
    roles = {k: {i for i, (kind, _) in nodes.items() if kind == k} for k in KINDS}
    require(len(nodes) <= 40 and all(roles.values()) and len(roles["base"]) == 1
            and len(roles["pick"]) == 1 and len(roles["option"]) >= 2, "INCOMPLETE_STRUCTURE")
    pick = next(iter(roles["pick"]))
    require(roles["option"] <= ancestors[pick], "MISSING_COMPARISON")
    return nodes


def objections(raw, arm, nodes, later):
    targets = []
    for who, key, anchor, _ in table(raw, CHALLENGE):
        if who == arm:
            require(key in nodes and cited(anchor, later), "BAD_CHALLENGE " + key)
            targets.append(key)
    require(1 <= len(targets) <= 3, "MISSING_OR_EXCESS_CHALLENGES")
    return set(targets)


def decisions(raw, nodes, main, later):
    actions, new_evidence = {}, False
    for key, action, anchor, _ in table(raw, UPDATE):
        require(key in nodes and key not in actions and action in ACTIONS, "BAD_ACTION " + key)
        require(anchor == "-" or cited(anchor, main, later), "NO_UPDATE_ANCHOR " + key)
        new_evidence |= cited(anchor, later)
        actions[key] = action
    require(list(actions) == list(nodes) and new_evidence, "INCOMPLETE_REVIEW")
    return actions


def impacts(nodes, targets, actions):
    """Retain all upstream causes in a DAG, including converging paths.

    A reopened item is a review obligation, never a prediction of failure.
    A changed or withdrawn item can also invalidate a previously separate branch.
    """
    roots, rows = {}, []
    for key, (kind, parents) in nodes.items():
        action = actions.get(key, "-")
        causes = set().union(*(roots[p] for p in parents))
        if key in targets or action in {"change", "open", "drop"}:
            causes.add(key)
        roots[key] = causes
        if causes and action == "keep":
            audit = "STALE_KEEP"
        elif causes:
            audit = "REOPEN"
        else:
            audit = "UNCHALLENGED"
        rows.append((key, kind, ",".join(parents) or "-", ",".join(sorted(causes)) or "-",
                     action, audit))
    return rows


def replay(sources, arm):
    main = sources["main.md"]
    nodes = initial(sources["first.tsv"], main)
    targets, actions = set(), {}
    if "challenge.tsv" in sources:
        targets = objections(sources["challenge.tsv"], arm, nodes, sources["later.md"])
        targets.update(sources.get("_observation_roots",()))
    if "update.tsv" in sources:
        actions = decisions(sources["update.tsv"], nodes, main, sources["later.md"])
    return impacts(nodes, targets, actions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--arm", required=True)
    args = parser.parse_args()
    try:
        sources = read_files(args.folder, args.manifest, args.stage)
        rows = replay(sources, args.arm)
    except (OSError, ValueError) as exc:
        print("BLOCKED", exc, file=sys.stderr)
        return 2
    print("id\tkind\tneeds\treopen_roots\taction\taudit")
    for row in rows:
        print(*row, sep="\t")
    print("RESEARCH ONLY. Semantic review required. Product HOLD.", file=sys.stderr)
    return int(any(row[-1] == "STALE_KEEP" for row in rows))


if __name__ == "__main__":
    sys.exit(main())
