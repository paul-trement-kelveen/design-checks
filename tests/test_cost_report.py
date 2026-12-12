# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Text, CSV and dict output. Prices are arbitrary test values."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
    from .test_cost_costing import DATA, block
except ImportError:
    import _repo  # noqa: F401
    from test_cost_costing import DATA, block

import csv
import io
import json
import unittest

from freecad.design_checks.core.cost import DISCLAIMER, PartInput, compute


def report():
    return compute([block(processes=("Extrude",)),
                    PartInput(key="d#S", label="Screw", quantity=4, purchased="SCREW"),
                    PartInput(key="d#U", label="Loose", volume_mm3=1.0)], DATA, 50)


class Text(unittest.TestCase):
    def test_content(self):
        t = report().to_text()
        for s in ("Block", "Screw", "Loose", "unassigned", "Batch size: 50",
                  "INCOMPLETE: 1 unassigned", "Breakdown", "Process: Extrude",
                  "setup 100 / batch 50", DISCLAIMER):
            self.assertIn(s, t)


class Csv(unittest.TestCase):
    def test_rows(self):
        r = report()
        rows = list(csv.DictReader(io.StringIO(r.to_csv())))
        self.assertEqual(len(rows), 4)  # 3 lines + total
        blk = rows[0]
        self.assertEqual(blk["part"], "Block")
        self.assertAlmostEqual(float(blk["total_cost"]), 2.4 + 0.5 + 2.0, places=9)
        self.assertEqual(blk["cost_basis"], "material Alu per_kg; Extrude per_metre + setup")
        self.assertEqual(rows[2]["status"], "unassigned")
        self.assertEqual(rows[2]["total_cost"], "")
        total = rows[3]
        self.assertEqual(total["status"], "incomplete")
        self.assertAlmostEqual(float(total["total_cost"]), r.total_cost, places=9)
        self.assertEqual(total["message"], DISCLAIMER)


    def test_formula_like_labels(self):
        # A label read as a formula by a spreadsheet gets a leading apostrophe.
        r = compute([PartInput(key="d#A", label="=HYPERLINK(1)", volume_mm3=1.0),
                     PartInput(key="d#B", label="-Bracket", volume_mm3=1.0),
                     PartInput(key="d#C", label="Plate", volume_mm3=1.0)], DATA, 50)
        rows = list(csv.DictReader(io.StringIO(r.to_csv())))
        self.assertEqual([rows[i]["part"] for i in range(3)],
                         ["'=HYPERLINK(1)", "'-Bracket", "Plate"])


class Dict(unittest.TestCase):
    def test_json_serialisable(self):
        d = report().to_dict()
        json.dumps(d)
        self.assertEqual(d["lines"][1]["kind"], "purchased")
        self.assertFalse(d["complete"])


if __name__ == "__main__":
    unittest.main()
