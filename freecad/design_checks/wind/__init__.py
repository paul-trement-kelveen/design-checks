# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Wind check: checks in one step that a solid part withstands a uniform
wind pressure on one face (linear elastic FEM with Gmsh and CalculiX).

Script use (freecadcmd or the FreeCAD Python console)::

    from freecad.design_checks.wind import check, Limits, peak_velocity_pressure
    wind = peak_velocity_pressure(z=10, vb0=26, terrain="II", cp_net=1.2)
    report = check(obj, fixed_faces=["Face1"], loaded_face="Face6",
                   pressure_pa=wind, material="6060",
                   limits=Limits(span_mm=500, deflection_ratio=200))
    print(report.to_text())

Material names and terrain categories come from the materials and wind
terrain data files: the user's files chosen in the preferences, else the
files shipped with the extension.

This module does not import FreeCAD at import time: the engine is in
`freecad.design_checks.core.wind`.
"""

from .. import icon
from ..core.wind import (MATERIALS, FeaResults, Limits, Material, Report, WindPressure, evaluate,
                         net_pressure)
from ..core.wind import peak_velocity_pressure as _peak_velocity_pressure

ICON_PATH = icon("WindCheck.svg")


def materials():
    """MaterialSet of the materials data file in use."""
    from ..preferences import load
    return load("materials")


def wind_parameters():
    """WindParameters of the wind terrain data file in use."""
    from ..preferences import load
    return load("wind_terrain")


def get_material(name_or_material):
    """Material from a Material, a name or an alias of the materials data
    file in use (case-insensitive)."""
    if isinstance(name_or_material, Material):
        return name_or_material
    return materials().get(name_or_material)


def peak_velocity_pressure(z, vb0, terrain="II", cdir=None, cseason=None, co=None, k_i=None,
                           rho=None, cp_net=None, strict=False, parameters=None):
    """Peak velocity pressure after EN 1991-1-4 section 4 (see
    core.wind.peak_velocity_pressure). parameters None: the wind terrain
    data file in use; factors left to None take its values."""
    if parameters is None:
        parameters = wind_parameters()
    return _peak_velocity_pressure(z, vb0, terrain=terrain, cdir=cdir, cseason=cseason, co=co,
                                   k_i=k_i, rho=rho, cp_net=cp_net, strict=strict,
                                   parameters=parameters)


def check(solid, fixed_faces, loaded_face, pressure_pa, material, limits=None,
          self_weight=False, gravity_direction=(0.0, 0.0, -1.0), mesh_size_mm=None,
          away_distance_mm=None, keep_document=False, work_dir=None):
    """Run the analysis and return a Report.

    solid: a document object with a one-solid Shape, or a Part.Shape.
    fixed_faces: face references fully fixed (all displacements zero): a
    list of "FaceN" names, 1-based indices or Part.Face objects of the solid.
    loaded_face: the face under pressure (same kinds of reference), or None
    for self weight only.
    pressure_pa: net pressure in Pa, > 0 towards the face, < 0 suction; or
    a WindPressure from peak_velocity_pressure(..., cp_net=...), whose
    net pressure is used and whose details are added to the report.
    material: a Material, or a name or an alias ("6060", "6063", "S235",
    "304") of the materials data file in use.
    limits: Limits (gamma_M, span L and n of L / n); None: Limits().
    self_weight: add gravity along gravity_direction (9.80665 m/s2).
    mesh_size_mm: maximum element size; None: automatic (see README).
    away_distance_mm: distance from the fixed faces beyond which the
    "away" stress is taken; None: 2 x mesh size.
    keep_document: leave the temporary FEM document open; it is then in
    report.document.
    work_dir: keep the Gmsh and CalculiX files in this folder.
    """
    mat = get_material(material)
    if limits is None:
        limits = Limits()
    wind = None
    if isinstance(pressure_pa, WindPressure):
        wind = pressure_pa
        if wind.net_pressure is None:
            raise ValueError("the WindPressure has no cp_net: give cp_net to "
                             "peak_velocity_pressure(), the tool does not guess it")
        pressure_pa = wind.net_pressure
    if pressure_pa is None:
        pressure_pa = 0.0
    pressure_pa = float(pressure_pa)

    from .fea import run_fea
    results, label, doc = run_fea(solid, fixed_faces, loaded_face, pressure_pa, mat,
                                  self_weight=self_weight, gravity_direction=gravity_direction,
                                  mesh_size_mm=mesh_size_mm,
                                  away_distance_mm=away_distance_mm,
                                  keep_document=keep_document, work_dir=work_dir)
    report = evaluate(results, mat, limits, pressure_pa=pressure_pa, self_weight=self_weight,
                      wind=wind, source=label)
    report.document = doc
    return report


__all__ = ["ICON_PATH", "MATERIALS", "FeaResults", "Limits", "Material", "Report",
           "WindPressure", "check", "evaluate", "get_material", "materials", "net_pressure",
           "peak_velocity_pressure", "wind_parameters"]
