"""Compare selected drawing fields to a fixed functional range after a CAD edit.

All lengths are in millimetres. The caller independently identifies features,
declared note fields and versions, extracts the actual SOLIDWORKS values and
checks the physical source files. No file edits and no approval decisions.
"""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class RangeCheck:
    feature: str
    revision: str
    target: float
    limits: tuple | None  # absolute lower/upper, or None for a reference
    text_fields: tuple  # named numeric fields, including repeated callouts
    epsilon: float  # maximum allowed comparison error, not manufacturing tolerance


@dataclass(frozen=True)
class Readback:
    feature: str
    revision: str
    geometry: float
    dimension: float
    deviations: tuple | None  # signed low and high deviations from dimension
    texts: tuple  # (field ID, numeric value read) pairs; preserve duplicates
    linked: bool


def _number(v):
    return type(v) in (int, float) and isfinite(v)


def _pair(p):
    return (isinstance(p, tuple) and len(p) == 2
            and all(_number(x) for x in p) and p[0] <= p[1])


def _key(x):
    return isinstance(x, str) and x.strip() == x and bool(x)


def inspect_revision(*, expected, observed):
    """Return findings. Empty means agreement on declared fields only."""
    e = expected
    if (not isinstance(e, RangeCheck) or not _key(e.feature) or not _key(e.revision)
            or not _number(e.target) or not _number(e.epsilon)
            or not 0 < e.epsilon < e.target
            or not isinstance(e.text_fields, tuple)
            or not all(_key(k) for k in e.text_fields)
            or len(set(e.text_fields)) != len(e.text_fields)):
        raise ValueError("incomplete drawing basis")
    if e.limits is not None:
        if not _pair(e.limits):
            raise ValueError("absolute range required")
        lo, hi = e.limits
        if not (0 < lo <= e.target <= hi and 2 * e.epsilon < hi - lo):
            raise ValueError("target or comparison precision outside range")
    r = observed
    if not isinstance(r, Readback):
        return ("MISSING",)
    if (r.feature, r.revision) != (e.feature, e.revision):
        return ("WRONG_SOURCE",)
    issues = []
    if r.linked is not True:
        issues.append("LINK")
    if not _number(r.geometry) or abs(e.target - r.geometry) > e.epsilon:
        issues.append("GEOMETRY")
    value = r.dimension
    if (not _number(value) or abs(value - e.target) > e.epsilon
            or not _number(r.geometry) or abs(value - r.geometry) > e.epsilon):
        issues.append("DIMENSION")
    if e.limits is None:
        if r.deviations is not None:
            issues.append("UNEXPECTED_LIMITS")
    elif (not _number(value) or not _pair(r.deviations)
          or any(abs(value + d - end) > e.epsilon
                 for d, end in zip(r.deviations, e.limits))):
        issues.append("LIMITS")
    seen = set()
    if not isinstance(r.texts, tuple):
        issues.append("TEXT_READ")
    else:
        for item in r.texts:
            if not (isinstance(item, tuple) and len(item) == 2 and _key(item[0])):
                issues.append("TEXT_READ")
                continue
            key, number = item
            if key in seen or key not in e.text_fields:
                issues.append("TEXT_ID")
            seen.add(key)
            if not _number(number) or abs(number - e.target) > e.epsilon:
                issues.append(f"TEXT:{key}")
    issues.extend(f"MISSING:{key}" for key in e.text_fields if key not in seen)
    return tuple(issues)
