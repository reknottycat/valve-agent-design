"""Product-independent, bounded condition algebra for research candidates."""
from itertools import product
from math import prod

from .values import UNKNOWN, contains, domain, label, parse, relation, require, screen_columns


def _compile(axes, rule):
    require(type(axes) is dict and 1 <= len(axes) <= 12 and all(map(label, axes)), "AXES")
    require(type(rule) is dict and set(rule) == {"any"} and type(rule["any"]) is list
            and 1 <= len(rule["any"]) <= 12, "RULE")
    boxes = []
    for row in rule["any"]:
        require(type(row) is dict and row.keys() == axes.keys(), "AXIS_COVERAGE")
        boxes.append({k: parse(spec, row[k]) for k, spec in axes.items()})
    return boxes


def _accepts(boxes, point):
    return any(all(contains(region, point[k]) for k, region in box.items()) for box in boxes)


def evaluate(axes, rule, context):
    """Single-point evaluation. Missing values and interval contexts stay unresolved."""
    try:
        boxes = _compile(axes, rule)
        require(type(context) is dict and context.keys() == axes.keys(), "POINT_COVERAGE")
        point = {}
        for k, spec in axes.items():
            v = parse(spec, context[k])
            if isinstance(v, frozenset):
                require(len(v) == 1, "ENUM_POINT")
                point[k] = next(iter(v))
            else:
                require(v[0] == v[1], "POINT_REQUIRED")
                point[k] = v[0]
        return _accepts(boxes, point)
    except (ValueError, KeyError, TypeError):
        return UNKNOWN


def _partition(boxes, key, spec):
    kind, detail = domain(spec)
    if kind == "enum":
        return detail
    cuts = sorted({x for box in boxes for x in box[key][:2]})
    # Both finite unions reject everything outside the extreme endpoints.
    return [(a+b)/2 for a, b in zip(cuts, cuts[1:])] + cuts


def equivalent(axes, before, after):
    """Exact over the supported finite unions. Return a witness in canonical units."""
    try:
        a, b = _compile(axes, before), _compile(axes, after)
        keys = sorted(axes)
        cells = [_partition(a+b, k, axes[k]) for k in keys]
        require(prod(map(len, cells)) <= 50000, "CELL_BUDGET")
        for values in product(*cells):
            point = dict(zip(keys, values))
            left, right = _accepts(a, point), _accepts(b, point)
            if left != right:
                return False, dict(point={k: str(x) for k, x in point.items()},
                                   before=left, after=right)
        return True, None
    except (ValueError, KeyError, TypeError) as exc:
        return UNKNOWN, str(exc)
