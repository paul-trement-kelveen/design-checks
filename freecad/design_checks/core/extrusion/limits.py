# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Manufacturing limits used to grade the measurements.

`Limits()` is empty: every check then reports the measured value with the
status "info". `default_limits()` returns the published guide values listed
in README.md, read from data/extrusion_limits.json where each value has its
source; `load_limits(path)` reads a file of the same layout.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..datafiles import (DataFileError, default_path, header, is_number, keys, positive,
                         read_json, show, sourced)

# A table of tiers ((upper_bound_1, value_1), (upper_bound_2, value_2), ...)
# sorted by increasing upper bound; an upper bound of None means "no upper
# bound". The first tier whose bound is >= the looked-up quantity applies.
Tiers = Sequence[Tuple[Optional[float], float]]

# Polyline (x, y) points sorted by increasing x.
Curve = Sequence[Tuple[float, float]]

CURVE_HOLLOW = "hollows_and_semi_hollows"
CURVE_DEEP = "deep_channels"
CURVE_MEDIUM = "medium_deep_channels_angles_flats"


@dataclass
class Limits:
    """Limits for an extrusion profile (mm unless stated). Every field is
    optional; a check whose limit is missing reports "info".

    Size (circumscribing circle diameter, CCD):
        max_ccd_mm: above it, "fail".
        very_large_ccd_mm: above it (up to max_ccd_mm), "warning".
        average_ccd_mm: below it the section is called "average", above it
            "medium" (message only).
        min_economical_ccd_mm: below it, "warning".
    Minimum wall:
        min_wall_curves: curve name -> points (CCD mm, thickness mm),
            linear interpolation; below the first point the first thickness
            applies; beyond the last point there is no limit. Curve names:
            CURVE_HOLLOW, CURVE_DEEP, CURVE_MEDIUM.
        alloy_factors: alloy name -> factor applied to the curve thickness.
        small_press_wall_mm: a measured minimum wall below it gets a note.
    Walls:
        max_wall_ratio: thickest / thinnest wall, "warning" above.
    Open pockets (aspect ratio = void area / gap^2):
        max_slot_aspect_ratio: "warning" above.
        small_gap_mm: below this gap, the note says a lower maximum applies.
        hollow_aspect_ratio: tiers (gap_max_mm or None, ratio): above the
            ratio, the pocket is classified as a hollow.
    Corners:
        min_inner_radius_mm: concave corners (re-entrant corners of the
            material, where the die has a point); sharp = 0.
        min_outer_radius_mm: convex corners of the material; sharp = 0.
    Information only:
        shape_factor_typical: (low, high) typical range of the shape factor.
    sources:
        rule name -> short source text, shown with each check. Rule names:
        "ccd", "min_wall", "wall_ratio", "slot_aspect_ratio",
        "hollow_aspect_ratio", "inner_radius", "outer_radius",
        "shape_factor".
    """

    max_ccd_mm: Optional[float] = None
    very_large_ccd_mm: Optional[float] = None
    average_ccd_mm: Optional[float] = None
    min_economical_ccd_mm: Optional[float] = None
    min_wall_curves: Optional[Dict[str, List[Tuple[float, float]]]] = None
    alloy_factors: Dict[str, float] = field(default_factory=dict)
    small_press_wall_mm: Optional[float] = None
    max_wall_ratio: Optional[float] = None
    max_slot_aspect_ratio: Optional[float] = None
    small_gap_mm: Optional[float] = None
    hollow_aspect_ratio: Optional[List[Tuple[Optional[float], float]]] = None
    min_inner_radius_mm: Optional[float] = None
    min_outer_radius_mm: Optional[float] = None
    shape_factor_typical: Optional[Tuple[float, float]] = None
    sources: Dict[str, str] = field(default_factory=dict)

    def source(self, rule):
        return self.sources.get(rule, "")

    def alloy_factor(self, alloy):
        """Factor for `alloy` (1.0 when no table is set). Raises ValueError
        for an alloy missing from a non-empty table."""
        if not self.alloy_factors:
            return 1.0
        key = normalise_alloy(alloy)
        table = {normalise_alloy(k): v for k, v in self.alloy_factors.items()}
        if key not in table:
            raise ValueError("unknown alloy %r; known alloys: %s"
                             % (alloy, ", ".join(sorted(table))))
        return table[key]


    def alloys(self):
        """Alloys of the factor table, in the file's order ([] without a
        table)."""
        return list(self.alloy_factors or [])

    def default_alloy(self):
        """6060 when the table has it (or when there is no table), else the
        first alloy of the table."""
        names = self.alloys()
        for n in names:
            if normalise_alloy(n) == "6060":
                return n
        return names[0] if names else "6060"


def normalise_alloy(alloy):
    return str(alloy).strip().upper()


def lookup_tier(tiers, quantity):
    """Return (value, bound) for the first tier whose bound is >= quantity
    (None = no bound), or (None, None) when the quantity is beyond it."""
    def key(t):
        return float("inf") if t[0] is None else t[0]
    for bound, value in sorted(tiers, key=key):
        if bound is None or quantity <= bound:
            return value, bound
    return None, None


def interpolate_curve(points, x):
    """Linear interpolation on a polyline sorted by x. Below the first
    point: the first y. Beyond the last point: None."""
    pts = sorted(points)
    if not pts:
        return None
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return None


# ---------------------------------------------------------------------------
# Default limits: read from a data file (published guide values; see README.md)
# ---------------------------------------------------------------------------

DEFAULT_FILE = default_path("extrusion_limits.json")
FORMAT = "design-checks/extrusion-limits"


class LimitsFileError(DataFileError):
    what = "extrusion limits data"


def _optional_number(value):
    return "" if value is None else positive(value)


def _curves(value):
    if not isinstance(value, dict) or not value:
        return "expected a non-empty object: curve name -> [[CCD mm, thickness mm], ...]"
    known = (CURVE_HOLLOW, CURVE_DEEP, CURVE_MEDIUM)
    unknown = sorted(n for n in value if n not in known)
    if unknown:
        return "unknown curve %r: the curves are %s" % (unknown[0], ", ".join(known))
    missing = [n for n in known if n not in value]
    if missing:
        # the check of the minimum wall uses the 3 curves
        return "missing curve %r: the 3 curves %s are needed" % (missing[0], ", ".join(known))
    for name, pts in value.items():
        if not isinstance(pts, list) or not pts or not all(
                isinstance(p, list) and len(p) == 2 and all(is_number(v) and v > 0 for v in p)
                for p in pts):
            return "curve %r: expected a non-empty list of [x > 0, y > 0] points" % name
    return ""


def _factors(value):
    if not isinstance(value, dict) or not all(is_number(v) and v > 0 for v in value.values()):
        return "expected an object: alloy -> factor > 0"
    return ""


def _tiers(value):
    if not isinstance(value, list) or not value or not all(
            isinstance(t, list) and len(t) == 2 and (t[0] is None or is_number(t[0]))
            and is_number(t[1]) and t[1] > 0 for t in value):
        return "expected a non-empty list of [gap_max_mm or null, ratio > 0]"
    return ""


def _range(value):
    if not (isinstance(value, list) and len(value) == 2 and all(is_number(v) for v in value)):
        return "expected [low, high]"
    return ""


# field name -> (check, conversion)
_FIELDS = {
    "max_ccd_mm": (_optional_number, float),
    "very_large_ccd_mm": (_optional_number, float),
    "average_ccd_mm": (_optional_number, float),
    "min_economical_ccd_mm": (_optional_number, float),
    "min_wall_curves": (_curves, lambda v: {k: [tuple(p) for p in pts] for k, pts in v.items()}),
    "alloy_factors": (_factors, lambda v: {k: float(f) for k, f in v.items()}),
    "small_press_wall_mm": (_optional_number, float),
    "max_wall_ratio": (_optional_number, float),
    "max_slot_aspect_ratio": (_optional_number, float),
    "small_gap_mm": (_optional_number, float),
    "hollow_aspect_ratio": (_tiers, lambda v: [(t[0], t[1]) for t in v]),
    "min_inner_radius_mm": (_optional_number, float),
    "min_outer_radius_mm": (_optional_number, float),
    "shape_factor_typical": (_range, tuple),
}
RULES = ("shape_factor", "ccd", "min_wall", "wall_ratio", "slot_aspect_ratio",
         "hollow_aspect_ratio", "inner_radius", "outer_radius")


def parse_limits(raw, source=""):
    """Validate a decoded extrusion limits file and return Limits. Every
    field of Limits is optional in the file (missing: no limit, "info");
    each one present is written {"value": ..., "source": "..."}. The
    "rule_sources" object gives the short source shown with each check."""
    errors = []
    if not header(raw, FORMAT, errors, optional=("note", "references", "rule_sources"),
                  required=["limits"]):
        raise LimitsFileError(errors, source)
    values = {}
    lim = raw.get("limits")
    if keys(lim, "limits", [], list(_FIELDS), errors):
        for name, (check, convert) in _FIELDS.items():
            if name not in lim:
                continue
            v, _src = sourced(lim, name, "limits", errors, check)
            if v is not None:
                values[name] = convert(v)
    sources = {}
    rs = raw.get("rule_sources", {})
    if keys(rs, "rule_sources", [], list(RULES), errors):
        for rule, text in rs.items():
            if not isinstance(text, str):
                errors.append("rule_sources.%s: expected a string, got %s" % (rule, show(text)))
            else:
                sources[rule] = text
    refs = raw.get("references", {})
    if not isinstance(refs, dict) or not all(isinstance(v, str) for v in refs.values()):
        errors.append("references: expected an object of strings")
    if errors:
        raise LimitsFileError(errors, source)
    return Limits(sources=sources, **values)


def load_limits(path=None):
    """Read an extrusion limits data file; None: the file shipped with the
    extension (published guide values)."""
    path = path or DEFAULT_FILE
    return parse_limits(read_json(path, LimitsFileError), str(path))


def default_limits(path=None):
    """Published guide values (AAC manual 2023, AEC design tips), read from
    the shipped data file, or from `path`. Used by check() and by the
    graphical command when no limits are given. A new Limits object is
    returned at each call: changing it does not change the defaults."""
    return load_limits(path)
