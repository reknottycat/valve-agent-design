"""Validate a handoff and keep evidence lookup distinct from a field change."""
from candidate import check, consumers, names, require, walk
from handoff import prepare


def snapshot(proposal, records, pin, subjects):
    packet = prepare(proposal, records, pin)
    checked = check(packet, records)
    claims = packet['claims']
    reviews = {k: c['subject'] for k, c in claims.items() if c['kind'] == 'review'}
    require(names(subjects) and len(reviews) == len(subjects) and
            set(reviews.values()) == set(subjects), 'review coverage')
    require(all(claims[k]['status'] == 'HOLD' and claims[k]['upstream'] for k in reviews),
            'review requires HOLD and explicit dependencies')
    for key, item in claims.items():
        if item['kind'] == 'input':
            require(not item['upstream'] and len(item['evidence']) == 1, 'non-atomic input '+key)
        if item['kind'] == 'derived':
            require(item['upstream'], 'derived without upstream '+key)
    return dict(graph=packet, children=consumers(checked), reviews=reviews)


def paths_from(view, seeds, reached=None):
    if not seeds:
        return {}
    # Never join edges from two versions into one explanatory path.
    routes = walk(view['children'], seeds)
    if reached is not None:
        reached.update(routes)
    return {s: routes[k] for k, s in sorted(view['reviews'].items()) if k in routes}


def inspect_graph(proposal, records, pin, subjects, changes):
    view = snapshot(proposal, records, pin, subjects)
    claims, reviews = view['graph']['claims'], view['reviews']
    results = {}
    for loc in changes:
        require(loc in records, 'unregistered change')
        roots = sorted(k for k,c in claims.items() if k not in reviews and loc in c['evidence'])
        paths = paths_from(view, roots)
        # A shared record or a citation on a computed result does not
        # identify which input triggered review.
        ambiguous = bool(paths) and (len(roots) != 1 or claims[roots[0]]['kind'] == 'derived')
        results[loc] = dict(seeds=roots, paths={} if ambiguous else paths,
                            candidate_subjects=sorted(paths), needs_attribute=ambiguous,
                            observed=bool(roots))
    return dict(engineering_release=False, size=len(claims), reviews=reviews, changes=results)
