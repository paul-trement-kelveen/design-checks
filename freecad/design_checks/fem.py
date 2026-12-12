# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""FreeCAD side shared by the finite element tools (wind, thermal,
torsion): a FEM analysis (Gmsh mesh, CalculiX solver) built in a temporary
hidden document, run, and read back as plain nodal values.

Works in freecadcmd (no GUI): the mesher and the solver are run as
blocking subprocesses; no Qt event loop is needed. The differences between
FreeCAD releases are handled in compat.py.
"""

import os
import shutil
import subprocess
import tempfile

import FreeCAD as App

from . import compat
from .core import fem as alg

KELVIN = 273.15  # 0 degC in K
# CalculiX wants a specific heat in a thermomechanical analysis; a steady
# state result does not depend on it (no time derivative, no density
# written): any positive value gives the same result.
UNUSED_SPECIFIC_HEAT = "900.0 J/kg/K"


def default_mesh_size(shape):
    """Maximum element size in mm: half the smallest bounding box side,
    but not finer than 1/60 of the diagonal (keeps thin parts tractable)."""
    bb = shape.BoundBox
    smallest = min(bb.XLength, bb.YLength, bb.ZLength)
    return max(smallest / 2.0, bb.DiagonalLength / 60.0)


def mesh(mesh_obj, work_dir):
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


def solve(analysis, solver, work_dir, boundary=None):
    """Write the CalculiX input, run ccx and load the result object.
    boundary: extra *BOUNDARY lines (nodes held), inserted in the model
    definition of the input."""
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
    if boundary:
        with open(fea.inp_file_name, encoding="utf-8", errors="replace") as f:
            text = f.read()
        with open(fea.inp_file_name, "w", encoding="utf-8") as f:
            f.write(alg.insert_before_step(text, boundary))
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


def near_nodes(fem_mesh, faces, distance):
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


def point(v):
    return (float(v.x), float(v.y), float(v.z))


def close_document(doc, previous):
    try:
        App.closeDocument(doc.Name)
    except Exception:
        pass
    if previous is not None:
        try:
            App.setActiveDocument(previous.Name)
        except Exception:
            pass


class Nodal:
    """Nodal results in the order of the result object: ids, points (mm),
    von Mises stress (MPa), displacement lengths and vectors (mm),
    temperatures (K, empty without a thermal analysis)."""

    def __init__(self, fem_mesh, result):
        nodes = fem_mesh.Nodes
        self.ids = list(result.NodeNumbers)
        self.von_mises = [float(v) for v in result.vonMises]
        self.displacement = [float(v) for v in result.DisplacementLengths]
        self.vectors = [point(v) for v in result.DisplacementVectors]
        n = len(self.ids)
        if not n or len(self.von_mises) != n or len(self.displacement) != n \
                or len(self.vectors) != n:
            raise RuntimeError("unexpected result size")
        self.points = [point(nodes[i]) for i in self.ids]
        temps = compat.result_temperatures(result)
        self.temperatures = [float(t) for t in temps] if len(temps) == n else []

    def argmax(self, values, among=None):
        keys = range(len(self.ids)) if among is None else among
        return max(keys, key=lambda k: values[k])

    def away(self, near):
        """Indices of the nodes not in the set of node ids `near`."""
        return [k for k in range(len(self.ids)) if self.ids[k] not in near]


def material_card(mat, thermal=False):
    """FreeCAD material card of a core Material (units written out)."""
    card = {
        "Name": mat.name,
        "YoungsModulus": "%r MPa" % float(mat.youngs_modulus_mpa),
        "PoissonRatio": "%r" % float(mat.poisson_ratio),
        "Density": "%r kg/m^3" % float(mat.density_kg_m3),
    }
    if thermal:
        if not mat.has_thermal():
            raise ValueError("material %s has no thermal expansion coefficient or no thermal "
                             "conductivity: add them to the materials file or use a custom "
                             "material" % mat.name)
        card["ThermalExpansionCoefficient"] = "%r m/m/K" % float(mat.thermal_expansion_per_k)
        card["ThermalConductivity"] = "%r W/m/K" % float(mat.thermal_conductivity_w_mk)
        card["SpecificHeat"] = UNUSED_SPECIFIC_HEAT
    return card


class FemRun:
    """A FEM analysis of one shape in a temporary hidden document.

    Use as a context manager: on an error the document is closed and an
    own working folder removed. Objects are added in the order of the
    calls; run() meshes, solves and returns (fem_mesh, result object);
    finish(keep_document) closes the document unless it is kept, and
    returns it or None."""

    def __init__(self, shape, work_dir=None, prefix="designchecks_"):
        import ObjectsFem
        self.objects_fem = ObjectsFem
        self.shape = shape
        self.own_dir = work_dir is None
        if self.own_dir:
            work_dir = tempfile.mkdtemp(prefix=prefix)
        else:
            os.makedirs(work_dir, exist_ok=True)
        self.work_dir = work_dir
        self.previous = App.ActiveDocument
        try:
            self.doc = compat.new_document("DesignChecksFEA")
        except Exception:
            self._remove_dir()
            raise
        self.closed = False
        try:
            self.part = self.doc.addObject("Part::Feature", "Part")
            self.part.Shape = shape
            self.analysis = ObjectsFem.makeAnalysis(self.doc, "Analysis")
        except Exception:
            self.abort()
            raise
        self.solver = None
        self.mesh_obj = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.abort()
        return False

    def add(self, obj):
        self.analysis.addObject(obj)
        return obj

    def add_solver(self, thermomech=False):
        solver = self.objects_fem.makeSolverCalculiXCcxTools(self.doc, "CalculiX")
        if thermomech:
            compat.set_thermomech(solver)
        else:
            solver.AnalysisType = "static"
        compat.set_linear(solver)
        solver.WorkingDir = self.work_dir
        self.solver = self.add(solver)
        return solver

    def add_material(self, mat, solids=None, thermal=False, name="Material"):
        """A solid material on the whole part (solids None) or on the given
        "SolidN" names."""
        obj = self.objects_fem.makeMaterialSolid(self.doc, name)
        obj.Material = material_card(mat, thermal)
        if solids:
            obj.References = [(self.part, tuple(solids))]
        return self.add(obj)

    def add_fixed(self, names, name="Fixed"):
        obj = self.objects_fem.makeConstraintFixed(self.doc, name)
        obj.References = [(self.part, tuple(names))]
        return self.add(obj)

    def run(self, mesh_size_mm, node_supports=None):
        """Mesh, solve, return (fem_mesh, result). node_supports: a function
        of the mesh returning [(node id, (fix_x, fix_y, fix_z)), ...], nodes
        held in the given directions (written as *BOUNDARY in the input)."""
        mesh_obj = self.objects_fem.makeMeshGmsh(self.doc, "Mesh")
        mesh_obj.Shape = self.part
        mesh_obj.ElementOrder = "2nd"
        mesh_obj.CharacteristicLengthMax = "%r mm" % float(mesh_size_mm)
        self.mesh_obj = self.add(mesh_obj)
        self.doc.recompute()
        fem_mesh = mesh(mesh_obj, self.work_dir)
        boundary = alg.boundary_block(node_supports(fem_mesh)) if node_supports else None
        result = solve(self.analysis, self.solver, self.work_dir, boundary)
        return fem_mesh, result

    def _remove_dir(self):
        if self.own_dir:
            shutil.rmtree(self.work_dir, ignore_errors=True)

    def abort(self):
        if not self.closed:
            close_document(self.doc, self.previous)
            self.closed = True
        self._remove_dir()

    def finish(self, keep_document=False):
        self._remove_dir()
        if keep_document:
            return self.doc
        if not self.closed:
            close_document(self.doc, self.previous)
            self.closed = True
        return None


__all__ = ["FemRun", "KELVIN", "Nodal", "close_document", "default_mesh_size", "material_card",
           "mesh", "near_nodes", "point", "solve"]
