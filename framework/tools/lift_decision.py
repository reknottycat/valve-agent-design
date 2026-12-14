"""Reproduce the bounded DN200 research decision. No CAD, solver or physical ranking."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from formalgen_lift import ROOT, run_study


REVIEW = ROOT / "framework/evidence/formalgen-lift/2026-12-14"
PINS = {
    "step_readback.txt": "eeeda44b3bbdd4c85c45f385c87c7fa79c154a22776cb7fa227353b504663fae",
    "flow_sections.txt": "9af280ce47eb059bc9cd05dd5a32ad30545d4cbacf95ae9afacc277f2be59d7b",
    "geometry_review.txt": "dafcdfb5cb881ebde9edbe1830d993bda91f0c28b46225460e491a12bcac8987",
    "sections.txt": "49c251ee2ccf077d380f0c75709ad09eadb477b0f04384c554d0b9ab80807ef9",
}


def observations(directory, parent):
    records = {}
    for name, expected in PINS.items():
        raw = (directory / name).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError("REVIEW_CHANGED:" + name)
        records[name] = raw.decode("utf-8").splitlines()
    step = records["step_readback.txt"]
    if not step[0].endswith(parent["parent_geometry_revision"]):
        raise ValueError("WRONG_PARENT_GEOMETRY")
    # Column 4 after the label is %pipe, column 5 is %DN.
    flow = records["flow_sections.txt"]

    def sampled(label, column):
        return [float(line[33:].split()[column]) / 100 for line in flow if line.startswith(label)]

    ellipse = float(step[1].split()[-1])
    throat = sampled("throat normal", 4)
    tilted = sampled("in x130 ", 3)
    outlet = sampled("out x495 ", 3)
    slots = [float(line.split()[6]) for line in flow if line.strip().startswith(("99.990 ", "100.010 "))]
    if not (ellipse < min(throat) and max(tilted) < min(outlet) and 0 < slots[1] < slots[0]):
        raise ValueError("REASSESS_RESEARCH_PRIORITY")
    return ellipse, min(throat), min(tilted), max(tilted), 1 - slots[1] / slots[0]


def first_meeting(ratios, factor):
    return next((h for h in sorted(ratios) if ratios[h] * factor >= 1), None)


def decision(directory=REVIEW):
    with TemporaryDirectory() as out:
        run = run_study(Path(out), review_pose=True)
    if run["status"] != "CONDITIONAL_ARITHMETIC_READY":
        raise ValueError("RESEARCH_BLOCKED:" + str(run["errors"]))
    study = run["study"]
    ellipse, throat, low, high, slot_loss = observations(directory, study["parent"])
    rows = {r["lift_mm"]: r for r in study["candidates"]}
    ratios = {h: Fraction(r["geometric_reference"]["ideal_area_ratio_fraction"]) for h, r in rows.items()}
    selected = first_meeting(ratios, 1)
    if (selected is None or rows[selected]["candidate_id"] != study["T36"]["selected_candidate_id"]
            or study["T36"]["product_decision"] != "HOLD" or not study["T37"]["operator_paused"]):
        raise ValueError("DECISION_CONFLICT")
    lines = [
        "# DN200 研究决策 · 2026-12-14",
        "",
        f"**先核进口过渡段，保留 {selected:g} mm 做几何对照。** 无后缀 522-35.4179，"
        "目标流量 100 m³/h。实物升程、压降和阻力系数均未确定。产品 HOLD，未启动建模、网格或求解。",
        "",
        "## 哪些参数值得改",
        "",
        f"1. **先核进口椭圆短半轴和过渡轮廓。** [57 mm 原始 STEP](step-readback.md) "
        f"在 x = 155 mm 处的面积占 DN200 的 {ellipse:.2%}。"
        f"[旧网格斜切](flow-review.md)在 x = 130 mm 处变换角度后占同版直管的 {low:.2%}–{high:.2%}。"
        "先核内型与壁厚约束。若有调整空间，固定接口和长半轴，单独评估短半轴或轮廓的改变。"
        "固定长半轴时，短半轴增 1% 只使该椭圆面积增 1%。斜切面不代表流线法向截面，旧网格质量未通过。",
        f"2. **保留座孔，分开核对升程与净隙。** 归档中央喉孔五个截面至少为 DN200 的 {throat:.2%}。"
        "[闭态总装和阀盘](geometry-review.md)支持 Ø200 名义孔径。"
        "同一阀杆位置可对应两种盘位。缺少开态胶圈突出量、受载接触和尺寸公差验证，暂缓扩孔。",
        f"3. **保留防转键与导向套。** 跨过键端，局部环隙面积减少 {slot_loss:.2%}。"
        "这只反映小通道的局部变化，不能从主流道面积直接扣除。现有证据不足以支持削键或放大导向间隙。",
        "",
        "## 升程筛选",
        "",
        "在均匀圆环假设下，理想面积比为 h/50。令 c = (有效直径/200) × (有效净隙/h)，长度均用 mm。"
        "修正后达到等面积要求需 c ≥ 50/h。每个姿态的实际 c 均未知。淘汰范围仅限本轮理想等面积筛选。",
        "",
        "| 升程 mm | 理想面积比 | c 下限（精确值） | 本轮处置 |",
        "|---:|---:|---:|---|",
    ]
    for h in sorted(rows):
        if rows[h]["is_parent"]:
            action = "保留历史对照"
        elif ratios[h] < 1:
            action = "未过理想门槛，移出本轮候选"
        elif h == selected:
            action = "优先复核，等面积余量为零"
        else:
            action = "保留备选"
        lines.append(f"| {h:g} | {float(ratios[h]):.2f} | {1 / ratios[h]} | {action} |")
    lines.extend(["", "下表只测试结论对假设的敏感性。每行让所有姿态共用一个假定 c，未用实测数据标定。",
                  "", "| 假定 c | 样本中达到等面积的最小升程 |", "|---:|---|"])
    for percent in (100, 98, 90, 85):
        h = first_meeting(ratios, Fraction(percent, 100))
        label = f"{h:g} mm" if h is not None else "没有候选通过"
        lines.append(f"| {percent / 100:.2f} | {label} |")
    lines.extend(["", "**下一步**　优先核对同版阀座、开态胶圈包络和公差，给各姿态的有效直径与净隙建立有依据的范围。"
                  "若范围跨越门槛，保留不确定状态。若均匀圆环假设不成立，停止使用该公式选型。"
                  "在可比的两档几何和合格的压差证据齐备前，不按流阻排名。", "",
                  "[复算与适用范围](README.md) · [筛选程序](../../../tools/lift_decision.py)"])
    return "\n".join(lines)


if __name__ == "__main__":
    print(decision())
