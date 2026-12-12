# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Which data file each tool reads.

The path chosen by the user is kept in the FreeCAD user parameters, one
group per tool, under BaseApp/Preferences/Mod/DesignChecks:

| key               | group     | parameter     | shipped default        |
|-------------------|-----------|---------------|------------------------|
| extrusion_limits  | Extrusion | LimitsFile    | extrusion_limits.json  |
| materials         | Materials | MaterialsFile | materials.json         |
| wind_terrain      | Wind      | TerrainFile   | wind_terrain.json      |
| cost_data         | Cost      | DataFile      | cost.example.json      |

The materials file is read by the wind, thermal and torsion checks. An
empty parameter means the file shipped with the extension. Outside a
running FreeCAD (plain Python) the shipped files are always used.
"""

import os
import sys

from .core.datafiles import default_path

BASE = "User parameter:BaseApp/Preferences/Mod/DesignChecks"

# key -> (group, parameter, shipped file, label)
FILES = {
    "extrusion_limits": ("Extrusion", "LimitsFile", "extrusion_limits.json",
                         "Extrusion limits"),
    "materials": ("Materials", "MaterialsFile", "materials.json", "Materials"),
    "wind_terrain": ("Wind", "TerrainFile", "wind_terrain.json", "Wind terrain"),
    "cost_data": ("Cost", "DataFile", "cost.example.json", "Cost data"),
}


def _group(key):
    # Only inside a running FreeCAD: a plain Python that could import the
    # FreeCAD module (as FreeCAD's own python.exe can) must not read or
    # write the user's parameters.
    App = sys.modules.get("FreeCAD")
    if App is None or not hasattr(App, "ParamGet"):
        return None
    return App.ParamGet("%s/%s" % (BASE, FILES[key][0]))


def default_file(key):
    """Path of the file shipped with the extension for `key`."""
    return default_path(FILES[key][2])


def stored_path(key):
    """Path chosen by the user, or "" (shipped file)."""
    group = _group(key)
    return group.GetString(FILES[key][1], "") if group is not None else ""


def set_path(key, path):
    """Remember the user's file for `key`; "" goes back to the shipped file."""
    group = _group(key)
    if group is None:
        raise RuntimeError("the preferences need FreeCAD")
    group.SetString(FILES[key][1], path or "")


def data_file(key):
    """File to read for `key`: the user's choice, else the shipped file."""
    path = stored_path(key)
    return path if path else default_file(key)


def is_default(key):
    path = stored_path(key)
    return not path or os.path.normcase(os.path.abspath(path)) == \
        os.path.normcase(os.path.abspath(default_file(key)))


def load(key, path=None):
    """Read and check the data file of `key` (path None: data_file(key)).
    Returns the parsed data; raises a DataFileError (a ValueError) listing
    every problem of the file."""
    path = path or data_file(key)
    if key == "extrusion_limits":
        from .core.extrusion import load_limits
        return load_limits(path)
    if key == "materials":
        from .core.wind import load_materials
        return load_materials(path)
    if key == "wind_terrain":
        from .core.wind import load_wind_parameters
        return load_wind_parameters(path)
    if key == "cost_data":
        from .core.cost import load_data
        return load_data(path)
    raise KeyError(key)
