# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Wind tool engine: wind pressure after EN 1991-1-4, materials, limits,
verdict and report. Standard library only: no FreeCAD.
"""

from .materials import (ALIASES, MATERIALS, Material, MaterialSet, MaterialsFileError,
                        load_materials, material, parse_materials)
from .report import Check, Report
from .verdict import RESERVATIONS, FeaResults, Limits, evaluate
from .wind import (TERRAIN_CATEGORIES, WindFileError, WindParameters, WindPressure,
                   load_wind_parameters, net_pressure, parse_wind_parameters,
                   peak_velocity_pressure, terrain_parameters)

__all__ = [
    "ALIASES", "MATERIALS", "RESERVATIONS", "TERRAIN_CATEGORIES",
    "Check", "FeaResults", "Limits", "Material", "MaterialSet", "MaterialsFileError", "Report",
    "WindFileError", "WindParameters", "WindPressure",
    "evaluate", "load_materials", "load_wind_parameters", "material", "net_pressure",
    "parse_materials", "parse_wind_parameters", "peak_velocity_pressure", "terrain_parameters",
]
