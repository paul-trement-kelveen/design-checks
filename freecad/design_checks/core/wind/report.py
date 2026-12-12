# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Report of the wind tool (statuses, Check and table: core/report.py)."""

from dataclasses import dataclass, field
from typing import Any, List, Optional

from ..report import STATUSES, Check, CheckReport, check_notes_lines, check_table_lines
from ..report import fmt as _fmt

__all__ = ["STATUSES", "Check", "Report"]


@dataclass
class Report(CheckReport):
    checks: List[Check]
    material: Any                   # materials.Material
    limits: Any                     # verdict.Limits
    results: Any                    # verdict.FeaResults
    pressure_pa: Optional[float] = None
    self_weight: bool = False
    wind: Any = None                # wind.WindPressure or None
    source: str = ""
    reservations: List[str] = field(default_factory=list)

    def to_text(self):
        lines = []
        title = "Wind check"
        if self.source:
            title += ": " + self.source
        lines.append(title)
        m = self.material
        lines.append("Material: %s (E = %g MPa, nu = %g, density = %g kg/m3, fy = %g MPa; %s)"
                     % (m.name, m.youngs_modulus_mpa, m.poisson_ratio, m.density_kg_m3,
                        m.yield_strength_mpa, m.source))
        load = "Load: uniform pressure %s Pa on the loaded face" % _fmt(self.pressure_pa)
        if self.pressure_pa is not None and self.pressure_pa < 0:
            load += " (suction)"
        if self.self_weight:
            load += " + self weight"
        lines.append(load)
        r = self.results
        if r is not None:
            if r.pressure_force_n is not None:
                lines.append("  resultant of the pressure: %s N on %s mm2"
                             % (_fmt(r.pressure_force_n), _fmt(r.loaded_area_mm2)))
            if r.self_weight_n is not None:
                lines.append("  self weight: %s N" % _fmt(r.self_weight_n))
            lines.append("Mesh: %d nodes, %d elements (second order tetrahedra), "
                         "max element size %s mm" % (r.node_count, r.element_count,
                                                    _fmt(r.mesh_size_mm)))
        lines.append("Overall status: %s" % self.status)
        if self.wind is not None:
            lines.append("")
            lines.append(self.wind.to_text())
        lines.append("")
        lines.extend(check_table_lines(self.checks))
        lines.extend(check_notes_lines(self.checks))
        if self.reservations:
            lines.append("")
            lines.append("Reservations:")
            for text in self.reservations:
                lines.append("- " + text)
        return "\n".join(lines)
