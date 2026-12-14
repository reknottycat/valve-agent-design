"""Read the rejected, held-open 57 mm v22 boundary. No CAD, meshing or solver calls."""
import argparse
from collections import defaultdict
import gzip
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from math import cos, fsum, pi, radians, sin, sqrt
from pathlib import Path

DIGEST = "5e3a72898fe148b5fcfcd38bd0d7b7e5636439ae144ada446f7a2982b3e58a81"
# Offset planes avoid intersecting a vertex at the station or a symmetry plane.
CUTS = [(0, -310.123), (0, 154.99), (0, 155.01), (2, 16.123)]
RADII = (100.5, 101.5, 102.5, 104.5, 106.5, 108.5, 110.5, 112.5, 113.5)
ANGLES = (7, 53, 97, 143, 187, 233, 277, 323)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read_boundary(path):
    content = path.read_bytes()
    require(sha256(content).hexdigest() == DIGEST, "expected frozen v22 compressed bytes")
    with TextIOWrapper(gzip.GzipFile(fileobj=BytesIO(content)), encoding="ascii") as f:
        require(next(f).strip() == "$MeshFormat" and next(f).strip() == "2.2 0 8", "MSH2.2 ASCII required")
        while next(f).strip() != "$Nodes":
            pass
        xyz = {}
        for _ in range(int(next(f))):
            i, x, y, z = next(f).split()
            xyz[int(i)] = tuple(float(s) * 1000 for s in (x, y, z))
        require(len(xyz) == 305152 and min(p[0] for p in xyz.values()) == -600 and
                max(p[0] for p in xyz.values()) == 1200, "node count or SI envelope")
        require(next(f).strip() == "$EndNodes" and next(f).strip() == "$Elements", "element table missing")
        count = int(next(f))
        triangles = []
        for _ in range(count):
            fields = next(f).split()
            if fields[1] == "4":
                continue
            require(fields[1] == "2" and fields[3] in {"1", "2", "3"}, "unexpected boundary")
            triangles.append(tuple(map(int, fields[-3:])))
        require(len(triangles) == 363068 and count - len(triangles) == 1291975, "element count")
    return xyz, triangles


def section(xyz, triangles, axis, cut):
    """Return separate polygon loops. Do not add unknown cavities to the port."""
    ab = [d for d in range(3) if d != axis]
    points, adj = {}, defaultdict(list)
    for i, j, k in triangles:
        vv = xyz[i][axis], xyz[j][axis], xyz[k][axis]
        if min(vv) > cut or max(vv) < cut:
            continue
        require(cut not in vv, "plane through vertex, change position")
        hits = []
        for s, t in ((i, j), (j, k), (k, i)):
            if (xyz[s][axis] < cut) == (xyz[t][axis] < cut):
                continue
            edge = min(s, t), max(s, t)
            if edge not in points:
                a, b = (xyz[v] for v in edge)
                w = (cut - a[axis]) / (b[axis] - a[axis])
                points[edge] = tuple(a[d] + w * (b[d] - a[d]) for d in ab)
            hits.append(edge)
        u, v = hits
        adj[u].append(v)
        adj[v].append(u)
    require(adj and all(len(v) == 2 and v[0] != v[1] for v in adj.values()), "open or nonmanifold contour")
    loops = []
    while adj:
        start = key = next(iter(adj))
        prev = None
        p = []
        while True:
            p.append(points[key])
            a, b = adj.pop(key)
            prev, key = key, b if a == prev else a
            if key == start:
                break
        area = abs(fsum(x*y2 - y*x2 for (x, y), (x2, y2) in zip(p, p[1:] + p[:1]))) / 2
        loops.append((area, len(p), *[v for col in zip(*p) for v in (min(col), max(col))]))
    print(f'{"xyz"[axis]}={cut:g} mm  loops={len(loops)}  axes={"".join("xyz"[d] for d in ab)}')
    for area, n, *bounds in sorted(loops, reverse=True):
        print(f"  edges={n}  bbox_mm=[{', '.join(f'{x:.6f}' for x in bounds)}]  "
              f"abs_loop_mm2={area:.6f}  ratio_DN200={area / (pi*100**2):.8f}")
    return loops


def axial_intersections(xyz, triangles):
    """Probe the first pair of wet walls in z=10..90 mm. Preserve any extra intersections."""
    rays = {(r, angle): (300 + r*cos(radians(angle)), r*sin(radians(angle)))
            for r in RADII for angle in ANGLES}
    hits = defaultdict(list)
    for i, j, k in triangles:
        x1, y1, z1 = xyz[i]
        x2, y2, z2 = xyz[j]
        x3, y3, z3 = xyz[k]
        if min(z1, z2, z3) > 90 or max(z1, z2, z3) < 10:
            continue
        lo, hi = min(x1, x2, x3), max(x1, x2, x3)
        if lo > 415 or hi < 185:
            continue
        a, b = x2 - x1, y2 - y1
        c, d = x3 - x1, y3 - y1
        det = a*d - b*c
        if not det:
            continue
        for key, (x, y) in rays.items():
            if not lo <= x <= hi:
                continue
            u = ((x - x1)*d - (y - y1)*c) / det
            v = (a*(y - y1) - b*(x - x1)) / det
            if u >= 0 and v >= 0 and u + v <= 1:
                z = z1 + u*(z2 - z1) + v*(z3 - z1)
                if 10 <= z <= 90:
                    hits[key].append(z)
    print("radius_mm angle_deg wall_z_mm_in_ascending_order first_pair_separation_mm")
    for key in rays:
        z = sorted(hits[key])
        require(len(z) in (2, 4) and 20 < z[0] < 23 < z[1], "ambiguous wall pair")
        print(*key, ",".join(f"{x:.5f}" for x in z), f"{z[1] - z[0]:.5f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    nodes, faces = read_boundary(parser.parse_args().archive)
    print(f"v22 failed quality / diagnostic only / no pressure assessment / SHA256={DIGEST}")
    print(f"nodes={len(nodes)} boundary_triangles={len(faces)}")
    straight, transition, _, cross = [section(nodes, faces, *cut) for cut in CUTS]
    require(len(straight) == len(transition) == 1, "ambiguous inlet")
    central, = [a for a, n, xmin, xmax, ymin, ymax in cross if xmin < 300 < xmax and ymin < 0 < ymax]
    print(f"transition/straight={transition[0][0]/straight[0][0]:.8f} "
          f"central_circle_equivalent_diameter_mm={2*sqrt(central/pi):.5f}")
    axial_intersections(nodes, faces)


if __name__ == "__main__":
    main()
