"""Compare stable input slots, not arbitrary paths from a shared source."""
import re

from candidate import digest, require
from replay_contract import paths_from, snapshot


def _fact(view, key):
    c = view['graph']['claims'].get(key)
    if not c:
        return None
    return dict(subject=c['subject'], attribute=c['predicate'], value=c['object'],
                scope=c['scope'], status=c['status'], evidence=sorted(c['evidence']))


def _signature(view, c):
    graph = view['graph']
    return (c['subject'], c['predicate'], c['kind'], graph['predicates'][c['predicate']],
            graph['entities'][c['subject']], graph['entities'][c['object']])


def _routes(old, new, key, reached=None):
    def one(view):
        return paths_from(view, [key], reached) if key in view['graph']['claims'] else {}
    return {'before': one(old), 'after': one(new)}


def _pending(old, new, key, why):
    paths = _routes(old, new, key)
    item = dict(claim=key, reason=why, candidates=sorted(set(paths['before']) |
                set(paths['after'])), paths=paths)
    if why == 'SCOPE_REVIEW':
        item['before_scope'] = old['graph']['claims'][key]['scope']
        item['after_scope'] = new['graph']['claims'][key]['scope']
    return item


def _text_edits(before, after):
    # This is only a display index. Give irregular edits their full text.
    a, b = (re.findall(r'\d+|[A-Za-z]+|.', text, re.S) for text in (before, after))
    if len(a) != len(b):
        return ((before, after),)
    return tuple(dict.fromkeys((x,y) for x,y in zip(a,b) if x != y))


def _scope_groups(pending, before, after, results=None):
    """Index similar edits by source, retaining each unresolved claim and path."""
    groups = {}
    for event in pending:
        if event['reason'] != 'SCOPE_REVIEW':
            continue
        key = event['claim']
        sources = tuple(sorted(before[key]['evidence']))
        edits = _text_edits(before[key]['scope'], after[key]['scope'])
        changed = before[key]['object'] != after[key]['object']
        if results is not None:
            same = results.get(key, {}).get('equal')
            changed = not same if type(same) is bool else None
        group = groups.setdefault((sources,edits,changed),dict(evidence=list(sources),
            edits=[dict(before=x,after=y) for x,y in edits], value_changed=changed,
            claims=[], candidates=[]))
        group['claims'].append(key)
        group['candidates'] = sorted(set(group['candidates']).union(event['candidates']))
    return list(groups.values())


def compare_fields(old_records, old_graph, old_pin, new_records, new_graph, new_pin, subjects,
                   *, semantics=None):
    """Find all changed leaf values; identify each cause separately in each version.

    Stable claim IDs are the cross-version join key. A fact's object identifies its
    value including the unit in legacy mode. Pinned annotations enable typed comparisons. A reviewed scope, source binding or vocabulary may
    itself need inspection but is never guessed to be a physical value change.
    """
    old = snapshot(old_graph, old_records, old_pin, subjects)
    new = snapshot(new_graph, new_records, new_pin, subjects)
    semantic_results = {}
    if semantics is not None:
        from semantic_inputs import compare_slot, load_slots
        (profile_a, pin_a), (profile_b, pin_b) = semantics
        left = load_slots(profile_a, old_graph, old_pin, pin_a)
        right = load_slots(profile_b, new_graph, new_pin, pin_b)
    before, after = (v['graph']['claims'] for v in (old,new))
    require(old['reviews'] == new['reviews'], 'review identity changed')
    source_changes = sorted(k for k in old_records.keys() | new_records.keys()
                            if k not in old_records or k not in new_records
                            or digest(old_records[k]) != digest(new_records[k]))
    changes, reasons, pending, provenance = {}, {}, [], []
    citations = {}
    downstream_edits, reached, accounted = [], set(), set()
    for key in sorted(before.keys() | after.keys()):
        a, b = before.get(key), after.get(key)
        if not a or not b:
            pending.append(_pending(old,new,key,'ADDED_OR_MISSING'))
            continue
        if a.get('citation') != b.get('citation'):
            citations[key] = dict(before=a.get('citation'), after=b.get('citation'))
        if _signature(old,a) != _signature(new,b):
            pending.append(_pending(old,new,key,'IDENTITY_OR_DEFINITION'))
            continue
        if set(a['upstream']) != set(b['upstream']):
            pending.append(_pending(old,new,key,'DEPENDENCIES_CHANGED'))
            continue
        moved = a['evidence'].keys() != b['evidence'].keys()
        if moved or a['scope'] != b['scope']:
            provenance.append(key)
        if a['upstream']:
            # An upstream value delta can explain a new result, but cannot
            # resolve a conflict or justify switching evidence.
            if moved:
                pending.append(_pending(old,new,key,'SOURCE_BINDING_CHANGED'))
            if a['status'] != b['status']:
                pending.append(_pending(old,new,key,'STATUS_CHANGED'))
            separate_scope = 'citation' in a or 'citation' in b
            if separate_scope and a['scope'] != b['scope']:
                pending.append(_pending(old,new,key,'SCOPE_REVIEW'))
            if a['object'] != b['object'] or (not separate_scope and a['scope'] != b['scope']):
                downstream_edits.append(key)
            continue
        if moved:
            pending.append(_pending(old,new,key,'SOURCE_BINDING_CHANGED'))
            continue
        # Old proposals mix conditions and locators. A simultaneous value
        # change does not make an unexplained qualifier safe to ignore.
        if a['scope'] != b['scope']:
            pending.append(_pending(old,new,key,'SCOPE_REVIEW'))
        if a['status'] != b['status']:
            if b['status']=='WITHDRAWN':
                event='WITHDRAWN'
            else:
                pending.append(_pending(old,new,key,'STATUS_CHANGED'))
                continue
        elif semantics is not None and a['kind'] == 'input':
            if b['status'] != 'CANDIDATE':
                pending.append(_pending(old,new,key,'UNRESOLVED_INPUT'))
                continue
            result = compare_slot(old, new, left, right, key)
            if result is None:
                if a['object'] == b['object']:
                    continue
                event = 'VALUE_CHANGED'
            else:
                semantic_results[key] = result
                if result['equal'] == 'UNKNOWN':
                    pending.append(_pending(old,new,key,'SEMANTICS_UNKNOWN'))
                    continue
                if result.get('point_changed') == 'UNKNOWN':
                    pending.append(_pending(old,new,key,'POINT_UNKNOWN'))
                if result['equal']:
                    continue
                if a == b:
                    pending.append(_pending(old,new,key,'ANNOTATION_ONLY'))
                event = 'CONDITION_CHANGED' if result['kind'] == 'condition' else 'VALUE_CHANGED'
        elif a['object'] != b['object']:
            if b['status']!='CANDIDATE':
                pending.append(_pending(old,new,key,'UNRESOLVED_INPUT'))
                continue
            event='VALUE_CHANGED'
        else:
            continue
        paths = _routes(old,new,key,reached)
        changes[key] = dict(event=event, before=_fact(old,key), after=_fact(new,key), paths=paths)
        accounted.update(a['evidence'])
        for version in paths.values():
            for job in version:
                reasons.setdefault(job,set()).add(key)

    # Changed outputs are observations, not explanations of themselves.
    for key in downstream_edits:
        if key not in reached:
            pending.append(_pending(old,new,key,'OUTPUT_WITHOUT_CHANGED_INPUT'))
    unresolved_sources = sorted(set(source_changes)-accounted)
    for loc in unresolved_sources:
        jobs = set()
        for v in (old,new):
            roots = [k for k,c in v['graph']['claims'].items() if loc in c['evidence']]
            jobs.update(paths_from(v,roots))
        pending.append(dict(record=loc,reason='SOURCE_WITHOUT_FIELD_DIFF',candidates=sorted(jobs)))
    candidates = {job for item in pending for job in item['candidates']}
    groups = _scope_groups(pending, before, after, semantic_results if semantics is not None else None)
    report = dict(status='RESEARCH_ONLY', engineering_release=False, source_changes=source_changes,
                before_pin=old_pin, after_pin=new_pin, graph_digests=[digest(old_graph),digest(new_graph)],
                field_changes=changes, reasons={k:sorted(v) for k,v in sorted(reasons.items())},
                review_subjects=sorted(reasons), provenance_or_scope=provenance,
                pending_only_subjects=sorted(candidates - reasons.keys()),
                citation_changes=citations, scope_groups=groups,
                pending=pending, requires_review=bool(pending))
    if semantics is not None:
        report.update(semantic_pins=[pin_a, pin_b], semantic_results=semantic_results)
    return report
