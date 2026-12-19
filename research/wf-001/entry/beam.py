"""R17 analytical challenge only, not an observed shaft. Dimensions mm, N."""
from math import pi
L, F = 160., 800.
print("x_mm\tRA_N\tRB_N\tM_B_Nmm\td_mm\tE_MPa\tgap_mm\tdelta_mm\tunit_load_integral_mm\tthreshold_N")
for x in (195., 235.):
    b = x - L
    ra, rb = -b * F / L, F * x / L
    assert abs(ra + rb - F) < 1e-10 and abs(rb*L-F*x) < 1e-10
    for d in (30., 25.):
        E = 200000.
        EI = E * pi * d**4 / 64.
        # Free-end displacement. Independently integrate real and unit-load moment fields.
        delta = F * b*b*x / (3*EI)
        dx = .01
        area = 0.
        for i in range(round(x/dx)):
            u = (i+.5)*dx
            m = ra*u + rb*max(0, u-L)
            unit = -b*u/L if u < L else u-x
            area += m*unit*dx/EI
        assert abs(delta - area) < 2.e-9
        print(x, ra, rb, -F*b, d, E, .06, f"{delta:.8f}", f"{area:.8f}",
              f"{.06*F/delta:.4f}", sep="\t")
