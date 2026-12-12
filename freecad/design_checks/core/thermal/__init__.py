# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Thermal tool engine: hand formulas of thermal expansion, minimal
supports of a free body, verdict and report. Standard library only: no
FreeCAD. The materials come from the materials data file (core/wind)."""

from ..fem import Limits
from .formulas import (TIMOSHENKO, bimetal_curvature, cantilever_deflection, free_elongation,
                       gradient_curvature, isostatic_supports, restrained_stress, support_rank)
from .verdict import CASES, PEAK_NOTE, RESERVATIONS, ThermalReport, ThermalResults, evaluate

__all__ = ["CASES", "Limits", "PEAK_NOTE", "RESERVATIONS", "TIMOSHENKO", "ThermalReport",
           "ThermalResults",
           "bimetal_curvature", "cantilever_deflection", "evaluate", "free_elongation",
           "gradient_curvature", "isostatic_supports", "restrained_stress", "support_rank"]
