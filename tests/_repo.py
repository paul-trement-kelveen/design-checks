# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Makes `freecad.design_checks` the copy of this repository.

FreeCAD's Python ships a regular `freecad` package that imports FreeCAD
itself, and an installed copy of the extension may also be on the path.
To test the pure-Python engine without loading FreeCAD, a bare namespace
module pointing at this repository's `freecad/` folder is registered
first. Every test module imports this module before the package, so the
tests run the same with `unittest discover -s tests -t .` (package
`tests`) and with `unittest discover -s tests` (top-level modules).
"""


import os
import sys
import types

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_NS = os.path.join(_ROOT, "freecad")

if "freecad" not in sys.modules:
    _pkg = types.ModuleType("freecad")
    _pkg.__path__ = [_NS]
    sys.modules["freecad"] = _pkg
elif _NS not in list(sys.modules["freecad"].__path__):
    sys.modules["freecad"].__path__.insert(0, _NS)
