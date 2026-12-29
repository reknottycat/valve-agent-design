"""Exact point/interval semantics. No presentation rounding or implicit datum changes."""
from fractions import Fraction
import re

UNKNOWN = "UNKNOWN"
# Canonical units: Pa, K, mm, N, V, A, Hz, s, ratio. Changes require a contract bump.
UNITS = {
    "Pa": ("pressure", 1, 0), "kPa": ("pressure", 1000, 0),
    "MPa": ("pressure", 10**6, 0), "bar": ("pressure", 10**5, 0),
    "K": ("temperature", 1, 0), "°C": ("temperature", 1, Fraction("273.15")),
    "ΔK": ("temperature_difference", 1, 0), "Δ°C": ("temperature_difference", 1, 0),
    "mm": ("length", 1, 0), "m": ("length", 1000, 0), "in": ("length", Fraction("25.4"), 0),
    "N": ("force", 1, 0), "kN": ("force", 1000, 0),
    "V": ("voltage", 1, 0), "mV": ("voltage", Fraction(1, 1000), 0),
    "A": ("current", 1, 0), "mA": ("current", Fraction(1, 1000), 0),
    "Hz": ("frequency", 1, 0), "kHz": ("frequency", 1000, 0),
    "s": ("time", 1, 0), "ms": ("time", Fraction(1, 1000), 0),
    "1": ("ratio", 1, 0), "%": ("ratio", Fraction(1, 100), 0),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def label(s):
    return isinstance(s, str) and s.strip() == s and s.casefold() not in {
        "", "unknown", "?", "待核", "-", "hold", "n/a"}


def number(s):
    require(isinstance(s, str) and re.fullmatch(r"-?\d{1,18}(?:\.\d{1,15})?", s, re.ASCII),
            "DECIMAL_STRING_REQUIRED")
    return Fraction(s)


def domain(spec):
    require(type(spec) is dict, "MISSING_DOMAIN")
    if set(spec) == {"choices"}:
        items = spec["choices"]
        require(type(items) is list and 0 < len(items) <= 128 and all(map(label, items))
                and len(set(items)) == len(items), "INVALID_ENUM")
        return ("enum", tuple(sorted(items)))
    require(set(spec) in ({"quantity", "datum"}, {"quantity", "datum", "units", "source"})
            and label(spec["quantity"]) and label(spec["datum"]), "DOMAIN")
    q, datum = spec["quantity"], spec["datum"]
    if q == "pressure":
        require(datum in ("absolute", "gauge", "differential"), "PRESSURE_DATUM")
    if "units" in spec:
        units = spec["units"]
        require(label(spec["source"]) and type(units) is dict and 0 < len(units) <= 32,
                "UNIT_SOURCE")
        require(all(label(u) and u.startswith("local.") and u not in UNITS
                    and number(factor) > 0 for u, factor in units.items()), "LOCAL_SCALE")
        if q.startswith("local."):
            require(any(number(v) == 1 for v in units.values()), "CANONICAL_UNIT_REQUIRED")
        else:
            require(any(q == row[0] for row in UNITS.values()) and q != "temperature",
                    "UNSUPPORTED_EXTENSION")
        return q, (datum, spec["source"], tuple(sorted(units.items())))
    require(any(q == row[0] for row in UNITS.values()), "UNKNOWN_QUANTITY")
    return q, datum


def parse(spec, raw):
    q, datum = domain(spec)
    if q == "enum":
        require(isinstance(raw, list) and raw and all(s in datum for s in raw)
                and len(set(raw)) == len(raw), "UNKNOWN_MEMBER")
        return frozenset(raw)
    require(type(raw) is dict and isinstance(raw.get("unit"), str), "UNIT_REQUIRED")
    unit = UNITS.get(raw["unit"])
    if raw["unit"] in spec.get("units", {}):
        unit = (q, number(spec["units"][raw["unit"]]), 0)
    require(unit and unit[0] == q, "UNIT_OR_DIMENSION")
    _, scale, offset = unit

    def convert(x):
        n = number(x) * scale + offset
        if q == "temperature" or (q, spec["datum"]) == ("pressure", "absolute"):
            require(n >= 0, "NEGATIVE_ABSOLUTE")
        return n

    if set(raw) == {"value", "unit"}:
        x = convert(raw["value"])
        return x, x, True, True
    require(set(raw) == {"lo", "hi", "unit", "ends"} and
            raw["ends"] in ("[]", "[)", "(]", "()"), "INTERVAL_FIELDS")
    a, b = convert(raw["lo"]), convert(raw["hi"])
    ends = raw["ends"]
    require(a < b or (a == b and ends == "[]"), "EMPTY_INTERVAL")
    return a, b, ends[0] == "[", ends[1] == "]"


def contains(region, x):
    if isinstance(region, frozenset):
        return x in region
    lo, hi, left, right = region
    return (lo < x or (left and x == lo)) and (x < hi or (right and x == hi))


def relation(spec, a, b, op="equal"):
    """Boolean for comparable values, UNKNOWN for unresolved input. Left subset of right."""
    try:
        x, y = parse(spec, a), parse(spec, b)
        if op == "equal":
            return x == y
        if isinstance(x, frozenset):
            return {"subset": x <= y, "overlap": bool(x & y)}.get(op, UNKNOWN)
        if op == "subset":
            return ((x[0] > y[0] or (x[0] == y[0] and (not x[2] or y[2]))) and
                    (x[1] < y[1] or (x[1] == y[1] and (not x[3] or y[3]))))
        if op == "overlap":
            lo, hi = max(x[0], y[0]), min(x[1], y[1])
            return lo < hi or (lo == hi and contains(x, lo) and contains(y, lo))
    except (KeyError, TypeError, ValueError):
        pass
    return UNKNOWN


def screen_columns(spec, columns, allowed, control=None):
    """Keep conflicting column decisions visible. No implicit choice or release."""
    require(type(columns) is dict and columns and all(map(label, columns)), "COLUMNS")
    decisions = {}
    for k, value in columns.items():
        inside = relation(spec, value, allowed, "subset")
        if inside is False and relation(spec, value, allowed, "overlap") is not False:
            inside = UNKNOWN
        decisions[k] = inside
    if control is not None:
        result = decisions.get(control, UNKNOWN) if label(control) else UNKNOWN
    else:
        result = next(iter(decisions.values())) if len(set(decisions.values())) == 1 else UNKNOWN
    return dict(columns=decisions, control=control, result=result,
                status="HOLD" if result == UNKNOWN else "RESEARCH_ONLY", engineering_release=False)
