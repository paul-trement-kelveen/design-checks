# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""FreeCAD side of the torsion tool: a static analysis where the loaded
face is a rigid body loaded by a moment (rigid body constraint of the FEM
workbench, see compat.make_rigid_body_moment), the fixed faces fully
fixed; built with the shared runner of fem.py, in a temporary document.

The twist angle is the rotation of the loaded face about the axis, fitted
on the displacements of its nodes (the face turns as one body).
"""

import math

from .. import compat
from ..bridge import face_by_name, face_name, face_normal, is_planar, single_solid
from ..core import fem as alg
from ..core.torsion import TorsionResults
from ..fem import FemRun, Nodal, default_mesh_size, near_nodes, point

__all__ = ["run_fea"]

METHOD = ("a rigid body constraint on the loaded face (CalculiX *RIGID BODY) with the "
          "moment on its rotation node; the face turns as one body, without warping")


def _vector(v, what):
    try:
        x, y, z = (float(c) for c in v)
    except (TypeError, ValueError):
        raise ValueError("%s must be 3 numbers, got %r" % (what, v))
    if not all(math.isfinite(c) for c in (x, y, z)):
        raise ValueError("%s must be finite" % what)
    return (x, y, z)


def run_fea(solid, fixed_faces, loaded_face, torque_nm, mat, axis=None, axis_point=None,
            mesh_size_mm=None, away_distance_mm=None, keep_document=False, work_dir=None):
    """Run the analysis. Returns (TorsionResults, label, document or None).
    See torsion.check()."""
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
    if loaded_face is None:
        raise ValueError("a loaded face is needed")
    loaded = face_name(shape, loaded_face)
    if loaded in fixed:
        raise ValueError("the loaded face %s is also a fixed face" % loaded)
    torque_nm = float(torque_nm)
    if not math.isfinite(torque_nm) or torque_nm == 0.0:
        raise ValueError("the torque must be a non-zero number (N.m)")
    face = face_by_name(shape, loaded)
    if axis is None:
        if not is_planar(face):
            raise ValueError("the loaded face is not planar: give the axis of the torque")
        axis = tuple(face_normal(face))
    axis = alg.unit(_vector(axis, "axis"))
    center = point(face.CenterOfMass)
    if axis_point is None:
        axis_point = center
    axis_point = tuple(round(c, 6) + 0.0 for c in _vector(axis_point, "axis_point"))
    if mesh_size_mm is None:
        mesh_size_mm = default_mesh_size(shape)
    if mesh_size_mm <= 0:
        raise ValueError("mesh_size_mm must be > 0")
    if away_distance_mm is None:
        away_distance_mm = 2.0 * mesh_size_mm

    # Length along the axis between the loaded face and the fixed faces
    # (centres of mass, the fixed faces weighted by their areas).
    fixed_shapes = [face_by_name(shape, n) for n in fixed]
    area = sum(f.Area for f in fixed_shapes)
    c_fixed = alg.scale(tuple(map(sum, zip(*[alg.scale(point(f.CenterOfMass), f.Area)
                                               for f in fixed_shapes]))), 1.0 / area)
    length = abs(alg.dot(alg.sub(center, c_fixed), axis)) or None

    moment = alg.scale(axis, torque_nm * 1000.0)   # N.mm
    with FemRun(shape, work_dir, prefix="designchecks_torsion_") as run:
        run.add_solver()
        run.add_material(mat)
        run.add_fixed(fixed)
        rb = compat.make_rigid_body_moment(run.doc, [(run.part, loaded)], axis_point, moment,
                                           run.objects_fem)
        run.add(rb)
        fem_mesh, result = run.run(mesh_size_mm)

        nodal = Nodal(fem_mesh, result)
        k_s = nodal.argmax(nodal.von_mises)
        k_d = nodal.argmax(nodal.displacement)
        on_face = set(fem_mesh.getNodesByFace(face))
        index = {nid: k for k, nid in enumerate(nodal.ids)}
        ks = [index[n] for n in on_face if n in index]
        if len(ks) < 3:
            raise RuntimeError("too few nodes on the loaded face to measure the twist")
        theta = alg.twist_angle([nodal.points[k] for k in ks], [nodal.vectors[k] for k in ks],
                                axis)
        near = near_nodes(fem_mesh, fixed_shapes + [face], away_distance_mm)
        away = nodal.away(near)
        away_vm = away_at = None
        if away:
            k_a = nodal.argmax(nodal.von_mises, away)
            away_vm = nodal.von_mises[k_a]
            away_at = nodal.points[k_a]
        results = TorsionResults(
            torque_nm=torque_nm,
            axis=axis,
            axis_point=axis_point,
            twist_rad=theta,
            length_mm=length,
            max_von_mises_mpa=nodal.von_mises[k_s],
            max_von_mises_at=nodal.points[k_s],
            max_displacement_mm=nodal.displacement[k_d],
            max_displacement_at=nodal.points[k_d],
            away_von_mises_mpa=away_vm,
            away_von_mises_at=away_at,
            away_distance_mm=float(away_distance_mm),
            loaded_node_count=len(ks),
            node_count=fem_mesh.NodeCount,
            element_count=fem_mesh.VolumeCount,
            mesh_size_mm=float(mesh_size_mm),
            volume_mm3=shape.Volume,
            method=METHOD,
        )
    return results, label, run.finish(keep_document)
