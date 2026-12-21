"""Sample a distance mate on an isolated, already checked SOLIDWORKS assembly.

This is an explicit test action, not a repair for a dirty document. Do not
activate, save or reopen documents, change preferences or retry a failed pose.
The caller owns the read-only copy, source/instance verification, evidence
and independent expected trajectory. Lengths are in metres.
"""
from dataclasses import dataclass
from math import isfinite
from types import FunctionType, MethodType

if __package__:
    from .assembly import MotionSample
else:
    from assembly import MotionSample


def _read(value):
    # Late bound pywin32 may expose no-argument methods as properties.
    return value() if isinstance(value, (FunctionType, MethodType)) else value


@dataclass(frozen=True)
class FixedReadback:
    fixed: bool
    status: int
    transform: tuple


@dataclass(frozen=True)
class PoseReadback:
    rebuild_ok: bool
    constraint_code: int
    fixed: bool
    motion: MotionSample
    reference: FixedReadback = None


def _set(doc, dimension, component, setting_m):
    if (type(setting_m) not in (int, float) or not isfinite(setting_m)
            or setting_m < 0):
        raise ValueError("finite non-negative distance required")
    if (_read(doc.GetType) != 2 or _read(doc.IsOpenedReadOnly) is not True
            or _read(component.IsFixed) is not False):
        raise ValueError("movable component in a read-only assembly required")
    dimension.SystemValue = float(setting_m)


def _capture(doc, dimension, component, ok, reference=None):
    status = _read(component.GetConstrainedStatus)
    fixed = _read(component.IsFixed)
    actual = dimension.SystemValue
    needs = _read(doc.Extension.NeedsRebuild2)
    transform = tuple(component.Transform2.ArrayData[:13])
    solved = (ok is True and type(status) is int and status == 3
              and fixed is False and type(needs) is int and needs == 0)
    anchor = None
    if reference is not None:
        anchor = FixedReadback(_read(reference.IsFixed),
                               _read(reference.GetConstrainedStatus),
                               tuple(reference.Transform2.ArrayData[:13]))
        solved = (solved and anchor.fixed is True and type(anchor.status) is int
                  and anchor.status == 3)
    return PoseReadback(ok, status, fixed, MotionSample(actual, transform, needs, solved), anchor)


def drive_distance(*, doc, dimension, component, setting_m):
    """Apply one setting and record the result of just one full rebuild."""
    _set(doc, dimension, component, setting_m)
    return _capture(doc, dimension, component, doc.ForceRebuild3(False))


@dataclass(frozen=True)
class DistanceStages:
    """Neither the final state nor a successful rebuild clears the first observation."""
    edited: PoseReadback
    rebuilt: PoseReadback

    @property
    def both_constrained(self):
        return self.edited.motion.constrained and self.rebuilt.motion.constrained


def sample_distance_stages(*, doc, dimension, component, setting_m, reference=None):
    """One edit followed by a fixed, unconditional pair of observations.

    Always audit both trajectories against the intended motion and the fixed
    component. This object reports raw states, never a release decision.
    """
    if reference is not None and _read(reference.IsFixed) is not True:
        raise ValueError("stationary reference must be fixed")
    _set(doc, dimension, component, setting_m)
    first = _capture(doc, dimension, component, _read(doc.EditRebuild3), reference)
    second = _capture(doc, dimension, component, doc.ForceRebuild3(False), reference)
    return DistanceStages(first, second)
