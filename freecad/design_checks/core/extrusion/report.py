# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Report of the extrusion tool (statuses, Check and table: core/report.py)."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..report import STATUSES, Check, CheckReport, check_notes_lines, check_table_lines
from ..report import fmt as _fmt
from .limits import Limits

__all__ = ["STATUSES", "Check", "CornerRadii", "Measure", "Pocket", "Report"]

Point = Tuple[float, float]


@dataclass
class Measure:
    name: str
    value: Optional[float]
    unit: str
    location: Optional[Point] = None


@dataclass
class Pocket:
    """An open pocket of the outer contour (void between the contour and
    its convex hull, closed by the hull edge: the mouth).

    aspect_ratio_mouth = area_mm2 / mouth_mm^2 (complete void, mouth).
    aspect_ratio_gap = inner_area_mm2 / gap_mm^2 (void beyond the narrowest
    opening, that opening), None when the narrowest opening is the mouth.
    aspect_ratio = the larger of the two; aspect_gap_mm = its gap."""

    index: int
    area_mm2: float
    mouth_mm: float
    gap_mm: float
    depth_mm: float
    depth_ratio: float
    aspect_ratio_mouth: float
    aspect_ratio_gap: Optional[float]
    inner_area_mm2: Optional[float]
    aspect_ratio: float
    aspect_gap_mm: float
    mouth_center: Point
    gap_location: Point
    deepest_point: Point
    hollow_class: Optional[bool] = None  # True: exceeds the hollow table


@dataclass
class CornerRadii:
    """Fillet radii and sharp corners measured on the exact geometry
    (before discretisation). "concave" corners are those where the void
    enters the material (inner corners), "convex" corners are the outer
    corners of the material."""

    min_concave_radius_mm: Optional[float] = None
    min_concave_location: Optional[Point] = None
    min_convex_radius_mm: Optional[float] = None
    min_convex_location: Optional[Point] = None
    sharp_concave_corners: List[Point] = field(default_factory=list)
    sharp_convex_corners: List[Point] = field(default_factory=list)


@dataclass
class Report(CheckReport):
    classification: str
    measures: Dict[str, Measure]
    pockets: List[Pocket]
    checks: List[Check]
    limits: Limits
    corner_radii: Optional[CornerRadii] = None
    # Section frame in 3D: {"origin": (x, y, z), "x_dir": ..., "y_dir": ...,
    # "normal": ...}; set by the FreeCAD adapter, None for raw polygons.
    frame: Optional[dict] = None
    source: str = ""
    alloy: str = ""

    def to_global(self, point):
        """Map a section point (x, y) to 3D using the frame, or return
        (x, y, 0) when there is no frame."""
        x, y = point
        if not self.frame:
            return (x, y, 0.0)
        o, u, v = self.frame["origin"], self.frame["x_dir"], self.frame["y_dir"]
        return tuple(o[i] + x * u[i] + y * v[i] for i in range(3))

    def to_text(self):
        lines = []
        title = "Extrusion profile check"
        if self.source:
            title += ": " + self.source
        lines.append(title)
        lines.append("Classification: %s" % self.classification)
        if self.alloy:
            lines.append("Alloy: %s" % self.alloy)
        lines.append("Overall status: %s" % self.status)
        lines.append("")
        lines.extend(check_table_lines(self.checks))
        lines.extend(check_notes_lines(self.checks))
        if self.pockets:
            lines.append("")
            lines.append("Open pockets:")
            for p in self.pockets:
                lines.append(
                    "- pocket %d: area %s, mouth %s, narrowest opening %s, depth %s, "
                    "depth/opening %s, aspect ratio %s (area/mouth^2 %s, inner area/gap^2 %s)"
                    % (p.index, _fmt(p.area_mm2, "mm2"), _fmt(p.mouth_mm, "mm"),
                       _fmt(p.gap_mm, "mm"), _fmt(p.depth_mm, "mm"),
                       _fmt(p.depth_ratio), _fmt(p.aspect_ratio),
                       _fmt(p.aspect_ratio_mouth), _fmt(p.aspect_ratio_gap)))
        return "\n".join(lines)
