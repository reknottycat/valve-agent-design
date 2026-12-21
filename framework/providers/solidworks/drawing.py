"""Check selected positive lengths measured on geometry after drawing exchange.

Inputs are independent points/radii, not texts, annotation scale factors or
a fit to the output. The result cannot certify an entire view or drawing.
"""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Witness:
    model_mm: float
    # Ratio of the view scale to the base chosen for export.
    model_space_ratio: float
    tolerance_mm: float


def _positive(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def inspect_lengths(*, expected, observations, unit):
    """Keyed by (view id, feature id). Do not collapse duplicate observations.

    A 1:1 reference view and secondary enlarged views have different ratios.
    Set ratios and allowed *exchange* errors before reading the file. Never
    infer a new accepted ratio from erroneous output or from DIMLFAC.
    """
    if not expected:
        raise ValueError("expected model geometry is required")
    for key, w in expected.items():
        if (not isinstance(key, tuple) or len(key) != 2
                or any(not isinstance(k, str) or not k.strip() for k in key)
                or not isinstance(w, Witness)
                or not all(_positive(x) for x in (w.model_mm, w.model_space_ratio,
                                                   w.tolerance_mm))
                or w.tolerance_mm >= w.model_mm):
            raise ValueError("invalid view, feature or dimensional limits")
    problems = []
    if unit != "mm":
        problems.append("UNIT")
    seen = set()
    for key, value in observations:
        if key not in expected or key in seen:
            problems.append("EXTRA_OR_DUPLICATE")
            continue
        seen.add(key)
        w = expected[key]
        if not _positive(value):
            problems.append("/".join(key) + ":NO_MEASUREMENT")
        elif abs(value / w.model_space_ratio - w.model_mm) > w.tolerance_mm:
            problems.append("/".join(key) + ":GEOMETRY")
    for key in sorted(set(expected) - seen):
        problems.append("/".join(key) + ":MISSING")
    return tuple(problems)
