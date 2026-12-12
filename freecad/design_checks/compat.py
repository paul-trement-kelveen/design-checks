# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Every difference between the FreeCAD releases the extension was tried
with (1.0, 1.1 and 26.3), in one place.

Each helper tests the API (attributes, signatures, property types,
exceptions), never the version number, so that a release that keeps one
API or the other works unchanged. FreeCAD is imported inside the helpers
only: this module can be imported, and its detection tested, without
FreeCAD.
"""

import inspect
import os


def qt():
    """(QtCore, QtGui, QtWidgets). Older PySide shims of FreeCAD expose the
    widgets in QtGui; recent ones have QtWidgets."""
    from PySide import QtCore, QtGui
    try:
        from PySide import QtWidgets
    except ImportError:
        QtWidgets = QtGui
    return QtCore, QtGui, QtWidgets


def new_document(name, app=None):
    """A hidden temporary document when the release accepts the keyword
    arguments (hidden, temp), else a hidden one, else a plain one."""
    if app is None:
        import FreeCAD as app
    for kwargs in ({"hidden": True, "temp": True}, {"hidden": True}, {}):
        try:
            return app.newDocument(name, **kwargs)
        except TypeError:
            continue
    raise RuntimeError("cannot create a document")


def set_linear(solver):
    """Linear geometry on a CalculiX solver object. 1.1: enumeration
    "linear"/"nonlinear"; 26.3 (the refactored solver object): boolean,
    False meaning linear. Detected by the TypeError of the assignment."""
    try:
        solver.GeometricalNonlinearity = "linear"
    except TypeError:
        solver.GeometricalNonlinearity = False


def gmsh_tool(mesh_obj, work_dir, tool_class=None):
    """GmshTools writing into work_dir. 26.3 takes the folder from the mesh
    object's WorkingDirectory property; it must be set before the tool is
    created (otherwise the tool makes its own temporary folder). 1.1 has no
    such property."""
    if tool_class is None:
        from femmesh.gmshtools import GmshTools as tool_class
    if hasattr(mesh_obj, "WorkingDirectory"):
        mesh_obj.WorkingDirectory = work_dir
    return tool_class(mesh_obj)


def gmsh_prepare(tool, work_dir):
    """Write the geometry and the Gmsh input file. 1.1:
    get_tmp_file_paths() takes the folder as an argument (and prepare()
    would use the preference folder); 26.3: get_tmp_file_paths() takes no
    argument and prepare() uses the WorkingDirectory set by gmsh_tool().
    Detected by the signature of get_tmp_file_paths()."""
    params = inspect.signature(tool.get_tmp_file_paths).parameters
    if "param_working_dir" in params:
        tool.load_properties()
        tool.update_mesh_data()
        tool.get_tmp_file_paths(work_dir, create=False)
        tool.get_gmsh_command()
        tool.write_gmsh_input_files()
    else:
        tool.prepare()


def gmsh_input_file(tool):
    """Path of the Gmsh .geo file: attribute model_file in 26.3,
    temp_file_geo in 1.1."""
    path = getattr(tool, "model_file", None) or getattr(tool, "temp_file_geo", None)
    if not path or not os.path.isfile(path):
        raise RuntimeError("Gmsh input file not written")
    return path


def set_thermomech(solver):
    """Steady state thermomechanical analysis (heat conduction and
    displacements solved together) on a CalculiX solver object. The
    property names are the same in 1.0, 1.1 and 26.3; ThermoMechType is
    set only where it exists."""
    solver.AnalysisType = "thermomech"
    solver.ThermoMechSteadyState = True
    if hasattr(solver, "ThermoMechType"):
        solver.ThermoMechType = "coupled"


def set_initial_temperature(constraint, kelvin):
    """Initial temperature of a ConstraintInitialTemperature object, in K.
    26.3: property InitialTemperature; 1.0 and 1.1: initialTemperature.
    Detected by the property list."""
    value = "%r K" % float(kelvin)
    if "InitialTemperature" in constraint.PropertiesList:
        constraint.InitialTemperature = value
    elif "initialTemperature" in constraint.PropertiesList:
        constraint.initialTemperature = value
    else:
        raise RuntimeError("this FreeCAD has no initial temperature property")


def has_rigid_body_moment(objects_fem=None, doc=None):
    """True when the FEM workbench has the rigid body constraint with
    moment loads (MomentX/Y/Z, RotationalMode "Load"): 1.0, 1.1 and 26.3
    have it. Detected by the factory function, then by the property list
    of an object made in `doc` and removed at once."""
    if objects_fem is None:
        import ObjectsFem as objects_fem
    if not hasattr(objects_fem, "makeConstraintRigidBody"):
        return False
    if doc is None:
        return True
    obj = objects_fem.makeConstraintRigidBody(doc, "RigidBodyProbe")
    try:
        props = obj.PropertiesList
        return all(p in props for p in ("MomentX", "MomentY", "MomentZ", "RotationalModeX",
                                        "ReferenceNode")) and \
            "Load" in obj.getEnumerationsOfProperty("RotationalModeX")
    finally:
        doc.removeObject(obj.Name)


def make_rigid_body_moment(doc, references, point, moment_nmm, objects_fem=None):
    """A rigid body constraint on `references` (the loaded face) loaded by
    a moment (N.mm, a vector) at `point`, translations free. CalculiX
    writes it as *RIGID BODY with a reference node and a rotation node, and
    a *CLOAD on the rotation node. Same properties in 1.0, 1.1 and 26.3.
    Raises RuntimeError when the constraint is missing (no fallback by
    equivalent forces: none of the releases tried needs one)."""
    if objects_fem is None:
        import ObjectsFem as objects_fem
    if not has_rigid_body_moment(objects_fem, doc):
        raise RuntimeError("this FreeCAD has no rigid body constraint with moment loads: "
                           "the torsion check needs FreeCAD 1.0 or later")
    import FreeCAD as App
    rb = objects_fem.makeConstraintRigidBody(doc, "RigidBody")
    rb.References = references
    # The writer of 1.0, 1.1 and 26.3 prints the reference node with the full
    # repr of each coordinate (1.7763568394002505e-15), but CalculiX reads a
    # field of 20 characters at most: such a card is refused ("ERROR reading
    # *NODE"). Rounded to 1e-6 mm, a coordinate stays short.
    rb.ReferenceNode = App.Vector(*(round(float(c), 6) + 0.0 for c in point))
    for axis in "XYZ":
        setattr(rb, "TranslationalMode" + axis, "Free")
        setattr(rb, "RotationalMode" + axis, "Load")
    rb.MomentX = "%r N*mm" % float(moment_nmm[0])
    rb.MomentY = "%r N*mm" % float(moment_nmm[1])
    rb.MomentZ = "%r N*mm" % float(moment_nmm[2])
    return rb


def result_temperatures(result):
    """Nodal temperatures (K) of a CalculiX result object, in the order
    of NodeNumbers; empty when the result has none."""
    values = getattr(result, "Temperature", None)
    return list(values) if values else []


__all__ = ["gmsh_input_file", "gmsh_prepare", "gmsh_tool", "has_rigid_body_moment",
           "make_rigid_body_moment", "new_document", "qt", "result_temperatures",
           "set_initial_temperature", "set_linear", "set_thermomech"]
