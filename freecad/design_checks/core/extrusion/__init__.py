# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Extrusion tool engine: measurements of a cross-section and grading.

Pure Python, standard library only: no FreeCAD, no numpy. The section is
given as an outer polygon and hole polygons, lists of (x, y) in mm.
"""

from .analysis import Options, Section, WallSample, analyze, find_pockets, wall_samples
from .geometry import convex_hull_indices, min_enclosing_circle
from .limits import (CURVE_DEEP, CURVE_HOLLOW, CURVE_MEDIUM, Limits, LimitsFileError,
                     default_limits, interpolate_curve, load_limits, lookup_tier, parse_limits)
from .report import Check, CornerRadii, Measure, Pocket, Report

__all__ = [
    "CURVE_DEEP", "CURVE_HOLLOW", "CURVE_MEDIUM", "interpolate_curve",
    "Check", "CornerRadii", "Limits", "LimitsFileError", "Measure", "Options", "Pocket",
    "Report", "Section", "WallSample", "analyze", "convex_hull_indices", "default_limits",
    "find_pockets", "load_limits", "lookup_tier", "min_enclosing_circle", "parse_limits",
    "wall_samples",
]
