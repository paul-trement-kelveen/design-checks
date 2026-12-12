# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Cost assignment of several objects edited together (pure Python).

The assignment panel shows what the selected objects have in common; a
field whose values differ shows SEVERAL, and only the fields the user
changed are written back, so that the other values of each object stay.
"""

SEVERAL = "(several values)"

# Fields of an assignment (as read by cost.adapter.read_assignment). The
# material and the purchased part are one choice: setting one clears the
# other.
FIELDS = ("material", "purchased", "processes", "extrusion_length_mm", "cut_length_mm",
          "hours")


def merge_assignments(assignments):
    """One dict over the fields: the common value, or SEVERAL where the
    objects differ. The material and the purchased part are compared as a
    pair (both SEVERAL when the pairs differ)."""
    assignments = list(assignments)
    if not assignments:
        raise ValueError("no assignment to merge")
    first = assignments[0]
    out = {}
    for name in FIELDS:
        values = [a.get(name) for a in assignments]
        out[name] = first.get(name) if all(v == values[0] for v in values) else SEVERAL
    pairs = {(a.get("material"), a.get("purchased")) for a in assignments}
    if len(pairs) > 1:
        out["material"] = out["purchased"] = SEVERAL
    return out


def edits(changed, values):
    """Keyword arguments of cost.adapter.assign for the fields the user
    changed: `changed` is a set of field names, `values` the values shown
    in the panel. A field left at SEVERAL is not written. Changing the
    material or the purchased part writes both (they exclude each other)."""
    out = {}
    if changed & {"material", "purchased"}:
        material, purchased = values.get("material"), values.get("purchased")
        if material != SEVERAL and purchased != SEVERAL:
            out["material"], out["purchased"] = material or "", purchased or ""
        elif material != SEVERAL:
            out["material"] = material or ""
        elif purchased != SEVERAL:
            out["purchased"] = purchased or ""
    if "processes" in changed and values.get("processes") != SEVERAL:
        out["processes"] = list(values.get("processes") or [])
    for name, key in (("extrusion_length_mm", "extrusion_length"),
                      ("cut_length_mm", "cut_length"), ("hours", "hours")):
        if name in changed and values.get(name) != SEVERAL:
            out[key] = values.get(name) or 0.0
    return out


__all__ = ["FIELDS", "SEVERAL", "edits", "merge_assignments"]
