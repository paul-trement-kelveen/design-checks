# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo, shapes  # noqa: F401
except ImportError:
    import _repo, shapes  # noqa: F401

import math
import unittest

from freecad.design_checks.core.extrusion import Section, convex_hull_indices, min_enclosing_circle
from freecad.design_checks.core.extrusion.geometry import clean_ring, signed_area



class MinEnclosingCircle(unittest.TestCase):
    def test_right_triangle(self):
        # Right triangle: the hypotenuse (5) is the diameter.
        cx, cy, r = min_enclosing_circle([(0, 0), (4, 0), (0, 3)])
        self.assertAlmostEqual(2 * r, 5.0, places=9)
        self.assertAlmostEqual(cx, 2.0, places=9)
        self.assertAlmostEqual(cy, 1.5, places=9)

    def test_obtuse_triangle(self):
        # Obtuse triangle: the longest side is the diameter, not the
        # circumcircle (whose radius would be 12.99).
        cx, cy, r = min_enclosing_circle([(0, 0), (10, 0), (5, 1)])
        self.assertAlmostEqual(2 * r, 10.0, places=9)
        self.assertAlmostEqual(cx, 5.0, places=9)
        self.assertAlmostEqual(cy, 0.0, places=9)

    def test_equilateral_triangle(self):
        # Circumradius of an equilateral triangle of side 2: 2 / sqrt(3).
        cx, cy, r = min_enclosing_circle([(0, 0), (2, 0), (1, math.sqrt(3))])
        self.assertAlmostEqual(r, 2 / math.sqrt(3), places=9)
        self.assertAlmostEqual(cx, 1.0, places=9)
        self.assertAlmostEqual(cy, 1 / math.sqrt(3), places=9)

    def test_rectangle(self):
        cx, cy, r = min_enclosing_circle(shapes.rectangle(40, 20))
        self.assertAlmostEqual(2 * r, math.hypot(40, 20), places=9)
        self.assertAlmostEqual(cx, 20.0, places=9)
        self.assertAlmostEqual(cy, 10.0, places=9)

    def test_many_points_on_circle(self):
        pts = shapes.circle_n(12.5, 2000, cx=3.0, cy=-4.0)
        pts += [(3.0 + 0.3 * k, -4.0) for k in range(10)]  # interior points
        cx, cy, r = min_enclosing_circle(pts)
        self.assertAlmostEqual(r, 12.5, places=7)
        self.assertAlmostEqual(cx, 3.0, places=6)
        self.assertAlmostEqual(cy, -4.0, places=6)


class Orientation(unittest.TestCase):
    def test_normalised_whatever_the_input(self):
        outer, holes = shapes.rect_tube(40, 20, 2)
        for o in (outer, list(reversed(outer))):
            for h in (holes[0], list(reversed(holes[0]))):
                sec = Section(o, [h])
                self.assertGreater(signed_area(sec.outer), 0)
                self.assertLess(signed_area(sec.holes[0]), 0)
                self.assertAlmostEqual(sec.area, 224.0, places=9)

    def test_closing_point_and_duplicates_removed(self):
        ring = [(0, 0), (1, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
        self.assertEqual(clean_ring(ring), [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])

    def test_degenerate_ring_rejected(self):
        with self.assertRaises(ValueError):
            Section([(0, 0), (1, 0), (2, 0)])


class ConvexHull(unittest.TestCase):
    def test_u_hull(self):
        u = shapes.u_channel()
        hull = sorted(convex_hull_indices(u))
        self.assertEqual([u[i] for i in hull], [(0, 0), (40, 0), (40, 30), (0, 30)])

    def test_collinear_points_not_on_hull(self):
        pts = [(0, 0), (5, 0), (10, 0), (10, 10), (0, 10)]
        self.assertEqual(len(convex_hull_indices(pts)), 4)


if __name__ == "__main__":
    unittest.main()
