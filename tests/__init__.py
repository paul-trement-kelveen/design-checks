# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Unit tests of the pure Python engine (run without FreeCAD).

FreeCAD's Python ships a regular `freecad` package that imports FreeCAD
itself. To test the pure-Python engine without loading FreeCAD, a bare
namespace module pointing at this repository's `freecad/` folder is
registered first.
"""

from . import _repo  # noqa: F401
