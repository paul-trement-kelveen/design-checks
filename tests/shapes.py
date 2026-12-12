# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Generic test sections (mm). Outer contours counter-clockwise unless
stated; the engine normalises orientation anyway."""

import math


def rectangle(w, h, x0=0.0, y0=0.0):
    return [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]


def rect_tube(w, h, t):
    """Rectangular tube, sharp corners: (outer, [hole])."""
    return rectangle(w, h), [rectangle(w - 2 * t, h - 2 * t, t, t)]


def circle(r, deflection=0.01, cx=0.0, cy=0.0):
    """Circle discretised with vertices on the circle and a chord
    deflection not larger than `deflection`."""
    n = max(8, int(math.ceil(math.pi / math.acos(1.0 - deflection / r))))
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n))
            for k in range(n)]


def circle_n(r, n, cx=0.0, cy=0.0):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n))
            for k in range(n)]


def rounded_rectangle(w, h, r, x0=0.0, y0=0.0, deflection=0.01):
    """Rectangle with corner fillets of radius r, arcs discretised with
    vertices on the arcs."""
    n = max(2, int(math.ceil((math.pi / 2) / (2 * math.acos(1.0 - deflection / r)))))
    pts = []
    corners = [(x0 + w - r, y0 + r, -90), (x0 + w - r, y0 + h - r, 0),
               (x0 + r, y0 + h - r, 90), (x0 + r, y0 + r, 180)]
    for cx, cy, a0 in corners:
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def u_channel(w=40.0, h=30.0, t=3.0):
    """U open upwards, web at the bottom, wall t everywhere."""
    return [(0, 0), (w, 0), (w, h), (w - t, h), (w - t, t), (t, t), (t, h), (0, h)]


def c_lipped(w=40.0, h=30.0, t=2.0, lip=8.0):
    """C channel open upwards with inward lips of length `lip` (measured
    from the outside), wall t everywhere. Opening between lips:
    w - 2*lip; inside width w - 2*t."""
    return [(0, 0), (w, 0), (w, h), (w - lip, h), (w - lip, h - t), (w - t, h - t),
            (w - t, t), (t, t), (t, h - t), (lip, h - t), (lip, h), (0, h)]


def tee(flange_w=40.0, flange_t=4.0, stem_w=4.0, height=30.0):
    """T: flange on top, stem centred below."""
    x0 = (flange_w - stem_w) / 2.0
    x1 = x0 + stem_w
    y = height - flange_t
    return [(x0, 0), (x1, 0), (x1, y), (flange_w, y), (flange_w, height),
            (0, height), (0, y), (x0, y)]


def angle(leg_h=50.0, t_h=5.0, leg_v=40.0, t_v=3.0):
    """Angle: horizontal leg (length leg_h, thickness t_h), vertical leg
    (height leg_v, thickness t_v)."""
    return [(0, 0), (leg_h, 0), (leg_h, t_h), (t_v, t_h), (t_v, leg_v), (0, leg_v)]


def necked_slot():
    """Block 60 x 30 with a slot from the top: 20 wide mouth, chamfer to a
    10 wide neck (3 deep), neck 3 high, then a 30 wide cavity down to
    y = 10. Void area 45 + 30 + 420 = 495, depth 20, narrowest opening 10."""
    return [(0, 0), (60, 0), (60, 30), (40, 30), (35, 27), (35, 24), (45, 24), (45, 10),
            (15, 10), (15, 24), (25, 24), (25, 27), (20, 30), (0, 30)]


def comb(n_fins=60, fin_w=1.5, pitch=3.3, base_t=5.0, height=35.0, tip_segments=30):
    """Heat-sink like comb: base and n_fins fins with half-round tips."""
    W = (n_fins - 1) * pitch + fin_w
    pts = [(0.0, 0.0), (W, 0.0)]
    r = fin_w / 2.0
    for i in reversed(range(n_fins)):
        x0 = i * pitch
        x1 = x0 + fin_w
        if i != n_fins - 1:
            pts.append((x1, base_t))
        tip_y = height - r
        for k in range(tip_segments + 1):
            a = math.pi * k / tip_segments
            pts.append((x0 + r + r * math.cos(a), tip_y + r * math.sin(a)))
        if i != 0:
            pts.append((x0, base_t))
    return pts
