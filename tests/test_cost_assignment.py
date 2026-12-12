# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Several objects assigned together: common values, and only the fields
the user changed are written."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import unittest

from freecad.design_checks.core.cost.assignment import SEVERAL, edits, merge_assignments


def a(material="", purchased="", processes=(), ext=None, cut=None, hours=None):
    return {"material": material, "purchased": purchased, "processes": tuple(processes),
            "extrusion_length_mm": ext, "cut_length_mm": cut, "hours": hours}


class Merge(unittest.TestCase):

    def test_common_and_several(self):
        m = merge_assignments([a("Alu", processes=["Cut"], ext=500.0),
                               a("Steel", processes=["Cut"], ext=600.0)])
        self.assertEqual((m["material"], m["purchased"]), (SEVERAL, SEVERAL))
        self.assertEqual(m["processes"], ("Cut",))
        self.assertEqual(m["extrusion_length_mm"], SEVERAL)
        self.assertIsNone(m["hours"])

    def test_same_material_different_part(self):
        m = merge_assignments([a("Alu"), a("", "SCREW")])
        self.assertEqual((m["material"], m["purchased"]), (SEVERAL, SEVERAL))
        self.assertEqual(merge_assignments([a("Alu"), a("Alu")])["material"], "Alu")
        with self.assertRaises(ValueError):
            merge_assignments([])


class Edits(unittest.TestCase):

    def test_only_changed_fields(self):
        # Before: the panel wrote every field of the first object on all of them.
        shown = merge_assignments([a("Alu", ext=500.0), a("Steel", ext=600.0)])
        shown["hours"] = 0.5
        self.assertEqual(edits({"hours"}, shown), {"hours": 0.5})
        self.assertEqual(edits(set(), shown), {})

    def test_material_or_part(self):
        self.assertEqual(edits({"material"}, a("Alu")), {"material": "Alu", "purchased": ""})
        self.assertEqual(edits({"purchased"}, a("", "SCREW")),
                         {"material": "", "purchased": "SCREW"})
        v = a(SEVERAL, SEVERAL)
        self.assertEqual(edits({"material", "purchased"}, v), {})

    def test_several_left_unchanged(self):
        v = a(processes=(), ext=SEVERAL)
        v["processes"] = SEVERAL
        self.assertEqual(edits({"processes", "extrusion_length_mm"}, v), {})
        v["processes"] = ["Cut", "Coat"]
        self.assertEqual(edits({"processes"}, v), {"processes": ["Cut", "Coat"]})


if __name__ == "__main__":
    unittest.main()
