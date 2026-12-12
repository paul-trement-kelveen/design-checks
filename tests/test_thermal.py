# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Thermal tool without FreeCAD: hand formulas, minimal supports, nodal
post-processing, verdict and report."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import json
import math
import unittest

from freecad.design_checks.core import fem
from freecad.design_checks.core.fem import Limits
from freecad.design_checks.core.thermal import (PEAK_NOTE, ThermalResults, bimetal_curvature,
                                                cantilever_deflection, evaluate,
                                                free_elongation, gradient_curvature,
                                                isostatic_supports, restrained_stress,
                                                support_rank)
from freecad.design_checks.core.wind import Material, material

ALU = Material("alu", 70000.0, 0.3, 2700.0, 150.0, "test", thermal_expansion_per_k=23e-6,
               thermal_conductivity_w_mk=200.0)
STEEL = Material("steel", 210000.0, 0.3, 7850.0, 235.0, "test",
                 thermal_expansion_per_k=12e-6, thermal_conductivity_w_mk=50.0)
BOX = [(x, y, z) for x in (0.0, 200.0) for y in (0.0, 20.0) for z in (0.0, 10.0)]


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


class Formulas(unittest.TestCase):

    def test_bar(self):
        self.assertAlmostEqual(free_elongation(23e-6, 200.0, 50.0), 0.23)
        self.assertAlmostEqual(free_elongation(23e-6, 200.0, -50.0), -0.23)
        self.assertAlmostEqual(restrained_stress(70000.0, 23e-6, 50.0), -80.5)
        with self.assertRaises(ValueError):
            free_elongation(0.0, 200.0, 50.0)
        with self.assertRaises(ValueError):
            free_elongation(23e-6, float("nan"), 50.0)

    def test_gradient(self):
        kappa = gradient_curvature(23e-6, 20.0, 4.0)
        self.assertAlmostEqual(kappa, 1.15e-4)
        self.assertAlmostEqual(cantilever_deflection(kappa, 200.0), 2.3)

    def test_bimetal(self):
        # equal layers and moduli: kappa = 3/2 d(alpha) dT / h (Timoshenko, m = n = 1)
        k = bimetal_curvature(10e-6, 20e-6, 1.0, 1.0, 1.0, 1.0, 100.0)
        self.assertAlmostEqual(k, 1.5 * 10e-6 * 100.0 / 2.0)
        # value of the integration test: steel 2 mm on aluminium 2 mm, dT = 50 K
        k = bimetal_curvature(12e-6, 23e-6, 210000.0, 70000.0, 2.0, 2.0, 50.0)
        self.assertAlmostEqual(k, 0.0132 / (4.0 * (12.0 + 4.0 * (1.0 + 1.0 / 3.0))))
        # swapping the layers turns the strip the other way
        self.assertAlmostEqual(bimetal_curvature(23e-6, 12e-6, 70000.0, 210000.0, 2.0, 2.0,
                                                 50.0), -k)


class Supports(unittest.TestCase):

    def test_box(self):
        s = isostatic_supports(BOX)
        self.assertEqual(sum(sum(f) for _i, f in s), 6)
        self.assertEqual(support_rank(s, BOX), 6)
        self.assertEqual(BOX[s[0][0]], (0.0, 0.0, 0.0))
        self.assertEqual(s[0][1], (True, True, True))
        self.assertEqual(BOX[s[1][0]], (200.0, 20.0, 10.0))
        self.assertEqual(s[1][1], (False, True, True))    # x is the main direction of AB

    def test_free_expansion_needs_no_reaction(self):
        # A uniform expansion plus a rigid motion fits any 6 independent
        # components: solve for the rigid motion that zeroes them.
        s = isostatic_supports(BOX)
        rows, rhs = [], []
        a = BOX[s[0][0]]
        for i, fix in s:
            r = fem.sub(BOX[i], a)
            for k in range(3):
                if fix[k]:
                    row = [1.0 if j == k else 0.0 for j in range(3)]
                    for j in range(3):
                        e = tuple(1.0 if m == j else 0.0 for m in range(3))
                        row.append(fem.cross(e, r)[k])
                    rows.append(row)
                    rhs.append(-1e-3 * r[k])
        self.assertEqual(fem.rank(rows), 6)
        aug = [row + [b] for row, b in zip(rows, rhs)]
        self.assertEqual(fem.rank(aug), 6)    # consistent: no reaction needed

    def test_degenerate(self):
        with self.assertRaises(ValueError):
            isostatic_supports([(0, 0, 0), (1, 0, 0)])
        with self.assertRaises(ValueError):
            isostatic_supports([(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)])
        tilted = [(0, 0, 0), (10, 10, 0), (0, 5, 3), (3, 1, 7)]
        self.assertEqual(support_rank(isostatic_supports(tilted), tilted), 6)


class NodeSupports(unittest.TestCase):
    """Minimal supports on mesh nodes: a full cylinder has only 2 vertices,
    its mesh nodes span the solid."""

    def test_round_bar_nodes(self):
        with self.assertRaises(ValueError):           # the 2 vertices of a cylinder
            isostatic_supports([(0.0, 0.0, 0.0), (0.0, 0.0, 100.0)])
        nodes = [(10 * math.cos(a), 10 * math.sin(a), z) for z in (0.0, 50.0, 100.0)
                 for a in [k * math.pi / 4 for k in range(8)]]
        s = isostatic_supports(nodes)
        self.assertEqual(support_rank(s, nodes), 6)

    def test_boundary_block(self):
        lines = fem.boundary_block([(12, (True, True, True)), (40, (False, True, True)),
                                    (7, (False, False, True))])
        self.assertEqual(lines[1], "*BOUNDARY")
        self.assertEqual(lines[2:], ["12,1,1", "12,2,2", "12,3,3", "40,2,2", "40,3,3",
                                     "7,3,3"])
        text = "*NODE\n1,0,0,0\n*STEP\n*STATIC\n*END STEP\n"
        out = fem.insert_before_step(text, lines).splitlines()
        self.assertLess(out.index("*BOUNDARY"), out.index("*STEP"))
        self.assertEqual(out[0], "*NODE")
        with self.assertRaises(ValueError):
            fem.insert_before_step("*NODE\n", lines)


class FaceReferences(unittest.TestCase):

    def test_bare_pair_refused(self):
        # Before: (1, 2) was taken as face 2 of part 1.
        with self.assertRaises(ValueError) as cm:
            fem.face_list((1, 2), "fixed_faces", pairs=True)
        self.assertIn("ambiguous", str(cm.exception))
        self.assertEqual(fem.face_list([(1, 2)], pairs=True), [(1, 2)])
        self.assertEqual(fem.face_list((1, 2)), [1, 2])          # one part: faces 1 and 2
        self.assertEqual(fem.face_list("Face1"), ["Face1"])
        self.assertEqual(fem.face_list(None), [])
        with self.assertRaises(ValueError):
            fem.face_list([(0, "Face1")])                        # pair, one part
        with self.assertRaises(ValueError):
            fem.face_list([[1, 2]], pairs=True)


class NodalAlgebra(unittest.TestCase):

    def test_rigid_motion_removed(self):
        pts = BOX
        w = (1e-4, -2e-4, 3e-4)
        t = (0.5, -0.1, 0.2)
        alpha_dt = 1e-3
        c = (100.0, 10.0, 5.0)
        disp = [_add(_add(t, fem.cross(w, fem.sub(p, c))), fem.scale(fem.sub(p, c),
                                                                             alpha_dt))
                for p in pts]
        out, t_fit, w_fit, c_fit = fem.remove_rigid_motion(pts, disp)
        for p, u in zip(pts, out):
            for k in range(3):
                self.assertAlmostEqual(u[k], alpha_dt * (p[k] - c[k]), places=12)
        for k in range(3):
            self.assertAlmostEqual(w_fit[k], w[k], places=12)
        el = fem.bounding_box_elongation(pts, out)
        self.assertAlmostEqual(el[0], 0.2)
        self.assertAlmostEqual(el[1], 0.02)

    def test_twist_angle(self):
        theta = 0.01
        axis = (0.0, 0.0, 1.0)
        center = (1.0, 2.0, 50.0)
        pts = [(1.0 + 10 * math.cos(a), 2.0 + 10 * math.sin(a), 50.0)
               for a in [k * 0.7 for k in range(9)]]
        disp = [_add(fem.cross(fem.scale(axis, theta), fem.sub(p, center)), (0.1, 0.2, 0.3))
                for p in pts]
        self.assertAlmostEqual(fem.twist_angle(pts, disp, axis), theta, places=12)
        self.assertAlmostEqual(fem.twist_angle(pts, disp, (0, 0, -2.0)), -theta,
                               places=12)
        with self.assertRaises(ValueError):
            fem.twist_angle([center, center], [(0, 0, 0), (1, 0, 0)], axis)

    def test_solve3(self):
        x = fem.solve3([[2, 0, 0], [0, 3, 0], [1, 0, 1]], [2, 6, 3])
        self.assertEqual(tuple(round(v, 12) for v in x), (1.0, 2.0, 2.0))
        with self.assertRaises(ValueError):
            fem.solve3([[1, 2, 3], [2, 4, 6], [0, 0, 1]], [1, 2, 3])


def results(case="uniform", stress=50.0, away=None, disp=0.3, bending=None, removed=False):
    return ThermalResults(
        case=case, reference_temperature_c=20.0,
        final_temperature_c=70.0 if case == "uniform" else None,
        face_temperatures=[("Face6", 30.0), ("Face5", 10.0)] if case == "faces" else [],
        max_von_mises_mpa=stress, max_von_mises_at=(0.0, 0.0, 0.0),
        max_displacement_mm=disp, max_displacement_at=(200.0, 0.0, 0.0),
        max_displacement_vector=(0.0, 0.0, -disp),
        away_von_mises_mpa=away, away_von_mises_at=(100.0, 0.0, 0.0),
        away_distance_mm=10.0 if away is not None else None,
        elongation_mm=(0.23, 0.023, 0.0115), bounding_box_mm=(200.0, 20.0, 10.0),
        bending_deflection_mm=bending, bending_at=(200.0, 0.0, 0.0),
        bending_direction=(0.0, 0.0, 1.0), temperature_min_c=10.0, temperature_max_c=30.0,
        rigid_motion_removed=removed, supports=["Vertex1 held along x y z"] if removed else [],
        node_count=100, element_count=40, mesh_size_mm=5.0)


class Verdict(unittest.TestCase):

    def test_uniform(self):
        r = evaluate(results(), ALU, Limits(gamma_m=1.1, span_mm=200.0))
        c = r.check_named("Max von Mises stress")
        self.assertAlmostEqual(c.limit, 150.0 / 1.1)
        self.assertEqual(c.status, "ok")
        d = r.check_named("Max displacement")
        self.assertEqual((d.limit, d.status), (1.0, "ok"))
        e = r.check_named("Max elongation (x)")
        self.assertEqual((e.value, e.status), (0.23, "info"))
        self.assertIn("alpha . L . dT", e.message)
        self.assertIn("0.23 mm", e.message)
        self.assertEqual(r.status, "ok")
        with self.assertRaises(KeyError):
            r.check_named("Bending deflection")

    def test_fixed_faces_all_pass(self):
        r = evaluate(results(stress=120.0, away=80.0), ALU, Limits())
        self.assertEqual(r.check_named("Max von Mises stress").status, "ok")
        self.assertEqual(r.check_named("Max von Mises away from fixed faces").status, "ok")
        self.assertEqual(r.status, "ok")

    def test_fixed_faces_only_peak_fails(self):
        r = evaluate(results(stress=248.0, away=91.0), ALU, Limits())
        c = r.check_named("Max von Mises stress")
        self.assertEqual((c.value, c.status), (248.0, "warning"))
        self.assertIn(PEAK_NOTE, c.message)
        self.assertNotIn("singularity", c.message)
        self.assertEqual(r.check_named("Max von Mises away from fixed faces").status, "ok")
        self.assertEqual(r.status, "warning")
        self.assertIn("check the real fixing", r.to_text())

    def test_fixed_faces_body_fails(self):
        r = evaluate(results(stress=248.0, away=160.0), ALU, Limits())
        self.assertEqual(r.check_named("Max von Mises stress").status, "fail")
        self.assertEqual(r.check_named("Max von Mises away from fixed faces").status, "fail")
        self.assertEqual(r.status, "fail")

    def test_no_fixed_face_unchanged(self):
        # free expansion (minimal supports): the peak keeps the verdict
        r = evaluate(results(stress=200.0, away=80.0, removed=True), ALU, Limits())
        c = r.check_named("Max von Mises stress")
        self.assertEqual(c.status, "fail")
        self.assertIn("singularity", c.message)
        self.assertEqual(r.check_named("Max von Mises away from fixed faces").status, "info")
        self.assertEqual(r.status, "fail")

    def test_faces_case(self):
        r = evaluate(results("faces", disp=2.4, bending=2.3), ALU, Limits(span_mm=200.0,
                                                                         deflection_ratio=100))
        b = r.check_named("Bending deflection")
        self.assertEqual((b.value, b.limit, b.status), (2.3, 2.0, "fail"))
        self.assertEqual(r.check_named("Max displacement").status, "info")
        self.assertEqual(r.check_named("Lowest node temperature").value, 10.0)
        self.assertEqual(r.check_named("Highest node temperature").value, 30.0)
        self.assertNotIn("alpha . L . dT", r.check_named("Max elongation (x)").message)

    def test_several_materials(self):
        r = evaluate(results(stress=200.0), [ALU, STEEL], Limits())
        c = r.check_named("Max von Mises stress")
        self.assertEqual(c.limit, 150.0)      # the lowest fy governs
        self.assertIn("lowest fy of the 2 materials", c.message)
        self.assertTrue(any("bonded" in t for t in r.reservations))
        with self.assertRaises(TypeError):
            evaluate(results(), [ALU, "steel"], Limits())

    def test_text_and_dict(self):
        r = evaluate(results(removed=True), ALU, Limits(), source="Bar")
        text = r.to_text()
        for expected in ("Thermal check: Bar", "uniform temperature change from 20 to 70 degC",
                         "dT = 50 K", "alpha = 2.3e-05", "Minimal supports", "NOT computed",
                         "Solar radiation", "rigid motion", "buckling", "Reservations:"):
            self.assertIn(expected, text)
        d = r.to_dict()
        self.assertEqual(d["status"], "ok")
        json.dumps(d)
        text = evaluate(results("faces", bending=1.0), ALU, Limits()).to_text()
        self.assertIn("Face6 = 30 degC", text)
        self.assertIn("adiabatic", text)


class Materials(unittest.TestCase):

    def test_thermal_values(self):
        m = material("6060")
        self.assertEqual((m.thermal_expansion_per_k, m.thermal_conductivity_w_mk),
                         (23e-6, 191.4))
        self.assertEqual(material("S235").thermal_expansion_per_k, 12e-6)
        self.assertEqual(material("304").thermal_expansion_per_k, 16e-6)
        self.assertTrue(all(material(n).has_thermal() for n in ("6060", "6063", "S235",
                                                                 "304")))
        self.assertAlmostEqual(m.shear_modulus_mpa, 70000.0 / 2.6)

    def test_optional_and_checked(self):
        m = Material("no thermal", 70000.0, 0.3, 2700.0, 150.0)
        self.assertFalse(m.has_thermal())
        for kwargs in ({"thermal_expansion_per_k": 0.0}, {"thermal_conductivity_w_mk": -1.0},
                       {"thermal_expansion_per_k": True}):
            with self.assertRaises(ValueError):
                Material("bad", 70000.0, 0.3, 2700.0, 150.0, "x", **kwargs)


if __name__ == "__main__":
    unittest.main()
