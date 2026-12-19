"""Check wet-face selection before transferring a pressure field to a moving body.

Use SI units, a common moment origin and normals pointing OUT of the fluid.
For a closed solid these normals point inward. The integral of r_i n_j dA
is then -V delta_ij. Each actual wet surface group must be identified from
geometry independently of CFD. Supply imaginary closing caps separately.
Only returns geometry errors and sensitivities to a unit pressure offset.
It cannot establish convergence, exterior loading, contact or release.
"""
import math
from numbers import Real
from typing import NamedTuple


class Surface(NamedTuple):
    name: str
    area_m2: float
    vector_m2: tuple
    first_m3: tuple  # row-major integral of r_i n_j dA, 9 scalars


class Diagnostics(NamedTuple):
    area_errors: dict
    dforce_dpressure_m2: tuple
    dmoment_dpressure_m3: tuple
    closure_m2: tuple
    linear_error_m3: tuple


def _finite(x):
    return isinstance(x, Real) and not isinstance(x, bool) and math.isfinite(x)


def _check(group):
    if not isinstance(group.name, str) or not group.name.strip():
        raise ValueError("unidentified surface")
    if len(group.vector_m2) != 3 or len(group.first_m3) != 9:
        raise ValueError("expected vector and 3 x 3 first moment")
    if not all(map(_finite, (group.area_m2, *group.vector_m2, *group.first_m3))):
        raise ValueError("nonfinite surface")
    if group.area_m2 <= 0 or math.hypot(*group.vector_m2) > group.area_m2 * (1 + 1e-12):
        raise ValueError("impossible surface area")


def audit(*, expected_m2, wet, caps, volume_m3):
    """Compare measured groups with a separate mapping of required groups to CAD areas.

    caps must be explicit, including an empty sequence for a fully submerged body.
    Coverage and pressure sensitivity use real patches only. Closure and the
    linear-field identity include the virtual caps. No engineering tolerance is assumed.
    """
    if not _finite(volume_m3) or volume_m3 <= 0:
        raise ValueError("need a positive independent solid volume")
    wet = tuple(wet)
    all_faces = wet + tuple(caps)
    for group in all_faces:
        _check(group)
    if len({g.name for g in all_faces}) != len(all_faces):
        raise ValueError("duplicate surface")
    if not wet or set(expected_m2) != {g.name for g in wet}:
        raise ValueError("wet groups disagree with the independent inventory")
    if any(not _finite(a) or a <= 0 for a in expected_m2.values()):
        raise ValueError("invalid reference areas")

    def total(groups, attr, size):
        return tuple(math.fsum(getattr(g, attr)[i] for g in groups) for i in range(size))

    areas = {g.name: g.area_m2 / expected_m2[g.name] - 1 for g in wet}
    vector = total(wet, "vector_m2", 3)
    b = total(wet, "first_m3", 9)
    moment = (b[5] - b[7], b[6] - b[2], b[1] - b[3])
    closed = total(all_faces, "vector_m2", 3)
    first = total(all_faces, "first_m3", 9)
    linear = tuple(value + (volume_m3 if i % 4 == 0 else 0) for i, value in enumerate(first))
    if not all(map(_finite, (*areas.values(), *vector, *moment, *closed, *linear))):
        raise ValueError("nonfinite result")
    return Diagnostics(areas, vector, moment, closed, linear)
