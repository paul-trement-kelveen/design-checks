# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD side: builds a FEM analysis (Gmsh mesh, CalculiX solver) in a
temporary document, runs it and returns plain results.

Works in freecadcmd (no GUI): the mesher and the solver are run as
blocking subprocesses; no Qt event loop is needed. The differences between
FreeCAD releases are handled in compat.py; solids and faces are read
through bridge.py.
"""

import os
import shutil
import subprocess
import tempfile

import FreeCAD as App

from .. import compat
from ..bridge import face_by_name, face_name, single_solid
from ..core.wind import FeaResults

GRAVITY = 9.80665  # m/s2, standard acceleration of gravity


def default_mesh_size(shape):
    """Maximum element size in mm: half the smallest bounding box side,
    but not finer than 1/60 of the diagonal (keeps thin parts tractable)."""
    bb = shape.BoundBox
    smallest = min(bb.XLength, bb.YLength, bb.ZLength)
    return max(smallest / 2.0, bb.DiagonalLength / 60.0)


def _mesh(mesh_obj, work_dir):
    """Mesh with Gmsh, run as a blocking subprocess (no QProcess, no event
    loop), then read the mesh with the tool's own reader."""
    tool = compat.gmsh_tool(mesh_obj, work_dir)
    compat.gmsh_prepare(tool, work_dir)
    log_level = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/Gmsh").GetString(
        "LogVerbosity", "3")
    command = [tool.gmsh_bin, "-v", log_level, "-", compat.gmsh_input_file(tool)]
    kwargs = {}
    try:
        from femtools import femutils
        kwargs["startupinfo"] = femutils.startProgramInfo("hide")
    except Exception:
        pass
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=work_dir, **kwargs)
    error = proc.stderr.decode("utf-8", "replace").strip()
    if proc.returncode != 0 or not os.path.isfile(tool.temp_file_mesh):
        hint = ""
        if proc.returncode in (0xC0000135, -0x3FFFFECB):  # Windows STATUS_DLL_NOT_FOUND
            hint = (" Gmsh could not start: a DLL it needs is missing next to %s "
                    "(check that Gmsh runs on its own, or set another Gmsh binary in "
                    "the FEM preferences)." % tool.gmsh_bin)
        raise RuntimeError("Gmsh failed (exit code %d).%s %s"
                           % (proc.returncode, hint, error[-2000:]))
    tool.update_properties()  # reads the mesh file into mesh_obj.FemMesh
    fem_mesh = mesh_obj.FemMesh
    if fem_mesh is None or fem_mesh.VolumeCount == 0:
        raise RuntimeError("Gmsh did not produce a volume mesh. %s" % error[-2000:])
    return fem_mesh


def _solve(analysis, solver, work_dir):
    from femtools import ccxtools
    fea = ccxtools.FemToolsCcx(analysis, solver)
    fea.update_objects()
    fea.setup_working_dir(work_dir)
    message = fea.check_prerequisites()
    if message:
        raise RuntimeError("CalculiX prerequisites: %s" % message)
    fea.write_inp_file()
    if not fea.inp_file_name:
        raise RuntimeError("could not write the CalculiX input file")
    fea.setup_ccx()
    if not fea.ccx_binary_present:
        raise RuntimeError("CalculiX binary (ccx) not found: set its path in the FEM "
                           "preferences")
    code = fea.ccx_run()
    if code != 0:
        tail = "\n".join((fea.ccx_stdout or "").strip().splitlines()[-15:])
        raise RuntimeError("CalculiX failed (exit code %r):\n%s" % (code, tail))
    fea.load_results()
    for obj in analysis.Group:
        if obj.isDerivedFrom("Fem::FemResultObject"):
            return obj
    raise RuntimeError("CalculiX ran but no result was read")


def _near_nodes(fem_mesh, faces, distance):
    """Node ids within `distance` mm of any of `faces`."""
    import Part
    near = set()
    nodes = fem_mesh.Nodes
    for face in faces:
        bb = face.BoundBox
        bb.enlarge(distance)
        for nid, p in nodes.items():
            if nid in near or not bb.isInside(p):
                continue
            if face.distToShape(Part.Vertex(p))[0] <= distance:
                near.add(nid)
    return near


def _point(v):
    return (float(v.x), float(v.y), float(v.z))


def run_fea(solid, fixed_faces, loaded_face, pressure_pa, mat, self_weight=False,
            gravity_direction=(0.0, 0.0, -1.0), mesh_size_mm=None, away_distance_mm=None,
            keep_document=False, work_dir=None):
    """Run the analysis. Returns (FeaResults, label, document or None).

    pressure_pa > 0 pushes on the loaded face (towards the solid),
    pressure_pa < 0 pulls (suction). With keep_document=True the temporary
    document holding the analysis and the results is left open and
    returned; otherwise it is closed. work_dir: folder for the mesher and
    solver files (kept); None: a temporary folder, removed afterwards."""
    import ObjectsFem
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

    own_dir = work_dir is None
    if own_dir:
        work_dir = tempfile.mkdtemp(prefix="designchecks_wind_")
    else:
        os.makedirs(work_dir, exist_ok=True)
    previous = App.ActiveDocument
    doc = compat.new_document("DesignChecksFEA")
    try:
        part = doc.addObject("Part::Feature", "Part")
        part.Shape = shape
        analysis = ObjectsFem.makeAnalysis(doc, "Analysis")
        solver = ObjectsFem.makeSolverCalculiXCcxTools(doc, "CalculiX")
        solver.AnalysisType = "static"
        compat.set_linear(solver)
        solver.WorkingDir = work_dir
        analysis.addObject(solver)

        material_obj = ObjectsFem.makeMaterialSolid(doc, "Material")
        card = material_obj.Material
        card["Name"] = mat.name
        card["YoungsModulus"] = "%r MPa" % float(mat.youngs_modulus_mpa)
        card["PoissonRatio"] = "%r" % float(mat.poisson_ratio)
        card["Density"] = "%r kg/m^3" % float(mat.density_kg_m3)
        material_obj.Material = card
        analysis.addObject(material_obj)

        fixed_obj = ObjectsFem.makeConstraintFixed(doc, "Fixed")
        fixed_obj.References = [(part, tuple(fixed))]
        analysis.addObject(fixed_obj)

        pressure_force = None
        area = None
        if pressure_pa:
            face = face_by_name(shape, loaded)
            area = face.Area
            pressure_force = abs(pressure_pa) * area * 1e-6
            p_obj = ObjectsFem.makeConstraintPressure(doc, "Pressure")
            p_obj.References = [(part, loaded)]
            p_obj.Pressure = "%r MPa" % (abs(float(pressure_pa)) * 1e-6)
            p_obj.Reversed = pressure_pa < 0
            analysis.addObject(p_obj)

        weight = None
        if self_weight:
            g = App.Vector(*gravity_direction)
            if g.Length == 0:
                raise ValueError("gravity_direction must not be zero")
            g.normalize()
            w_obj = ObjectsFem.makeConstraintSelfWeight(doc, "SelfWeight")
            w_obj.GravityAcceleration = "%r m/s^2" % GRAVITY
            w_obj.GravityDirection = g
            analysis.addObject(w_obj)
            weight = mat.density_kg_m3 * shape.Volume * 1e-9 * GRAVITY

        mesh_obj = ObjectsFem.makeMeshGmsh(doc, "Mesh")
        mesh_obj.Shape = part
        mesh_obj.ElementOrder = "2nd"
        mesh_obj.CharacteristicLengthMax = "%r mm" % float(mesh_size_mm)
        analysis.addObject(mesh_obj)
        doc.recompute()

        fem_mesh = _mesh(mesh_obj, work_dir)
        result = _solve(analysis, solver, work_dir)

        nodes = fem_mesh.Nodes
        ids = list(result.NodeNumbers)
        vm = list(result.vonMises)
        disp = list(result.DisplacementLengths)
        if not ids or len(vm) != len(ids) or len(disp) != len(ids):
            raise RuntimeError("unexpected result size")
        k_s = max(range(len(ids)), key=lambda k: vm[k])
        k_d = max(range(len(ids)), key=lambda k: disp[k])
        fixed_shapes = [face_by_name(shape, n) for n in fixed]
        near = _near_nodes(fem_mesh, fixed_shapes, away_distance_mm)
        away = [k for k in range(len(ids)) if ids[k] not in near]
        away_vm = away_at = None
        if away:
            k_a = max(away, key=lambda k: vm[k])
            away_vm = float(vm[k_a])
            away_at = _point(nodes[ids[k_a]])
        results = FeaResults(
            max_von_mises_mpa=float(vm[k_s]),
            max_von_mises_at=_point(nodes[ids[k_s]]),
            max_displacement_mm=float(disp[k_d]),
            max_displacement_at=_point(nodes[ids[k_d]]),
            max_displacement_vector=_point(result.DisplacementVectors[k_d]),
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
    except Exception:
        _close(doc, previous)
        if own_dir:
            shutil.rmtree(work_dir, ignore_errors=True)
        raise
    if own_dir:
        shutil.rmtree(work_dir, ignore_errors=True)
    if keep_document:
        return results, label, doc
    _close(doc, previous)
    return results, label, None


def _close(doc, previous):
    try:
        App.closeDocument(doc.Name)
    except Exception:
        pass
    if previous is not None:
        try:
            App.setActiveDocument(previous.Name)
        except Exception:
            pass

