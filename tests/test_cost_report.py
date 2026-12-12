# SPDX-License-Identifier: LGPL-2.1-or-later
"""Text, CSV and dict output. Prices are arbitrary test values."""

import csv
import io
import json
import unittest

from freecad.design_checks.core.cost import DISCLAIMER, PartInput, compute

from .test_cost_costing import DATA, block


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


class Dict(unittest.TestCase):
    def test_json_serialisable(self):
        d = report().to_dict()
        json.dumps(d)
        self.assertEqual(d["lines"][1]["kind"], "purchased")
        self.assertFalse(d["complete"])


if __name__ == "__main__":
    unittest.main()
