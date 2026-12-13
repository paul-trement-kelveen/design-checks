# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Design Checks: first-pass engineering checks of FreeCAD parts, in one
workbench.

- freecad.design_checks.extrusion: manufacturability of the cross-section
  of an extruded aluminium profile (check);
- freecad.design_checks.wind: a solid part under a uniform wind pressure,
  linear elastic FEM with Gmsh and CalculiX (check, peak_velocity_pressure);
- freecad.design_checks.thermal: deformation and stress under a uniform
  temperature change or temperatures imposed on faces, one or several
  bonded materials (check); solar radiation is not computed;
- freecad.design_checks.torsion: twist angle, stress and torsional
  stiffness of a solid under a torque on one face (check);
- freecad.design_checks.cost: mass and estimated cost price of a part or
  an assembly from a cost data file (assign, estimate).

The reference values (extrusion limits, materials, wind terrain, an
example wind terrain file for the French annex, example cost data) are
JSON files in the `data` folder of this package, each value
with its source; preferences let the user choose files of their own.

Importing this package, its `core` and the five tool modules does not
import FreeCAD: the engines can be used and tested without it.
"""

import os

__version__ = "0.1.0"

_HERE = os.path.dirname(os.path.abspath(__file__))
ICON_DIR = os.path.join(_HERE, "resources", "icons")
ICON_PATH = os.path.join(ICON_DIR, "DesignChecks.svg")
DATA_DIR = os.path.join(_HERE, "data")


def icon(name):
    """Path of an icon of the extension (file name with its extension)."""
    return os.path.join(ICON_DIR, name)


__all__ = ["DATA_DIR", "ICON_DIR", "ICON_PATH", "icon"]
