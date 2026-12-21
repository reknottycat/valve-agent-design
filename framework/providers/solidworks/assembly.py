
"""Evidence checks for relocated, fully resolved, flat SOLIDWORKS assemblies.

No COM startup, preference changes, writes to a document or release decisions.
The adapter must read load diagnostics *before* touching the rebuild command.
Transforms use SOLIDWORKS' first thirteen array entries (translation in m).
"""
from dataclasses import dataclass
from math import isfinite
from pathlib import Path, PureWindowsPath
import hashlib


@dataclass(frozen=True)
class Instance:
    file: str
    digest: str
    configuration: str
    fixed: bool
    transform: tuple


def _zero(x):
    return type(x) is int and x == 0


def initial_action(*, error, warning, document_needs_rebuild):
    """Only the isolated NeedsRegen case may be tried on a separate copy."""
    if _zero(error) and _zero(warning) and _zero(document_needs_rebuild):
        return "CHECK_REFERENCES"
    if (_zero(error) and type(warning) is int and warning == 32
            and type(document_needs_rebuild) is int and document_needs_rebuild == 1):
        return "UPDATE_COPY_THEN_REOPEN"
    return "REVIEW"


def _valid_number(v):
    return type(v) in (int, float) and isfinite(v)


def _valid_instance(rec):
    if not isinstance(rec, Instance) or not isinstance(rec.file, str):
        return False
    path = PureWindowsPath(rec.file)
    return (bool(path.name) and path.name == rec.file
            and path.suffix.lower() == ".sldprt" and ":" not in rec.file
            and isinstance(rec.digest, str) and len(rec.digest) == 64
            and all(ch in "0123456789abcdef" for ch in rec.digest)
            and isinstance(rec.configuration, str) and bool(rec.configuration.strip())
            and type(rec.fixed) is bool and isinstance(rec.transform, tuple)
            and len(rec.transform) == 13 and all(map(_valid_number, rec.transform))
            and rec.transform[12] > 0)


def inspect_cold(*, error, warning, document_needs_rebuild, expected, resolved,
                 translation_tol_m, matrix_tol):
    """Compare against a separately prepared map keyed by unique instance names.

    resolved holds (component path, loaded model path, instance) for each item.
    expected is a map of identity -> (absolute path in new directory, instance).
    Preserve missing and duplicate items in the list instead of collapsing to a dict.
    """
    if (not expected or not all(_valid_number(n) and n >= 0
                                for n in [translation_tol_m, matrix_tol])):
        raise ValueError("explicit assembly and finite nonnegative bounds required")
    references = {}
    for key, (file, rec) in expected.items():
        p = Path(file)
        if (not isinstance(key, str) or not key.strip() or not _valid_instance(rec)
                or not p.is_absolute() or p.name != rec.file):
            raise ValueError("invalid expected instance")
        references[key] = (p, rec)
    issues = []
    if initial_action(error=error, warning=warning,
                      document_needs_rebuild=document_needs_rebuild) != "CHECK_REFERENCES":
        issues.append("COLD_OPEN")
    seen = set()
    digests = {}
    for key, path, model_path, item in resolved:
        if key in seen or key not in references:
            issues.append("EXTRA_OR_DUPLICATE")
            continue
        seen.add(key)
        p, want = references[key]
        if not _valid_instance(item) or not path or not model_path:
            issues.append(f"{key}:UNRESOLVED")
            continue
        if p != Path(path) or p != Path(model_path) or p.name != item.file:
            issues.append(f"{key}:WRONG_LOCATION")
        if p not in digests:
            try:
                digests[p] = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                digests[p] = None
        if digests[p] != want.digest or item.digest != want.digest:
            issues.append(f"{key}:REVISION")
        if (item.configuration, item.fixed) != (want.configuration, want.fixed):
            issues.append(f"{key}:CONFIG_OR_FIX")
        for k, (a, b) in enumerate(zip(item.transform, want.transform)):
            tol = translation_tol_m if 9 <= k < 12 else matrix_tol
            if abs(a-b) > tol:
                issues.append(f"{key}:POSE")
                break
    issues.extend(f"{k}:MISSING" for k in sorted(references.keys() - seen))
    return tuple(issues)


@dataclass(frozen=True)
class MotionSample:
    """Absolute SW distance setting and moving-component transform, both in SI."""
    setting_m: float
    transform: tuple
    needs_rebuild: int
    constrained: bool


def inspect_axial_cycle(*, travel_m, samples, origin_setting_m, centre_xy_m,
                        signed_lead_m, observed_lead_m, length_tol_m, matrix_tol):
    """Check a prescribed +Z distance mate in a shared zero pose.

    None denotes an angle-locked slide. A nonzero signed lead denotes a
    screw, with sign defined by positive rotation around +Z. The observed
    feature lead is its positive magnitude. Check direction from transforms
    at fractional turns, not from a solver's "Reverse" flag. This inspects
    sampled poses only. It cannot establish continuous motion or engagement.
    """
    from math import cos, sin, tau

    moves, readings = tuple(travel_m), tuple(samples)
    centre = tuple(centre_xy_m)
    if (len(moves) < 3 or len(centre) != 2
            or not all(_valid_number(v) for v in (
                *moves, *centre, origin_setting_m, length_tol_m, matrix_tol))
            or min(moves) < 0 or origin_setting_m < 0
            or moves[0] != 0 or moves[-1] != 0
            or not 0 <= length_tol_m < max(moves) or not 0 <= matrix_tol < 1):
        raise ValueError("finite +Z round trip and explicit tolerances required")
    if len(readings) != len(moves):
        return ("INCOMPLETE_CYCLE",)
    issues = []
    if signed_lead_m is None:
        if observed_lead_m is not None:
            issues.append("UNEXPECTED_SCREW")
    else:
        if not _valid_number(signed_lead_m) or abs(signed_lead_m) <= length_tol_m:
            raise ValueError("signed lead required for a screw")
        if (not _valid_number(observed_lead_m) or observed_lead_m <= 0
                or abs(observed_lead_m - abs(signed_lead_m)) > length_tol_m):
            issues.append("PITCH")
        # Integer and half turns alone cannot distinguish left from right.
        if not any(abs(sin(tau * z / signed_lead_m)) > matrix_tol for z in moves):
            issues.append("AMBIGUOUS_DIRECTION")
    x, y = centre
    for i, (z, r) in enumerate(zip(moves, readings)):
        if (not isinstance(r, MotionSample) or not _valid_number(r.setting_m)
                or not isinstance(r.transform, tuple) or len(r.transform) != 13
                or not all(_valid_number(v) for v in r.transform)):
            issues.append(f"{i}:UNRESOLVED")
            continue
        if not _zero(r.needs_rebuild) or r.constrained is not True:
            issues.append(f"{i}:UNSOLVED")
        if abs(r.setting_m - (origin_setting_m + z)) > length_tol_m:
            issues.append(f"{i}:SETTING")
        angle = 0 if signed_lead_m is None else tau * z / signed_lead_m
        c, s = cos(angle), sin(angle)
        want = (c, s, 0, -s, c, 0, 0, 0, 1, x*(1-c)+y*s, y*(1-c)-x*s, z, 1)
        if any(abs(a-b) > (length_tol_m if 9 <= k < 12 else matrix_tol)
               for k, (a, b) in enumerate(zip(r.transform, want))):
            issues.append(f"{i}:POSE")
    return tuple(issues)
