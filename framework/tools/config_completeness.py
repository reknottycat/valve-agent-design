"""Reconcile the configuration graph's instance, BOM and mass inventories.

An instance represents one BOM unit (which can itself be a pair or set).
Required drawings and inspection coverage come from the independent manifest.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from math import isfinite
import re
from unicodedata import normalize


KG_TOL = Fraction(1, 1_000_000)


def _key(text):
    return normalize('NFC', text).casefold()


def _kg(node, field, emit):
    """Use exact arithmetic even when the decimal strings have unequal precision."""
    raw = node.get(field)
    if isinstance(raw, str) and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', raw):
        try:
            value = Fraction(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    emit('MASS_UNKNOWN' if raw == '' else 'MASS_INVALID', node['id'], field)
    return None


def _compare(node, code, left, right, detail, emit):
    if left is not None and right is not None and abs(left - right) > KG_TOL:
        emit(code, node['id'], detail)


def _rigid(matrix):
    # SW ArrayData: nine rotation elements, three offsets, scale, three unused.
    if not isinstance(matrix, list) or len(matrix) != 16:
        return False
    try:
        if any(type(x) not in (int, float) or not isfinite(x) for x in matrix):
            return False
    except OverflowError:
        return False
    if matrix[12] != 1 or any(abs(x) > 1 + 1e-8 for x in matrix[:9]):
        return False
    rows = [matrix[i:i + 3] for i in (0, 3, 6)]
    # Allow roundoff of direction cosines, never a scale applied to a part.
    return all(abs(sum(a * b for a, b in zip(u, v)) - int(i == j)) <= 1e-8
               for i, u in enumerate(rows) for j, v in enumerate(rows))


def _inventory(cfg, members, evidence, emit):
    cid = cfg['id']
    revisions = {node['id']: node for node in members if node['kind'] == 'PartRevision'}
    roots = {pid: p for pid, p in revisions.items() if p.get('role') == 'assembly_root'}
    parts = {pid: p for pid, p in revisions.items() if pid not in roots}
    standalone = cfg.get('scope') == 'standalone'
    if standalone and roots:
        emit('STANDALONE_ROOT', cid, 'assembly_root')
    if len(roots) > 1:
        emit('DUPLICATE_ASSEMBLY_ROOT', cid, str(len(roots)))
    if not parts:
        emit('EMPTY_CONFIGURATION', cid, 'PartRevision')
    elif standalone and len(parts) != 1:
        emit('STANDALONE_PART_COUNT', cid, str(len(parts)))

    for node in [cfg, *members]:
        if node['kind'] not in ('Configuration', 'PartRevision', 'BOMRow'):
            continue
        basis = node.get('mass_basis')
        if not basis or basis.upper() == 'UNKNOWN':
            emit('MASS_BASIS_UNKNOWN', node['id'], 'mass_basis')
        elif basis != cfg.get('mass_basis'):
            emit('MASS_BASIS_MISMATCH', node['id'], cid)

    instances = Counter()
    names, assemblies, inspections = set(), set(), set()
    rows = defaultdict(list)
    for node in members:
        kind, nid = node['kind'], node['id']
        if kind not in ('AssemblyOccurrence', 'BOMRow', 'ProcessInspectionLink'):
            continue
        pid = node.get('target')
        part = revisions.get(pid)
        if not part:
            emit('TARGET_OUTSIDE_CONFIGURATION', nid, str(pid))
            continue
        if node.get('state') != part.get('state'):
            emit('TARGET_STATE', nid, pid)
        if kind == 'ProcessInspectionLink':
            key = (pid, _key(node['process']), _key(node['inspection']))
            if key in inspections:
                emit('DUPLICATE_PROCESS_INSPECTION', nid, pid)
            inspections.add(key)
        elif pid in roots:
            emit('ASSEMBLY_ROOT_AS_MEMBER', nid, pid)
        elif standalone:
            emit('STANDALONE_SCOPE', nid, kind)
        elif kind == 'BOMRow':
            rows[pid].append(node)
        else:
            assembly, name = node.get('assembly'), node.get('occurrence')
            if assembly not in evidence:
                emit('INVALID_ASSEMBLY_REFERENCE', nid, str(assembly))
            assemblies.add(assembly)
            if _key(name) in names:
                emit('DUPLICATE_OCCURRENCE', nid, str(name))
            names.add(_key(name))
            if type(node.get('quantity')) is not int or node['quantity'] != 1:
                emit('OCCURRENCE_QUANTITY', nid, 'expected 1')
            if not _rigid(node.get('transform')):
                emit('INVALID_TRANSFORM', nid, 'expected rigid SW ArrayData, scale 1')
            instances[pid] += 1
    if len(assemblies) > 1:
        emit('MIXED_ASSEMBLY', cid, 'assembly')

    total = _kg(cfg, 'total_mass_kg', emit)
    # Optional root identifies the assembly itself. It contributes no extra mass.
    for rid, root in roots.items():
        if root.get('state') != cfg.get('state'):
            emit('ASSEMBLY_ROOT_STATE', rid, cid)
        if root.get('model') not in evidence or assemblies != {root.get('model')}:
            emit('ASSEMBLY_ROOT_MODEL', rid, cid)
        _compare(root, 'ASSEMBLY_ROOT_MASS', _kg(root, 'unit_mass_kg', emit), total, cid, emit)

    part_masses, row_masses = [], []
    for pid, part in parts.items():
        count = 1 if standalone else instances[pid]
        mass = _kg(part, 'unit_mass_kg', emit)
        if mass is not None and count:
            part_masses.append(mass * count)
        if standalone:
            continue
        if not count:
            emit('MISSING_OCCURRENCE', pid, cid)
        if len(rows[pid]) != 1:
            emit('DUPLICATE_BOM_ROW' if rows[pid] else 'MISSING_BOM_ROW', pid, cid)
        for row in rows[pid]:
            rid, qty = row['id'], row.get('qty')
            if type(qty) is not int or qty <= 0 or qty != count:
                emit('BOM_QUANTITY_MISMATCH', rid, f'{pid} instances={count}')
            if row.get('material') != part.get('material'):
                emit('BOM_MATERIAL_MISMATCH', rid, pid)
            if 'count_unit' in part and row.get('unit') != part['count_unit']:
                emit('BOM_UNIT_MISMATCH', rid, pid)
            unit = _kg(row, 'unit_mass_kg', emit)
            line = _kg(row, 'total_mass_kg', emit)
            _compare(row, 'BOM_UNIT_MASS_MISMATCH', unit, mass, pid, emit)
            if type(qty) is int and qty > 0 and unit is not None:
                _compare(row, 'BOM_LINE_MASS_MISMATCH', line, qty * unit, pid, emit)
            if count and mass is not None:
                _compare(row, 'INSTANCE_MASS_MISMATCH', line, count * mass, pid, emit)
            if line is not None and len(rows[pid]) == 1:
                row_masses.append(line)

    # Check independent totals, never summing a partial list as the full mass.
    calculated = sum(part_masses) if parts and len(part_masses) == len(parts) else None
    listed = sum(row_masses) if parts and len(row_masses) == len(parts) else None
    _compare(cfg, 'CONFIG_MASS_MISMATCH', total, calculated, 'PartRevision', emit)
    _compare(cfg, 'CONFIG_MASS_MISMATCH', total, listed, 'BOMRow', emit)
    _compare(cfg, 'BOM_SUM_MISMATCH', calculated, listed, 'PartRevision / BOMRow', emit)


def check(nodes, root, emit):
    """Validate each configuration independently of node order and file location."""
    configs = {n['id']: n for n in nodes if n['kind'] == 'Configuration'}
    evidence = {n['id'] for n in nodes if n['kind'] == 'Evidence'}
    members = defaultdict(list)
    for node in nodes:
        if node['kind'] in ('PartRevision', 'AssemblyOccurrence', 'BOMRow', 'ProcessInspectionLink'):
            cid = node.get('config')
            if cid not in configs:
                emit('INVALID_CONFIG', node['id'], str(cid))
            else:
                members[cid].append(node)
    for cid, cfg in configs.items():
        _inventory(cfg, members[cid], evidence, emit)
