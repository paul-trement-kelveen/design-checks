# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Extrusion check: manufacturability checks for the cross-section of an
extruded aluminium profile.

Script use (inside FreeCAD)::

    from freecad.design_checks.extrusion import check, Limits
    report = check(obj)            # obj: face, solid, sketch or object;
                                   # limits of the data file, alloy 6060
    print(report.to_text())

This module does not import FreeCAD at import time: the engine is in
`freecad.design_checks.core.extrusion`.
"""

from .. import icon
from ..core.extrusion import (Limits, LimitsFileError, Options, Report, analyze, default_limits,
                              load_limits)

ICON_PATH = icon("ExtrusionCheck.svg")


def check(obj, limits=None, density=2700.0, bar_length_m=6.0, deflection=0.01, options=None,
          alloy="6060"):
    """Check the extrusion profile of `obj` and return a Report.

    obj: a planar Part face, a prismatic solid (its largest planar end
    face is used), a closed Sketch, a document object holding one of
    these, or a Part.Shape.
    limits: a Limits object; None means the limits of the extrusion limits
    data file (the user's file chosen in the preferences, else the shipped
    published guide values, see README.md). Pass Limits() for measurements
    only ("info").
    density: kg/m3. bar_length_m: length used for the bar mass.
    alloy: alloy name looked up in limits.alloy_factors for the minimum
    wall (default "6060"); an unknown alloy raises ValueError.
    deflection: chord deflection in mm used to discretise curved edges.
    """
    from .adapter import section_from_object

    if limits is None:
        from ..preferences import load
        limits = load("extrusion_limits")
    if limits.min_wall_curves is not None:
        limits.alloy_factor(alloy)  # unknown alloy: error before any work
    data = section_from_object(obj, deflection=deflection)
    report = analyze(data.outer, data.holes, limits=limits, density=density,
                     bar_length_m=bar_length_m, options=options,
                     corner_radii=data.corner_radii, alloy=alloy)
    report.frame = data.frame
    report.source = data.label
    return report


__all__ = ["ICON_PATH", "Limits", "LimitsFileError", "Options", "Report", "analyze", "check",
           "default_limits", "load_limits"]
