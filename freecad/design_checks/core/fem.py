# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""What the finite element tools (wind, thermal, torsion) have in common,
without FreeCAD: the limits of the verdict, the stress and deflection
checks, and the post-processing of nodal results (small vector algebra).

Pure Python, standard library only.
"""

import math
from dataclasses import dataclass
from typing import Optional

from .report import Check

# ---------------------------------------------------------------------------
# Limits and common checks
# ---------------------------------------------------------------------------


@dataclass
class Limits:
    """gamma_m: partial factor on the yield strength (stress limit
    fy / gamma_m). 1.0 by default: choose the value of the design standard
    that applies (e.g. gamma_M1 of EN 1999-1-1 or gamma_M0 of EN 1993-1-1
    and their national annexes).
    span_mm: reference length L of the deflection limit L / n, mm. None:
    the deflection is reported without a limit (status "info").
    deflection_ratio: n of L / n. 200 by default: a common choice, not a
    rule of any standard; set the value agreed for your part."""

    gamma_m: float = 1.0
    span_mm: Optional[float] = None
    deflection_ratio: float = 200.0

    def __post_init__(self):
        for name in ("gamma_m", "deflection_ratio"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                    or v <= 0:
                raise ValueError("%s must be a number > 0, got %r" % (name, v))
        if self.span_mm is not None:
            v = self.span_mm
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                    or v <= 0:
                raise ValueError("span_mm must be a number > 0 or None, got %r" % (v,))

    def stress_limit(self, mat):
        return mat.yield_strength_mpa / self.gamma_m

    def deflection_limit(self):
        if self.span_mm is None:
            return None
        return self.span_mm / self.deflection_ratio


def stress_checks(max_mpa, max_at, away_mpa, away_at, away_distance_mm, mat, limits,
                  away_name="Max von Mises away from fixed faces",
                  away_what="every fixed face"):
    """The checks "Max von Mises stress" (fy / gamma_M, ok or fail) and,
    when away_mpa is not None, the stress away from the supports (info).
    mat: one Material, or a list of Materials (the lowest fy / gamma_M is
    the limit)."""
    mats = list(mat) if isinstance(mat, (list, tuple)) else [mat]
    governing = min(mats, key=lambda m: m.yield_strength_mpa)
    s_lim = limits.stress_limit(governing)
    status = "ok" if max_mpa <= s_lim else "fail"
    msg = ("fy = %g MPa (%s), gamma_M = %g (user choice, shown in the limit)"
           % (governing.yield_strength_mpa, governing.name, limits.gamma_m))
    if len(mats) > 1:
        msg += "; lowest fy of the %d materials" % len(mats)
    if status == "fail" and away_mpa is not None and away_mpa <= s_lim:
        msg += ("; the stress away from the fixed faces passes: the peak may be a "
                "support singularity, refine the mesh or model the support")
    checks = [Check("Max von Mises stress", max_mpa, "MPa", s_lim, status, msg, max_at,
                    "fy / gamma_M; " + governing.source)]
    if away_mpa is not None:
        checks.append(Check(away_name, away_mpa, "MPa", s_lim, "info",
                            "nodes farther than %g mm from %s" % (away_distance_mm, away_what),
                            away_at, "for comparison only"))
    return checks


def deflection_check(name, value, at, limits, message=""):
    """A displacement against the limit L / n (info without a span L)."""
    d_lim = limits.deflection_limit()
    if d_lim is None:
        text = "no span L given: no deflection limit"
        return Check(name, value, "mm", None, "info",
                     (message + "; " + text) if message else text, at, "-")
    text = ("limit L / n = %g / %g (n is a user choice, not a rule of a standard)"
            % (limits.span_mm, limits.deflection_ratio))
    return Check(name, value, "mm", d_lim, "ok" if value <= d_lim else "fail",
                 (message + "; " + text) if message else text, at, "L / n, user choice")


def face_list(refs, what="fixed_faces", pairs=False):
    """A list of face references from what the user gave: None (no face),
    one reference ("FaceN", a 1-based index or a face object) or a list of
    them. With pairs=True (several parts) a (part index, face) pair is a
    reference, but only inside a list: a bare 2-tuple such as (1, 2) is
    refused as ambiguous (faces 1 and 2, or face 2 of part 1?)."""
    if refs is None:
        return []
    if isinstance(refs, tuple):
        if pairs and len(refs) == 2 and isinstance(refs[0], int) and \
                not isinstance(refs[0], bool):
            raise ValueError(
                "%s=%r is ambiguous: write [%r] for face %r of part %r, or a list of "
                "faces of the assembly such as [%r, %r]"
                % (what, refs, refs, refs[1], refs[0], refs[0], refs[1]))
        refs = list(refs)
    if not isinstance(refs, list):
        return [refs]
    for r in refs:
        if isinstance(r, tuple) and not pairs:
            raise ValueError("%s: a (part, face) pair %r is only for several parts"
                             % (what, r))
        if isinstance(r, list):
            raise ValueError("%s: nested list %r; give a flat list of faces" % (what, r))
    return refs


def boundary_block(supports):
    """CalculiX *BOUNDARY lines holding nodes: supports is [(node id,
    (fix_x, fix_y, fix_z)), ...]; one line per blocked direction, zero
    displacement."""
    lines = ["** Minimal supports (Design Checks): node, first dof, last dof", "*BOUNDARY"]
    for node, fix in supports:
        for k, f in enumerate(fix):
            if f:
                lines.append("%d,%d,%d" % (int(node), k + 1, k + 1))
    return lines


def insert_before_step(text, lines):
    """Insert lines in a CalculiX input before its first *STEP card (in
    the model definition, where fixed boundary conditions hold for every
    step). Raises ValueError when the input has no *STEP."""
    out = text.splitlines()
    for i, line in enumerate(out):
        if line.strip().upper().startswith("*STEP"):
            return "\n".join(out[:i] + list(lines) + out[i:]) + "\n"
    raise ValueError("no *STEP card in the CalculiX input")


# ---------------------------------------------------------------------------
# Vector algebra on nodal results (tuples of 3 floats)
# ---------------------------------------------------------------------------

def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = norm(a)
    if n == 0.0:
        raise ValueError("zero vector")
    return scale(a, 1.0 / n)


def solve3(m, b):
    """Solution x of m x = b for a 3 x 3 matrix (Cramer). Raises
    ValueError when m is singular."""
    def det(a):
        return (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
                - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
                + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    d = det(m)
    size = max(abs(v) for row in m for v in row) or 1.0
    if abs(d) <= 1e-12 * size ** 3:
        raise ValueError("singular 3 x 3 system")
    x = []
    for k in range(3):
        mk = [[(b[i] if j == k else m[i][j]) for j in range(3)] for i in range(3)]
        x.append(det(mk) / d)
    return tuple(x)


def rank(rows, tol=1e-9):
    """Numerical rank of a small matrix (list of rows), by Gaussian
    elimination with partial pivoting; tol is relative to the largest
    entry."""
    a = [list(map(float, r)) for r in rows]
    if not a:
        return 0
    big = max(abs(v) for r in a for v in r) or 1.0
    n_rows, n_cols = len(a), len(a[0])
    r = 0
    for c in range(n_cols):
        pivot = max(range(r, n_rows), key=lambda i: abs(a[i][c]), default=None)
        if pivot is None or abs(a[pivot][c]) <= tol * big:
            continue
        a[r], a[pivot] = a[pivot], a[r]
        for i in range(r + 1, n_rows):
            f = a[i][c] / a[r][c]
            for j in range(c, n_cols):
                a[i][j] -= f * a[r][j]
        r += 1
        if r == n_rows:
            break
    return r


def remove_rigid_motion(points, displacements):
    """Displacements minus their best-fit small rigid motion (least
    squares translation t and rotation w about the centre c of the
    points): u' = u - t - w x (p - c). Used for a body on minimal supports,
    whose displacement otherwise depends on where the supports are.
    Returns (list of u', t, w, c)."""
    n = len(points)
    if n == 0 or n != len(displacements):
        raise ValueError("points and displacements must be non-empty and of equal length")
    c = scale(tuple(map(sum, zip(*points))), 1.0 / n)
    t = scale(tuple(map(sum, zip(*displacements))), 1.0 / n)
    m = [[0.0] * 3 for _ in range(3)]
    b = [0.0, 0.0, 0.0]
    for p, u in zip(points, displacements):
        r = sub(p, c)
        rr = dot(r, r)
        for i in range(3):
            for j in range(3):
                m[i][j] += (rr if i == j else 0.0) - r[i] * r[j]
        rxu = cross(r, sub(u, t))
        for i in range(3):
            b[i] += rxu[i]
    try:
        w = solve3(m, b)
    except ValueError:  # all points on a line: no rotation to fit about it
        w = (0.0, 0.0, 0.0)
    out = [sub(sub(u, t), cross(w, sub(p, c))) for p, u in zip(points, displacements)]
    return out, t, w, c


def bounding_box_elongation(points, displacements):
    """Change of the bounding box lengths (x, y, z) between the deformed
    and the undeformed nodes: (dLx, dLy, dLz) in the unit of the inputs.
    Insensitive to a translation, but not to a rotation (a corner moves
    to the first order): remove the rigid motion of a free body first
    (remove_rigid_motion)."""
    out = []
    for k in range(3):
        before = [p[k] for p in points]
        after = [p[k] + u[k] for p, u in zip(points, displacements)]
        out.append((max(after) - min(after)) - (max(before) - min(before)))
    return tuple(out)


def twist_angle(points, displacements, axis):
    """Least-squares small rotation (rad) about the direction `axis` of a
    set of nodes that move as one body (a rigid face). The mean
    translation is removed first (a rigid body turns by the same angle
    about any parallel axis): theta = sum(a . (r x u)) / sum(|r|^2), r and
    u taken from their means and perpendicular to the axis. Positive by the
    right-hand rule."""
    a = unit(axis)
    n = len(points)
    if n == 0 or n != len(displacements):
        raise ValueError("points and displacements must be non-empty and of equal length")
    center = scale(tuple(map(sum, zip(*points))), 1.0 / n)
    mean_u = scale(tuple(map(sum, zip(*displacements))), 1.0 / n)
    num = den = 0.0
    for p, u in zip(points, displacements):
        u = sub(u, mean_u)
        r = sub(p, center)
        r = sub(r, scale(a, dot(r, a)))
        up = sub(u, scale(a, dot(u, a)))
        num += dot(a, cross(r, up))
        den += dot(r, r)
    if den == 0.0:
        raise ValueError("the nodes all lie on the axis: no rotation to measure")
    return num / den


__all__ = ["Limits", "boundary_block", "bounding_box_elongation", "cross", "deflection_check",
           "dot", "face_list", "insert_before_step", "norm", "rank", "remove_rigid_motion",
           "scale", "solve3", "stress_checks", "sub", "twist_angle", "unit"]
