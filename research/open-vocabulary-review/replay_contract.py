"""Domain-independent, read-only consumer of a candidate graph."""
from candidate import check, impact, require
from handoff import prepare


def inspect_graph(proposal, records, pin, subjects, changes):
    packet = prepare(proposal, records, pin)
    checked = check(packet, records)
    claims = packet['claims']
    reviews = {k: c['subject'] for k, c in claims.items() if c['kind'] == 'review'}
    require(len(reviews) == len(subjects) and set(reviews.values()) == set(subjects),
            'review coverage')
    require(all(claims[k]['status'] == 'HOLD' and claims[k]['upstream'] for k in reviews),
            'review requires HOLD and explicit dependencies')
    results = {}
    for loc in changes:
        require(loc in records, 'unregistered change')
        roots = sorted(k for k, c in claims.items() if k not in reviews and loc in c['evidence'])
        paths = impact(checked, checked, roots)
        affected = {s:paths[k] for k,s in sorted(reviews.items()) if k in paths}
        results[loc] = dict(seeds=roots, paths=affected, observed=bool(roots))
    return dict(engineering_release=False, size=len(claims), reviews=reviews, changes=results)
