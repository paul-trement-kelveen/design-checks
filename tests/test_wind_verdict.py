# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Verdict logic, limits, materials and text report (no FreeCAD)."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import json
import unittest

from freecad.design_checks.core.wind import (MATERIALS, FeaResults, Limits, Material, evaluate, material,
                                     peak_velocity_pressure)


def results(stress=100.0, deflection=1.0, away=None):
    return FeaResults(max_von_mises_mpa=stress, max_von_mises_at=(0.0, 0.0, 0.0),
                      max_displacement_mm=deflection, max_displacement_at=(500.0, 0.0, 0.0),
                      away_von_mises_mpa=away, away_von_mises_at=(20.0, 0.0, 0.0),
                      away_distance_mm=20.0, node_count=10, element_count=2, mesh_size_mm=10.0,
                      loaded_area_mm2=2500.0, pressure_force_n=2.5)


STEEL = material("S235")


class StressVerdict(unittest.TestCase):

    def test_limit_is_fy_over_gamma(self):
        r = evaluate(results(stress=200.0), STEEL, Limits(gamma_m=1.1))
        c = r.check_named("Max von Mises stress")
        self.assertAlmostEqual(c.limit, 235.0 / 1.1)
        self.assertEqual(c.status, "ok")
        self.assertIn("gamma_M = 1.1", c.message)

    def test_fail_above_limit(self):
        r = evaluate(results(stress=236.0), STEEL, Limits())
        self.assertEqual(r.check_named("Max von Mises stress").status, "fail")
        self.assertEqual(r.status, "fail")

    def test_exactly_at_limit_passes(self):
        r = evaluate(results(stress=235.0), STEEL, Limits())
        self.assertEqual(r.check_named("Max von Mises stress").status, "ok")

    def test_singularity_hint(self):
        r = evaluate(results(stress=300.0, away=120.0), STEEL, Limits())
        c = r.check_named("Max von Mises stress")
        self.assertEqual(c.status, "fail")
        self.assertIn("singularity", c.message)
        self.assertEqual(r.check_named("Max von Mises away from fixed faces").status, "info")
        r2 = evaluate(results(stress=300.0, away=260.0), STEEL, Limits())
        self.assertNotIn("singularity", r2.check_named("Max von Mises stress").message)


class DeflectionVerdict(unittest.TestCase):

    def test_no_span_is_info(self):
        r = evaluate(results(deflection=50.0), STEEL, Limits())
        c = r.check_named("Max deflection")
        self.assertEqual(c.status, "info")
        self.assertIsNone(c.limit)
        self.assertEqual(r.status, "ok")

    def test_span_over_n(self):
        r = evaluate(results(deflection=2.4), STEEL, Limits(span_mm=500.0))
        c = r.check_named("Max deflection")
        self.assertEqual(c.limit, 2.5)   # 500 / 200, default n
        self.assertEqual(c.status, "ok")
        self.assertIn("user choice", c.message)
        r = evaluate(results(deflection=2.6), STEEL, Limits(span_mm=500.0))
        self.assertEqual(r.check_named("Max deflection").status, "fail")
        r = evaluate(results(deflection=2.4), STEEL, Limits(span_mm=500.0, deflection_ratio=300))
        self.assertEqual(r.check_named("Max deflection").status, "fail")

    def test_bad_limits(self):
        for kwargs in ({"gamma_m": 0}, {"gamma_m": -1.0}, {"span_mm": 0.0},
                       {"deflection_ratio": 0}, {"gamma_m": True}, {"span_mm": float("nan")}):
            with self.assertRaises(ValueError):
                Limits(**kwargs)


class Materials(unittest.TestCase):

    def test_values(self):
        self.assertEqual(material("6060").yield_strength_mpa, 150.0)
        self.assertEqual(material("EN AW-6060 T66 (extruded, t <= 3 mm)").yield_strength_mpa,
                         160.0)
        self.assertEqual(material("6063-t6").yield_strength_mpa, 160.0)
        self.assertEqual(material("s235").youngs_modulus_mpa, 210000.0)
        self.assertEqual(material("304").yield_strength_mpa, 210.0)
        self.assertEqual(material("1.4301").youngs_modulus_mpa, 200000.0)
        for m in MATERIALS.values():
            self.assertTrue(m.source.startswith("EN "))

    def test_custom_and_errors(self):
        m = Material("custom", 70000.0, 0.33, 2700.0, 120.0)
        self.assertIs(material(m), m)
        with self.assertRaises(ValueError):
            material("7075")
        for args in ((0.0, 0.3, 2700.0, 100.0), (70000.0, 0.5, 2700.0, 100.0),
                     (70000.0, 0.3, -1.0, 100.0), (70000.0, 0.3, 2700.0, 0.0)):
            with self.assertRaises(ValueError):
                Material("bad", *args)


class TextReport(unittest.TestCase):

    def test_text_and_dict(self):
        wind = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", cp_net=1.2)
        r = evaluate(results(stress=300.0, deflection=3.0, away=100.0), material("6060"),
                     Limits(span_mm=500.0), pressure_pa=wind.net_pressure, wind=wind,
                     source="Bracket")
        text = r.to_text()
        for expected in ("Wind check: Bracket", "Overall status: fail", "Max von Mises stress",
                         "Max deflection", "EN 1999-1-1", "Reservations:", "buckling",
                         "fatigue", "dynamic", "depends on the mesh", "(4.8)",
                         "L / n, user choice"):
            self.assertIn(expected, text)
        d = r.to_dict()
        self.assertEqual(d["status"], "fail")
        json.dumps(d)


if __name__ == "__main__":
    unittest.main()
