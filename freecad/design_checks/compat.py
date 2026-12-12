# SPDX-License-Identifier: LGPL-2.1-or-later
"""Every difference between the FreeCAD releases the extension was tried
with (1.1 and 26.3), in one place.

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


__all__ = ["gmsh_input_file", "gmsh_prepare", "gmsh_tool", "new_document", "qt",
           "set_linear"]
