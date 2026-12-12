# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD side of the thermal tool: a steady state thermomechanical
analysis of CalculiX (heat conduction and displacements solved together)
built with the shared runner of fem.py, in a temporary document.

The stress free state is the reference temperature: it is the initial
temperature of every node. The final temperature field comes from
temperatures imposed on faces: on every face for a uniform change, on the
faces given otherwise (the other faces are adiabatic).
"""

from ..bridge import (assembly, assembly_face_names, face_by_name, face_name, face_normal,
                      is_planar)
from ..core import fem as alg
from ..core.thermal import ThermalResults, isostatic_supports
from ..fem import KELVIN, FemRun, Nodal, default_mesh_size, near_nodes
from .. import compat

__all__ = ["run_fea"]


def run_fea(parts, materials, fixed_faces, reference_temperature_c, final_temperature_c=None,
            face_temperatures=None, mesh_size_mm=None, away_distance_mm=None,
            keep_document=False, work_dir=None):
    """Run the analysis. Returns (ThermalResults, label, document or None).

    parts: list of one-solid parts (document objects or shapes);
    materials: list of Materials, one per part. See thermal.check()."""
    import Part
    shape, labels, solids = assembly(parts)
    several = len(solids) > 1
    if len(materials) != len(solids):
        raise ValueError("give one material per part (%d parts, %d materials)"
                         % (len(solids), len(materials)))
    for m in materials:
        if not m.has_thermal():
            raise ValueError("material %s has no thermal expansion coefficient or no thermal "
                             "conductivity: add them to the materials file or use a custom "
                             "material" % m.name)

    def names(ref):
        if several:
            return assembly_face_names(shape, solids, ref)
        return [face_name(shape, ref)]

    if fixed_faces is None or isinstance(fixed_faces, (str, int, Part.Face)) or \
            (isinstance(fixed_faces, tuple) and len(fixed_faces) == 2
             and isinstance(fixed_faces[0], int)):
        fixed_faces = [] if fixed_faces is None else [fixed_faces]
    fixed = []
    for ref in fixed_faces:
        for n in names(ref):
            if n not in fixed:
                fixed.append(n)

    if (final_temperature_c is None) == (not face_temperatures):
        raise ValueError("give either a final temperature (uniform change) or face "
                         "temperatures, not both")
    reference = float(reference_temperature_c)
    imposed = []           # [(face names, temperature in degC, label)]
    if face_temperatures:
        used = set()
        for ref, temp in face_temperatures:
            ns = names(ref)
            if used.intersection(ns):
                raise ValueError("a face is given two temperatures")
            used.update(ns)
            imposed.append((ns, float(temp), "+".join(ns)))
        case = "faces"
    else:
        case = "uniform"
        imposed.append(([("Face%d" % (i + 1)) for i in range(len(shape.Faces))],
                        float(final_temperature_c), "all faces"))
    for _ns, temp, _l in imposed + [([], reference, "")]:
        if temp + KELVIN <= 0.0:
            raise ValueError("temperature below absolute zero: %g degC" % temp)

    if mesh_size_mm is None:
        mesh_size_mm = default_mesh_size(shape)
    if mesh_size_mm <= 0:
        raise ValueError("mesh_size_mm must be > 0")
    if away_distance_mm is None:
        away_distance_mm = 2.0 * mesh_size_mm

    supports = []
    support_text = []
    if not fixed:
        vertices = [tuple(v.Point) for v in shape.Vertexes]
        supports = isostatic_supports(vertices)
        for index, fix in supports:
            support_text.append("Vertex%d (%s) held along %s"
                                % (index + 1, ", ".join("%g" % c for c in vertices[index]),
                                   " ".join(a for a, f in zip("xyz", fix) if f)))

    with FemRun(shape, work_dir, prefix="designchecks_thermal_") as run:
        doc, part = run.doc, run.part
        run.add_solver(thermomech=True)
        if several:
            for i, m in enumerate(materials):
                run.add_material(m, ["Solid%d" % (i + 1)], thermal=True,
                                 name="Material%d" % (i + 1))
        else:
            run.add_material(materials[0], thermal=True)
        if fixed:
            run.add_fixed(fixed)
        for k, (index, fix) in enumerate(supports):
            d = run.objects_fem.makeConstraintDisplacement(doc, "Support%d" % (k + 1))
            d.References = [(part, "Vertex%d" % (index + 1))]
            for axis, f in zip("xyz", fix):
                setattr(d, axis + "Free", not f)
                if f:
                    setattr(d, axis + "Displacement", "0 mm")
            run.add(d)
        init = run.objects_fem.makeConstraintInitialTemperature(doc, "InitialTemperature")
        compat.set_initial_temperature(init, reference + KELVIN)
        run.add(init)
        for k, (ns, temp, _label) in enumerate(imposed):
            t = run.objects_fem.makeConstraintTemperature(doc, "Temperature%d" % (k + 1))
            t.References = [(part, tuple(ns))]
            t.ConstraintType = "Temperature"
            t.Temperature = "%r K" % (temp + KELVIN)
            run.add(t)

        fem_mesh, result = run.run(mesh_size_mm)

        nodal = Nodal(fem_mesh, result)
        k_s = nodal.argmax(nodal.von_mises)
        away_vm = away_at = None
        if fixed:
            fixed_shapes = [face_by_name(shape, n) for n in fixed]
            away = nodal.away(near_nodes(fem_mesh, fixed_shapes, away_distance_mm))
            if away:
                k_a = nodal.argmax(nodal.von_mises, away)
                away_vm = nodal.von_mises[k_a]
                away_at = nodal.points[k_a]
        vectors = nodal.vectors
        if not fixed:
            vectors = alg.remove_rigid_motion(nodal.points, vectors)[0]
        lengths = [alg.norm(v) for v in vectors]
        k_d = max(range(len(lengths)), key=lambda k: lengths[k])
        bb = shape.BoundBox
        bending = bending_at = direction = None
        if case == "faces":
            first = face_by_name(shape, imposed[0][0][0])
            if is_planar(first):
                direction = tuple(face_normal(first))
                along = [abs(alg.dot(v, direction)) for v in vectors]
                k_b = max(range(len(along)), key=lambda k: along[k])
                bending, bending_at = along[k_b], nodal.points[k_b]
        temps = [t - KELVIN for t in nodal.temperatures]
        results = ThermalResults(
            case=case,
            reference_temperature_c=reference,
            final_temperature_c=None if case == "faces" else float(final_temperature_c),
            face_temperatures=[(label, temp) for _ns, temp, label in imposed]
            if case == "faces" else [],
            max_von_mises_mpa=nodal.von_mises[k_s],
            max_von_mises_at=nodal.points[k_s],
            max_displacement_mm=lengths[k_d],
            max_displacement_at=nodal.points[k_d],
            max_displacement_vector=tuple(vectors[k_d]),
            away_von_mises_mpa=away_vm,
            away_von_mises_at=away_at,
            away_distance_mm=float(away_distance_mm) if fixed else None,
            elongation_mm=alg.bounding_box_elongation(nodal.points, vectors),
            bounding_box_mm=(bb.XLength, bb.YLength, bb.ZLength),
            bending_deflection_mm=bending,
            bending_at=bending_at,
            bending_direction=direction,
            temperature_min_c=min(temps) if temps else None,
            temperature_max_c=max(temps) if temps else None,
            supports=support_text,
            rigid_motion_removed=not fixed,
            node_count=fem_mesh.NodeCount,
            element_count=fem_mesh.VolumeCount,
            mesh_size_mm=float(mesh_size_mm),
            volume_mm3=shape.Volume,
            solid_count=len(solids),
        )
    label = " + ".join(l for l in labels if l)
    return results, label, run.finish(keep_document)
