# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Torsion check: twist and stress of a solid part held by fixed faces and
loaded by a torque on one face, linear elastic FEM with Gmsh and CalculiX.

Script use (freecadcmd or the FreeCAD Python console)::

    from freecad.design_checks.torsion import check, Limits
    r = check(obj, fixed_faces=["Face1"], loaded_face="Face2", torque_nm=50,
              material="S235")
    print(r.to_text(), r.results.twist_deg, r.results.stiffness_nm_per_rad)

This module does not import FreeCAD at import time: the engine is in
`freecad.design_checks.core.torsion`.
"""

from .. import icon
from ..core.torsion import (Limits, TorsionReport, TorsionResults, bredt_rectangular,
                            bredt_shear_stress, circular_polar_moment, circular_shear_stress,
                            evaluate, open_thin_walled_constant, shear_modulus, twist)
from ..core.wind import Material

ICON_PATH = icon("TorsionCheck.svg")


def get_material(name_or_material):
    """Material from a Material, a name or an alias of the materials data
    file in use (case-insensitive)."""
    if isinstance(name_or_material, Material):
        return name_or_material
    from ..preferences import load
    return load("materials").get(name_or_material)


def check(solid, fixed_faces, loaded_face, torque_nm, material, axis=None, axis_point=None,
          limits=None, mesh_size_mm=None, away_distance_mm=None, keep_document=False,
          work_dir=None):
    """Run the analysis and return a TorsionReport.

    solid: a document object with a one-solid Shape, or a Part.Shape.
    fixed_faces: faces fully fixed: "FaceN" names, 1-based indices or
    Part.Face objects.
    loaded_face: the face that takes the torque; it is held rigid (turns as
    one body).
    torque_nm: the torque in N.m, positive by the right-hand rule about
    the axis.
    axis: direction of the torque (3 numbers); None: the outward normal of
    the (planar) loaded face.
    axis_point: a point of the axis, the reference node of the rigid face;
    None: the centre of mass of the loaded face. A torque is a couple and
    the face turns as one body: neither the load nor the twist angle
    depends on this point.
    material: a Material or a name / alias of the materials data file.
    limits, mesh_size_mm, away_distance_mm, keep_document, work_dir: as the
    wind check; the "away" stress is taken away from the fixed faces and
    from the loaded face.
    """
    mat = get_material(material)
    if limits is None:
        limits = Limits()
    from .fea import run_fea
    results, label, doc = run_fea(solid, fixed_faces, loaded_face, torque_nm, mat, axis=axis,
                                  axis_point=axis_point, mesh_size_mm=mesh_size_mm,
                                  away_distance_mm=away_distance_mm,
                                  keep_document=keep_document, work_dir=work_dir)
    report = evaluate(results, mat, limits, source=label)
    report.document = doc
    return report


__all__ = ["ICON_PATH", "Limits", "Material", "TorsionReport", "TorsionResults",
           "bredt_rectangular", "bredt_shear_stress", "check", "circular_polar_moment",
           "circular_shear_stress", "evaluate", "get_material", "open_thin_walled_constant",
           "shear_modulus", "twist"]
