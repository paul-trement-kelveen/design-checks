# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Peak velocity pressure after EN 1991-1-4, recomputed by hand.

Each case writes the chain of the standard step by step with the numbers:
(4.1) vb = cdir.cseason.vb0, (4.5) kr = 0.19 (z0 / 0.05)^0.07,
(4.4) cr = kr ln(z / z0), (4.3) vm = cr.co.vb, (4.7) Iv = kI / (co ln(z / z0)),
(4.8) qp = [1 + 7 Iv] . 0.5 . rho . vm^2, with the recommended values
rho = 1.25 kg/m3, kI = co = cdir = cseason = 1 unless stated.
"""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import unittest

from freecad.design_checks.core.wind import (TERRAIN_CATEGORIES, net_pressure, peak_velocity_pressure,
                                     terrain_parameters)


class HandComputedCases(unittest.TestCase):

    def test_category_II_z10_vb26(self):
        # z0 = 0.05, zmin = 2: z = 10 m >= zmin.
        # kr = 0.19 (0.05/0.05)^0.07 = 0.19
        # ln(10 / 0.05) = ln(200) = 5.298317
        # cr = 0.19 x 5.298317 = 1.006680
        # vm = 1.006680 x 1 x 26 = 26.17369 m/s
        # Iv = 1 / 5.298317 = 0.188739
        # qp = (1 + 7 x 0.188739) x 0.5 x 1.25 x 26.17369^2
        #    = 2.321172 x 0.625 x 685.0620 = 993.84 Pa
        # (check: qp / qb = 993.84 / (0.625 x 26^2 = 422.5) = 2.352, the exposure
        # factor ce(10 m) of category II read on Figure 4.2, about 2.35)
        r = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II")
        self.assertAlmostEqual(r.kr, 0.19, places=9)
        self.assertAlmostEqual(r.cr, 1.006680, places=6)
        self.assertAlmostEqual(r.vm, 26.17369, places=4)
        self.assertAlmostEqual(r.iv, 0.188739, places=6)
        self.assertAlmostEqual(r.qp, 993.84, delta=0.01)

    def test_category_IV_below_zmin(self):
        # z0 = 1.0, zmin = 10: z = 5 m < zmin, so cr and Iv are taken at zmin (4.4), (4.7).
        # kr = 0.19 (1.0/0.05)^0.07 = 0.19 x 20^0.07 = 0.19 x 1.233310 = 0.234329
        # ln(10 / 1) = 2.302585
        # cr = 0.234329 x 2.302585 = 0.539562
        # vm = 0.539562 x 24 = 12.94949 m/s
        # Iv = 1 / 2.302585 = 0.434294
        # qp = (1 + 7 x 0.434294) x 0.625 x 12.94949^2
        #    = 4.040061 x 0.625 x 167.6893 = 423.42 Pa
        r = peak_velocity_pressure(z=5.0, vb0=24.0, terrain="IV")
        self.assertEqual(r.z_used, 10.0)
        self.assertAlmostEqual(r.kr, 0.234329, places=6)
        self.assertAlmostEqual(r.cr, 0.539562, places=6)
        self.assertAlmostEqual(r.iv, 0.434294, places=6)
        self.assertAlmostEqual(r.qp, 423.42, delta=0.01)
        self.assertTrue(r.notes and "zmin" in r.notes[0])

    def test_category_0_z20_vb30(self):
        # z0 = 0.003, zmin = 1.
        # kr = 0.19 (0.003/0.05)^0.07 = 0.19 x 0.06^0.07 = 0.19 x 0.821241 = 0.156036
        # ln(20 / 0.003) = ln(6666.67) = 8.804875
        # cr = 0.156036 x 8.804875 = 1.373876
        # vm = 1.373876 x 30 = 41.21627 m/s
        # Iv = 1 / 8.804875 = 0.113573
        # qp = (1 + 7 x 0.113573) x 0.625 x 41.21627^2
        #    = 1.795013 x 0.625 x 1698.781 = 1905.83 Pa
        r = peak_velocity_pressure(z=20.0, vb0=30.0, terrain="0")
        self.assertAlmostEqual(r.kr, 0.156036, places=6)
        self.assertAlmostEqual(r.cr, 1.373876, places=6)
        self.assertAlmostEqual(r.qp, 1905.83, delta=0.01)

    def test_category_III_with_factors(self):
        # z0 = 0.3, zmin = 5, z = 15 m, vb0 = 25, cdir = 0.9, cseason = 0.98,
        # co = 1.1, kI = 1, rho = 1.20.
        # vb = 0.9 x 0.98 x 25 = 22.05 m/s
        # kr = 0.19 (0.3/0.05)^0.07 = 0.19 x 6^0.07 = 0.19 x 1.133628 = 0.215389
        # ln(15 / 0.3) = ln(50) = 3.912023
        # cr = 0.215389 x 3.912023 = 0.842608
        # vm = 0.842608 x 1.1 x 22.05 = 20.43746 m/s
        # Iv = 1 / (1.1 x 3.912023) = 0.232384
        # qp = (1 + 7 x 0.232384) x 0.5 x 1.20 x 20.43746^2
        #    = 2.626687 x 0.6 x 417.6897 = 658.28 Pa
        r = peak_velocity_pressure(z=15.0, vb0=25.0, terrain="iii", cdir=0.9, cseason=0.98,
                                   co=1.1, rho=1.20)
        self.assertAlmostEqual(r.vb, 22.05, places=9)
        self.assertAlmostEqual(r.vm, 20.43746, places=4)
        self.assertAlmostEqual(r.iv, 0.232384, places=6)
        self.assertAlmostEqual(r.qp, 658.28, delta=0.01)

    def test_net_pressure(self):
        r = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", cp_net=-1.5)
        self.assertAlmostEqual(r.net_pressure, -1.5 * r.qp, places=9)
        self.assertAlmostEqual(net_pressure(1000.0, 0.8), 800.0)
        self.assertIn("cp,net = -1.5", r.to_text())
        self.assertIn("(4.8)", r.to_text())


class TerrainTable(unittest.TestCase):

    def test_table_4_1(self):
        self.assertEqual(TERRAIN_CATEGORIES, {
            "0": (0.003, 1.0), "I": (0.01, 1.0), "II": (0.05, 2.0),
            "III": (0.3, 5.0), "IV": (1.0, 10.0)})

    def test_aliases(self):
        self.assertEqual(terrain_parameters("ii"), (0.05, 2.0))
        self.assertEqual(terrain_parameters(4), (1.0, 10.0))
        self.assertEqual(terrain_parameters(0), (0.003, 1.0))


class InputErrors(unittest.TestCase):

    def test_unknown_category(self):
        for bad in ("V", "2", "", None, 5, "open"):
            with self.assertRaises(ValueError):
                peak_velocity_pressure(z=10.0, vb0=26.0, terrain=bad)

    def test_below_zmin_strict(self):
        with self.assertRaises(ValueError) as ctx:
            peak_velocity_pressure(z=1.5, vb0=26.0, terrain="II", strict=True)
        self.assertIn("zmin", str(ctx.exception))
        # Exactly zmin is accepted in strict mode.
        peak_velocity_pressure(z=2.0, vb0=26.0, terrain="II", strict=True)

    def test_out_of_range_heights(self):
        for z in (0.0, -1.0, 200.5, float("nan")):
            with self.assertRaises(ValueError):
                peak_velocity_pressure(z=z, vb0=26.0, terrain="II")

    def test_bad_numbers(self):
        for kwargs in ({"vb0": 0.0}, {"vb0": -3.0}, {"vb0": "26"}, {"rho": 0.0},
                       {"cdir": -1.0}, {"co": 0.0}, {"k_i": float("inf")}):
            args = {"z": 10.0, "vb0": 26.0, "terrain": "II"}
            args.update(kwargs)
            with self.assertRaises(ValueError):
                peak_velocity_pressure(**args)
        with self.assertRaises(ValueError):
            net_pressure(1000.0, None)


if __name__ == "__main__":
    unittest.main()
