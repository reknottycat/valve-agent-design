"""Strict standard-library reader for configuration-graph.schema.json v1.

Only evaluates the subset used here. Node alternatives are disjoint on kind.
Reference resolution, evidence and engineering checks belong to the caller.
"""
import json
from hashlib import sha256
import math
from pathlib import Path
import re


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key {key!r}')
        result[key] = value
    return result


def _invalid_constant(token):
    raise ValueError(f'non-finite JSON number {token}')


_SPEC = Path(__file__).with_name('configuration-graph.schema.json').read_bytes()
if sha256(_SPEC).hexdigest() != '7e3634a96f57b5ecbaea411c70b715c751365dcef01ade590eb3868f956bd632':
    raise ValueError('CONFIGURATION_SCHEMA_DRIFT')
_SCHEMA = json.loads(_SPEC.decode('utf-8'), object_pairs_hook=_unique_object)
_TYPES = {'object': (dict,), 'array': (list,), 'string': (str,),
          'integer': (int,), 'number': (int, float)}
_KINDS = {s['properties']['kind']['const']: s for s in _SCHEMA['$defs']['node']['oneOf']}


def _check(value, rule, path):
    if '$ref' in rule:
        rule = _SCHEMA['$defs'][rule['$ref'].removeprefix('#/$defs/')] | rule
    kind = rule['type']
    # A Python bool compares equal to 0 or 1 but is never a graph number.
    if type(value) not in _TYPES[kind]:
        raise ValueError(f'{path} expected {kind}')
    if 'const' in rule and value != rule['const']:
        raise ValueError(f"{path} expected {rule['const']!r}")
    if 'enum' in rule and value not in rule['enum']:
        raise ValueError(f'{path} invalid choice {value!r}')
    if kind == 'object':
        fields = rule['properties']
        required = set(rule['required'])
        if 'oneOf' in rule:
            tag = value.get('kind')
            if type(tag) is not str or tag not in _KINDS:
                raise ValueError(f'{path}.kind missing or unknown')
            fields = fields | _KINDS[tag]['properties']
            required.update(_KINDS[tag]['required'])
        missing = required - value.keys()
        extra = value.keys() - fields.keys()
        if missing or extra:
            raise ValueError(f'{path} missing {sorted(missing)} extra {sorted(map(repr, extra))}')
        for key, item in value.items():
            _check(item, fields[key], f'{path}.{key}')
    elif kind == 'array':
        if not rule.get('minItems', 0) <= len(value) <= rule.get('maxItems', math.inf):
            raise ValueError(f'{path} invalid array length {len(value)}')
        for i, item in enumerate(value):
            _check(item, rule['items'], f'{path}[{i}]')
        if rule.get('uniqueItems') and len(set(value)) != len(value):
            raise ValueError(f'{path} duplicate item')
    elif kind == 'string':
        value.encode('utf-8')  # Reject unpaired surrogates accepted by json.loads.
        if 'pattern' in rule and not re.fullmatch(rule['pattern'], value):
            raise ValueError(f'{path} invalid string')
    elif kind == 'number':
        try:
            if not math.isfinite(value):
                raise ValueError(f'{path} non-finite number')
        except OverflowError as exc:
            raise ValueError(f'{path} outside binary64 range') from exc
    elif 'minimum' in rule and value < rule['minimum']:
        raise ValueError(f'{path} below minimum')


def validate(graph: dict) -> None:
    _check(graph, _SCHEMA, '$')
    seen = set()
    for node in graph['nodes']:
        key = node['id']
        if key in seen:
            raise ValueError(f'duplicate node id {key!r}')
        seen.add(key)
        if key in node['depends']:
            raise ValueError(f'{key!r} self dependency')
        if node['kind'] == 'Configuration' and node['config'] != key:
            raise ValueError(f'{key!r} configuration must reference itself')


def load(path: Path) -> dict:
    try:
        graph = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_object,
                           parse_constant=_invalid_constant)
    except (OSError, RecursionError) as exc:
        raise ValueError(f'cannot read configuration graph {path}: {exc}') from exc
    validate(graph)
    return graph
