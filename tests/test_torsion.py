# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Torsion tool without FreeCAD: hand formulas, verdict and report."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import json
import math
import unittest

from freecad.design_checks.core.fem import Limits
from freecad.design_checks.core.torsion import (TorsionResults, bredt_rectangular,
                                                bredt_shear_stress, circular_polar_moment,
                                                circular_shear_stress, evaluate,
                                                open_thin_walled_constant, shear_modulus, twist)
from freecad.design_checks.core.wind import material


class Formulas(unittest.TestCase):

    def test_circular_shaft(self):
        J = circular_polar_moment(20.0)
        self.assertAlmostEqual(J, math.pi * 20.0 ** 4 / 32.0)
        self.assertAlmostEqual(circular_shear_stress(1e5, 10.0, J), 1e6 / J)
        G = shear_modulus(210000.0, 0.3)
        self.assertAlmostEqual(G, 210000.0 / 2.6)
        self.assertAlmostEqual(twist(1e5, 100.0, G, J), 1e7 / (G * J))
        for nu in (-1.0, 0.5, 0.7, float("nan"), "0.3", True):
            with self.assertRaises(ValueError):
                shear_modulus(210000.0, nu)
        self.assertAlmostEqual(shear_modulus(1.0, -0.5), 1.0)

    def test_bredt(self):
        J, am = bredt_rectangular(40.0, 30.0, 2.0)
        self.assertEqual(am, 38.0 * 28.0)
        self.assertAlmostEqual(J, 4.0 * am ** 2 * 2.0 / 132.0)
        self.assertAlmostEqual(bredt_shear_stress(5e4, am, 2.0), 5e4 / (4.0 * am))
        with self.assertRaises(ValueError):
            bredt_rectangular(10.0, 10.0, 5.0)

    def test_open_section_much_more_flexible(self):
        J_closed, _am = bredt_rectangular(40.0, 30.0, 2.0)
        J_open = open_thin_walled_constant(131.0, 2.0)
        self.assertAlmostEqual(J_open, 131.0 * 8.0 / 3.0)
        self.assertGreater(J_closed / J_open, 100.0)


def results(stress=100.0, away=60.0, twist_rad=0.01, length=100.0, disp=0.2):
    return TorsionResults(torque_nm=100.0, axis=(0.0, 0.0, 1.0), axis_point=(0.0, 0.0, 100.0),
                          twist_rad=twist_rad, length_mm=length, max_von_mises_mpa=stress,
                          max_von_mises_at=(10.0, 0.0, 50.0), max_displacement_mm=disp,
                          max_displacement_at=(10.0, 0.0, 100.0), away_von_mises_mpa=away,
                          away_von_mises_at=(10.0, 0.0, 50.0), away_distance_mm=8.0,
                          loaded_node_count=50, node_count=100, element_count=40,
                          mesh_size_mm=4.0, method="a rigid body constraint")


class Verdict(unittest.TestCase):

    def test_values(self):
        r = evaluate(results(), material("S235"), Limits(gamma_m=1.0))
        self.assertAlmostEqual(r.check_named("Twist angle").value, math.degrees(0.01))
        self.assertAlmostEqual(r.check_named("Twist per metre").value,
                               math.degrees(0.01) / 0.1)
        self.assertAlmostEqual(r.check_named("Torsional stiffness").value, 1e4)
        self.assertIn("1000 N.m2", r.check_named("Torsional stiffness").message)
        self.assertAlmostEqual(r.check_named("Shear stress (von Mises / sqrt 3)").value,
                               60.0 / math.sqrt(3.0))
        self.assertEqual(r.check_named("Max von Mises stress").status, "ok")
        self.assertEqual(r.check_named("Max von Mises away from fixed and loaded faces").status,
                         "info")
        self.assertEqual(r.check_named("Max displacement").status, "info")
        self.assertEqual(r.status, "ok")

    def test_fail_and_deflection_limit(self):
        r = evaluate(results(stress=250.0, away=100.0, disp=0.6), material("S235"),
                     Limits(span_mm=100.0))
        c = r.check_named("Max von Mises stress")
        self.assertEqual((c.limit, c.status), (235.0, "fail"))
        self.assertIn("singularity", c.message)
        d = r.check_named("Max displacement")
        self.assertEqual((d.limit, d.status), (0.5, "fail"))

    def test_no_length(self):
        r = evaluate(results(length=None), material("S235"))
        with self.assertRaises(KeyError):
            r.check_named("Twist per metre")
        self.assertNotIn("G.J", r.check_named("Torsional stiffness").message)

    def test_text_and_dict(self):
        r = evaluate(results(), material("S235"), Limits(), source="Shaft")
        text = r.to_text()
        for expected in ("Torsion check: Shaft", "torque 100 N.m about the axis (0, 0, 1)",
                         "G = 80769.231 MPa", "rigid body", "warping", "Reservations:",
                         "Twist per metre", "deg/m", "N.m/rad"):
            self.assertIn(expected, text)
        d = r.to_dict()
        self.assertEqual(d["status"], "ok")
        json.dumps(d)
        with self.assertRaises(TypeError):
            evaluate(results(), "S235")


if __name__ == "__main__":
    unittest.main()
