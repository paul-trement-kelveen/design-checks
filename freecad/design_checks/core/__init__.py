# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Pure Python part of Design Checks: no FreeCAD import, standard library
only, tested without FreeCAD.

- report.py: statuses, Check and the text table shared by the reports;
- datafiles.py: reading and checking the JSON data files;
- fem.py: limits, stress and deflection verdicts and nodal algebra of the
  finite element tools (wind, thermal, torsion);
- extrusion/, wind/, thermal/, torsion/, cost/: the engine of each tool.
"""
