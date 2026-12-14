"""Read-only DN200 seal prerequisite review. No CAD, solver, scheduling or release."""
import argparse
from io import BytesIO
from math import isclose, sqrt
from pathlib import Path
import sys
from collections import defaultdict
from zipfile import ZipFile

import data_revalidation as data
from formalgen_lift import check_inputs, check_pose_records


# Byte identity from docs/engineering/PRODUCT_INDEX.json. No private archive in Git.
PDR1 = "5c18bba335024b2c64026e73f0f1c834aef702bbc78979c88f8cf7c7cefb323b"
SITES = (
    ("阀座内漏", ("seat_source.step", "disc_AGR1.step"), "缺开态胶圈轮廓与受载接触基准"),
    ("阀杆填料外漏", ("stem_source.step", "cover_AGR1.step"), "参数封口不能代表填料接触与摩擦"),
    ("体盖接合处外漏", ("body_source.step", "cover_AGR1.step", "gasket_2mm_uncompressed_envelope.step"),
     "垫片为未压缩包络，缺预紧、压缩后基准与装配公差"),
)

# Each edge is a reason to review a dependency, never a predicted failure.
EDGES = {
    "胶圈分档": ("胶圈接触", "防脱与挤出", "采购与更换", "加工检验"),
    "相对平面误差": ("止挡分载", "受载位移", "加工检验"),
    "止挡分载": ("胶圈接触", "阀杆与压鞋载荷", "局部壁厚"),
    "独立压环": ("紧固与松脱", "开态包络", "采购与更换", "低压侧支承"),
    "紧固与松脱": ("局部壁厚", "防脱与挤出", "加工检验", "保持件移位"),
    "过盈座圈": ("温差与剩余过盈",),
    "温差与剩余过盈": ("固持不足",),
    "固持不足": ("座圈移位",),
    "座圈移位": ("侵入流道",),
    "保持件移位": ("侵入流道",),
    "侵入流道": ("流道连通",),
    "导向对中": ("胶圈接触", "操作扭矩与回座", "加工检验"),
    "接触带宽度": ("胶圈接触", "加工检验"),
    "压缩限位": ("受载位移", "限位分载", "加工检验"),
    "限位分载": ("阀杆与压鞋载荷", "局部壁厚"),
    "槽形": ("局部壁厚", "防脱与挤出", "加工检验", "胶圈接触"),
    "座面": ("胶圈接触", "开态包络", "局部壁厚", "加工检验"),
    "泄压通道": ("低压侧支承", "流道连通", "加工检验"),
    "受载位移": ("胶圈接触", "开态包络"),
    "胶料": ("胶圈接触", "开态包络", "介质与老化", "采购与更换"),
    "低压侧支承": ("防脱与挤出",),
    "防脱与挤出": ("阀座内漏", "寿命", "开态包络"),
    "胶圈接触": ("阀座内漏", "关闭反力", "寿命"),
    "关闭反力": ("阀杆与压鞋载荷", "操作扭矩与回座"),
    "开态包络": ("流道连通",),
    "流道连通": ("流通面积与压降",),
    "局部壁厚": ("阀盘与阀座强度",),
    "加工检验": ("制造成本",),
    "采购与更换": ("制造成本", "寿命"),
    "介质与老化": ("寿命", "防脱与挤出"),
}

# Review evidence is independent of the calculations that raised the question.
EVIDENCE = {
    "阀座内漏": "核接触带及压差方向，补同版关闭载荷、分路泄漏原始记录和批准限值",
    "寿命": "核磨损、老化与永久变形，补介质相容性、循环前后泄漏与拆检报告",
    "阀杆与压鞋载荷": "复算受限反力与传力链，核对材料、允许载荷和压鞋接触",
    "操作扭矩与回座": "核摩擦和启闭阻力，分别验证强制关闭与自由回座",
    "流通面积与压降": "核开态胶圈及过流边界，补同工况同取压定义的压差证据",
    "阀盘与阀座强度": "核槽底与退让处最小厚度、局部应力及加工公差",
    "制造成本": "核采购、加工与检验差异，补同批量的 BOM、报价和工时",
}

# The same parameter name must mean the same physical quantity in both revisions.
FIELDS = {
    "槽形": ("groove_depth", "mouth_sharp", "wall_deg", "lip_R", "bottom_R"),
    "座面": ("seat_relief", "relative_plane", "stop_"),
    "泄压通道": ("vent_",),
    "受载位移": ("allowed_loaded_",),
}


def changes(old, new):
    changed = set()
    for k in (old.keys() | new.keys()) - {"status"}:
        if k in old and k in new and old[k] == new[k] and old[k] is not None:
            continue
        groups = [group for group, prefixes in FIELDS.items() if k.startswith(prefixes)]
        if len(groups) != 1:
            raise ValueError("UNMAPPED_PARAMETER:" + k)
        changed.add(groups[0])
    return changed


def paths(triggers, *, via=None):
    """Find a shortest path to each observation, optionally through a mechanism."""
    result = []
    for root in sorted(triggers):
        if root not in EDGES:
            raise ValueError("UNMAPPED_CHANGE:" + root)
        seen = {(root, via is None or root == via)}
        queue = [(root,)]
        for chain in queue:
            passed = via is None or via in chain
            if chain[-1] not in EDGES and passed:
                result.append(chain)
            for child in EDGES.get(chain[-1], ()):
                state = (child, passed or child == via)
                if state not in seen:
                    queue.append(chain + (child,))
                    seen.add(state)
    return result


def tasks(triggers):
    """Group repeat checks by deliverable. Show one causal path and all its triggers."""
    grouped = defaultdict(list)
    for chain in paths(triggers):
        grouped[chain[-1]].append(chain)
    for target, chains in grouped.items():
        example = min(chains, key=len)
        others = [chain[0] for chain in chains if chain != example]
        suffix = "（另受" + "、".join(others) + "影响）" if others else ""
        if target not in EVIDENCE:
            raise ValueError("NO_REVIEW_CRITERION:" + target)
        yield "- " + " → ".join(example) + suffix


def read_archive(path):
    raw = data.read_relative(path.parent, path.name)
    if data.digest(raw) != PDR1:
        raise ValueError("PDR1_IDENTITY_MISMATCH")
    with ZipFile(BytesIO(raw)) as archive:
        inputs, result, review = [data.parse_json(archive.read("PDR1/" + name + ".json"))
                                  for name in ("source/SGR1/INPUTS", "source/SGR1/RESULTS",
                                               "review/INDEPENDENT_STEP_SEAL")]
        joint = data.parse_json(archive.read("PDR1/JOINT_DISC_SEAL_RESULTS.json"))
    if (inputs["study_only"] is not True or inputs["manufacturing_release"] is not False
            or review["C1_full_disc_STEP_exists"] is not False):
        raise ValueError("PDR1_SCOPE_CHANGED")
    return inputs, result, joint


def compare_archive(path):
    inputs, result, _ = read_archive(path)
    slot = {"A05": inputs["A05"], "C1": inputs["C1_proposed_unloaded_geometry_only"],
            "C2": inputs["C2_P01_G14_synchronized_candidate"]}
    ring = inputs["ring"]
    section = ring["free_CS_mm"]
    installed = section * sqrt((ring["free_ID_mm"] + section) / ring["mean_D_mm"])
    ratios = {}
    for name, shape in slot.items():
        dry = 1 - (shape["groove_depth_mm"] + shape["seat_relief_mm"]) / installed
        if not isclose(dry, result[name + "_nominal"]["squeeze_dry_fraction"], rel_tol=0, abs_tol=1e-12):
            raise ValueError("DRY_REPLAY_MISMATCH:" + name)
        ratios[name] = dry
    lines = ["", "## PDR1 历史方案复核", "",
             "仅对照早期设计。C1 只有中间参数，不能当作完整阀盘。没有与 FDG1 建立同版对应。",
             "三组名义干压缩率重算一致。受载位移为研究假设。"]
    if slot["A05"]["seat_relief_tolerance_mm"] is None:
        lines.append("- A05 退让量公差缺失，禁止以零公差替代。")
    for left, right in (("A05", "C2"), ("C1", "C2")):
        triggers = changes(slot[left], slot[right])
        lines.extend(["", f"### {left} → {right}", ""])
        if isclose(ratios[left], ratios[right], abs_tol=1e-12, rel_tol=0):
            lines.append("名义干压缩率相同，仍需核对结构差异。")
        a, b = (result[n + "_nominal"]["initial_capture_per_side_mm"] for n in (left, right))
        if not isclose(a, b, abs_tol=1e-12, rel_tol=0):
            lines.append("归档初始单侧防脱余量不同，需复核低压侧支承、挤出与防脱。")
        lines.append("变更或定义缺项涉及" + "、".join(sorted(triggers)) + "。以下为待复查路径。")
        lines.extend(tasks(triggers))
    lines.extend(["", "### 胶料与工况仍需核对", ""])
    if result["specific_compound_confined_force_curve"] is None:
        lines.extend(tasks({"胶料"}))
    for field, need in (("operating_ring_CS_thermal_swelling_aging_bound", "工作截面温胀与老化范围"),
                        ("specific_compound_confined_force_curve", "指定胶料受限反力曲线"),
                        ("leakage_acceptance", "泄漏验收依据")):
        if result[field] is None:
            lines.append(f"\n缺少{need}。")
    lines.extend(["", "### 关闭复查项所需的证据", ""])
    lines.extend(f"- **{title}**　{need}。" for title, need in EVIDENCE.items())
    return lines


def report(pdr1=None, standards_root=None, geometry_root=None, root=data.ROOT):
    base, _, inputs = check_inputs(root)
    check_pose_records(root, base, inputs)
    lock = data.load_lock(root / data.EVIDENCE.relative_to(data.ROOT))
    files, receipt = data.capture(root, lock["repository_files"])
    if len(files) != receipt["expected"]:
        raise ValueError("CHANGED_REPOSITORY_INPUT")
    fdg = data.parse_json(files["framework/cad/p08-pose/FDG1_验证摘要.json"])
    spec = fdg["geometry_results"]["inputs"]
    manifest = {x["file"] for x in fdg["source_manifest"]["sources"]}
    if (lock["model_id"] != "522-35.4179" or not spec["rubber_geometry"].startswith("OMITTED")
            or spec["manufacturing_release"] is not False
            or not inputs["projection_checks"]["seat_datum_unverified"]):
        raise ValueError("SEAL_SCOPE_CHANGED")
    lines = [f"# {lock['model_id']} 密封研究前置检查", "",
             f"研究基线 {lock['study_id']}。开态流道省略胶圈。禁止用闭态压缩量替代开态净隙。",
             "", "## 由装配记录定位的三处检查", ""]
    for name, components, missing in SITES:
        if not set(components) <= manifest:
            raise ValueError("INTERFACE_NOT_BOUND:" + name)
        lines.append(f"- {name} · {'、'.join(components)} · {missing}。")
    if geometry_root is None:
        lines.append("\n未挂载 FDG1 原件，仅核对记录。")
    else:
        _, checked = data.capture(geometry_root, lock["geometry_sources"])
        absent = [r["path"] for r in checked["files"] if r["status"] == "MISSING"]
        if checked["verified"] + len(absent) != checked["expected"]:
            raise ValueError("FDG1_INPUT_CHANGED_OR_UNSAFE")
        lines.append(f"\nFDG1 原件核对 {checked['verified']}/{checked['expected']}。")
        if absent:
            lines.append("缺件 · " + "、".join(absent) + "。整套重载受阻。")
    if standards_root is None:
        lines.append("\n未挂载标准快照，未复核批准限值。")
    else:
        info = data.audit_standards(standards_root)
        lines.append(f"\n标准快照 {info['commit'][:7]} · {info['record_count']} 条 · "
                     f"验收卡 {info['acceptance_status']} · 全卡待定数值 {info['pending_numeric_limits_count']} 项。")
    if pdr1 is None:
        lines.append("\n未挂载 PDR1，未执行历史方案比较。")
    else:
        lines.extend(compare_archive(pdr1))
    lines.extend(["", "## 下一项可独立核查的工作", "",
                  "- 查原始要求和适用标准，分别核实三路泄漏依据、工况、关闭载荷及检测限。",
                  "- 先确认同版胶圈截面、公差和开态轮廓，再核查受载接触和低压侧支承。",
                  "- 先保留独立候选，取得同边界的试验、寿命与制造依据后再比较。",
                  "", "**HOLD** · 仅生成复查任务。未验证密封、压降、启闭、寿命或成本，未运行 CAD、网格或求解。"])
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("--pdr1", "--standards-root", "--geometry-root"):
        p.add_argument(option, type=Path)
    try:
        print(report(**vars(p.parse_args())))
    except (ValueError, KeyError, OSError, RuntimeError, ImportError) as exc:
        sys.exit("BLOCKED · " + str(exc))
