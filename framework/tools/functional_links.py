"""Change impact on process successors and cross-part functions. Read-only, never release."""
from collections import defaultdict
from pathlib import Path
import csv
import io
import hashlib

import revision_links as refs

PLAN = 'functional-plan.tsv'
REVIEW = 'functional-reviews.tsv'
PIN = 'functional-links.tsv'
IMPACT = 'functional-impact.tsv'
HEADER = 'revision configuration before before_sha256 after after_sha256 groups groups_sha256 changed choices'
GROUP = '组合 工序 改变后核什么 依据'
RESULT = 'plan_sha256 revision configuration change group members disposition evidence sha256 finding'
OUT = 'revision configuration change group hits peers members check basis disposition evidence parts drawings exports'
DRAW = 'functional-drawings.tsv'
DRAW_FIELDS = 'revision configuration part prior_model_sha256 model_sha256 drawing drawing_sha256 export export_sha256 proof'

OP = {'工序键', '件', '前序', '依赖'}


def need(cond, why):
    if not cond:
        raise ValueError('FUNCTIONAL_LINKS ' + why + ' HOLD NO_TRANSFER')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rows(data, fields):
    try:
        return refs.table(data, fields)
    except ValueError as exc:
        raise ValueError('FUNCTIONAL_LINKS MALFORMED ' + fields) from exc


def operations(data):
    # Existing route tables may have more columns. Compare all of them, by header.
    header = next(csv.reader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t'))
    need(len(header) == len(set(header)) and OP <= set(header), 'OPERATION_HEADER')
    result = {}
    for row in rows(data, ' '.join(header)):
        key = row['工序键']
        need(key not in result and len(key.split()) == 1 and key != '起点', 'BAD_KEY ' + key)
        result[key] = row
    return result


def edges(cards, choices):
    selected = {}
    for item in ([] if choices == 'none' else choices.split()):
        target, eq, source = item.partition('=')
        need(eq and target not in selected and source, 'AMBIGUOUS_CHOICE ' + item)
        selected[target] = source
    children, complete = defaultdict(set), defaultdict(set)
    pending = set()
    for key, row in cards.items():
        prev = [] if row['前序'] == '起点' else row['前序'].split(' / ')
        need(len(set(prev)) == len(prev) and all(k in cards for k in prev), 'BAD_PREDECESSOR ' + key)
        for parent in prev:
            complete[parent].add(key)
        if row['依赖'] == '二选一':
            pick = selected.pop(key, None)
            need(len(prev) == 2 and pick in [*prev, 'pending'], 'NEED_CHOICE ' + key)
            if pick == 'pending':
                pending.add(key)
            else:
                prev = [pick]
        else:
            need(row['依赖'] == '全部', 'UNKNOWN_DEPENDENCY ' + key)
        for parent in prev:
            children[parent].add(key)
    need(not selected, 'UNKNOWN_CHOICE')
    # A cycle hidden in a currently inactive option must not become valid later.
    degree = dict.fromkeys(cards, 0)
    for targets in complete.values():
        for target in targets:
            degree[target] += 1
    todo = [k for k in cards if not degree[k]]
    while todo:
        for k in complete[todo.pop()]:
            degree[k] -= 1
            if not degree[k]:
                todo.append(k)
    need(not any(degree.values()), 'CYCLE')
    return children, pending


def drawing_map(base, read, p, cards, root, pins):
    """Join the independently frozen part register to the native view and export observations."""
    read(refs.PLAN)
    observations = read(refs.REFS)
    refs.audit(base, p['revision'], root=root, pins=pins)
    current = p['configuration']
    edges = defaultdict(set)
    used = set()
    for r in rows(observations, refs.REF_FIELDS):
        need(r['configuration'] == current, 'SPLIT_CONFIGURATION_FIRST')
        edge = (r['parent'], r['relation'], r['child'])
        edges[edge].add((r['parent_sha256'], r['child_sha256']))
        if r['relation'] == 'instance':
            used.add((r['child'], r['child_sha256']))
    expected = {r['件'] for r in cards.values()}
    mapped, prior, current_parts, uncertain = defaultdict(set), {}, {}, set()
    for r in rows(read(DRAW), DRAW_FIELDS):
        part, dr, pdf = r['part'], r['drawing'], r['export']
        need(r['configuration'] == current and r['revision'] == p['revision'], 'DRAWING_SCOPE')
        previous, model, drawing, exported = (r[k+'_sha256'] for k in ('prior_model','model','drawing','export'))
        need(refs.SHA.fullmatch(previous) and prior.setdefault(part, previous) == previous and
             current_parts.setdefault(part,model) == model and (dr,pdf) not in mapped.get(part,()),
             'AMBIGUOUS_DRAWING ' + part)
        need((part,model) in used and r['proof'] in ('resolved','archived','missing'), 'NOT_IN_ASSEMBLY ' + part)
        if r['proof'] != 'resolved':
            uncertain.add(part)
        if r['proof'] == 'missing':
            need(all(x == 'missing' for x in (dr,drawing,pdf,exported)) and part not in mapped, 'BAD_MISSING_ROW')
            mapped[part].add((dr,pdf))
            continue
        need(('missing','missing') not in mapped[part] and edges[dr,'view',part] == {(drawing,model)}
             and edges[pdf,'derived',dr] == {(exported,drawing)}, 'DRAWING_MISMATCH ' + part + '/' + dr)
        mapped[part].add((dr,pdf))
    need(expected <= set(mapped), 'DRAWING_COVERAGE ' + ','.join(sorted(expected-set(mapped))))
    for dr, kind, part in list(edges):
        if kind == 'view' and part in expected:
            need(dr in {d for d,_ in mapped[part]}, 'UNREGISTERED_VIEW ' + dr)
        if kind == 'derived':
            for entries in mapped.values():
                if part in {d for d,_ in entries}:
                    need((part,dr) in entries, 'UNREGISTERED_EXPORT ' + dr)
    # Carry assembly drawings and their derived pages, without pulling in unrelated parts.
    parents = defaultdict(set)
    for par, role, child in edges:
        if role == 'instance':
            parents[child].add(par)
    for part in expected:
        todo, visited = [part], set()
        while todo:
            for parent in parents[todo.pop()] - visited:
                visited.add(parent)
                todo.append(parent)
        for dr, role, target in edges:
            if role == 'view' and target in visited:
                exports = {x for x, rel, y in edges if rel == 'derived' and y == dr}
                mapped[part].update((dr, x) for x in (exports or {'missing'}))
                if not exports:
                    uncertain.add(part)
    return mapped, {k for k in prior if prior[k] != current_parts[k]}, uncertain


def impact(base, revision=None, *, pins=None, bom=None, root=None):
    base = base.resolve()
    bound = {}

    def read(name, expected=None):
        raw = refs.file(base, name).read_bytes()
        h = digest(raw)
        need(expected is None or h == expected, 'SOURCE_CHANGED ' + name)
        need(name not in bound or h == bound[name], 'CHANGED_DURING_READ ' + name)
        if pins is not None:
            need(name in pins and pins[name]['SHA256'] == h, 'UNBOUND ' + name)
        bound[name] = h
        return raw

    raw_plan = read(PLAN)
    linked = raw_plan.decode('utf-8-sig').splitlines()[0].endswith('\tdrawings_sha256')
    plans = rows(raw_plan, HEADER + (' drawings_sha256' if linked else ''))
    if any((base/x).exists() for x in (refs.PLAN,refs.REFS,DRAW)) or pins is not None and DRAW in pins:
        need(linked, 'NEED_DRAWING_REGISTER')
    need(len(plans) == 1, 'ONE_CONFIGURATION_PER_PLAN')
    p = plans[0]
    rev, cfg = p['revision'], p['configuration']
    need(revision is None or rev == revision, 'WRONG_REVISION')
    before, after, groups = [read(p[k], p[k+'_sha256']) for k in ('before','after','groups')]
    old, cards = operations(before), operations(after)
    need(set(old) == set(cards) and all(cards[k]['件'] == old[k]['件'] for k in cards),
         'REBASE_REQUIRED operation identities')
    if bom is not None:
        need({r['件'] for r in cards.values()} == set(bom), 'BOM_SCOPE')
    changed = [] if p['changed'] == 'auto' else p['changed'].split()
    need(len(changed) == len(set(changed)) and set(changed) <= cards.keys(), 'BAD_CHANGE')
    seeds = set(changed) | {k for k in cards if old[k] != cards[k]}
    mapped, uncertain = {}, set()
    if linked:
        read(DRAW, p['drawings_sha256'])
        mapped, replacements, uncertain = drawing_map(base, read, p, cards, root, pins)
        seeds.update(k for k,v in cards.items() if v['件'] in replacements)
    need(seeds, 'NO_IDENTIFIED_CHANGE')
    children, pending = edges(cards, p['choices'])
    # A removed dependency must not make a formerly affected consumer disappear.
    for k, followers in edges(old, p['choices'])[0].items():
        children[k].update(followers)
    graph = {}
    for row in rows(groups, GROUP):
        label = row['组合']
        members = row['工序'].split()
        need(label not in graph and label not in ('SEQUENCE','CHOICE','DRAW')
             and len(members) == len(set(members)) and set(members) <= cards.keys()
             and len({cards[k]['件'] for k in members}) >= 2, 'BAD_GROUP ' + label)
        graph[label] = (set(members), row['改变后核什么'], row['依据'])
    checks = {}
    for seed in sorted(seeds):
        reached, todo = {seed}, [seed]
        while todo:
            for target in children[todo.pop()] - reached:
                reached.add(target)
                todo.append(target)
        checks[seed, 'SEQUENCE'] = (reached, '复核变更点和顺序后续', p['after'])
        affected = set(reached)
        # A peer is a review target, not an observed change. No recursive flood.
        for name, group in graph.items():
            if reached & group[0]:
                checks[seed, name] = group
                affected.update(group[0])
        unproven = {k for k in affected if cards[k]['件'] in uncertain}
        if unproven:
            checks[seed, 'DRAW'] = (unproven, '缺原生图或同摘要引用实证，先核原件', DRAW)
        if affected & pending:
            checks[seed, 'CHOICE'] = (affected & pending, '路线未定，分支不得合并采信', p['after'])
    findings = {}
    if (base/REVIEW).exists() or (pins is not None and REVIEW in pins):
        for r in rows(read(REVIEW), RESULT):
            key = r['change'], r['group']
            need(r['plan_sha256'] == bound[PLAN] and (r['revision'],r['configuration']) == (rev,cfg)
                 and key in checks and key not in findings, 'STALE_OR_EXTRA_RESULT ' + repr(key))
            need(r['members'] == ' '.join(sorted(checks[key][0])), 'MEMBER_COVERAGE ' + repr(key))
            need(r['disposition'] in ('recheck','blocked','reviewed') and
                 not (r['group'] in ('CHOICE','DRAW') and r['disposition']=='reviewed'), 'BAD_DISPOSITION')
            need(r['evidence'] not in (PLAN, REVIEW, p['before'],p['after'],p['groups']) and
                 r['sha256'] not in (bound[PLAN],bound[REVIEW],*[p[t+'_sha256'] for t in ('before','after','groups')]),
                 'CIRCULAR_EVIDENCE')
            evidence = read(r['evidence'], r['sha256'])
            if r['disposition'] == 'reviewed':
                # An attachment hash alone cannot establish even documentary coverage.
                note = evidence.decode('utf-8-sig')
                need(any(all(value in line.split('\t') for value in
                             (r['change'],r['group'],r['members'],r['finding'],r['plan_sha256']))
                         for line in note.splitlines()), 'NO_EVIDENCE_ANCHOR ' + repr(key))
            findings[key] = r
    out = io.StringIO()
    writer = csv.writer(out, delimiter='\t', lineterminator='\n')
    writer.writerow(OUT.split())
    show = lambda s: ' '.join(sorted(s)) or 'none'
    for (seed, label), (members, check, basis) in checks.items():
        reached = checks[seed,'SEQUENCE'][0]
        r = findings.get((seed,label), {})
        parts = {cards[x]['件'] for x in members}
        views = {pair for part in parts for pair in mapped.get(part,())}
        writer.writerow([rev,cfg,seed,label,show(reached & members),show(members - reached),
                         show(members),check,basis,r.get('disposition','missing'),r.get('evidence','none'),
                         show(parts),show({d for d,_ in views}),show({x for _,x in views})])
    need(all(refs.sha(refs.file(base,k)) == h for k,h in bound.items()), 'CHANGED_DURING_READ')
    return out.getvalue(), bound, p


def gaps(text):
    return [r['change'] + '/' + r['group'] for r in rows(text.encode(), OUT)
            if r['disposition'] != 'reviewed']


def intake(inputs, previous=None, binding=None):
    sources = set()
    maps = set()
    for p in inputs:
        if p.suffix.lower() in ('.pdf','.dwg','.dxf','.step','.stp'):
            for d in (p.parent, p.parent.parent):
                if (d/PLAN).is_file() and (d/refs.REFS).is_file():
                    # Notice controlled exports without attaching unrelated reports.
                    observed = rows(refs.file(d.resolve(),refs.REFS).read_bytes(),refs.REF_FIELDS)
                    if any((d/r[side+'_file']).resolve()==p.resolve() for r in observed
                           for side in ('parent','child')):
                        maps.add(d.resolve())
        if p.name in (PLAN, REVIEW, DRAW):
            need(not p.is_symlink(), 'SYMLINK')
            maps.add(p.parent.resolve())
        elif p.suffix.lower() in ('.tsv','.csv'):
            with p.open('rb') as f:
                cols = set(f.readline().decode('utf-8-sig').strip().split('\t'))
            if OP <= cols or set(GROUP.split()) <= cols:
                sources.add(p)
    maps.update(p.parent.resolve() for p in sources if (p.parent/PLAN).exists())
    if binding:
        parent = Path(binding.split('\t')[0])
        if (parent/PLAN).exists():
            maps.add(parent)
    if not maps and not sources and not (previous and (previous/PIN).exists()):
        return None
    need(len(maps) == 1, 'NEED_CONTROLLED_PLAN')
    base = maps.pop()
    text, bound, p = impact(base)
    for path in sources:
        need(not path.is_symlink() and path.resolve() in {base/p[k] for k in ('before','after','groups')},
             'UNBOUND_INPUT ' + path.name)
    if previous and (previous/PIN).is_file():
        old = (previous/PIN).read_text().split('\t')
        need(len(old)==7 and (old[5]=='none' or 'drawings_sha256' in p), 'NATIVE_SCOPE_DROPPED')
    if binding:
        native = Path(binding.split('\t')[0])
        need(base == native and 'drawings_sha256' in p, 'UNBOUND_NATIVE_PLAN')
        plan = refs.table(refs.file(native,refs.PLAN).read_bytes(), refs.PLAN_FIELDS)
        need(any((r['revision'],r['configuration']) == (p['revision'],p['configuration']) for r in plan),
             'CONFIGURATION_MISMATCH')
    need(not any(c in str(base) for c in '\n\t\r'), 'BAD_PATH')
    frozen = '\t'.join((str(base), refs.sha(Path(__file__)), refs.sha(Path(refs.__file__)),
                        bound[PLAN], bound.get(REVIEW,'none'),bound.get(refs.PLAN,'none'),
                        bound.get(refs.REFS,'none'))) + '\n'
    return frozen, text


def recheck(folder):
    frozen = (folder/PIN).read_text()
    base = Path(frozen.split('\t')[0])
    current = intake([base/PLAN])
    need(current == (frozen, (folder/IMPACT).read_text()), 'FUNCTIONAL_DRIFT')
    return gaps(current[1])


def pending(folder, ledger, states):
    problems = []
    for r in rows((folder/IMPACT).read_bytes(), OUT):
        if r['disposition'] == 'reviewed':
            continue
        reason = r['change'] + '/' + r['group']
        key = 'FL-' + digest(reason.encode())[:16]
        need(key not in ledger and key not in states, 'DUPLICATE_ISSUE')
        ledger[key] = dict(id=key, title=reason, level='P0', owner='-', cause=key,
                           impact=r['members'].replace(' ',','), blocker=r['disposition'],
                           next=r['check']+' 图 '+r['drawings']+' 导出 '+r['exports'], accept='同版核对全部成员及证据 ' + r['basis'])
        states[key] = dict(state='WAIT_EVIDENCE', dispatch='NO', flags='FUNCTIONAL_RECHECK',
                           node=key, event='-', owner='-', action=ledger[key]['next'], resume_if=reason,
                           basis=digest(repr(r).encode()))
        problems.append(key)
    return problems


def check(folder, revision, **kwargs):
    text, _, _ = impact(folder, revision, **kwargs)
    missing = gaps(text)
    print(text, end='')
    need(not missing, 'RECHECK=' + ','.join(missing))
    print('FUNCTIONAL_EVIDENCE_ONLY HOLD NO_TRANSFER')
    return 0


def station_pairs(expected, observed, tolerance):
    """Match same-frame coordinate keys one-to-one, independently of CAD instance order.

    Caller supplies Cartesian tuples in common units and an explicit comparison tolerance
    for the precision of the records. It is not a manufacturing tolerance.
    """
    from math import dist, isfinite
    need(isfinite(tolerance) and tolerance >= 0 and expected and len(expected)==len(observed),
         'STATION_COUNTS_OR_PRECISION')
    width = len(next(iter(expected.values())))
    need(width in (2,3) and all(len(v)==width and all(isfinite(x) for x in v)
         for table in (expected,observed) for v in table.values()), 'STATION_FRAME')
    matched, used = {}, set()
    for key, target in expected.items():
        hits = [(name,dist(target,v)) for name,v in observed.items() if dist(target,v)<=tolerance]
        need(len(hits)==1 and hits[0][0] not in used, 'AMBIGUOUS_OR_MISSING_STATION ' + str(key))
        matched[key] = hits[0]
        used.add(hits[0][0])
    return matched
