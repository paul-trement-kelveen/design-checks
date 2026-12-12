# SPDX-License-Identifier: LGPL-2.1-or-later
"""Planar geometry helpers in pure Python (standard library only).

Polygons ("rings") are lists of (x, y) tuples in millimetres, without a
repeated closing point. Arcs must already be discretised by the caller.
"""

import math
import random

INF = float("inf")


# ---------------------------------------------------------------------------
# Rings
# ---------------------------------------------------------------------------

def _same(p, q, tol):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def clean_ring(points, tol=1e-9):
    """Return the ring as float tuples, without consecutive duplicates and
    without a repeated closing point."""
    out = []
    for pt in points:
        p = (float(pt[0]), float(pt[1]))
        if out and _same(p, out[-1], tol):
            continue
        out.append(p)
    while len(out) > 1 and _same(out[0], out[-1], tol):
        out.pop()
    if len(out) < 3:
        raise ValueError("a ring needs at least 3 distinct points")
    return out


def signed_area(ring):
    """Shoelace area, positive when the ring is counter-clockwise."""
    s = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return 0.5 * s


def oriented(ring, ccw):
    """Return the ring counter-clockwise (ccw=True) or clockwise."""
    a = signed_area(ring)
    if a == 0.0:
        raise ValueError("degenerate ring (zero area)")
    if (a > 0.0) != ccw:
        return list(reversed(ring))
    return list(ring)


def ring_perimeter(ring):
    n = len(ring)
    return sum(math.hypot(ring[(i + 1) % n][0] - ring[i][0],
                          ring[(i + 1) % n][1] - ring[i][1]) for i in range(n))


def point_in_ring(pt, ring):
    """Even-odd point in polygon test."""
    x, y = pt
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y):
            xc = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < xc:
                inside = not inside
        j = i
    return inside


def bounding_box(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def distance_to_line(p, a, b):
    """Distance from p to the infinite line through a and b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length == 0.0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    return abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / length


# ---------------------------------------------------------------------------
# Convex hull and minimal enclosing circle
# ---------------------------------------------------------------------------

def convex_hull_indices(points):
    """Andrew's monotone chain. Returns indices of the hull vertices in
    counter-clockwise order; collinear points are not hull vertices."""
    n = len(points)
    if n < 3:
        return list(range(n))
    x0, y0, x1, y1 = bounding_box(points)
    scale = max(x1 - x0, y1 - y0, 1e-12)
    tol = 1e-12 * scale * scale
    order = sorted(range(n), key=lambda i: points[i])

    def cross(o, a, b):
        return ((points[a][0] - points[o][0]) * (points[b][1] - points[o][1])
                - (points[a][1] - points[o][1]) * (points[b][0] - points[o][0]))

    lower = []
    for i in order:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], i) <= tol:
            lower.pop()
        lower.append(i)
    upper = []
    for i in reversed(order):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], i) <= tol:
            upper.pop()
        upper.append(i)
    return lower[:-1] + upper[:-1]


def _circle_two(a, b):
    cx, cy = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
    return cx, cy, math.hypot(a[0] - cx, a[1] - cy)


def _circle_three(a, b, c):
    ax, ay = a
    bx, by = b
    cx, cy = c
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-14:
        # Collinear: the circle on the two farthest points.
        cands = [_circle_two(a, b), _circle_two(a, c), _circle_two(b, c)]
        return max(cands, key=lambda k: k[2])
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return ux, uy, math.hypot(ax - ux, ay - uy)


def min_enclosing_circle(points):
    """Exact minimal enclosing circle (Welzl's algorithm, iterative form,
    expected linear time). Returns (cx, cy, radius)."""
    pts = list(dict.fromkeys((float(x), float(y)) for x, y in points))
    if not pts:
        raise ValueError("no points")
    random.Random(20261210).shuffle(pts)
    x0, y0, x1, y1 = bounding_box(pts)
    tol = 1e-10 * max(x1 - x0, y1 - y0, 1.0)

    def inside(c, p):
        return math.hypot(p[0] - c[0], p[1] - c[1]) <= c[2] + tol

    c = (pts[0][0], pts[0][1], 0.0)
    for i in range(1, len(pts)):
        p = pts[i]
        if inside(c, p):
            continue
        c = (p[0], p[1], 0.0)
        for j in range(i):
            q = pts[j]
            if inside(c, q):
                continue
            c = _circle_two(p, q)
            for k in range(j):
                r = pts[k]
                if not inside(c, r):
                    c = _circle_three(p, q, r)
    return c


# ---------------------------------------------------------------------------
# Ray / segment and disc / segment primitives
# ---------------------------------------------------------------------------

def ray_segment(ox, oy, dx, dy, ax, ay, bx, by):
    """Parameter t >= 0 where the ray o + t*d meets segment [a, b] (d is a
    unit vector), or None."""
    ex, ey = bx - ax, by - ay
    denom = dx * ey - dy * ex
    if abs(denom) < 1e-15 * (abs(ex) + abs(ey) + 1e-300):
        return None
    wx, wy = ax - ox, ay - oy
    t = (wx * ey - wy * ex) / denom
    u = (wx * dy - wy * dx) / denom
    if u < -1e-12 or u > 1.0 + 1e-12 or t < 0.0:
        return None
    return t


def tangent_disc_radius(px, py, nx, ny, ax, ay, bx, by):
    """Largest radius r such that the open disc of centre p + r*n and
    radius r (tangent to the boundary at p, n unit) does not contain any
    point of segment [a, b].

    For a point q, the disc through p (tangent there) and q has radius
    f(q) = |q - p|^2 / (2 n.(q - p)) when n.(q - p) > 0, infinite otherwise.
    The bound for the segment is the minimum of f over the segment; the
    stationary points solve a quadratic in the segment parameter s.

    Returns (r, s) with s the segment parameter of the contact point, or
    (inf, None)."""
    Ax, Ay = ax - px, ay - py
    Dx, Dy = bx - ax, by - ay
    alpha = Dx * Dx + Dy * Dy
    beta = Ax * Dx + Ay * Dy
    gamma = Ax * Ax + Ay * Ay
    h = nx * Ax + ny * Ay
    k = nx * Dx + ny * Dy
    cands = [0.0, 1.0]
    if alpha > 0.0:
        qa = k
        qb = 2.0 * h
        qc = (2.0 * beta * h - gamma * k) / alpha
        if abs(qa) > 1e-12 * (abs(qb) + abs(qc) + 1e-300):
            disc = qb * qb - 4.0 * qa * qc
            if disc >= 0.0:
                sq = math.sqrt(disc)
                cands.append((-qb + sq) / (2.0 * qa))
                cands.append((-qb - sq) / (2.0 * qa))
        elif qb != 0.0:
            cands.append(-qc / qb)
    best, best_s = INF, None
    scale = math.sqrt(gamma) + math.sqrt(alpha)
    gmin = 1e-12 * (scale + 1e-300)
    for s in cands:
        if s < 0.0 or s > 1.0:
            continue
        g = h + s * k
        if g <= gmin:
            continue
        ux, uy = Ax + s * Dx, Ay + s * Dy
        f = (ux * ux + uy * uy) / (2.0 * g)
        if f < best:
            best, best_s = f, s
    return best, best_s


# ---------------------------------------------------------------------------
# Uniform grid over segments
# ---------------------------------------------------------------------------

class SegmentGrid:
    """Uniform grid of segments for ray casting and local queries.

    segments: list of (ax, ay, bx, by)."""

    def __init__(self, segments):
        if not segments:
            raise ValueError("no segments")
        self.segments = segments
        xs = [s[0] for s in segments] + [s[2] for s in segments]
        ys = [s[1] for s in segments] + [s[3] for s in segments]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        w, h = x1 - x0, y1 - y0
        size = max(w, h, 1e-9)
        pad = 1e-6 * size
        self.x0, self.y0 = x0 - pad, y0 - pad
        w += 2 * pad
        h += 2 * pad
        n = len(segments)
        cs = math.sqrt(max(w * h, 1e-18) / max(n, 1))
        cs = max(cs, size / 512.0)
        self.cs = cs
        self.nx = max(1, int(math.ceil(w / cs)))
        self.ny = max(1, int(math.ceil(h / cs)))
        self.cells = {}
        for idx, (ax, ay, bx, by) in enumerate(segments):
            i0, j0 = self._cell(min(ax, bx), min(ay, by))
            i1, j1 = self._cell(max(ax, bx), max(ay, by))
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    self.cells.setdefault(i * self.ny + j, []).append(idx)

    def _cell(self, x, y):
        i = int((x - self.x0) / self.cs)
        j = int((y - self.y0) / self.cs)
        return min(max(i, 0), self.nx - 1), min(max(j, 0), self.ny - 1)

    def ray_cast(self, ox, oy, dx, dy, skip=()):
        """First hit of the ray o + t*d (d unit) with any segment not in
        skip. Returns (t, segment_index) or (inf, None). Cells are walked
        with the Amanatides-Woo traversal."""
        cs = self.cs
        i, j = self._cell(ox, oy)
        if dx > 0.0:
            step_i, t_dx = 1, cs / dx
            tx = (self.x0 + (i + 1) * cs - ox) / dx
        elif dx < 0.0:
            step_i, t_dx = -1, -cs / dx
            tx = (self.x0 + i * cs - ox) / dx
        else:
            step_i, t_dx, tx = 0, INF, INF
        if dy > 0.0:
            step_j, t_dy = 1, cs / dy
            ty = (self.y0 + (j + 1) * cs - oy) / dy
        elif dy < 0.0:
            step_j, t_dy = -1, -cs / dy
            ty = (self.y0 + j * cs - oy) / dy
        else:
            step_j, t_dy, ty = 0, INF, INF
        best_t, best = INF, None
        tested = set(skip)
        segs = self.segments
        while 0 <= i < self.nx and 0 <= j < self.ny:
            for s in self.cells.get(i * self.ny + j, ()):
                if s in tested:
                    continue
                tested.add(s)
                ax, ay, bx, by = segs[s]
                t = ray_segment(ox, oy, dx, dy, ax, ay, bx, by)
                if t is not None and t < best_t:
                    best_t, best = t, s
            t_exit = min(tx, ty)
            if best_t <= t_exit:
                break
            if tx < ty:
                i += step_i
                tx += t_dx
            else:
                j += step_j
                ty += t_dy
        return best_t, best

    def tangent_disc(self, px, py, nx, ny, own, tie_tol=1e-9):
        """Largest empty disc tangent to the boundary at p, centred on the
        ray p + r*n. Segment `own` (the one carrying p) is ignored.

        The ray p + t*n is cast first: its first hit q at distance T bounds
        the radius (the disc through p and q has radius T/2). Discs tangent
        at p with the same normal are nested, so only segments meeting the
        current disc can shrink it: the cells of the grid are scanned
        inside the bounding box of the first disc and skipped when they do
        not meet the current (shrinking) disc.

        Returns (r, contacts) where contacts is a list of
        (segment_index, s) for every segment whose own bound is within a
        relative `tie_tol` of r (the limiting segment first)."""
        cs = self.cs
        grow = 1.0 + tie_tol
        t_hit, _ = self.ray_cast(px, py, nx, ny, skip=(own,))
        if t_hit == INF:
            best = INF
            i0, j0, i1, j1 = 0, 0, self.nx - 1, self.ny - 1
        else:
            best = 0.5 * t_hit * (1.0 + 1e-9)
            R = best * grow
            cx, cy = px + R * nx, py + R * ny
            i0, j0 = self._cell(cx - R, cy - R)
            i1, j1 = self._cell(cx + R, cy + R)
        limit = best * grow
        cands = []
        found = False
        seen = {own}
        segs = self.segments
        ny_cells = self.ny
        x0, y0 = self.x0, self.y0
        for i in range(i0, i1 + 1):
            cxa = x0 + i * cs
            for j in range(j0, j1 + 1):
                lst = self.cells.get(i * ny_cells + j)
                if not lst:
                    continue
                if best != INF:
                    R = best * grow
                    cx, cy = px + R * nx, py + R * ny
                    cya = y0 + j * cs
                    ddx = max(cxa - cx, 0.0, cx - (cxa + cs))
                    ddy = max(cya - cy, 0.0, cy - (cya + cs))
                    if ddx * ddx + ddy * ddy >= R * R:
                        continue
                for s in lst:
                    if s in seen:
                        continue
                    seen.add(s)
                    ax, ay, bx, by = segs[s]
                    r, t = tangent_disc_radius(px, py, nx, ny, ax, ay, bx, by)
                    if r == INF or r > limit:
                        continue
                    cands.append((r, s, t))
                    if not found or r < best:
                        best, found = r, True
        if not found:
            return INF, []
        cands.sort()
        return best, [(s, t) for r, s, t in cands if r <= best * grow]
