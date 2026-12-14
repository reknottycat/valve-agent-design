"""Read selected finite boundaries of one frozen STEP as text. No kernel or imports of model code."""
from collections import defaultdict
from hashlib import sha256
from math import atan2, degrees, hypot, pi
from pathlib import Path
import re
import sys

PIN = "a9aeb45996a388a3d894f69605205c70c25edd154adc6d3c71658329a730e787"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def review(file):
    raw = file.read_bytes()
    require(sha256(raw).hexdigest() == PIN, "Expected original archived 57 mm STEP")
    # Entity numbers and simplified syntax are specific to this exact AP214 export.
    rows = {int(k): " ".join(s.split()) for k, s in
            re.findall(r"#(\d+)\s*=\s*(.*?);", raw.decode("latin1"), re.S)}

    def refs(i, name=""):
        require(rows[i].startswith(name), f"Unexpected entity #{i}")
        return [int(v) for v in re.findall(r"#(\d+)", rows[i])]

    def xyz(i):
        return tuple(map(float, rows[i].split("(")[-1].rstrip(")").split(",")))

    def axes(i):
        placement = refs(i)[0]
        return tuple(xyz(j) for j in refs(placement, "AXIS2_PLACEMENT_3D"))

    def radius(i):
        return float(rows[i].split(",")[-1].rstrip(")"))

    representation = refs(10, "ADVANCED_BREP_SHAPE_REPRESENTATION")
    require(15 in representation and 9642 in refs(representation[-1])
            and "SI_UNIT(.MILLI.,.METRE.)" in rows[9642], "Unconfirmed unit or solid")
    shell, void = refs(15, "BREP_WITH_VOIDS")
    exterior = refs(shell, "CLOSED_SHELL")
    interior = refs(refs(void, "ORIENTED_CLOSED_SHELL")[0], "CLOSED_SHELL")
    require(len(exterior) + len(interior) == 132, "Wrong face inventory")
    bounds, surfaces, owners = {}, {}, defaultdict(list)
    for face in exterior:
        *rings, surfaces[face] = refs(face, "ADVANCED_FACE")
        bounds[face] = []
        for ring in rings:
            loop, = refs(ring, "FACE_BOUND")
            edges, oriented = [], []
            for use in refs(loop, "EDGE_LOOP"):
                edge, = refs(use, "ORIENTED_EDGE")
                a, b, _ = refs(edge, "EDGE_CURVE")
                oriented.append((a, b) if rows[use].endswith(".T.)") else (b, a))
                edges.append(edge)
                owners[edge].append(face)
            require(all(x[1] == y[0] for x, y in zip(oriented, oriented[1:] + oriented[:1])),
                    f"Unclosed loop #{loop}")
            bounds[face].append(edges)

    def curve(edge, kind=""):
        a, b, link = refs(edge)
        c = refs(link, "SURFACE_CURVE")[0]
        refs(c, kind)
        return c, a == b

    def plane(face):
        i = surfaces[face]
        refs(i, "PLANE")
        centre, axis, _ = axes(i)
        require(axis == (0, 0, 1), "Expected horizontal plane")
        return centre[2]

    def cylinder(face):
        i = surfaces[face]
        refs(i, "CYLINDRICAL_SURFACE")
        centre, axis, _ = axes(i)
        require(centre[:2] == (300, 0) and abs(axis[2]) == 1, "Not coaxial")
        return radius(i)

    def full_ring(edge, face):
        c, closed = curve(edge, "CIRCLE")
        centre, axis, _ = axes(c)
        require(closed and [edge] in bounds[face] and abs(axis[2]) == 1 and
                abs(centre[0]-300) < 1e-8 and abs(centre[1]) < 1e-8
                and centre[2] == plane(face), "Not a complete planar ring")
        return radius(c)

    for e, c, x in [(5241, 5245, 300), (5265, 5267, 300), (5293, 5297, 155)]:
        require(curve(e, "ELLIPSE") == (c, x == 155), "Wrong ellipse trim")
        require(axes(c) == ((x, 0, -80), (1, 0, 0), (0, 1, 0)), "Wrong ellipse placement")
        require(sorted(owners[e]) == ([5289, 5436] if x == 155 else [5237, 5289]), "Wrong owners")
    major, minor = map(float, rows[5297].rstrip(")").split(",")[-2:])
    throat = full_ring(4143, 3887)
    require(4407 in owners[4143] and cylinder(4407) == throat, "Missing shared throat edge")
    print(f"57 mm proxy only | {len(exterior)} outer + {len(interior)} inner faces | SHA256 {PIN}")
    print(f"#5297 closed area {pi*major*minor:.2f} mm2 | #4143 diameter {2*throat:g} mm"
          f" | area ratio {major*minor/throat**2:.6f}")

    # For the 7 degree sample, check arcs of the outer land and the inner step.
    # The two straight end cuts of the land lie on opposite sides of this ray.
    def span(e):
        c, closed = curve(e, "CIRCLE")
        centre, axis, start = axes(c)
        require(not closed and axis == (0, 0, 1) and start == (1, 0, 0)
                and rows[e].endswith(".T.)") and hypot(centre[0]-300, centre[1]) < 1e-8,
                "Wrong trimmed arc")
        angles = []
        for v in refs(e)[:2]:
            x, y, z = xyz(refs(v, "VERTEX_POINT")[0])
            require(abs(z-centre[2]) < 1e-8, "Arc elevation mismatch")
            angles.append(degrees(atan2(y, x-300)))
        require(0 < angles[0] < 7 < angles[1] < 60, "Probe not on sector")
        return radius(c)

    require(2194 in owners[2223] and 2194 in owners[1836] and 3887 in owners[3892]
            and 4171 in owners[3892] and 4171 in owners[2223], "Step faces disconnected")
    for edge in (2173, 2200):
        curve(edge, "LINE")
        require(2194 in owners[edge], "Missing sector end cut")
        ends = [xyz(refs(v)[0]) for v in refs(edge)[:2]]
        angles = [degrees(atan2(y, x-300)) for x, y, _ in ends]
        require((max(angles) < 7 if edge == 2173 else min(angles) > 7), "End cut crosses sample")
    require(throat < 100.5 < 106.5 < span(3892) == span(2223) == cylinder(4171)
            < 113.5 < span(1836), "Sample not on expected radial band")
    require([len(bounds[f]) for f in (9307, 9105, 8903)] == [1, 2, 2], "Extra disc trims")
    require(100.5 < full_ring(9255, 9307)
            and full_ring(9109, 9105) < 106.5 < full_ring(9079, 9105)
            and full_ring(8910, 8903) < 113.5 < full_ring(8852, 8903), "Disc trims")
    require(len({plane(f) for f in (2013, 2343, 2640, 2937, 3234, 3531)}) == 1
            and plane(2013) < plane(3887) < plane(2194), "Relief levels")
    archive = Path(__file__).with_name("sections.txt").read_text()
    for r, floor, roof in [(100.5, 3887, 9307), (106.5, 3887, 9105), (113.5, 2194, 8903)]:
        pair = (plane(floor), plane(roof))
        row, = [s for s in archive.splitlines() if s.startswith(f"{r} 7 ")]
        require(tuple(map(float, row.split()[2].split(","))) == pair, "v22 pair differs")
        print(f"r={r} mm 7 deg | #{floor} to #{roof} | axial {pair[1]-pair[0]:.2f} mm | v22 pair matches")

    require(5101 in owners[5129] and 5530 in owners[5404] and 8272 in owners[8276]
            and full_ring(5129, 5397) == cylinder(5101)
            and full_ring(5404, 5397) == cylinder(5530)
            and full_ring(8276, 8806) == cylinder(8272), "Guide trims")
    require(len(bounds[5530]) == 3 and len(bounds[8272][0]) > 4, "Guide cutouts missing")
    print(f"Guide support radii difference {cylinder(5530)-cylinder(8272):g} mm (trimmed surfaces)"
          f" | opposed ring planes {plane(5397)-plane(8806):g} mm apart")
    print("No closed contact, seal, 50 mm geometry, pressure or conformity inferred.")


if __name__ == "__main__":
    review(Path(sys.argv[1]))
