# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Cost check: mass and estimated cost price of a part or an assembly, from
a cost data file of your own.

Script use (inside FreeCAD, no interface needed)::

    from freecad.design_checks.cost import assign, estimate
    assign(obj, material="Aluminium", processes=["Extrusion"])
    report = estimate(App.ActiveDocument, "my_costs.json", batch_size=100)
    print(report.to_text())

This module does not import FreeCAD at import time: the engine is in
`freecad.design_checks.core.cost`.
"""

from .. import icon
from ..core.cost import (DISCLAIMER, EXAMPLE_FILE, CostData, DataError, PartInput, Report,
                         as_data, compute, load_data, parse_data)

ICON_PATH = icon("CostCheck.svg")


def estimate(document_or_objects, data=None, batch_size=None):
    """Cost the parts of a FreeCAD document, or of a list of objects, and
    return a Report.

    document_or_objects: an App.Document (every top-level part and
    assembly is costed) or one object or a list of objects (each is costed
    with its contents, links followed).
    data: a CostData, a decoded JSON dict or the path of a JSON file; None:
    the cost data file of the preferences, else the example file shipped
    with the extension (placeholder prices).
    batch_size: assemblies per run; None means the data's default.
    """
    from .adapter import collect_parts, describe_source

    if data is None:
        from ..preferences import load
        data = load("cost_data")
    data = as_data(data)
    parts = collect_parts(document_or_objects, data)
    return compute(parts, data, batch_size, source=describe_source(document_or_objects))


def assign(obj, **kwargs):
    """Record a cost assignment on obj (see adapter.assign)."""
    from .adapter import assign as _assign
    return _assign(obj, **kwargs)


def clear_assignment(obj):
    """Remove the Cost properties from obj."""
    from .adapter import clear_assignment as _clear
    return _clear(obj)


__all__ = ["DISCLAIMER", "EXAMPLE_FILE", "ICON_PATH", "CostData", "DataError", "PartInput",
           "Report", "as_data", "assign", "clear_assignment", "compute", "estimate",
           "load_data", "parse_data"]
