# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Results, verdict and report of the torsion tool: a torque about an axis
applied to one face (held rigid), the fixed faces fully fixed."""

import math
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

from ..fem import Limits, deflection_check, stress_checks
from ..report import STATUSES, Check, CheckReport, check_notes_lines, check_table_lines
from ..report import fmt as _fmt
from ..wind.materials import Material

Point = Tuple[float, float, float]

RESERVATIONS = (
    "Linear elastic, small displacement, static analysis.",
    "The loaded face is held rigid (it turns as one body, without warping), the fixed "
    "faces are fully fixed: both ends are restrained against warping. An open section "
    "(channel, angle, slit tube) is then stiffer than its free warping (Saint-Venant) "
    "value, the more so the shorter the part.",
    "No buckling check (lateral-torsional, local buckling of thin walls), no fatigue, "
    "no dynamic effect.",
    "The peak stress at fixed faces, at the edge of the rigid face and at sharp "
    "corners depends on the mesh. Compare with the stress away from these faces.",
)


@dataclass
class TorsionResults:
    """Raw results of the finite element run (filled by the adapter)."""

    torque_nm: float
    axis: Point                       # unit vector, right-hand rule
    axis_point: Point
    twist_rad: float                  # rotation of the loaded face about the axis
    length_mm: Optional[float]        # distance loaded face - fixed faces along the axis
    max_von_mises_mpa: float
    max_von_mises_at: Optional[Point]
    max_displacement_mm: float
    max_displacement_at: Optional[Point]
    away_von_mises_mpa: Optional[float] = None
    away_von_mises_at: Optional[Point] = None
    away_distance_mm: Optional[float] = None
    loaded_node_count: int = 0
    node_count: int = 0
    element_count: int = 0
    mesh_size_mm: Optional[float] = None
    volume_mm3: Optional[float] = None
    method: str = ""                  # how the torque was applied

    @property
    def twist_deg(self):
        return math.degrees(self.twist_rad)

    @property
    def twist_deg_per_m(self):
        if not self.length_mm:
            return None
        return self.twist_deg / (self.length_mm / 1000.0)

    @property
    def stiffness_nm_per_rad(self):
        if self.twist_rad == 0.0:
            return None
        return self.torque_nm / self.twist_rad


def evaluate(results, mat, limits=None, source=""):
    """Build the TorsionReport from TorsionResults, a Material and Limits."""
    if limits is None:
        limits = Limits()
    if not isinstance(mat, Material):
        raise TypeError("mat must be a Material")
    r = results
    checks = stress_checks(r.max_von_mises_mpa, r.max_von_mises_at, r.away_von_mises_mpa,
                           r.away_von_mises_at, r.away_distance_mm, mat, limits,
                           away_name="Max von Mises away from fixed and loaded faces",
                           away_what="every fixed face and the loaded face")
    tau_from = r.away_von_mises_mpa if r.away_von_mises_mpa is not None else r.max_von_mises_mpa
    checks.append(Check(
        "Shear stress (von Mises / sqrt 3)", tau_from / math.sqrt(3.0), "MPa", None, "info",
        "%s von Mises stress divided by sqrt 3: the shear stress where the state is pure "
        "shear, as in a shaft away from its ends"
        % ("away" if r.away_von_mises_mpa is not None else "max"),
        r.away_von_mises_at if r.away_von_mises_mpa is not None else r.max_von_mises_at,
        "tau = sigma_vM / sqrt 3 (pure shear)"))
    checks.append(Check(
        "Twist angle", r.twist_deg, "deg", None, "info",
        "rotation of the loaded face about the axis direction, least squares on its %d "
        "nodes (mean translation removed)"
        % r.loaded_node_count, r.axis_point, "FEM"))
    if r.twist_deg_per_m is not None:
        checks.append(Check(
            "Twist per metre", r.twist_deg_per_m, "deg/m", None, "info",
            "twist angle / L, L = %s mm between the loaded face and the fixed faces along "
            "the axis" % _fmt(r.length_mm), None, "theta / L"))
    k = r.stiffness_nm_per_rad
    if k is not None:
        msg = "torque / twist angle"
        if r.length_mm:
            msg += "; G.J equivalent = k . L = %s N.m2" % _fmt(k * r.length_mm / 1000.0)
        checks.append(Check("Torsional stiffness", k, "N.m/rad", None, "info", msg, None,
                            "k = T / theta"))
    checks.append(deflection_check("Max displacement", r.max_displacement_mm,
                                   r.max_displacement_at, limits,
                                   "length of the displacement vector"))
    return TorsionReport(checks=checks, material=mat, limits=limits, results=results,
                         source=source, reservations=list(RESERVATIONS))


@dataclass
class TorsionReport(CheckReport):
    checks: List[Check]
    material: Any                 # Material
    limits: Any                   # Limits
    results: Any                  # TorsionResults
    source: str = ""
    reservations: List[str] = field(default_factory=list)

    def to_text(self):
        r = self.results
        m = self.material
        lines = ["Torsion check" + (": " + self.source if self.source else "")]
        lines.append("Material: %s (E = %g MPa, nu = %g, G = %s MPa, fy = %g MPa; %s)"
                     % (m.name, m.youngs_modulus_mpa, m.poisson_ratio,
                        _fmt(m.shear_modulus_mpa), m.yield_strength_mpa, m.source))
        lines.append("Load: torque %s N.m about the axis (%s) through (%s)"
                     % (_fmt(r.torque_nm), ", ".join("%.4g" % c for c in r.axis),
                        ", ".join(_fmt(float(c)) for c in r.axis_point)))
        if r.method:
            lines.append("  applied by " + r.method)
        lines.append("Mesh: %d nodes, %d elements (second order tetrahedra), max element "
                     "size %s mm" % (r.node_count, r.element_count, _fmt(r.mesh_size_mm)))
        lines.append("Overall status: %s" % self.status)
        lines.append("")
        lines.extend(check_table_lines(self.checks))
        lines.extend(check_notes_lines(self.checks))
        if self.reservations:
            lines.append("")
            lines.append("Reservations:")
            for text in self.reservations:
                lines.append("- " + text)
        return "\n".join(lines)


__all__ = ["RESERVATIONS", "STATUSES", "TorsionReport", "TorsionResults", "evaluate"]
