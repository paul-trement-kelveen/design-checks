# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Hand formulas of thermal expansion (references of the integration test
and of the report), and the minimal supports of a free body.

Units: mm, MPa (N/mm2), K (a temperature difference in K equals one in
degC), 1/K.
"""

import math

from ..fem import cross, norm, rank, sub, unit

TIMOSHENKO = ("S. Timoshenko, Analysis of bi-metal thermostats, Journal of the Optical "
              "Society of America 11 (1925) 233-255")


def _number(name, value, positive=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("%s must be a finite number, got %r" % (name, value))
    if positive and value <= 0:
        raise ValueError("%s must be > 0, got %r" % (name, value))
    return float(value)


def free_elongation(alpha, length, delta_t):
    """Elongation of a free bar under a uniform temperature change:
    dL = alpha . L . dT."""
    return _number("alpha", alpha) * _number("length", length) * \
        _number("delta_t", delta_t, positive=False)


def restrained_stress(youngs_modulus, alpha, delta_t):
    """Axial stress of a bar whose two ends are held, uniform temperature
    change, uniaxial state: sigma = -E . alpha . dT (compression when
    heated). Returns the signed value."""
    return -_number("E", youngs_modulus) * _number("alpha", alpha) * \
        _number("delta_t", delta_t, positive=False)


def gradient_curvature(alpha, delta_t, thickness):
    """Curvature of a free plate or beam whose two faces differ by dT,
    with a linear temperature profile through the thickness h:
    kappa = alpha . dT / h (1/mm). The bar bends towards its cold face."""
    return _number("alpha", alpha) * _number("delta_t", delta_t, positive=False) / \
        _number("thickness", thickness)


def cantilever_deflection(curvature, length):
    """Tip deflection of a cantilever of uniform curvature: kappa . L^2 / 2."""
    return _number("curvature", curvature, positive=False) * _number("length", length) ** 2 / 2.0


def bimetal_curvature(alpha1, alpha2, e1, e2, h1, h2, delta_t):
    """Curvature of a bi-metal strip under a uniform temperature change
    (Timoshenko 1925):

        kappa = 6 (alpha2 - alpha1) dT (1 + m)^2
                / (h [3 (1 + m)^2 + (1 + m n) (m^2 + 1 / (m n))])

    m = h1 / h2, n = E1 / E2, h = h1 + h2. Positive when layer 2 expands
    more: the strip bends towards layer 1."""
    a1, a2 = _number("alpha1", alpha1), _number("alpha2", alpha2)
    e1, e2 = _number("E1", e1), _number("E2", e2)
    h1, h2 = _number("h1", h1), _number("h2", h2)
    dt = _number("delta_t", delta_t, positive=False)
    m, n, h = h1 / h2, e1 / e2, h1 + h2
    return 6.0 * (a2 - a1) * dt * (1.0 + m) ** 2 / (
        h * (3.0 * (1.0 + m) ** 2 + (1.0 + m * n) * (m * m + 1.0 / (m * n))))


# ---------------------------------------------------------------------------
# Minimal supports of a free body
# ---------------------------------------------------------------------------

def _rigid_rows(supports, points, origin):
    """One row per blocked displacement component, one column per rigid
    body motion (3 translations, 3 rotations about origin)."""
    rows = []
    for index, fixed in supports:
        r = sub(points[index], origin)
        for k in range(3):
            if not fixed[k]:
                continue
            row = [1.0 if j == k else 0.0 for j in range(3)]
            for j in range(3):
                e = tuple(1.0 if i == j else 0.0 for i in range(3))
                row.append(cross(e, r)[k])
            rows.append(row)
    return rows


def isostatic_supports(points):
    """Minimal supports ("3-2-1") that block the 6 rigid body motions of a
    free body and nothing else, chosen among `points` (the mesh
    nodes): returns [(index, (fix_x, fix_y, fix_z)), ...] with 6 blocked
    components in all.

    A: the first point (smallest x, then y, then z), blocked in x, y, z;
    B: the point farthest from A, blocked along the two global axes other
    than the main direction of AB; C: the point farthest from the line AB,
    blocked along the global axis that best stops the rotation about AB.
    Six independent components and no more: the supports are statically
    determinate, so a self-balanced load (a free thermal expansion) leaves
    their reactions at zero and creates no stress. Raises ValueError when
    the points do not span a plane."""
    pts = [tuple(float(c) for c in p) for p in points]
    if len(pts) < 3:
        raise ValueError("at least 3 points are needed for the minimal supports")
    ia = min(range(len(pts)), key=lambda i: (pts[i][0], pts[i][1], pts[i][2]))
    a = pts[ia]
    ib = max(range(len(pts)), key=lambda i: norm(sub(pts[i], a)))
    d = sub(pts[ib], a)
    size = norm(d)
    if size == 0.0:
        raise ValueError("all points coincide")
    du = unit(d)

    def off_line(i):
        e = sub(pts[i], a)
        return norm(cross(du, e))

    ic = max(range(len(pts)), key=off_line)
    if off_line(ic) <= 1e-9 * size:
        raise ValueError("the points lie on one line: add a fixed face")
    main = max(range(3), key=lambda k: abs(du[k]))
    fix_b = tuple(k != main for k in range(3))
    speed = cross(du, sub(pts[ic], a))       # velocity of C turning about AB
    k_c = max(range(3), key=lambda k: abs(speed[k]))
    fix_c = tuple(k == k_c for k in range(3))
    supports = [(ia, (True, True, True)), (ib, fix_b), (ic, fix_c)]
    if rank(_rigid_rows(supports, pts, a)) != 6:
        raise ValueError("could not find 6 independent support components on the points")
    return supports


def support_rank(supports, points):
    """Number of independent rigid body motions blocked by supports
    (6 for a body held without mechanism)."""
    pts = [tuple(float(c) for c in p) for p in points]
    return rank(_rigid_rows(supports, pts, pts[supports[0][0]]))


def axis_name(k):
    return "xyz"[k]


__all__ = ["TIMOSHENKO", "axis_name", "bimetal_curvature", "cantilever_deflection",
           "free_elongation", "gradient_curvature", "isostatic_supports", "restrained_stress",
           "support_rank"]
