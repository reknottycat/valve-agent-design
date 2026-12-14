"""Bounded DN200 research proposals. Constraints are scenarios, never approvals."""
import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

import seal_research as seal


@dataclass(frozen=True)
class Option:
    name: str
    basis: str
    question: str
    challenge: str
    triggers: tuple[str, ...]
    capture: bool
    adds_parts: bool
    rectangular: bool = False


# A retention feature describes the proposed geometry, not proven retention.
OPTIONS = (
    Option("轴向矩形槽与弹性 O 形圈", "GB/T 3452.3-2005 §4.2、§5.2、§6.2.2 及 Parker PTD 5705 EN p.20",
           "开态失去对偶面时，圈能否留在槽内？",
           "核对自由状态和压力换向后的环位。若脱槽，停止无约束方案。",
           ("槽形", "胶料"), capture=False, adds_parts=False, rectangular=True),
    Option("燕尾槽与弹性 O 形圈", "Parker PTD 5705 EN p.11 §2.2.3，仅静态防脱类比",
           "缩口能否在开态留圈，同时允许无损装配？",
           "对照装配公差、槽唇损伤及循环后位置。若必须切伤胶圈才能装入，退回修改。",
           ("槽形", "胶料", "座面"), capture=True, adds_parts=False),
    Option("独立压环固定可换异形弹性圈", "项目假设，需另核压环连接与防松",
           "压环能否提供支承而不侵占流道或引入环背旁路？",
           "核紧固件包络与分载，分开测环背及座面漏路。干涉或失去支承时退回修改。",
           ("独立压环", "座面", "胶料"), capture=True, adds_parts=True),
)

# Only the first two concepts use a circular cross-section. No rectangular
# gland dimension table is imported into a dovetail or clamped profile.
PRESSURE = {
    "unknown": "压差方向待核，保留内外压两支，禁止选表取值。",
    "internal": "仅内压假设，核图 4 的 d₇ 与表 2、3、12，反向工况另核。",
    "external": "仅外压假设，核图 5 的 d₈ 与表 2、3、13，反向工况另核。",
}
PROBES = {
    "导向对中": "若接触缺口随倾斜换边，先比较对中前后的低力漏量。无可分辨差异时暂缓收紧公差。",
    "接触带宽度": "若对中后仍只在低载荷漏，控制材料与突出量比较带宽。核压痕及再启阻力，不能只看强关漏量。",
    "压缩限位": "若保载后再启峰值升高，比较有无限位的卸载恢复。若提前分载破坏整周接触，否决该限位位置。",
}


def screen(option, *, require_capture=False, no_added_parts=False):
    if require_capture and not option.capture:
        return "本情景排除，缺独立于对偶面的机械约束"
    if no_added_parts and option.adds_parts:
        return "本情景排除，需要新增零件"
    return "待核"


def report(*, pressure_side="unknown", require_capture=False, no_added_parts=False,
           interference_seat=False, standards_root=None, geometry_root=None):
    baseline = seal.report(standards_root=standards_root, geometry_root=geometry_root)
    domain = seal.data.load_lock()["domain"]
    if domain["medium"] != "seawater" or domain["pose_mode"] != "fixed_held_open":
        raise ValueError("RESEARCH_DOMAIN_CHANGED")
    branch = PRESSURE[pressure_side]
    assumptions = [s for s, active in (("须机械防脱", require_capture),
                                      ("禁止增件", no_added_parts)) if active]
    lines = [baseline, "", "## 阀座候选与反证", "",
             "约束情景 · " + ("、".join(assumptions) or "未指定防脱构造与增件限制") + "。仅作假设比较。",
             "先核原装配与环背旁路。以同版未改件为对照，历史方案不计为新方案。",
             "海水 −2 至 50 °C。先核低温相态、胶料牌号、浸泡后尺寸和受限反力。"
             "材料未知时不选牌号。固定开态不能证明自由开启或回座。"]
    for option in OPTIONS:
        decision = screen(option, require_capture=require_capture, no_added_parts=no_added_parts)
        lines += ["", f"### {option.name} · {decision}", "", option.basis + "。"]
        if decision != "待核":
            continue
        if option.rectangular:
            lines.append("一般液压气动轴向槽的检索分支，需先确认本阀适用性。" + branch)
        else:
            lines.append("另核实际轮廓、公差和支承，禁止套用矩形槽表。")
        lines += [option.question + option.challenge, ""]
        lines.extend(seal.tasks(option.triggers))
        # Nominal clearance and displacement in service can reach the same endpoint.
        lines.extend("- 另查 " + " → ".join(path)
                     for path in seal.paths(option.triggers, via="侵入流道"))
    lines += ["", "## 座圈与阀体接口", ""]
    if interference_seat:
        lines.append("情景假设为过盈配合。查异步冷热历程、材料热膨胀、公差极限及独立止退。"
                     "若仍有足够固持或移动包络碰不到通道，应记录反证，不能认定发生堵塞。")
        lines.extend(seal.tasks(["过盈座圈"]))
    else:
        lines.append("座圈固持方式未指定。先查同版装配、连接和止退，不能把过盈配合当作本阀事实。")
    lines += ["", "## 同件复查与条件分支", "",
              "先区分座面、环背及外漏。在同一件上对照自由回座、强关保载、撤杆再开和再次回座。"
              "各分支均为待验证预测，尚无试验观测。"]
    for cause, probe in PROBES.items():
        lines += ["", f"**{cause}**　{probe}", ""]
        lines.extend(seal.tasks([cause]))
    lines += ["", "## 所需独立证据", ""]
    lines.extend(f"- {target} · {evidence}。" for target, evidence in seal.EVIDENCE.items())
    lines += ["", "**HOLD** · 不按缺失值打分。情景排除不等于产品淘汰，候选仍须逐项取证。"]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pressure-side", choices=PRESSURE, default="unknown")
    parser.add_argument("--require-capture", action="store_true")
    parser.add_argument("--no-added-parts", action="store_true")
    parser.add_argument("--interference-seat", action="store_true")
    parser.add_argument("--standards-root", type=Path)
    parser.add_argument("--geometry-root", type=Path)
    try:
        print(report(**vars(parser.parse_args())))
    except (ValueError, KeyError, OSError, RuntimeError, ImportError) as exc:
        sys.exit("BLOCKED · " + str(exc))
