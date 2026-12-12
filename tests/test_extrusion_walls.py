# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Wall thickness on shapes whose thickness is known by construction."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo, shapes  # noqa: F401
except ImportError:
    import _repo, shapes  # noqa: F401

import math
import unittest

from freecad.design_checks.core.extrusion import Section, analyze, wall_samples
from freecad.design_checks.core.extrusion.geometry import SegmentGrid



def walls(outer, holes=()):
    r = analyze(outer, holes)
    return r.measures["min_wall"].value, r.measures["max_wall"].value, r


class WallThickness(unittest.TestCase):
    def test_solid_rectangle(self):
        # Solid 40 x 20 bar: the inscribed disc is 20 wide everywhere it is
        # pinched between the two long sides.
        mn, mx, r = walls(shapes.rectangle(40, 20))
        self.assertAlmostEqual(mn, 20.0, places=9)
        self.assertAlmostEqual(mx, 20.0, places=9)

    def test_rect_tube_constant_wall(self):
        outer, holes = shapes.rect_tube(40, 20, 2)
        mn, mx, r = walls(outer, holes)
        self.assertAlmostEqual(mn, 2.0, places=9)
        self.assertAlmostEqual(mx, 2.0, places=9)
        self.assertAlmostEqual(r.measures["wall_ratio"].value, 1.0, places=9)

    def test_rect_tube_every_kept_sample_is_exact(self):
        outer, holes = shapes.rect_tube(40, 20, 2)
        samples = wall_samples(Section(outer, holes))
        kept = [s for s in samples if s.accepted]
        self.assertGreater(len(kept), 0.8 * len(samples))
        for s in kept:
            self.assertAlmostEqual(s.thickness, 2.0, places=9)

    def test_plain_ray_is_wrong_at_corners(self):
        # Why the plain ray is not used: from (0.5, 0) on the bottom of the
        # tube, the ray along the normal runs up the side wall and meets the
        # top at 20 mm. The tangent disc is stopped by the side (contact at
        # 90 degrees) and the sample is rejected.
        outer, holes = shapes.rect_tube(40, 20, 2)
        sec = Section(outer, holes)
        segs = []
        for ring in sec.rings:
            n = len(ring)
            segs += [(ring[i][0], ring[i][1], ring[(i + 1) % n][0], ring[(i + 1) % n][1])
                     for i in range(n)]
        grid = SegmentGrid(segs)
        t, _ = grid.ray_cast(0.5, 0.0, 0.0, 1.0, skip=(0,))
        self.assertAlmostEqual(t, 20.0, places=9)
        r, contacts = grid.tangent_disc(0.5, 0.0, 0.0, 1.0, 0)
        self.assertAlmostEqual(2 * r, 1.0, places=9)  # stopped by the side x = 0
        samples = wall_samples(sec)
        near = [s for s in samples if s.point[1] == 0.0 and s.point[0] < 1.9]
        self.assertTrue(near)
        self.assertFalse(any(s.accepted for s in near))

    def test_rounded_rect_tube(self):
        # Outer 40 x 20 R3, inner 36 x 16 R1, concentric fillets: wall 2
        # everywhere, also along the arcs.
        outer = shapes.rounded_rectangle(40, 20, 3.0)
        hole = shapes.rounded_rectangle(36, 16, 1.0, 2, 2)
        mn, mx, r = walls(outer, [hole])
        self.assertAlmostEqual(mn, 2.0, delta=0.02)
        self.assertAlmostEqual(mx, 2.0, delta=0.02)
        area = (800 - (4 - math.pi) * 9) - (576 - (4 - math.pi) * 1)
        # Chords lose at most (arc length x deflection): 25.1 x 0.01 mm2.
        self.assertAlmostEqual(r.measures["area"].value, area, delta=0.26)

    def test_round_tube(self):
        # R 20 / r 18, both discretised with a 0.01 mm chord deflection:
        # thickness 2 within twice the deflection.
        outer = shapes.circle(20.0, 0.01)
        hole = shapes.circle(18.0, 0.01)
        mn, mx, r = walls(outer, [hole])
        self.assertAlmostEqual(mn, 2.0, delta=0.02)
        self.assertAlmostEqual(mx, 2.0, delta=0.02)
        self.assertAlmostEqual(r.measures["area"].value, math.pi * (400 - 324),
                               delta=0.005 * math.pi * 76)

    def test_solid_round_bar(self):
        # Every chord touches the inscribed disc: the opposite contact must
        # not be lost to a side contact a hair closer, nor the disc stopped
        # by the next chord (samples at chord middles). 2000 points: see
        # also test_performance.
        mn, mx, _ = walls(shapes.circle(20.0, 0.01))
        self.assertAlmostEqual(mn, 40.0, delta=0.02)
        self.assertAlmostEqual(mx, 40.0, delta=0.02)

    def test_u_channel(self):
        mn, mx, _ = walls(shapes.u_channel(40, 30, 3))
        self.assertAlmostEqual(mn, 3.0, places=9)
        self.assertAlmostEqual(mx, 3.0, places=9)

    def test_c_lipped(self):
        mn, mx, _ = walls(shapes.c_lipped(40, 30, 2, 8))
        self.assertAlmostEqual(mn, 2.0, places=9)
        self.assertAlmostEqual(mx, 2.0, places=9)

    def test_tee(self):
        mn, mx, _ = walls(shapes.tee(40, 4, 4, 30))
        self.assertAlmostEqual(mn, 4.0, places=9)
        self.assertAlmostEqual(mx, 4.0, places=9)

    def test_angle_unequal_legs(self):
        # Legs 5 and 3 thick: ratio 5/3, no inflated value at the heel.
        mn, mx, r = walls(shapes.angle(50, 5, 40, 3))
        self.assertAlmostEqual(mn, 3.0, places=9)
        self.assertAlmostEqual(mx, 5.0, places=9)
        self.assertAlmostEqual(r.measures["wall_ratio"].value, 5.0 / 3.0, places=9)

    def test_min_wall_location(self):
        _, _, r = walls(shapes.angle(50, 5, 40, 3))
        x, y = r.measures["min_wall"].location
        self.assertAlmostEqual(x, 1.5, places=9)  # centre of the 3 mm leg
        self.assertGreater(y, 5.0)

    def test_tapered_fin_within_tolerance(self):
        # Wedge fin, sides 4 degrees apart (inside the 15 degree tolerance):
        # thickness measured, between the tip and root widths.
        root, tip, L = 4.0, 2.0, 14.3
        outer = [(0, 0), (30, 0), (30, 5), (15 + root / 2, 5), (15 + tip / 2, 5 + L),
                 (15 - tip / 2, 5 + L), (15 - root / 2, 5), (0, 5)]
        r = analyze(outer)
        mn = r.measures["min_wall"].value
        self.assertGreater(mn, tip - 0.1)
        self.assertLess(mn, root)


if __name__ == "__main__":
    unittest.main()
