"""Read-only cross-document revision checks. No vendor connection or release decision.

A plan comes from the independent configuration/BOM and drawing register.
Observations come from the resolved dependencies of the individual artifacts.
The tables are frozen separately from those artifacts. No pick-newest logic.
"""
from collections import Counter, defaultdict
from pathlib import Path
import csv
import hashlib
import io
import re
import unicodedata

PLAN = 'revision-plan.tsv'
REFS = 'revision-refs.tsv'
PIN = 'revision-links.tsv'
LINK = 'revision configuration parent relation child'
PLAN_FIELDS = LINK + ' quantity child_sha256'
REF_FIELDS = LINK + ' occurrence parent_file parent_sha256 child_file child_sha256'
NATIVE = {'.sldprt', '.sldasm', '.slddrw'}
ROLES = {'instance', 'view', 'derived'}
SHA = re.compile('[a-f0-9]{64}')


def require(cond, code):
    if not cond:
        raise ValueError('REVISION_LINKS ' + code + ' HOLD NO_TRANSFER')


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def table(raw, header):
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')), delimiter='\t', strict=True)
    rows = list(reader)
    require(reader.fieldnames == header.split() and rows and
            all(None not in row and all(x and x == x.strip() and x not in ('-', '?')
                and not any(ord(c) < 32 for c in x) and x == unicodedata.normalize('NFC', x)
                for x in row.values()) for row in rows), 'BAD_FIELDS ' + header)
    return rows


def file(root, text):
    rel = Path(text)
    path = root / rel
    require(not rel.is_absolute() and '..' not in rel.parts and rel.as_posix() == text
            and not any(c in text for c in (':', chr(92))) and path.resolve() == path
            and path.is_file() and path.stat().st_size > 0, 'MISSING_OR_UNSAFE ' + text)
    return path


def audit(folder, revision=None, *, root=None, supplied=(), bom=None, assets=None, pins=None):
    """Check both ends and every occurrence, then trace invalidation upstream to consumers."""
    folder = folder.resolve()
    root = root.resolve() if root else folder
    data = {k: file(folder, k).read_bytes() for k in (PLAN, REFS)}
    plan, seen = table(data[PLAN], PLAN_FIELDS), table(data[REFS], REF_FIELDS)
    rev = revision or plan[0]['revision']
    require(all(r['revision'] == rev for r in plan + seen), 'WRONG_REVISION')
    expected, actual, identities = {}, Counter(), set()
    users, bindings, hashes = defaultdict(set), defaultdict(set), {}
    issues, stale = set(), set()
    def key(r):
        return tuple(r[k] for k in LINK.split()[1:])
    for r in plan:
        k = key(r)
        cfg, parent, role, child = k
        require(role in ROLES and k not in expected and parent != child and
                re.fullmatch('[1-9][0-9]*', r['quantity']), 'BAD_PLAN ' + '/'.join(k))
        expected[k] = int(r['quantity'])
        require(SHA.fullmatch(r['child_sha256']), 'PLAN_DIGEST')
        bindings[cfg,child].add(r['child_sha256'])
        users[cfg,child].add((cfg,parent))
    def flag(cfg, node, why):
        issues.add(cfg + '/' + node + ':' + why)
        stale.add((cfg,node))
    for r in seen:
        k = key(r)
        cfg, parent, role, child = k
        identity = cfg, parent, role, r['occurrence']
        require(identity not in identities, 'DUPLICATE_OCCURRENCE ' + '/'.join(identity))
        identities.add(identity)
        actual[k] += 1
        for side, node in (('parent',parent), ('child',child)):
            name, recorded = r[side+'_file'], r[side+'_sha256']
            require(SHA.fullmatch(recorded), 'INVALID_DIGEST')
            if name not in hashes:
                hashes[name] = sha(file(root, name))
            if hashes[name] != recorded:
                flag(cfg,node,'CONTENT_CHANGED')
            bindings[cfg,node].add(recorded)
    for cfg, node in bindings:
        versions = bindings[cfg,node]
        if len(versions) != 1:
            flag(cfg,node,'MIXED_REVISION(' + ','.join(sorted(h[:12] for h in versions)) + ')')
    for k in expected.keys() | actual.keys():
        if actual[k] != expected.get(k,0):
            cfg, parent, role, child = k
            flag(cfg,parent,f'COUNT/{role}/{child}/{actual[k]}/{expected.get(k,0)}')
    for attachment in supplied:
        require(not attachment.is_symlink() and attachment.resolve().is_relative_to(root)
                and attachment.resolve().relative_to(root).as_posix() in hashes,
                'UNBOUND_INPUT ' + attachment.name)
    if pins is not None:
        for name, value in {**hashes, **{k: hashlib.sha256(v).hexdigest() for k,v in data.items()}}.items():
            require(name in pins and pins[name]['SHA256'] == value, 'UNBOUND_FILE ' + name)
    if bom is not None:
        # Independent pack registers prevent dropping a whole row from both projections.
        slots = Counter((r['configuration'],r['parent'],r['child'],r['child_file'])
                        for r in seen if r['relation']=='instance')
        views = {(r['parent_file'],r['child_file']) for r in seen if r['relation']=='view'}
        for code, a in assets.items():
            require(('CAD/'+a['工程图'],'CAD/'+a['直接引用']) in views, 'MISSING_VIEW ' + code)
        for code, b in bom.items():
            for name in {b['闭位引用'],b['开位引用']}:
                matches = [(cfg, parent) for (cfg,parent,node,rel), count in slots.items()
                           if node==code and rel=='CAD/'+name and count==int(b['单台件数'])]
                require(matches, 'MISSING_INSTANCE ' + code + '/' + name)
                if name == assets[code]['直接引用']:
                    require(any(r['configuration'] in {c for c,_ in matches} and r['relation']=='view'
                                and r['child']==code and r['parent_file']=='CAD/'+assets[code]['工程图']
                                and r['child_file']=='CAD/'+name for r in seen), 'SPLIT_SCOPE ' + code)
    todo = list(stale)
    while todo:
        for node in users[todo.pop()] - stale:
            stale.add(node)
            todo.append(node)
    require(not issues, ' '.join(sorted(issues))+' RECHECK='+','.join('/'.join(n) for n in sorted(stale)))
    require(all(file(folder,k).read_bytes()==data[k] for k in data) and
            all(sha(file(root,k))==v for k,v in hashes.items()), 'CHANGED_DURING_READ')
    return rev, len(expected), len(seen), {k: hashlib.sha256(v).hexdigest() for k,v in data.items()}


def intake(inputs, previous=None, *, changed=False):
    native = [p for p in inputs if p.suffix.lower() in NATIVE]
    tables = [p for p in inputs if p.name in (PLAN, REFS)]
    if not tables and not native:
        return None
    nearby = {d for p in native for d in (p.parent.resolve(), p.parent.resolve().parent)
              if (d/PLAN).exists() or (d/REFS).exists()}
    if not tables and not nearby and not any(p.suffix.lower() in ('.sldasm','.slddrw') for p in native):
        if not (native and (len(native)>1 or previous or changed)):
            return None
    locations = {p.parent.resolve() for p in tables}
    if not locations:
        locations = nearby
    require(len(locations)==1 and all(not t.is_symlink() for t in tables), 'NEED_ONE_CONTROLLED_MAP')
    base = locations.pop()
    require(not any(c in str(base) for c in '\n\t\r'), 'INVALID_LOCATION')
    rev, edges, count, pins = audit(base, supplied=native)
    print('REFERENCE_CHECK',rev,edges,count,'HOLD NO_TRANSFER')
    return (str(base)+'\t'+pins[PLAN]+'\t'+pins[REFS]+'\t'+sha(Path(__file__))+'\n')


def recheck(folder):
    pin = folder / PIN
    if pin.is_file():
        base, plan, refs, impl = pin.read_text().rstrip('\n').split('\t')
        require(sha(Path(__file__)) == impl, 'WORKER_DRIFT')
        path = Path(base)
        require(path.resolve()==path and sha(file(path,PLAN))==plan and sha(file(path,REFS))==refs,
                'MAP_DRIFT')
        require(audit(path)[3] == {PLAN:plan, REFS:refs}, 'MAP_DRIFT')
