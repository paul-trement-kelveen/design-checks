# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""The engine must handle a 2 000 point contour in a few seconds (about 2 s
measured; the budget leaves room for a loaded machine)."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo, shapes  # noqa: F401
except ImportError:
    import _repo, shapes  # noqa: F401

import time
import unittest

from freecad.design_checks.core.extrusion import analyze


BUDGET_S = 15.0


class Performance(unittest.TestCase):
    def test_comb_2000_points(self):
        outer = shapes.comb()  # 60 fins with half-round tips
        self.assertGreaterEqual(len(outer), 1900)
        t0 = time.perf_counter()
        r = analyze(outer)
        dt = time.perf_counter() - t0
        print("\n  comb, %d points: %.2f s" % (len(outer), dt))
        self.assertLess(dt, BUDGET_S)
        self.assertEqual(len(r.pockets), 59)
        self.assertAlmostEqual(r.measures["min_wall"].value, 1.5, delta=0.01)
        self.assertAlmostEqual(r.measures["max_wall"].value, 5.0, places=6)
        for p in r.pockets:
            self.assertAlmostEqual(p.gap_mm, 1.8, places=6)

    def test_round_tube_2000_points(self):
        outer = shapes.circle_n(30.0, 1000)
        hole = shapes.circle_n(28.0, 1000)
        t0 = time.perf_counter()
        r = analyze(outer, [hole])
        dt = time.perf_counter() - t0
        print("\n  round tube, 2000 points: %.2f s" % dt)
        self.assertLess(dt, BUDGET_S)
        self.assertAlmostEqual(r.measures["min_wall"].value, 2.0, delta=0.02)

    def test_solid_round_bar_2000_points(self):
        # Worst case: every chord touches the inscribed disc of every
        # sample, so each sample examines all segments.
        outer = shapes.circle_n(20.0, 2000)
        t0 = time.perf_counter()
        r = analyze(outer)
        dt = time.perf_counter() - t0
        print("\n  solid round bar, 2000 points: %.2f s" % dt)
        self.assertLess(dt, BUDGET_S)
        self.assertAlmostEqual(r.measures["min_wall"].value, 40.0, delta=0.01)


if __name__ == "__main__":
    unittest.main()
