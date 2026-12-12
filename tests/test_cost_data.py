# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Validation of the cost data file. All prices are arbitrary test values."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import copy
import json
import os
import unittest

from freecad.design_checks.core.cost import DataError, load_data, loads_data, parse_data

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

VALID = {
    "format_version": 1,
    "currency": "EUR",
    "default_batch_size": 10,
    "materials": [{"name": "M", "density_kg_m3": 1000, "price_per_kg": 1.0,
                   "scrap_rate": 0.0}],
    "processes": [{"name": "P", "model": "per_part", "rate": 1.0},
                  {"name": "H", "model": "per_hour", "rate": 1.0, "hours": 0.5}],
    "purchased_parts": [{"reference": "R", "mass_kg": 0.1,
                         "price_breaks": [{"min_quantity": 1, "unit_price": 2.0},
                                          {"min_quantity": 10, "unit_price": 1.0}]}],
}


def errors_of(raw):
    try:
        parse_data(raw)
    except DataError as exc:
        return exc.errors
    raise AssertionError("no DataError")


class Valid(unittest.TestCase):
    def test_parse(self):
        d = parse_data(VALID)
        self.assertEqual(d.currency, "EUR")
        self.assertEqual(d.default_batch_size, 10)
        self.assertEqual(d.materials["M"].density_kg_m3, 1000.0)
        self.assertEqual(d.processes["P"].setup_cost, 0.0)
        self.assertEqual(d.processes["H"].hours, 0.5)
        self.assertEqual([b.min_quantity for b in d.purchased_parts["R"].price_breaks], [1, 10])

    def test_lists_are_optional(self):
        d = parse_data({"format_version": 1, "currency": "X", "default_batch_size": 1})
        self.assertEqual(d.materials, {})

    def test_example_file(self):
        d = load_data(os.path.join(ROOT, "freecad", "design_checks", "data", "cost.example.json"))
        self.assertEqual(d.materials["Aluminium"].density_kg_m3, 2700.0)
        self.assertEqual(d.materials["Steel"].density_kg_m3, 7850.0)
        self.assertIn("not real prices", d.note.lower())
        self.assertEqual(set(p.model for p in d.processes.values()),
                         {"per_kg", "per_metre", "per_cut_metre", "per_part", "per_hour"})


class Invalid(unittest.TestCase):
    def mutate(self, fn):
        raw = copy.deepcopy(VALID)
        fn(raw)
        return errors_of(raw)

    def assertError(self, errors, *fragments):
        for e in errors:
            if all(f in e for f in fragments):
                return
        self.fail("no error containing %r in %r" % (fragments, errors))

    def test_not_an_object(self):
        self.assertError(errors_of([1, 2]), "expected an object")

    def test_missing_top_keys(self):
        errs = errors_of({})
        for k in ("format_version", "currency", "default_batch_size"):
            self.assertError(errs, "missing key '%s'" % k)

    def test_wrong_version(self):
        self.assertError(self.mutate(lambda r: r.update(format_version=2)), "format_version")

    def test_unknown_key(self):
        errs = self.mutate(lambda r: r["materials"][0].update(densty=1))
        self.assertError(errs, "materials[0]", "unknown key 'densty'")

    def test_batch_size(self):
        self.assertError(self.mutate(lambda r: r.update(default_batch_size=0)),
                         "default_batch_size", ">= 1")
        self.assertError(self.mutate(lambda r: r.update(default_batch_size=2.5)),
                         "default_batch_size", "integer")
        self.assertError(self.mutate(lambda r: r.update(default_batch_size=True)),
                         "default_batch_size", "integer")

    def test_material_values(self):
        self.assertError(self.mutate(lambda r: r["materials"][0].update(density_kg_m3=0)),
                         "materials[0].density_kg_m3", "> 0")
        self.assertError(self.mutate(lambda r: r["materials"][0].update(price_per_kg=-1)),
                         "materials[0].price_per_kg", ">= 0")
        self.assertError(self.mutate(lambda r: r["materials"][0].update(scrap_rate=1.0)),
                         "materials[0].scrap_rate", "< 1")
        self.assertError(self.mutate(lambda r: r["materials"][0].update(price_per_kg="2")),
                         "materials[0].price_per_kg", "expected a number")
        self.assertError(self.mutate(lambda r: r["materials"][0].update(name=" ")),
                         "materials[0].name", "empty")

    def test_duplicate_name(self):
        errs = self.mutate(lambda r: r["materials"].append(dict(r["materials"][0])))
        self.assertError(errs, "materials[1].name", "duplicate 'M'")

    def test_process_model(self):
        self.assertError(self.mutate(lambda r: r["processes"][0].update(model="per_week")),
                         "processes[0].model", "unknown model 'per_week'")

    def test_hours_rules(self):
        self.assertError(self.mutate(lambda r: r["processes"][1].pop("hours")),
                         "processes[1]", "needs 'hours'")
        self.assertError(self.mutate(lambda r: r["processes"][0].update(hours=1.0)),
                         "processes[0].hours", "only allowed")
        self.assertError(self.mutate(lambda r: r["processes"][1].update(hours=0)),
                         "processes[1].hours", "> 0")

    def test_negative_setup(self):
        self.assertError(self.mutate(lambda r: r["processes"][0].update(setup_cost=-5)),
                         "processes[0].setup_cost")

    def test_price_breaks(self):
        pb = lambda r: r["purchased_parts"][0]["price_breaks"]  # noqa: E731
        self.assertError(self.mutate(lambda r: pb(r)[0].update(min_quantity=2)),
                         "price_breaks[0].min_quantity", "start at 1")
        self.assertError(self.mutate(lambda r: pb(r)[1].update(min_quantity=1)),
                         "strictly increasing")
        self.assertError(self.mutate(lambda r: r["purchased_parts"][0].update(price_breaks=[])),
                         "price_breaks", "non-empty list")
        self.assertError(self.mutate(lambda r: pb(r)[1].update(min_quantity=10.5)),
                         "price_breaks[1].min_quantity", "integer")

    def test_all_errors_reported_together(self):
        def bad(r):
            r["currency"] = ""
            r["materials"][0]["scrap_rate"] = 2
            r["processes"][0]["rate"] = None
        errs = self.mutate(bad)
        self.assertGreaterEqual(len(errs), 3)

    def test_json_syntax(self):
        with self.assertRaises(DataError) as cm:
            loads_data('{"format_version": 1,\n "currency": }', "f.json")
        self.assertIn("line 2", str(cm.exception))
        self.assertIn("f.json", str(cm.exception))

    def test_duplicate_json_key(self):
        text = json.dumps(VALID)[:-1] + ', "currency": "USD"}'
        with self.assertRaises(DataError) as cm:
            loads_data(text)
        self.assertIn("duplicate key 'currency'", str(cm.exception))

    def test_missing_file(self):
        with self.assertRaises(DataError) as cm:
            load_data(os.path.join(ROOT, "no_such_file.json"))
        self.assertIn("cannot read", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
