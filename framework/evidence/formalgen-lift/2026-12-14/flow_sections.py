"""Offline section diagnostics for the rejected v22, 57 mm metal proxy only."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
from math import atan2, cos, pi, radians, sin
from pathlib import Path

from archived_sections import DIGEST, read_boundary, require, section


def loops_at(nodes, faces, axis, offset):
    # Keep the shared closed-edge/vertex checks. Summarize only the selected region below.
    with redirect_stdout(StringIO()):
        return section(nodes, faces, axis, offset)


def local_section(loops, u, v):
    """Only accept a single contour separated from every other loop by its bounding box."""
    selected = [r for r in loops if r[2] < u < r[3] and r[4] < v < r[5]]
    require(len(selected) == 1, "section centre ambiguous")
    a, n, left, right, bottom, top = selected[0]
    for other in loops:
        if other is not selected[0]:
            _, _, l, r, b, t = other
            require(right < l or r < left or top < b or t < bottom, "other contour overlaps region")
    return a, n, left, right, bottom, top


def report(label, loops, p, straight):
    area, count, l, r, b, t = local_section(loops, *p)
    print(f"{label:33s} {len(loops):2d} {count:4d} {area:11.3f} {100*area/straight:8.4f} "
          f"{100*area/(10000*pi):8.4f} [{l:.3f},{r:.3f}] [{b:.3f},{t:.3f}]")


def inclined(nodes, faces, straight, side, origin, direction, stations, delta=0):
    # Coordinates (s,y,h) in a rotated orthonormal frame. The cut is normal to s,
    # through the linearly interpolated C2 section centre at each specified x.
    x0, z0 = origin
    dx, dz = direction
    angle = atan2(dz, dx) + radians(delta)
    c, s = cos(angle), sin(angle)
    uvw = {k: ((x-x0)*c + (z-z0)*s, y, -(x-x0)*s + (z-z0)*c)
           for k, (x,y,z) in nodes.items()}
    for x in stations:
        a, b = x-x0, (x-x0)*dz/dx
        loops = loops_at(uvw, faces, 0, a*c+b*s)
        label = f"{side} x{x:g} z{z0+b:.3f} d{delta:+g}deg"
        report(label, loops, (0, -a*s+b*c), straight)


def guide(nodes, faces, z):
    # Horizontal closed loops plus an independent ray at y=0.17 mm through the guide.
    # Match BOTH sides of each local contour, from outside in, before subtraction.
    loops = loops_at(nodes, faces, 2, z)
    near = sorted((r for r in loops if r[2] < 300 < r[3] and r[4] < 0.17 < r[5]), reverse=True)
    require(len(near) == 6 and all(r in near or r[3] < 155 for r in loops), "unexpected nesting")
    hits = []
    for i, j, k in faces:
        x1,y1,z1 = nodes[i]
        x2,y2,z2 = nodes[j]
        x3,y3,z3 = nodes[k]
        if not (min(z1,z2,z3) <= z <= max(z1,z2,z3) and min(y1,y2,y3) <= .17 <= max(y1,y2,y3)):
            continue
        a,b,c,d = y2-y1, z2-z1, y3-y1, z3-z1
        det = a*d-b*c
        if not det:
            continue
        u,v = ((.17-y1)*d-(z-z1)*c)/det, (a*(z-z1)-b*(.17-y1))/det
        if u >= 0 and v >= 0 and u+v <= 1:
            x = x1 + u*(x2-x1) + v*(x3-x1)
            if 250 < x < 350:
                hits.append(x)
    # Five concentric interior boundaries plus the outer chamber. Report no sum
    # across separate wet openings, and do not treat the occupied area as a loss.
    hits.sort()
    require(len(hits) == 10 and hits[4] < 300 < hits[5], "ambiguous local ray")
    for i, row in enumerate(near[1:]):
        require(abs(hits[i]-row[2]) < .25 and abs(hits[-1-i]-row[3]) < .25, "ray mismatch")
    _, outer, bore, moving, inner, core = (r[0] for r in near)
    require(outer > bore > moving > inner > core > 0, "invalid nesting order")
    print(f"{z:7.3f} {len(loops):2d} {outer:9.3f} {bore:9.3f} {moving:9.3f} {outer-bore:9.3f} "
          f"{bore-moving:9.3f} {inner-core:9.3f} {hits[2]-hits[1]:7.4f} {hits[8]-hits[7]:7.4f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    nodes, faces = read_boundary(parser.parse_args().archive)
    print(f"v22 57 mm rejected mesh, geometric diagnostics only, no solver. SHA256={DIGEST}")
    print("Distances mm, areas mm^2. Ratios use inlet straight section and nominal DN200.")
    print("Station                           all# edges    area     %pipe    %DN    selected loop bounds")
    straight = local_section(loops_at(nodes, faces, 0, -310.123), 0, 0)[0]
    for x in (-310.123, 15.123, 85.123, 130.123, 145.123, 154.99, 155.01, 170.123, 190.123, 199.123,
              445.123, 455.123, 475.123, 500.123, 530.123, 570.123, 585.123, 910.123):
        z = -80*max(0,min(1,(x-15)/140)) if x < 300 else 100*max(0,(585-x)/185)
        report(f"pipe normal X x={x:g}", loops_at(nodes, faces, 0, x), (0,z), straight)
    for z in (5.123, 12.123, 16.123, 18.123, 19.875):
        report(f"throat normal Z z={z:g}", loops_at(nodes, faces, 2, z), (300,0), straight)
    print("Oblique stations on C2 centre chord. d is extra normal rotation. Bounds are y,h.")
    for delta in (0, -5, 5):
        inclined(nodes, faces, straight, "in", (15,0), (140,-80),
                 (71,85,105,116,120,125,130,135.123,140,145.123,154.99) if not delta else (130,), delta)
        inclined(nodes, faces, straight, "out", (400,100), (185,-100),
                 (485,495,515,540) if not delta else (495,), delta)
    print("Guide, horizontal cuts only. Radial widths on y=0.17. Inner wet opening kept separate.")
    print("z       all# outer     bore    moving    sleeve     gap     innerWet leftGap rightGap")
    for z in (97.123, 99.123, 99.99, 100.01, 101.123, 106.123, 135.123, 160.123, 190.123):
        guide(nodes, faces, z)


if __name__ == "__main__":
    main()
