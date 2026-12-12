# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Results, verdict and report of the thermal tool.

Two load cases, chosen by the user:
- "uniform": the whole part goes from the reference temperature to the
  final temperature (uniform change dT);
- "faces": temperatures imposed on faces (typically one face and the
  opposite one), steady conduction through the part, every other face
  adiabatic; the strains are measured from the reference temperature.
"""

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

from ..fem import Limits, deflection_check, stress_checks
from ..report import STATUSES, Check, CheckReport, check_notes_lines, check_table_lines
from ..report import fmt as _fmt
from ..wind.materials import Material
from .formulas import axis_name, free_elongation

Point = Tuple[float, float, float]

CASES = ("uniform", "faces")

RESERVATIONS = (
    "Linear elastic, small displacement, steady state (no transient heating), "
    "properties constant with the temperature (room temperature values).",
    "Solar radiation, convection and radiation exchanges are NOT computed: the "
    "temperatures are given by the user (a uniform change, or temperatures imposed "
    "on faces, every other face adiabatic).",
    "No buckling check: a part held at both ends and heated is compressed and may "
    "buckle well before the stress limit. No fatigue (daily cycles), no creep.",
    "The peak stress at fixed faces and sharp corners depends on the mesh: a fully "
    "fixed face also blocks the expansion in its own plane, which a real support "
    "rarely does. With fixed faces the stress verdict (ok / fail) is therefore given "
    "by the stress away from them; a peak above the limit next to a fixed face alone "
    "is a warning: check the real fixing.",
)
RESERVATION_FREE = (
    "No fixed face: the tool held the part on 3 mesh nodes blocking only the 6 rigid "
    "body motions (statically determinate, no reaction under a free expansion, so no "
    "stress from them); displacements are given after removing the best-fit rigid "
    "motion about the centre of the nodes.")
RESERVATION_BONDED = (
    "Several solids: perfectly bonded at their shared faces (no slip, no adhesive or "
    "joint layer); the stress at the free edge of an interface is singular and mesh "
    "dependent.")


@dataclass
class ThermalResults:
    """Raw results of the finite element run (filled by the adapter)."""

    case: str
    reference_temperature_c: float
    max_von_mises_mpa: float
    max_von_mises_at: Optional[Point]
    max_displacement_mm: float
    max_displacement_at: Optional[Point]
    max_displacement_vector: Optional[Point] = None
    final_temperature_c: Optional[float] = None               # case "uniform"
    face_temperatures: List[Tuple[str, float]] = field(default_factory=list)  # case "faces"
    away_von_mises_mpa: Optional[float] = None
    away_von_mises_at: Optional[Point] = None
    away_distance_mm: Optional[float] = None
    elongation_mm: Optional[Tuple[float, float, float]] = None   # bounding box, x y z
    bounding_box_mm: Optional[Tuple[float, float, float]] = None  # undeformed lengths
    bending_deflection_mm: Optional[float] = None               # case "faces"
    bending_at: Optional[Point] = None
    bending_direction: Optional[Point] = None
    temperature_min_c: Optional[float] = None
    temperature_max_c: Optional[float] = None
    supports: List[str] = field(default_factory=list)          # minimal supports, if any
    rigid_motion_removed: bool = False
    node_count: int = 0
    element_count: int = 0
    mesh_size_mm: Optional[float] = None
    volume_mm3: Optional[float] = None
    solid_count: int = 1

    @property
    def delta_t(self):
        if self.final_temperature_c is None:
            return None
        return self.final_temperature_c - self.reference_temperature_c


def _materials(mat):
    mats = list(mat) if isinstance(mat, (list, tuple)) else [mat]
    for m in mats:
        if not isinstance(m, Material):
            raise TypeError("mat must be a Material or a list of Materials")
    return mats


PEAK_NOTE = ("peak next to an ideal fixed face: lateral expansion is fully blocked there, "
             "check the real fixing")


def _fixed_face_rule(checks):
    """Stress verdict of the thermal check when there are fixed faces.

    A fully fixed face also blocks the lateral thermal expansion of the
    part, which no real fixing does completely: the stress next to it is
    an artefact of the ideal support. The verdict (ok / fail) is therefore
    given by the stress away from the fixed faces; the peak stays shown and
    is graded "warning" when it alone exceeds the limit."""
    peak, away = checks[0], checks[1]
    limit = peak.limit
    away_ok = away.value <= limit
    away.status = "ok" if away_ok else "fail"
    away.source = "fy / gamma_M (verdict of the thermal check)"
    if peak.value <= limit:
        peak.status = "ok"
    elif away_ok:
        peak.status = "warning"
        peak.message = peak.message.split("; the stress away")[0] + "; " + PEAK_NOTE
    else:
        peak.status = "fail"
    return checks


def evaluate(results, mat, limits=None, source=""):
    """Build the ThermalReport from ThermalResults, the Material (or the
    list of Materials, one per solid) and Limits."""
    if limits is None:
        limits = Limits()
    if results.case not in CASES:
        raise ValueError("unknown case %r" % (results.case,))
    mats = _materials(mat)
    r = results
    checks = stress_checks(r.max_von_mises_mpa, r.max_von_mises_at, r.away_von_mises_mpa,
                           r.away_von_mises_at, r.away_distance_mm, mats, limits)
    if not r.rigid_motion_removed and r.away_von_mises_mpa is not None:
        checks = _fixed_face_rule(checks)
    reference = ("from the fixed faces" if not r.rigid_motion_removed
                 else "rigid motion removed (no fixed face)")
    if r.case == "faces" and r.bending_deflection_mm is not None:
        n = r.bending_direction
        checks.append(deflection_check(
            "Bending deflection", r.bending_deflection_mm, r.bending_at, limits,
            "largest displacement along the normal (%s) of the first face, %s"
            % (", ".join("%.3g" % c for c in n) if n else "-", reference)))
        checks.append(Check("Max displacement", r.max_displacement_mm, "mm", None, "info",
                            "length of the displacement vector, " + reference,
                            r.max_displacement_at, "FEM"))
    else:
        checks.append(deflection_check("Max displacement", r.max_displacement_mm,
                                       r.max_displacement_at, limits,
                                       "length of the displacement vector, " + reference))
    if r.elongation_mm is not None:
        k = max(range(3), key=lambda i: abs(r.elongation_mm[i]))
        value = r.elongation_mm[k]
        msg = ("change of the length of the bounding box of the nodes along %s "
               "(deformed minus undeformed)" % axis_name(k))
        src = "FEM, bounding box of the nodes"
        if r.case == "uniform" and len(mats) == 1 and r.bounding_box_mm is not None \
                and mats[0].thermal_expansion_per_k is not None:
            length = r.bounding_box_mm[k]
            free = free_elongation(mats[0].thermal_expansion_per_k, length, r.delta_t)
            msg += ("; free expansion alpha . L . dT = %s x %s x %s = %s mm for comparison"
                    % (_fmt(mats[0].thermal_expansion_per_k), _fmt(length), _fmt(r.delta_t),
                       _fmt(free)))
            src = "FEM; free expansion alpha . L . dT"
        checks.append(Check("Max elongation (%s)" % axis_name(k), value, "mm", None, "info",
                            msg, None, src))
    if r.case == "faces" and r.temperature_min_c is not None:
        checks.append(Check("Lowest node temperature", r.temperature_min_c, "degC", None,
                            "info", "steady conduction, other faces adiabatic", None, "FEM"))
        checks.append(Check("Highest node temperature", r.temperature_max_c, "degC", None,
                            "info", "steady conduction, other faces adiabatic", None, "FEM"))
    reservations = list(RESERVATIONS)
    if r.rigid_motion_removed:
        reservations.append(RESERVATION_FREE)
    if len(mats) > 1:
        reservations.append(RESERVATION_BONDED)
    return ThermalReport(checks=checks, materials=mats, limits=limits, results=results,
                         source=source, reservations=reservations)


@dataclass
class ThermalReport(CheckReport):
    checks: List[Check]
    materials: List[Any]          # Material, one per solid
    limits: Any                   # Limits
    results: Any                  # ThermalResults
    source: str = ""
    reservations: List[str] = field(default_factory=list)

    def to_text(self):
        r = self.results
        lines = ["Thermal check" + (": " + self.source if self.source else "")]
        for i, m in enumerate(self.materials):
            head = "Material" if len(self.materials) == 1 else "Material of solid %d" % (i + 1)
            lines.append("%s: %s (E = %g MPa, nu = %g, alpha = %s 1/K, lambda = %s W/(m K), "
                         "fy = %g MPa; %s)"
                         % (head, m.name, m.youngs_modulus_mpa, m.poisson_ratio,
                            _fmt(m.thermal_expansion_per_k), _fmt(m.thermal_conductivity_w_mk),
                            m.yield_strength_mpa, m.source))
        if r.case == "uniform":
            lines.append("Load: uniform temperature change from %s to %s degC (dT = %s K)"
                         % (_fmt(r.reference_temperature_c), _fmt(r.final_temperature_c),
                            _fmt(r.delta_t)))
        else:
            lines.append("Load: temperatures imposed on %s, steady conduction, other faces "
                         "adiabatic; reference (stress free) temperature %s degC"
                         % (", ".join("%s = %s degC" % (f, _fmt(t))
                                      for f, t in r.face_temperatures),
                            _fmt(r.reference_temperature_c)))
        if r.supports:
            lines.append("Minimal supports (no fixed face): " + "; ".join(r.supports))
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


__all__ = ["CASES", "PEAK_NOTE", "RESERVATIONS", "STATUSES", "ThermalReport", "ThermalResults",
           "evaluate"]
