# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Open pockets (semi-hollow features) with hand-computed values."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo, shapes  # noqa: F401
except ImportError:
    import _repo, shapes  # noqa: F401

import math
import unittest

from freecad.design_checks.core.extrusion import Section, analyze, default_limits, find_pockets



class Pockets(unittest.TestCase):
    def test_rectangle_has_none(self):
        self.assertEqual(find_pockets(Section(shapes.rectangle(40, 20))), [])

    def test_u_channel(self):
        # U 40 x 30, wall 3: void 34 x 27 = 918, mouth 34, depth 27.
        p, = find_pockets(Section(shapes.u_channel(40, 30, 3)))
        self.assertAlmostEqual(p.area_mm2, 918.0, places=9)
        self.assertAlmostEqual(p.mouth_mm, 34.0, places=9)
        self.assertAlmostEqual(p.gap_mm, 34.0, places=9)
        self.assertAlmostEqual(p.depth_mm, 27.0, places=9)
        self.assertAlmostEqual(p.depth_ratio, 27.0 / 34.0, places=9)
        self.assertAlmostEqual(p.aspect_ratio, 918.0 / 34.0 ** 2, places=9)
        self.assertIsNone(p.aspect_ratio_gap)  # narrowest opening = mouth

    def test_c_lipped(self):
        # Inside 36 x 26 = 936 plus the gap between lips 24 x 2 = 48.
        # Mouth = opening between lips = 24 (narrower than the 36 inside).
        p, = find_pockets(Section(shapes.c_lipped(40, 30, 2, 8)))
        self.assertAlmostEqual(p.area_mm2, 984.0, places=9)
        self.assertAlmostEqual(p.mouth_mm, 24.0, places=9)
        self.assertAlmostEqual(p.gap_mm, 24.0, places=9)
        self.assertAlmostEqual(p.depth_mm, 28.0, places=9)
        self.assertAlmostEqual(p.aspect_ratio, 984.0 / 24.0 ** 2, places=9)
        self.assertEqual(p.aspect_gap_mm, 24.0)

    def test_necked_slot_gap_below_mouth(self):
        # Mouth 20, neck 10 three millimetres down: the narrowest opening is
        # inside the pocket, not at the mouth.
        p, = find_pockets(Section(shapes.necked_slot()))
        self.assertAlmostEqual(p.area_mm2, 495.0, places=9)
        self.assertAlmostEqual(p.mouth_mm, 20.0, places=9)
        self.assertAlmostEqual(p.gap_mm, 10.0, places=9)
        self.assertAlmostEqual(p.depth_mm, 20.0, places=9)
        # Complete void / mouth^2 = 495 / 400. Void beyond the neck: the
        # cut is kept as close to the mouth as the 0.5 mm samples allow
        # (y = 26.75): 420 + 10 x 2.75 = 447.5, / 10^2 = 4.475, retained.
        self.assertAlmostEqual(p.aspect_ratio_mouth, 495.0 / 400.0, places=9)
        self.assertAlmostEqual(p.inner_area_mm2, 447.5, places=9)
        self.assertAlmostEqual(p.aspect_ratio_gap, 4.475, places=9)
        self.assertAlmostEqual(p.aspect_ratio, 4.475, places=9)
        self.assertEqual(p.aspect_gap_mm, 10.0)
        self.assertAlmostEqual(p.gap_location[0], 30.0, places=9)
        self.assertAlmostEqual(p.gap_location[1], 26.75, places=9)

    def test_tee(self):
        # Each side: triangle between stem, flange and hull edge,
        # legs 18 and 26: area 234, mouth = hypotenuse.
        pockets = find_pockets(Section(shapes.tee(40, 4, 4, 30)))
        self.assertEqual(len(pockets), 2)
        hyp = math.hypot(18, 26)
        for p in pockets:
            self.assertAlmostEqual(p.area_mm2, 234.0, places=9)
            self.assertAlmostEqual(p.mouth_mm, hyp, places=9)
            self.assertAlmostEqual(p.gap_mm, hyp, places=9)
            self.assertAlmostEqual(p.depth_mm, 18 * 26 / hyp, places=9)
            self.assertAlmostEqual(p.aspect_ratio, 234.0 / hyp ** 2, places=9)

    def test_angle(self):
        # Hull vertices (0,0), (50,0), (50,5), (3,40), (0,40): the pocket is
        # the triangle (50,5), (3,5), (3,40), area 47 * 35 / 2.
        p, = find_pockets(Section(shapes.angle(50, 5, 40, 3)))
        self.assertAlmostEqual(p.area_mm2, 47 * 35 / 2.0, places=9)
        self.assertAlmostEqual(p.mouth_mm, math.hypot(47, 35), places=9)

    def test_discretised_arc_noise_ignored(self):
        # A rectangle whose top edge is a slightly wavy chord chain: the
        # tiny pockets are below the area tolerance.
        top = [(40 - 0.5 * k, 20 - 1e-4 * (k % 2)) for k in range(81)]
        outer = [(0, 0), (40, 0)] + top
        self.assertEqual(find_pockets(Section(outer)), [])

    def test_orientation_does_not_matter(self):
        a = find_pockets(Section(shapes.u_channel()))
        b = find_pockets(Section(list(reversed(shapes.u_channel()))))
        self.assertAlmostEqual(a[0].area_mm2, b[0].area_mm2, places=9)
        self.assertAlmostEqual(a[0].gap_mm, b[0].gap_mm, places=9)


class Classification(unittest.TestCase):
    def test_hollow(self):
        outer, holes = shapes.rect_tube(40, 20, 2)
        self.assertEqual(analyze(outer, holes).classification, "hollow")
        r = analyze(outer, holes, limits=default_limits())
        self.assertEqual(r.classification, "hollow")

    def test_solid(self):
        self.assertEqual(analyze(shapes.rectangle(40, 20)).classification, "solid")
        r = analyze(shapes.rectangle(40, 20), limits=default_limits())
        self.assertEqual(r.classification, "solid")

    def test_undetermined_without_table(self):
        self.assertEqual(analyze(shapes.u_channel()).classification, "undetermined")

    def test_u_is_solid_with_default_table(self):
        # Aspect 918 / 34^2 = 0.794, gap 34 > 6: table ratio 4.0.
        r = analyze(shapes.u_channel(), limits=default_limits())
        self.assertEqual(r.classification, "solid")
        c = r.check_named("Pocket 1 hollow class")
        self.assertEqual((c.limit, c.status), (4.0, "ok"))

    def test_necked_slot_classified_as_hollow(self):
        # Aspect 4.475 with gap 10 > 6: table ratio 4.0, exceeded.
        r = analyze(shapes.necked_slot(), limits=default_limits())
        self.assertEqual(r.classification, "semi-hollow classified as hollow")
        c = r.check_named("Pocket 1 hollow class")
        self.assertEqual((c.limit, c.status), (4.0, "warning"))
        self.assertIn("symmetrical", c.message)
        # Also above the practical maximum aspect ratio 3.
        self.assertEqual(r.check_named("Pocket 1 aspect ratio").status, "warning")


if __name__ == "__main__":
    unittest.main()
