"""Screen a single solid at a common datum in mm. No design or release state."""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Snapshot:
    solids: int
    faces: int
    volume: float
    bounds: tuple[float, ...]  # xmin, ymin, zmin, xmax, ymax, zmax
    valid: bool


def number(x):
    return type(x) in (int, float) and isfinite(x)


def screen(source: Snapshot, readback: Snapshot, *, max_relative_volume,
           max_coordinate_delta, required, observations):
    """Return discrepancies. Empty means only that these particular checks agreed.

    required is the predeclared, nonempty collection of named observations,
    including identity, the reopen check and the relevant local measurements.
    A caller must independently derive each observation from the raw evidence.
    """
    if not all(number(v) and v >= 0 for v in (max_relative_volume, max_coordinate_delta)):
        raise ValueError("finite nonnegative tolerances required")
    if not required or any(not isinstance(k, str) or not k.strip() for k in required):
        raise ValueError("predeclare observation names")
    problems = []
    for name, item in (("source", source), ("readback", readback)):
        if item.valid is not True:
            problems.append(name + ".geometry")
        if type(item.solids) is not int or item.solids != 1:
            problems.append(name + ".solids")
        if type(item.faces) is not int or item.faces < 1:
            problems.append(name + ".faces")
        if not number(item.volume) or item.volume <= 0:
            problems.append(name + ".volume")
        if (len(item.bounds) != 6 or not all(map(number, item.bounds)) or
                any(lo >= hi for lo, hi in zip(item.bounds[:3], item.bounds[3:]))):
            problems.append(name + ".bounds")
    if not any(key.endswith(('.volume', '.bounds', '.faces')) for key in problems):
        if abs(readback.volume - source.volume) > max_relative_volume * source.volume:
            problems.append("volume")
        if any(abs(a-b) > max_coordinate_delta for a, b in zip(source.bounds, readback.bounds)):
            problems.append("bounds")
        if source.faces != readback.faces:
            problems.append("review_topology")
    for key in required:
        if observations.get(key) is not True:
            problems.append("observation." + key)
    return tuple(problems)
