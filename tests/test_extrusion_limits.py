# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Default limits (AAC manual 2023, AEC design tips): values computed by
hand from the tables given in README.md."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo, shapes  # noqa: F401
except ImportError:
    import _repo, shapes  # noqa: F401

import math
import unittest

from freecad.design_checks.core.extrusion import (CURVE_DEEP, CURVE_HOLLOW, CURVE_MEDIUM, Limits,
                                          analyze, default_limits, interpolate_curve,
                                          lookup_tier)



def min_wall(outer, holes=(), alloy="6060"):
    r = analyze(outer, holes, limits=default_limits(), alloy=alloy)
    return r.check_named("Minimum wall"), r


class Graph1(unittest.TestCase):
    def setUp(self):
        self.curves = default_limits().min_wall_curves

    def test_interpolation_at_ccd_125(self):
        # Halfway between the points at 100 and 150 mm.
        self.assertAlmostEqual(interpolate_curve(self.curves[CURVE_HOLLOW], 125), 2.585, places=9)
        self.assertAlmostEqual(interpolate_curve(self.curves[CURVE_DEEP], 125), 2.33, places=9)
        self.assertAlmostEqual(interpolate_curve(self.curves[CURVE_MEDIUM], 125), 2.13, places=9)

    def test_floor_and_end_of_graph(self):
        for name in (CURVE_HOLLOW, CURVE_DEEP, CURVE_MEDIUM):
            self.assertEqual(interpolate_curve(self.curves[name], 10), 1.00)
            self.assertIsNone(interpolate_curve(self.curves[name], 300.01))
        self.assertAlmostEqual(interpolate_curve(self.curves[CURVE_HOLLOW], 300), 4.86, places=9)

    def test_hollow_curve_for_tube(self):
        # Tube 100 x 50, wall 1: CCD 111.80; 2.26 + 0.65 x 11.803 / 50.
        c, _ = min_wall(*shapes.rect_tube(100, 50, 1))
        ccd = math.hypot(100, 50)
        self.assertAlmostEqual(c.limit, 2.26 + 0.65 * (ccd - 100) / 50, places=9)
        self.assertEqual(c.status, "warning")
        self.assertIn(CURVE_HOLLOW, c.message)
        self.assertIn("specialized presses", c.message)  # 1 mm < 1.20 mm

    def test_alloy_factor(self):
        c60, _ = min_wall(*shapes.rect_tube(100, 50, 1))
        c61, _ = min_wall(*shapes.rect_tube(100, 50, 1), alloy="6061")
        self.assertAlmostEqual(c61.limit, 1.25 * c60.limit, places=9)
        self.assertIn("x 1.25", c61.message)
        c05, _ = min_wall(*shapes.rect_tube(100, 50, 1), alloy="6005a")
        self.assertAlmostEqual(c05.limit, c61.limit, places=9)

    def test_alloy_choices(self):
        # The panel lists the alloys of the limits file (it was fixed to 6060).
        lim = default_limits()
        self.assertEqual(lim.alloys(), ["6060", "6063", "6005A", "6061", "6351", "6082"])
        self.assertEqual(lim.default_alloy(), "6060")
        self.assertEqual(Limits(alloy_factors={"6082": 1.25, "6061": 1.25}).default_alloy(),
                         "6082")
        self.assertEqual(Limits().alloys(), [])
        self.assertEqual(Limits().default_alloy(), "6060")

    def test_unknown_alloy(self):
        with self.assertRaises(ValueError) as ctx:
            analyze(shapes.rectangle(40, 5), limits=default_limits(), alloy="7075")
        self.assertIn("7075", str(ctx.exception))
        # Without limits the alloy is not used.
        analyze(shapes.rectangle(40, 5), alloy="7075")

    def test_medium_curve_for_flat(self):
        # Flat 40 x 5: no cavity, no pocket; CCD 40.3 < 54: floor 1.00.
        c, _ = min_wall(shapes.rectangle(40, 5))
        self.assertEqual((c.limit, c.status), (1.00, "ok"))
        self.assertIn(CURVE_MEDIUM, c.message)

    def test_channel_curves_for_u(self):
        # U 40 x 30 wall 3: CCD 50; medium 1.00, deep 1.05 + 0.31 x 10 / 11.
        c, _ = min_wall(shapes.u_channel(40, 30, 3))
        self.assertAlmostEqual(c.limit, 1.05 + 0.31 * 10 / 11, places=9)
        self.assertEqual(c.status, "ok")
        # U 100 x 60: CCD 116.62; medium 2.0529, deep 2.2395.
        ccd = math.hypot(100, 60)
        med = 1.90 + 0.46 * (ccd - 100) / 50
        deep = 2.06 + 0.54 * (ccd - 100) / 50
        c, _ = min_wall(shapes.u_channel(100, 60, 2.1))
        self.assertAlmostEqual(c.limit, deep, places=9)
        self.assertEqual(c.status, "warning")
        self.assertIn("does not define deep", c.message)
        self.assertIn("%.3f" % med, c.message)
        c, _ = min_wall(shapes.u_channel(100, 60, 1.5))
        self.assertEqual(c.status, "warning")
        self.assertIn("below the %s curve" % CURVE_MEDIUM, c.message)
        c, _ = min_wall(shapes.u_channel(100, 60, 2.5))
        self.assertEqual(c.status, "ok")

    def test_hollow_curve_for_pocket_classified_as_hollow(self):
        # Necked slot: aspect 4.475 > 4.0, classified as hollow.
        c, r = min_wall(shapes.necked_slot())
        self.assertEqual(r.classification, "semi-hollow classified as hollow")
        self.assertIn(CURVE_HOLLOW, c.message)

    def test_beyond_graph_is_info(self):
        c, _ = min_wall(*shapes.rect_tube(300, 50, 3))  # CCD 304
        self.assertEqual((c.status, c.limit), ("info", None))
        self.assertIn("beyond the graph", c.message)


class Table3(unittest.TestCase):
    def test_tiers_at_bounds(self):
        t = default_limits().hollow_aspect_ratio
        self.assertEqual(lookup_tier(t, 1.5)[0], 2.0)
        self.assertEqual(lookup_tier(t, 1.51)[0], 2.5)
        self.assertEqual(lookup_tier(t, 3.0)[0], 2.5)
        self.assertEqual(lookup_tier(t, 3.01)[0], 3.0)
        self.assertEqual(lookup_tier(t, 6.0)[0], 3.0)
        self.assertEqual(lookup_tier(t, 6.01)[0], 4.0)
        self.assertEqual(lookup_tier(t, 1000.0)[0], 4.0)


class Size(unittest.TestCase):
    def ccd_check(self, d):
        r = analyze(shapes.circle_n(d / 2.0, 64), limits=default_limits())
        c = r.check_named("Circumscribing circle diameter")
        self.assertAlmostEqual(c.value, d, places=6)
        return c

    def test_ccd_10(self):
        c = self.ccd_check(10)
        self.assertEqual(c.status, "warning")
        self.assertIn("most economical", c.message)

    def test_ccd_100(self):
        c = self.ccd_check(100)
        self.assertEqual(c.status, "ok")
        self.assertIn("average", c.message)

    def test_ccd_200(self):
        c = self.ccd_check(200)
        self.assertEqual(c.status, "ok")
        self.assertIn("medium", c.message)

    def test_ccd_300(self):
        c = self.ccd_check(300)
        self.assertEqual(c.status, "warning")
        self.assertIn("very large", c.message)

    def test_ccd_400(self):
        c = self.ccd_check(400)
        self.assertEqual(c.status, "fail")

    def test_empty_limits(self):
        r = analyze(shapes.circle_n(200, 64), limits=Limits())
        self.assertEqual(r.check_named("Circumscribing circle diameter").status, "info")


if __name__ == "__main__":
    unittest.main()
