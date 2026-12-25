"""Validate parameter definitions and their direct uses in a typed V1 graph."""

import re
from collections import defaultdict
from decimal import Decimal


USABLE = {'CONFIRMED', 'DERIVED'}
NUMBER = re.compile(r'[+-]?[0-9]+(?:\.[0-9]+)?')


def _value(text):
    # No floating point, rounding, tolerance or implicit unit conversion.
    if isinstance(text, str) and NUMBER.fullmatch(text):
        return Decimal(text)
    return None


def _definitions(params, by_id, emit):
    keys = defaultdict(set)
    quantities = defaultdict(set)
    aliases = defaultdict(set)
    for pid, param in params.items():
        scope = (param['config'], param['target'], param['state'])
        keys[scope, param['feature'], param['quantity']].add(pid)
        quantities[scope, param['quantity']].add(pid)
        for name in param['aliases']:
            ids = aliases[scope, name]
            if pid in ids:
                emit('PARAMETER_ALIAS_DUPLICATE', pid, name)
            ids.add(pid)

        # config_identity binds the definition to a same-state part revision.
        if param['status'] in USABLE:
            if _value(param['value']) is None:
                emit('PARAMETER_VALUE', pid, 'missing or invalid decimal')
            for field in ('state', 'feature', 'quantity', 'unit', 'datum'):
                if param[field].strip() in ('', 'UNKNOWN'):
                    emit('PARAMETER_UNDEFINED', pid, field)

    # Mark every conflicting definition, including the first one. A repeated
    # quantity on distinct features is valid unless a shorthand is ambiguous.
    for (_, feature, quantity), ids in keys.items():
        if len(ids) > 1:
            for pid in sorted(ids):
                emit('PARAMETER_DUPLICATE', pid, f'{feature}/{quantity}')
    for key, ids in aliases.items():
        _, name = key
        owners = ids | quantities[key]
        if name in by_id:
            owners.add(name)
        if len(owners) > 1:
            for pid in sorted(ids):
                emit('PARAMETER_ALIAS_AMBIGUOUS', pid, name)


def check(nodes, root, emit):
    """Check local semantics. Graph traversal propagates invalid upstream nodes."""
    by_id = {n['id']: n for n in nodes}
    params = {i: n for i, n in by_id.items() if n['kind'] == 'Parameter'}
    _definitions(params, by_id, emit)
    for node in nodes:
        if node['kind'] not in ('DrawingLink', 'ProcessInspectionLink'):
            continue
        nid = node['id']
        used = set()
        for use in node['uses']:
            pid = use['parameter']
            if pid in used:
                emit('USE_DUPLICATE', nid, pid)
            used.add(pid)
            param = params.get(pid)
            if param is None:  # Never resolve by alias or infer from equal values.
                emit('USE_PARAMETER', nid, pid)
                continue
            if param['status'] not in USABLE:
                emit('USE_UNVERIFIED', nid, pid)
            if param['config'] != node['config']:
                emit('USE_CONFIG', nid, pid)
            if not node['state'] == use['state'] == param['state']:
                emit('PARAMETER_STATE', nid, pid)
            for field in ('unit', 'datum'):
                if use[field] != param[field]:
                    emit('USE_' + field.upper(), nid, pid)
            value = _value(use['value'])
            if value is None or value != _value(param['value']):
                emit('USE_VALUE', nid, pid)

        for pid in sorted(set(node['depends']).intersection(params) - used):
            emit('USE_MISSING', nid, pid)
