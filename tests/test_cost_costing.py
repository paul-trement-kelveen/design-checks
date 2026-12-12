# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Cost models, each recomputed by hand. All prices are arbitrary test
values, not real prices."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import unittest

from freecad.design_checks.core.cost import PartInput, compute, parse_data

DATA = parse_data({
    "format_version": 1,
    "currency": "EUR",
    "default_batch_size": 50,
    "materials": [
        {"name": "Alu", "density_kg_m3": 2700, "price_per_kg": 2.0, "scrap_rate": 0.1},
        {"name": "Steel", "density_kg_m3": 7850, "price_per_kg": 1.0, "scrap_rate": 0.0},
    ],
    "processes": [
        {"name": "Kg", "model": "per_kg", "rate": 3.0},
        {"name": "Extrude", "model": "per_metre", "rate": 1.0, "setup_cost": 100.0},
        {"name": "Cut", "model": "per_cut_metre", "rate": 2.0, "setup_cost": 10.0},
        {"name": "Each", "model": "per_part", "rate": 0.5},
        {"name": "Labour", "model": "per_hour", "rate": 10.0, "hours": 0.2, "setup_cost": 5.0},
    ],
    "purchased_parts": [
        {"reference": "SCREW", "mass_kg": 0.01,
         "price_breaks": [{"min_quantity": 1, "unit_price": 1.0},
                          {"min_quantity": 100, "unit_price": 0.5},
                          {"min_quantity": 1000, "unit_price": 0.2}]},
    ],
})

# 500 x 40 x 20 mm block: 400 000 mm3.
BLOCK_V = 500.0 * 40.0 * 20.0


def block(**kw):
    args = dict(key="d#Block", label="Block", quantity=1, material="Alu",
                volume_mm3=BLOCK_V, extrusion_length_mm=500.0, cut_length_mm=1080.0)
    args.update(kw)
    return PartInput(**args)


def item(line, name):
    for i in line.items:
        if i.name == name:
            return i
    raise KeyError(name)


class Material(unittest.TestCase):
    def test_mass_and_scrap(self):
        ln = compute([block()], DATA).lines[0]
        mass = 400000e-9 * 2700           # 1.08 kg
        self.assertAlmostEqual(ln.unit_mass_kg, mass, places=12)
        self.assertAlmostEqual(ln.material_cost, mass / (1 - 0.1) * 2.0, places=12)  # 2.4
        self.assertAlmostEqual(ln.material_cost, 2.4, places=12)
        self.assertEqual(ln.status, "ok")
        self.assertEqual(ln.kind, "made")

    def test_quantity_multiplies(self):
        ln = compute([block(quantity=3)], DATA).lines[0]
        self.assertAlmostEqual(ln.total_mass_kg, 3 * 1.08, places=12)
        self.assertAlmostEqual(ln.material_cost, 3 * 2.4, places=12)


class Processes(unittest.TestCase):
    def cost(self, proc, batch=50, **kw):
        ln = compute([block(processes=(proc,), **kw)], DATA, batch).lines[0]
        self.assertEqual(ln.status, "ok", ln.message)
        return ln, item(ln, proc)

    def test_per_kg(self):
        ln, i = self.cost("Kg")
        self.assertAlmostEqual(i.line_cost, 1.08 * 3.0, places=12)
        self.assertEqual(i.model, "per_kg")

    def test_per_metre_with_setup(self):
        ln, i = self.cost("Extrude", batch=50, quantity=2)
        # 2 x (0.5 m x 1.0) + 100 / 50
        self.assertAlmostEqual(i.unit_cost, 0.5, places=12)
        self.assertAlmostEqual(i.setup_cost, 2.0, places=12)
        self.assertAlmostEqual(i.line_cost, 2 * 0.5 + 2.0, places=12)
        self.assertAlmostEqual(ln.unit_cost, (2.0 * 2.4 + 3.0) / 2, places=12)
        self.assertIn("extruded length", i.explanation)

    def test_setup_amortised_on_batch(self):
        _, i10 = self.cost("Extrude", batch=10)
        _, i1000 = self.cost("Extrude", batch=1000)
        self.assertAlmostEqual(i10.line_cost, 0.5 + 100 / 10, places=12)
        self.assertAlmostEqual(i1000.line_cost, 0.5 + 100 / 1000, places=12)

    def test_per_cut_metre(self):
        _, i = self.cost("Cut", batch=20)
        self.assertAlmostEqual(i.line_cost, 1.080 * 2.0 + 10.0 / 20, places=12)

    def test_per_part(self):
        _, i = self.cost("Each", quantity=4)
        self.assertAlmostEqual(i.line_cost, 4 * 0.5, places=12)

    def test_per_hour_default_and_override(self):
        _, i = self.cost("Labour", batch=50)
        self.assertAlmostEqual(i.line_cost, 10.0 * 0.2 + 5.0 / 50, places=12)
        _, i = self.cost("Labour", batch=50, hours=0.05)
        self.assertAlmostEqual(i.line_cost, 10.0 * 0.05 + 5.0 / 50, places=12)

    def test_processes_in_sequence(self):
        ln = compute([block(processes=("Extrude", "Kg", "Each"))], DATA, 50).lines[0]
        want = 2.4 + (0.5 + 2.0) + 3.24 + 0.5
        self.assertAlmostEqual(ln.total_cost, want, places=12)
        self.assertAlmostEqual(ln.process_cost, want - 2.4, places=12)
        self.assertEqual(ln.basis, "material Alu per_kg; Extrude per_metre + setup; "
                                   "Kg per_kg; Each per_part")

    def test_missing_driver_is_error(self):
        ln = compute([block(processes=("Extrude",), extrusion_length_mm=None)], DATA).lines[0]
        self.assertEqual(ln.status, "error")
        self.assertIn("extruded length", ln.message)
        self.assertIsNone(ln.total_cost)


class Purchased(unittest.TestCase):
    def screw(self, qty, batch):
        p = PartInput(key="d#S", label="Screw", quantity=qty, purchased="SCREW",
                      processes=("Each",))
        return compute([p], DATA, batch).lines[0]

    def test_price_breaks(self):
        # ordered = quantity x batch
        self.assertAlmostEqual(self.screw(4, 10).purchase_cost, 4 * 1.0, places=12)   # 40
        self.assertAlmostEqual(self.screw(4, 25).purchase_cost, 4 * 0.5, places=12)   # 100
        self.assertAlmostEqual(self.screw(4, 249).purchase_cost, 4 * 0.5, places=12)  # 996
        self.assertAlmostEqual(self.screw(4, 250).purchase_cost, 4 * 0.2, places=12)  # 1000

    def test_mass_and_process(self):
        ln = self.screw(4, 50)
        self.assertEqual(ln.kind, "purchased")
        self.assertAlmostEqual(ln.total_mass_kg, 0.04, places=12)
        self.assertAlmostEqual(ln.total_cost, 4 * 0.5 + 4 * 0.5, places=12)
        self.assertIn("price_break", ln.basis)


class Statuses(unittest.TestCase):
    def test_unassigned_is_never_zero(self):
        r = compute([block(), PartInput(key="d#X", label="X", volume_mm3=1000.0)], DATA)
        x = r.line_named("X")
        self.assertEqual(x.status, "unassigned")
        self.assertIsNone(x.total_cost)
        self.assertFalse(r.complete)
        self.assertEqual(len(r.unassigned), 1)
        self.assertAlmostEqual(r.total_cost, 2.4, places=12)

    def test_errors(self):
        cases = [
            (dict(material="Gold"), "unknown material 'Gold'"),
            (dict(material="", purchased="NUT"), "unknown purchased part 'NUT'"),
            (dict(processes=("Paint",)), "unknown process 'Paint'"),
            (dict(purchased="SCREW"), "both a material"),
            (dict(material="", processes=("Each",)), "without a material"),
            (dict(volume_mm3=None), "no solid volume"),
            (dict(problem="no shape"), "no shape"),
        ]
        for kw, text in cases:
            ln = compute([block(**kw)], DATA).lines[0]
            self.assertEqual(ln.status, "error", kw)
            self.assertIn(text, ln.message)
            self.assertIsNone(ln.total_cost)

    def test_batch_size_checked(self):
        for bad in (0, -1, 2.5, True):
            with self.assertRaises(ValueError):
                compute([block()], DATA, bad)


class Totals(unittest.TestCase):
    def test_assembly(self):
        parts = [
            block(processes=("Extrude", "Kg")),
            PartInput(key="d#S", label="Screw", quantity=4, purchased="SCREW",
                      processes=("Each",)),
            PartInput(key="d#P", label="Plate", quantity=2, material="Steel",
                      volume_mm3=10000.0, cut_length_mm=400.0, processes=("Cut",)),
        ]
        r = compute(parts, DATA, 50)
        bar = 2.4 + (0.5 + 100 / 50) + 1.08 * 3.0           # 8.14
        screw = 4 * 0.5 + 4 * 0.5                           # 4.0 (200 ordered)
        plate_mass = 10000e-9 * 7850                        # 0.0785 kg
        plate = 2 * plate_mass * 1.0 + (2 * 0.4 * 2.0 + 10 / 50)
        self.assertAlmostEqual(r.line_named("Block").total_cost, bar, places=12)
        self.assertAlmostEqual(r.line_named("Screw").total_cost, screw, places=12)
        self.assertAlmostEqual(r.line_named("Plate").total_cost, plate, places=12)
        self.assertAlmostEqual(r.total_cost, bar + screw + plate, places=12)
        self.assertAlmostEqual(r.batch_cost, 50 * (bar + screw + plate), places=9)
        self.assertAlmostEqual(r.total_mass_kg, 1.08 + 0.04 + 2 * plate_mass, places=12)
        self.assertTrue(r.complete)
        shares = [r.share(ln) for ln in r.lines]
        self.assertAlmostEqual(sum(shares), 1.0, places=12)
        bd = dict((n, a) for n, a, _ in r.breakdown())
        self.assertAlmostEqual(bd["Material"], 2.4 + 2 * plate_mass, places=12)
        self.assertAlmostEqual(bd["Purchased parts"], 2.0, places=12)
        self.assertAlmostEqual(bd["Process: Extrude"], 2.5, places=12)
        self.assertAlmostEqual(sum(bd.values()), r.total_cost, places=12)
        self.assertAlmostEqual(sum(s for _, _, s in r.breakdown()), 1.0, places=12)

    def test_default_batch_from_data(self):
        r = compute([block()], DATA)
        self.assertEqual(r.batch_size, 50)


if __name__ == "__main__":
    unittest.main()
