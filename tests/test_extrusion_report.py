# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Report content, grading and serialisation. Limit values here are
arbitrary test values, not recommendations."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo, shapes  # noqa: F401
except ImportError:
    import _repo, shapes  # noqa: F401

import json
import math
import unittest

from freecad.design_checks.core.extrusion import CornerRadii, analyze, default_limits



class Measures(unittest.TestCase):
    def test_solid_rectangle(self):
        r = analyze(shapes.rectangle(40, 20), density=2700.0, bar_length_m=6.0)
        m = r.measures
        self.assertAlmostEqual(m["area"].value, 800.0, places=9)
        self.assertAlmostEqual(m["perimeter"].value, 120.0, places=9)
        self.assertAlmostEqual(m["mass_per_length"].value, 2.16, places=9)
        self.assertAlmostEqual(m["bar_mass"].value, 12.96, places=9)
        self.assertAlmostEqual(m["ccd"].value, math.hypot(40, 20), places=9)
        self.assertEqual(m["cavities"].value, 0)

    def test_rect_tube(self):
        outer, holes = shapes.rect_tube(40, 20, 2)
        m = analyze(outer, holes).measures
        self.assertAlmostEqual(m["area"].value, 800.0 - 576.0, places=9)
        self.assertAlmostEqual(m["perimeter"].value, 120.0 + 104.0, places=9)
        self.assertEqual(m["cavities"].value, 1)
        self.assertEqual(m["open_pockets"].value, 0)


class Grading(unittest.TestCase):
    def test_no_limits_means_info(self):
        r = analyze(shapes.u_channel())
        self.assertTrue(all(c.status == "info" for c in r.checks), r.to_text())
        self.assertEqual(r.status, "ok")
        self.assertIsNone(r.check_named("Minimum wall").limit)

    def test_shape_factor(self):
        # 40 x 20: 120 / (800 x 0.0027) = 55.56, always info.
        r = analyze(shapes.rectangle(40, 20), limits=default_limits())
        c = r.check_named("Shape factor")
        self.assertAlmostEqual(c.value, 120 / (800 * 0.0027), places=9)
        self.assertEqual((c.unit, c.status), ("mm2/g", "info"))
        self.assertIn("50 to 500", c.message)

    def test_wall_ratio_warning(self):
        # Angle with legs 5 and 3: ratio 1.67 < 2 ok; legs 7 and 3: 2.33.
        lim = default_limits()
        self.assertEqual(analyze(shapes.angle(50, 5, 40, 3), limits=lim)
                         .check_named("Wall ratio max/min").status, "ok")
        c = analyze(shapes.angle(50, 7, 40, 3), limits=lim).check_named("Wall ratio max/min")
        self.assertEqual((c.limit, c.status), (2.0, "warning"))
        self.assertIn("adjacent", c.message)

    def test_slot_aspect_small_gap_note(self):
        # Comb pockets: gap 1.8 < 3 mm, the note asks for a lower maximum.
        r = analyze(shapes.comb(n_fins=3), limits=default_limits())
        c = r.check_named("Pocket 1 aspect ratio")
        self.assertIn("lower maximum", c.message)
        self.assertEqual(c.limit, 3.0)

    def test_depth_ratio_is_info(self):
        r = analyze(shapes.u_channel(), limits=default_limits())
        self.assertEqual(r.check_named("Pocket 1 depth/opening").status, "info")

    def test_corner_radii(self):
        cr = CornerRadii(min_concave_radius_mm=0.3, min_concave_location=(1, 1),
                         min_convex_radius_mm=2.0, min_convex_location=(2, 2),
                         sharp_convex_corners=[(0.0, 0.0)])
        r = analyze(shapes.rectangle(40, 20), corner_radii=cr, limits=default_limits())
        inner = r.check_named("Min inside (concave) corner radius")
        outer = r.check_named("Min outside (convex) corner radius")
        self.assertEqual((inner.value, inner.limit, inner.status), (0.3, 0.381, "warning"))
        self.assertEqual((outer.value, outer.limit, outer.status), (0.0, 0.508, "warning"))
        self.assertIn("1 sharp", outer.message)
        self.assertIn("0.5 mm radius", outer.message)
        cr = CornerRadii(min_concave_radius_mm=0.381, min_convex_radius_mm=0.508)
        r = analyze(shapes.rectangle(40, 20), corner_radii=cr, limits=default_limits())
        self.assertEqual(r.check_named("Min inside (concave) corner radius").status, "ok")
        self.assertEqual(r.check_named("Min outside (convex) corner radius").status, "ok")

    def test_every_graded_check_has_a_source(self):
        cr = CornerRadii(min_concave_radius_mm=1.0, min_convex_radius_mm=1.0)
        r = analyze(shapes.necked_slot(), corner_radii=cr, limits=default_limits())
        for c in r.checks:
            if c.limit is not None:
                self.assertTrue(c.source, c.name)
        self.assertIn("p. 12, Graph 1 (digitized", r.check_named("Minimum wall").source)


class Serialisation(unittest.TestCase):
    def test_to_dict_is_json(self):
        r = analyze(shapes.necked_slot(), limits=default_limits())
        d = r.to_dict()
        json.dumps(d, allow_nan=False)
        self.assertEqual(d["classification"], "semi-hollow classified as hollow")
        self.assertEqual(d["pockets"][0]["index"], 1)
        self.assertIn("checks", d)

    def test_to_text(self):
        outer, holes = shapes.rect_tube(40, 20, 2)
        text = analyze(outer, holes, limits=default_limits()).to_text()
        self.assertIn("Classification: hollow", text)
        self.assertIn("Minimum wall", text)
        self.assertIn("AAC manual 2023, p. 12", text)
        self.assertIn("Alloy: 6060", text)

    def test_to_global_without_frame(self):
        r = analyze(shapes.rectangle(1, 1))
        self.assertEqual(r.to_global((1.0, 2.0)), (1.0, 2.0, 0.0))


if __name__ == "__main__":
    unittest.main()
