# SPDX-License-Identifier: LGPL-2.1-or-later
"""Unit tests of the pure Python engine (run without FreeCAD).

FreeCAD's Python ships a regular `freecad` package that imports FreeCAD
itself. To test the pure-Python engine without loading FreeCAD, a bare
namespace module pointing at this repository's `freecad/` folder is
registered first.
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
