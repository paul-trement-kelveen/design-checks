# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""FreeCAD side of the wind tool: builds the FEM analysis (pressure, self
weight) with the shared runner of fem.py (Gmsh mesh, CalculiX solver, in a
temporary document), runs it and returns plain results.

Works in freecadcmd (no GUI). The differences between FreeCAD releases are
handled in compat.py; solids and faces are read through bridge.py.
"""

import FreeCAD as App

from ..bridge import face_by_name, face_name, single_solid
from ..core.wind import FeaResults
from ..fem import FemRun, Nodal, default_mesh_size, near_nodes

GRAVITY = 9.80665  # m/s2, standard acceleration of gravity

__all__ = ["GRAVITY", "default_mesh_size", "run_fea"]


def run_fea(solid, fixed_faces, loaded_face, pressure_pa, mat, self_weight=False,
            gravity_direction=(0.0, 0.0, -1.0), mesh_size_mm=None, away_distance_mm=None,
            keep_document=False, work_dir=None):
    """Run the analysis. Returns (FeaResults, label, document or None).

    pressure_pa > 0 pushes on the loaded face (towards the solid),
    pressure_pa < 0 pulls (suction). With keep_document=True the temporary
    document holding the analysis and the results is left open and
    returned; otherwise it is closed. work_dir: folder for the mesher and
    solver files (kept); None: a temporary folder, removed afterwards."""
    import Part

    shape, label = single_solid(solid)
    if isinstance(fixed_faces, (str, int, Part.Face)):
        fixed_faces = [fixed_faces]
    fixed = []
    for ref in fixed_faces or []:
        name = face_name(shape, ref)
        if name not in fixed:
            fixed.append(name)
    if not fixed:
        raise ValueError("at least one fixed face is needed")
    loaded = face_name(shape, loaded_face) if loaded_face is not None else None
    if pressure_pa and loaded is None:
        raise ValueError("a loaded face is needed for a non-zero pressure")
    if loaded is not None and loaded in fixed:
        raise ValueError("the loaded face %s is also a fixed face" % loaded)
    if not pressure_pa and not self_weight:
        raise ValueError("no load: give a non-zero pressure or enable the self weight")
    if mesh_size_mm is None:
        mesh_size_mm = default_mesh_size(shape)
    if mesh_size_mm <= 0:
        raise ValueError("mesh_size_mm must be > 0")
    if away_distance_mm is None:
        away_distance_mm = 2.0 * mesh_size_mm

    with FemRun(shape, work_dir, prefix="designchecks_wind_") as run:
        doc, part = run.doc, run.part
        run.add_solver()
        run.add_material(mat)
        run.add_fixed(fixed)

        pressure_force = None
        area = None
        if pressure_pa:
            face = face_by_name(shape, loaded)
            area = face.Area
            pressure_force = abs(pressure_pa) * area * 1e-6
            p_obj = run.objects_fem.makeConstraintPressure(doc, "Pressure")
            p_obj.References = [(part, loaded)]
            p_obj.Pressure = "%r MPa" % (abs(float(pressure_pa)) * 1e-6)
            p_obj.Reversed = pressure_pa < 0
            run.add(p_obj)

        weight = None
        if self_weight:
            g = App.Vector(*gravity_direction)
            if g.Length == 0:
                raise ValueError("gravity_direction must not be zero")
            g.normalize()
            w_obj = run.objects_fem.makeConstraintSelfWeight(doc, "SelfWeight")
            w_obj.GravityAcceleration = "%r m/s^2" % GRAVITY
            w_obj.GravityDirection = g
            run.add(w_obj)
            weight = mat.density_kg_m3 * shape.Volume * 1e-9 * GRAVITY

        fem_mesh, result = run.run(mesh_size_mm)

        nodal = Nodal(fem_mesh, result)
        k_s = nodal.argmax(nodal.von_mises)
        k_d = nodal.argmax(nodal.displacement)
        fixed_shapes = [face_by_name(shape, n) for n in fixed]
        away = nodal.away(near_nodes(fem_mesh, fixed_shapes, away_distance_mm))
        away_vm = away_at = None
        if away:
            k_a = nodal.argmax(nodal.von_mises, away)
            away_vm = nodal.von_mises[k_a]
            away_at = nodal.points[k_a]
        results = FeaResults(
            max_von_mises_mpa=nodal.von_mises[k_s],
            max_von_mises_at=nodal.points[k_s],
            max_displacement_mm=nodal.displacement[k_d],
            max_displacement_at=nodal.points[k_d],
            max_displacement_vector=nodal.vectors[k_d],
            away_von_mises_mpa=away_vm,
            away_von_mises_at=away_at,
            away_distance_mm=float(away_distance_mm),
            node_count=fem_mesh.NodeCount,
            element_count=fem_mesh.VolumeCount,
            mesh_size_mm=float(mesh_size_mm),
            loaded_area_mm2=area,
            pressure_force_n=pressure_force,
            self_weight_n=weight,
            volume_mm3=shape.Volume,
        )
    return results, label, run.finish(keep_document)
