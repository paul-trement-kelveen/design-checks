# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Thermal check: deformation and stress of a part (or of several bonded
parts of different materials) under a temperature change, linear elastic
FEM with Gmsh and CalculiX (steady state thermomechanical analysis).

Two cases:

- uniform change: the whole part goes from the reference temperature to
  the final temperature;
- temperatures on faces: a temperature imposed on a face, another on the
  opposite face (or more faces), steady conduction through the part, the
  other faces adiabatic, then the deformation.

Solar radiation and heat exchanges with the air are NOT computed: the
user gives the temperatures.

Script use (freecadcmd or the FreeCAD Python console)::

    from freecad.design_checks.thermal import check, Limits
    r = check(obj, fixed_faces=["Face1", "Face2"], material="6060",
              reference_temperature_c=20, final_temperature_c=70)
    r = check(obj, ["Face1"], "6060", 20,
              face_temperatures=[("Face6", 60), ("Face5", 20)])
    r = check([alu, steel], ["Face1"], ["6060", "S235"], 20, final_temperature_c=70)
    print(r.to_text())

This module does not import FreeCAD at import time: the engine is in
`freecad.design_checks.core.thermal`.
"""

from .. import icon
from ..core.thermal import (CASES, Limits, ThermalReport, ThermalResults, bimetal_curvature,
                            cantilever_deflection, evaluate, free_elongation,
                            gradient_curvature, restrained_stress)
from ..core.wind import Material

ICON_PATH = icon("ThermalCheck.svg")


def get_material(name_or_material):
    """Material from a Material, a name or an alias of the materials data
    file in use (case-insensitive)."""
    if isinstance(name_or_material, Material):
        return name_or_material
    from ..preferences import load
    return load("materials").get(name_or_material)


def _is_part_list(solid):
    return isinstance(solid, (list, tuple))


def check(solid, fixed_faces, material, reference_temperature_c, final_temperature_c=None,
          face_temperatures=None, limits=None, mesh_size_mm=None, away_distance_mm=None,
          keep_document=False, work_dir=None):
    """Run the analysis and return a ThermalReport.

    solid: a document object with a one-solid Shape, or a Part.Shape; or a
    list of them for several bonded parts (each with its own material),
    which must touch without a common volume.
    fixed_faces: faces fully fixed (all displacements zero), or an empty
    list for a free part (the tool then adds minimal supports on 3
    mesh nodes, which block the rigid body motions only and create no
    stress). One part: "FaceN" names, 1-based indices or Part.Face objects.
    Several parts: (part index from 0, face) pairs, Part.Face objects, or
    "FaceN" names of the fused assembly.
    material: a Material or a name / alias of the materials data file
    ("6060", "6063", "S235", "304"); for several parts, a list (one per
    part) or a single one for all. The material needs its thermal expansion
    coefficient and thermal conductivity.
    reference_temperature_c: temperature (degC) at which the part is
    stress free, as assembled.
    final_temperature_c: uniform change, the temperature (degC) of the whole
    part. Or else:
    face_temperatures: [(face, degC), ...] temperatures imposed on faces
    (same references as fixed_faces), steady conduction, the other faces
    adiabatic.
    limits: Limits (gamma_M, span L and n of L / n); None: Limits().
    mesh_size_mm, away_distance_mm, keep_document, work_dir: as the wind
    check (see README).
    """
    parts = list(solid) if _is_part_list(solid) else [solid]
    if not parts:
        raise ValueError("no part given")
    if isinstance(material, (list, tuple)):
        mats = [get_material(m) for m in material]
    else:
        mats = [get_material(material)] * len(parts)
    if len(mats) != len(parts):
        raise ValueError("give one material per part (%d parts, %d materials)"
                         % (len(parts), len(mats)))
    if limits is None:
        limits = Limits()
    from .fea import run_fea
    results, label, doc = run_fea(parts, mats, fixed_faces, reference_temperature_c,
                                  final_temperature_c=final_temperature_c,
                                  face_temperatures=face_temperatures,
                                  mesh_size_mm=mesh_size_mm, away_distance_mm=away_distance_mm,
                                  keep_document=keep_document, work_dir=work_dir)
    report = evaluate(results, mats if len(mats) > 1 else mats[0], limits, source=label)
    report.document = doc
    return report


__all__ = ["CASES", "ICON_PATH", "Limits", "Material", "ThermalReport", "ThermalResults",
           "bimetal_curvature", "cantilever_deflection", "check", "evaluate", "free_elongation",
           "get_material", "gradient_curvature", "restrained_stress"]
