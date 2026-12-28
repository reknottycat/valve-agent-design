"""Read-only, open-vocabulary relation checks. Never applies a production patch."""
import argparse
from collections import defaultdict, deque
from graphlib import TopologicalSorter
import hashlib
import json
from pathlib import Path


def require(cond, reason):
    if not cond:
        raise ValueError(reason)


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), 'duplicate JSON key')
    return dict(pairs)


def read(path):
    def nonfinite(_):
        raise ValueError('invalid number')
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique, parse_constant=nonfinite)


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                         separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def fields(record, spec):
    require(type(record) is dict and set(record) == set(spec.split()), 'unexpected fields')


def present(value):
    return isinstance(value, str) and value.strip().casefold() not in ('', '-', '?', 'unknown', '待核')


def names(items, allow_empty=False):
    return (type(items) is list and (allow_empty or len(items) > 0) and
            all(present(x) for x in items) and len(items) == len(set(items)))


def check(packet, records):
    """records = custodian-supplied {locator: canonical record}. Never infer release."""
    fields(packet, 'entities predicates claims')
    entities, predicates, claims = (packet[k] for k in ('entities','predicates','claims'))
    for table in (records, entities, predicates, claims):
        require(isinstance(table, dict) and table and all(present(k) for k in table), 'missing index')
    require(all(present(t) for t in entities.values()), 'entity type')
    for p, definition in predicates.items():
        fields(definition, 'subject_type object_type meaning counterexample')
        require(all(present(s) for s in definition.values()), 'incomplete predicate '+p)
        require(definition['meaning'] != definition['counterexample'], 'counterexample '+p)
    incoming = {}
    held = set()
    fingerprints = {}
    for key, c in claims.items():
        spec = 'subject predicate object scope kind status evidence upstream'
        fields(c, spec + (' citation' if isinstance(c,dict) and 'citation' in c else ''))
        s, p, o = (c[k] for k in ('subject','predicate','object'))
        require(all(present(z) for z in [s, p, o, c['scope'], c['kind']]), 'claim '+key)
        require(s != o and s in entities and o in entities and p in predicates, 'endpoints '+key)
        rule = predicates[p]
        require((entities[s], entities[o]) == (rule['subject_type'], rule['object_type']),
                'type/direction '+key)
        require(c['status'] in ['CANDIDATE','HOLD','CONFLICT','WITHDRAWN'], 'promotion forbidden')
        if c['status'] != 'CANDIDATE':
            held.add(key)
        ev = c['evidence']
        require(type(ev) is dict and ev, 'missing evidence '+key)
        if 'citation' in c:
            refs = c['citation']
            require(type(refs) is dict and refs.keys() == ev.keys() and all(
                present(x) for x in refs.values()), 'unbound citation '+key)
        for loc, ref in ev.items():
            require(loc in records and ref == digest(records[loc]), 'missing/changed record '+loc)
        parents = c['upstream']
        require(names(parents, allow_empty=True) and set(parents) <= claims.keys(), 'upstream '+key)
        incoming[key] = sorted(parents)
        fingerprints[key] = digest([c, rule, entities[s], entities[o]])
    ordered = list(TopologicalSorter(incoming).static_order())
    for k in ordered:
        if held.intersection(incoming[k]):
            held.add(k)
    return dict(status='RESEARCH_ONLY', engineering_release=False, needs_semantic_review=sorted(claims),
                blocked_by_status=sorted(held), parents=incoming, fingerprints=fingerprints)


def consumers(version):
    index = defaultdict(set)
    for consumer, parents in version['parents'].items():
        for parent in parents:
            index[parent].add(consumer)
    return {k:sorted(v) for k,v in index.items()}


def walk(downstream, changed):
    """One shortest route in one snapshot, never across versions."""
    paths = {v: [v] for v in sorted(changed)}
    queue = deque(paths)
    while queue:
        v = queue.popleft()
        for u in downstream.get(v, ()):
            if u not in paths:
                paths[u] = paths[v] + [u]
                queue.append(u)
    return paths


def impact(before, after, seeds=()):
    """Structural comparison only. Use compare_fields for causal attribution."""
    old, new = before['fingerprints'], after['fingerprints']
    changed = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
    require(set(seeds) <= old.keys() | new.keys(), 'unknown seed')
    changed.update(seeds)
    paths = {}
    for version in (before,after):
        for key, path in walk(consumers(version),changed & version['parents'].keys()).items():
            if key not in paths or len(path) < len(paths[key]):
                paths[key] = path
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet')
    parser.add_argument('records')
    parser.add_argument('--changed', nargs='*', default=[])
    parser.add_argument('--new', nargs=2, metavar=('PACKET', 'RECORDS'))
    args = parser.parse_args()
    before = check(read(args.packet), read(args.records))
    after = check(*map(read, args.new)) if args.new else before
    print(json.dumps({**after, 'basis':'STRUCTURAL_ONLY', 'review_paths': impact(before, after, args.changed)},
                     indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
