"""Offline C2 inverse screen. No material prediction, design update or release."""
import argparse
from dataclasses import dataclass, replace
from math import isclose, isfinite, pi, sqrt
from pathlib import Path
import sys

import seal_research as seal


def ordered(lo, hi):
    return 0 < lo <= hi and isfinite(hi)


def check_probe(probe):
    lo, hi = probe
    if not (-1 < lo <= 0 <= hi and isfinite(hi)):
        raise ValueError("PROBE_MUST_INCLUDE_DRY_STATE")


@dataclass(frozen=True)
class Case:
    # Effective dry section c, loaded height H and geometric limits are in mm.
    section: tuple[float, float]
    height: tuple[float, float]
    area_min: float
    squeeze: tuple[float, float]
    fill_limit: float
    plane: float
    before_plane: tuple[float, ...]

    def __post_init__(self):
        if not (ordered(*self.section) and ordered(*self.height) and
                ordered(*self.squeeze) and self.squeeze[1] < 1 and 0 < self.fill_limit < 1
                and 0 < self.area_min < float("inf") and 0 <= self.plane < float("inf")
                and self.before_plane and all(map(isfinite, self.before_plane))):
            raise ValueError("INVALID_SCREEN_INPUT")

    def with_plane(self, plane):
        # Reallocate only the relative plane term. Never count it twice.
        if not 0 <= plane <= self.plane:
            raise ValueError("OUTSIDE_ARCHIVED_PLANE_BUDGET")
        delta = self.plane - plane
        return replace(self, plane=plane, height=(self.height[0]+delta, self.height[1]-delta))

    @property
    def gaps(self):
        # Equal mm and µm values may differ by a roundoff bit. Never count
        # unresolved equality as positive clearance, including in the summary.
        return tuple(0.0 if isclose(g, self.plane, rel_tol=1e-14, abs_tol=1e-15)
                     else g - self.plane for g in self.before_plane)

    def limits(self):
        """Lower and two upper bounds on net fractional volume change."""
        small, large = self.section
        shallow, deep = self.height
        low, high = self.squeeze
        return ((deep / ((1-low)*small))**2 - 1,
                (shallow / ((1-high)*large))**2 - 1,
                4*self.area_min*self.fill_limit / (pi*large**2) - 1)

    def volume_interval(self):
        lower, high, fill = self.limits()
        upper = min(high, fill)
        if isclose(lower, upper, rel_tol=0, abs_tol=1e-12):
            point = 0.0 if max(abs(lower), abs(upper)) <= 1e-12 else (lower+upper)/2
            return point, point
        return (lower, upper) if lower < upper else None

    def propose(self, probe):
        """Intersect the inverse screen with the original dry section range."""
        qlo, qhi = probe
        check_probe(probe)
        low, high = self.squeeze
        lower = max(self.section[0], self.height[1]/((1-low)*sqrt(1+qlo)))
        upper = min(self.section[1], self.height[0]/((1-high)*sqrt(1+qhi)),
                    sqrt(4*self.area_min*self.fill_limit/(pi*(1+qhi))))
        if lower >= upper or isclose(lower, upper, rel_tol=1e-14, abs_tol=1e-15):
            return None
        return replace(self, section=(lower, upper))

    def challenge(self, probe):
        # Forward substitution, including the two *different* adverse corners.
        check_probe(probe)
        qlo, qhi = probe
        c0, c1 = self.section
        small, large = c0*sqrt(1+qlo), c1*sqrt(1+qhi)
        checks = (
            (1-self.height[1]/small, self.squeeze[0], "小端压缩不足"),
            (self.squeeze[1], 1-self.height[0]/large, "大端压缩过高"),
            (self.fill_limit, pi*large**2/(4*self.area_min), "大端填充过高"),
        )
        # Roundoff allowance for algebraically equal endpoints only. Metal contact
        # requires a strictly positive margin even at equality.
        failures = [reason for a, b, reason in checks
                    if a < b and not isclose(a, b, abs_tol=1e-12, rel_tol=0)]
        if min(self.gaps) <= 0:
            failures.append("不能排除金属提前接触")
        return failures


def load_case(path):
    inputs, result, joint = seal.read_archive(path)
    slot = inputs["C2_P01_G14_synchronized_candidate"]
    limits = inputs["screens"]
    corners = result["C2_ratio_only_with_P01_candidate_loaded_H_range"]["extrema"]
    joint_inputs = joint["parameters"]
    if (joint["schema"] != "valve.disc_seal_joint/G14_C2_V02"
            or joint["combined_candidate_not_released"] is not True
            or result["manufacturing_release"] is not False or len(joint["models"]) != 9
            or joint["selected_relative_plane_error_budget_mm"] != slot["relative_plane_error_tolerance_mm"]
            or joint_inputs["groove_depth"] != slot["groove_depth_mm"]
            or joint_inputs["seat_relief_nominal"] != slot["seat_relief_mm"]
            or joint_inputs["seat_relief_selected_tolerance"] != slot["seat_relief_tolerance_mm"]):
        raise ValueError("JOINT_SCOPE_CHANGED")
    # Compare archived numerical scenarios only. No assertion of STEP identity.
    case = Case(
        tuple(corners["installed_CS_mm"][k] for k in ("min", "max")),
        tuple(corners["H_mm"][k] for k in ("min", "max")),
        corners["groove_area_mm2"]["min"],
        (limits["static_general_min_squeeze_screen"], limits["static_general_max_squeeze_screen"]),
        limits["gland_fill_screen_max"], joint["selected_relative_plane_error_budget_mm"],
        tuple(m["selected_min_land_gap_after_deformation_and_relief_tolerance_mm"] for m in joint["models"]))
    if not (isclose(min(case.gaps), joint["minimum_model_land_gap_after_relative_plane_error_mm"],
                    abs_tol=1e-12, rel_tol=0)
            and isclose(case.limits()[2], result["C2_max_total_positive_volume_change_at_85pct_no_gap_credit"],
                        abs_tol=1e-12, rel_tol=0)):
        raise ValueError("ARCHIVED_BOUND_MISMATCH")
    return case


def report(path, probe, plane):
    case = load_case(path)
    changed = case.with_plane(plane)
    options = [("原方案", case), ("只筛胶圈", case.propose(probe)),
               ("只减平面误差", changed), ("联合复核", changed.propose(probe))]
    rows = ["# C2 历史研究条件下的反证", "",
            f"体积变化探针 {probe[0]:+.2%} 至 {probe[1]:+.2%}。包含干态，不代表实测海水溶胀。",
            "比较固定中心圆、圆截面与刚性阀座假设下的数值记录。未确认同版实物或开态净隙。",
            f"相对平面误差临界值约 {min(case.before_plane)*1000:.6f} μm。正间隙要求严格低于未舍入值。",
            "", "| 方案 | 等效干线径 mm | 三条研究线的体积变化交集 | 平面预算 μm | 最小金属间隙 μm | 正间隙组 | 处置 |",
            "|---|---|---|---:|---:|---:|---|"]
    for label, option in options:
        if option is None:
            rows.append(f"| {label} | 无正宽度选区 | — | — | — | — | 暂缓 |")
            continue
        interval = option.volume_interval()
        band = "空" if interval is None else f"{interval[0]:+.5%} 至 {interval[1]:+.5%}"
        a, b = option.section
        decision = "、".join(option.challenge(probe)) or "仅保留待测"
        rows.append(f"| {label} | {a:.7f}–{b:.7f} | {band} | {option.plane*1000:.3f} | "
                    f"{min(option.gaps)*1000:+.6f} | {sum(g>0 for g in option.gaps)}/{len(option.gaps)} | {decision} |")
    rows += ["", "选区端点仅为数学边界。实测误差、全周变化与受载变形均需留量。数值分组不代表概率。"]
    if min(changed.gaps) > 0:
        rows.append(f"若额外闭合量达到约 {min(changed.gaps)*1000:.6f} μm，最不利组将失去正间隙。")
    rows += ["", "## 变更触发的待核假设，均非实测故障", ""]
    rows.extend(seal.tasks({"胶圈分档", "相对平面误差"}))
    rows += ["", "**HOLD** · 先核同版整周间隙和量测不确定度，再核工作状态截面、受限反力与分路泄漏。"
             "未运行 CAD、求解或实物试验。"]
    return "\n".join(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdr1", type=Path, required=True)
    parser.add_argument("--volume-probe-pct", type=float, nargs=2, required=True, metavar=("LO", "HI"))
    parser.add_argument("--plane-budget-um", type=float, required=True)
    args = parser.parse_args()
    try:
        print(report(args.pdr1, tuple(x/100 for x in args.volume_probe_pct), args.plane_budget_um/1000))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, OverflowError) as exc:
        sys.exit("BLOCKED · " + str(exc))
