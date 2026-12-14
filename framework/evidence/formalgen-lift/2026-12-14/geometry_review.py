"""Read frozen DN200 records only. No CAD import or execution of archived code.

Optional stdin: original historical C2 build_report.json, never the drawing or STEP.
"""
import argparse
from decimal import Decimal
import hashlib
import json
from math import dist, isclose, pi
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[4]
SOURCES = ROOT / "research/reusable-framework-20261022/sources"
CAD = ROOT / "framework/cad"
R1_BUILD = "a4b929f4ee85ff7d86c80743fed60b3817363e3b3a2a068f2232eaf260815dce"
CLOSED_STEP = "4720192e2fb9d4c26b9a4b2be521d29508667eda67bd9301a9273df11c570fff"
# Report-rounding comparison in mm only. Not a machining or contact tolerance.
EPS = 1e-6


def require(ok, context):
    if not ok:
        raise ValueError(context)


def checked(raw, sha, name):
    require(hashlib.sha256(raw).hexdigest() == sha, f"unexpected bytes: {name}")
    return raw


def read(path, sha):
    return checked(path.read_bytes(), sha, path.relative_to(ROOT))


def box(solid):
    b = solid["bbox_imported_units"]
    return [v for pair in zip(b["min"], b["max"]) for v in pair]


def extract_faces(raw, disc_shell, seat_shell, transformations):
    """Only for the three hash-pinned files with reviewed face order and placement."""
    require("SI_UNIT(.MILLI.,.METRE.)" in raw, "unexpected length units")
    entities = {int(k): "".join(v.split()) for k, v in re.findall(r"#(\d+)\s*=\s*([^;]+);", raw)}

    def refs(key):
        return list(map(int, re.findall(r"#(\d+)", entities[key])))

    def vector(key):
        return tuple(map(float, entities[key].split(",(")[-1].rstrip(")").split(",")))

    def radius(key):
        return float(entities[key].split(",")[-1].rstrip(")"))

    for transformation in transformations:
        src, dst = refs(transformation)
        require([vector(k) for k in refs(src)] == [vector(k) for k in refs(dst)], "nonidentity placement")

    def plane(shell, face):
        require(face in refs(shell), f"face {face} on unexpected shell")
        *bounds, surface = refs(face)
        origin, axis, _ = refs(refs(surface)[0])
        z = vector(origin)[2]
        require(entities[surface].startswith("PLANE(") and vector(axis) == (0, 0, 1), "nonaxial normal")
        radii = []
        for bound in bounds:
            for oriented_edge in refs(refs(bound)[0]):
                edge = refs(oriented_edge)[-1]
                curve = refs(refs(edge)[-1])[0]
                if entities[curve].startswith("CIRCLE("):
                    center = vector(refs(refs(curve)[0])[0])
                    require(dist(center, (300, 0, z)) < EPS, "off-axis circle")
                    radii.append(radius(curve))
        return z, sorted(radii)

    # Shell IDs differ after serialization. Use zero-based positions within each
    # reviewed shell and then check surface type, orientation and bounding curves.
    profile = {}
    if disc_shell is not None:
        faces = refs(disc_shell)
        require(len(faces) == 34, "disc face count")
        profile["disc"] = [plane(disc_shell, faces[i]) for i in (22, 1, 16)]
    if seat_shell is not None:
        faces = refs(seat_shell)
        require(len(faces) == 40, "seat face count")
        bore = refs(faces[26])[-1]
        require(entities[bore].startswith("CYLINDRICAL_SURFACE("), "bore missing")
        center, axis, _ = refs(refs(bore)[0])
        require(vector(center)[:2] == (300, 0) and vector(axis) == (0, 0, -1), "bore axis")
        profile["seat"] = (radius(bore), plane(seat_shell, faces[29]),
                           [plane(seat_shell, faces[i]) for i in range(4, 25, 4)])
    return profile


def review_faces(assembly, disc, lock):
    folder = ROOT / "framework/providers/step-roundtrip"
    report = json.loads(read(folder / "result.json", "073fb1fbdd16c71565904e0fc342a4b90c1f52b77e35f68ea1049aa4b4d7e288"))
    require(report["source"]["sha256"] == CLOSED_STEP and report["numerical_roundtrip_passed"] is True
            and report["output"]["length_units"] == [".MILLI.,.METRE."], "roundtrip provenance")
    raw = read(folder / "actual/roundtrip.step", report["output"]["sha256"]).decode()
    profile = extract_faces(raw, 66, 7598, (2190, 10626))
    if assembly:
        source = checked(assembly.read_bytes(), CLOSED_STEP, "AGR1 closed assembly")
        require(extract_faces(source.decode(), 66, 7492, (2180, 10520)) == profile, "original assembly mismatch")
    if disc:
        source = checked(disc.read_bytes(), lock["geometry_sources"]["source/disc_AGR1.step"], "AGR1 disc")
        require(extract_faces(source.decode(), 16, None, ())["disc"] == profile["disc"], "original disc mismatch")
    (inside, lip), (outside, rim), (floor, groove) = profile["disc"]
    bore_radius, (inner, inner_edges), lands = profile["seat"]
    require(inner_edges == [bore_radius] + [112.5]*6, "inner land mismatch")
    outer, edges = lands[0]
    require(all(p == lands[0] for p in lands) and edges == [112.5, 114], "stop arcs")
    require(inside == outside and inner_edges[0] < lip[0] < rim[0] < edges[0] < edges[1] < rim[1],
            "non-overlapping profiles")
    gaps = (inside - inner, floor - inner, outside - outer)
    lines = [f"AGR1 archived STEP: bore diameter {2*bore_radius:g} mm; seat levels {inner:g}/{outer:g} mm",
             f"Disc lips r {lip[0]:.6f}/{rim[0]:.6f}, groove floor r {groove[0]:.6f}/{groove[1]:.6f} mm",
             "Conditional axial metal-plane offsets (inner land / groove floor / outer stop), no rubber:"]
    for h in (0, 50, 57):
        lines.append(f"h={h} mm: " + " / ".join(f"{h+g:.3f}" for g in gaps) + " mm")
    return lines


def review(build_raw=None, assembly=None, disc=None):
    lock_file = ROOT / "framework/evidence/data-revalidation/v1.0.0/baseline.lock.json"
    lock = json.loads(read(lock_file, "88b143e2e982ee65acba5556cd2f4f22cb87ce2521949469858fd88dc34f93f0"))
    require(lock["model_id"] == "522-35.4179", "wrong variant")
    for page, sha in enumerate((
        "6822a4f4945d2b9e04f5c1e1ef2905031dd41053c39ef2f45e6146e1af4d7131",
        "15b7e7e33b9cceb7c0f9ee2300dad2ba3636c402c1ab8f626000e51d3172db6b",
    ), 1):
        read(ROOT / f"图纸/522-35.4179СБ л{page}.jpg", sha)
    lines = ["522-35.4179 | 2 drawing hashes matched (interpretation reviewed manually)"]

    def archived(name):
        path = CAD / "p08-pose" / name
        return json.loads(read(path, lock["repository_files"][path.relative_to(ROOT).as_posix()]))

    pose = archived("pose_chain.json")
    fdg = archived("FDG1_验证摘要.json")
    inputs = fdg["geometry_results"]["inputs"]
    moving = fdg["independent_export_review"]["pose_identity"]
    require(moving == pose["historical_pose_identity"] and inputs["pose"] == pose["nominal_pose"],
            "archived pose disagreement")
    require(pose["historical_tested_hashes"]["output/AGR1_open_seal_omitted_proxy_main_mm.step"]
            == lock["geometry_revision"], "wrong parent domain")
    require(pose["actual_product_seat_datum_verified"] is False
            and inputs["rubber_geometry"].startswith("OMITTED:")
            and inputs["manufacturing_release"] is False, "review assumptions changed")

    # Both saved imports are of the same assembly. Do not treat them as two specimens.
    closed, other = [json.loads(read(CAD / name, sha)) for name, sha in (
        ("agr1_actual_probe.json", "6f3aa673d3ae29311502ef7a4a2c15ba6fcb0c8e1733ac3f42c6b87bcdda62e9"),
        ("independent_probe.json", "43321cb01c150796f981bc533c0b1481fd71e68c74993fc418e4b57353e0771f"),
    )]
    require(closed["sha256"] == other["sha256"] == CLOSED_STEP
            and closed["STEP_length_SI_declarations"] == other["STEP_length_SI_declarations"] == [".MILLI.,.METRE."]
            and closed["solids"] == other["solids"] and len(closed["solids"]) == 12, "closed records differ")
    solids = closed["solids"]
    matched = {}
    for name, record in moving.items():
        opened = record["bbox_mm"]
        dz = record["source_translation_z_mm"]
        require(dz == inputs["pose"]["disc_lift_mm"], "inconsistent translation")
        target = opened[:4] + [z - dz for z in opened[4:]]
        matches = [s for s in solids if dist(box(s), target) < EPS]
        require(len(matches) == 1, "missing/ambiguous closed envelope: " + name)
        match = matches[0]
        matched[name] = match["index"]
        lines.append(f"{name}: closed solid {match['index']}, z {box(match)[4]:.6f}..{box(match)[5]:.6f}"
                     f" -> {opened[4]:.6f}..{opened[5]:.6f} mm, delta {dz} mm")
    require(len(set(matched.values())) == len(matched) == 4, "non-unique part correspondence")

    lines.extend(review_faces(assembly, disc, lock))
    kin = json.loads(read(SOURCES / "sources_C2_T15_calc_results.json.txt",
                          "86d6f34436dee70b714cddc0d8f8dea05da2ef40e146565dacb5c56b03ad165c"))
    require(kin["parameters_sha256"] == lock["geometry_sources"]["source/C2_parameters.json"],
            "unrelated C2 calculation")
    if build_raw is not None:
        build = json.loads(checked(build_raw, R1_BUILD, "C2 build_report"))
        require(build["parameters_sha256"] == kin["parameters_sha256"]
                and build["builder_code_sha256"] == lock["geometry_sources"]["source/C2_build_lift_model.py"]
                and build["manufacturing_authorized"] is False, "C2 provenance")
        p = build["parameters"]["values"]
        shut, opened = [build["poses"][k] for k in ("check_closed", "open")]
        require(shut["stem_retraction_mm"] == opened["stem_retraction_mm"] == p["stem_travel"]["value"]
                and shut["disc_lift_mm"] == 0 < opened["disc_lift_mm"] == p["disc_max_lift"]["value"],
                "C2 counterexample not reproduced")
        lines.append(f"C2 stem {shut['stem_retraction_mm']:g} mm -> check_closed lift {shut['disc_lift_mm']:g} mm"
                     f" OR open lift {opened['disc_lift_mm']:g} mm (archived imposed poses)")
        # Find a compatible envelope, not proof of identity or face contact.
        od, thickness, diameter = [p[k]["value"] for k in ("seat_od", "seat_thickness", "bore")]
        z = p["chamber_floor_z"]["value"] + p["seat_proud_height"]["value"]
        seats = [s for s in solids if dist(s["bbox_imported_units"]["length"], [od, od, thickness]) < EPS
                 and abs(box(s)[-1] - z) < EPS]
        require(len(seats) == 1, "ambiguous seat envelope")
        seat = seats[0]
        c2_volume = pi * (od**2 - diameter**2) * thickness / 4
        require(isclose(c2_volume, opened["parts"]["seat_ring"]["volume_mm3"], rel_tol=1e-12)
                and isclose(c2_volume / thickness, kin["normalized_static_relations"]["seat_annular_area_mm2"],
                            rel_tol=1e-12), "C2 annulus mismatch")
        v = seat["volume_imported_units_cubed"]
        lines.append(f"Seat envelope candidate {seat['index']}, z top {z:g} mm, {seat['face_count']} faces;"
                     f" AGR1 {v:.3f} vs C2 {c2_volume:.3f} mm^3, delta {v-c2_volume:.3f} mm^3")
    else:
        lines.append("C2 build comparison NOT RUN (provide --c2-stdin for full replay)")

    # Read reported reactions, not a new solution. Check only printed scalar balance.
    crm = read(SOURCES / "CRM1.txt", "bd749f2cda934510fc3ac80d55d3e045543c47fe9235ba21244c9f047bf4e133").decode()
    rows = re.findall(r"^([\d.]+) kN ([\d.]+) mm ([\d.]+) kN ([\d.]+) kN ", crm, re.M)
    require(len(rows) == 5, "CRM1 row count")
    for row in rows:
        rubber, clearance, inner, outer = map(Decimal, row)
        require(rubber + inner + outer == Decimal("7.2"), "CRM1 printed balance")
        lines.append(f"CRM1 allowance {clearance} mm | rubber/inner/outer {rubber}/{inner}/{outer} kN")
    lines.append("Seat datum, effective diameter, loaded gap and natural lift UNKNOWN | product HOLD")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--c2-stdin", action="store_true", help="verify historical C2 build report from stdin")
    parser.add_argument("--assembly", type=Path, help="optional pinned original AGR1 closed assembly")
    parser.add_argument("--disc", type=Path, help="optional pinned original FDG1 disc source")
    args = parser.parse_args()
    print(review(sys.stdin.buffer.read() if args.c2_stdin else None, args.assembly, args.disc))
    for role in ("assembly", "disc"):
        if getattr(args, role):
            print(f"Original {role}: SHA-256, face counts and selected STEP dimensions match", file=sys.stderr)
