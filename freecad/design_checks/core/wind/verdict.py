# SPDX-License-Identifier: LGPL-2.1-or-later
"""Limits and verdict: maximum von Mises stress against fy / gamma_M and
maximum deflection against L / n."""

import math
from dataclasses import dataclass
from typing import Optional, Tuple

from .materials import Material
from .report import Check, Report

Point = Tuple[float, float, float]

RESERVATIONS = (
    "Linear elastic, small displacement, static analysis.",
    "No buckling check (local or global), no fatigue, no dynamic effect "
    "(gusts, vortex shedding, resonance).",
    "The peak stress at fixed faces and sharp corners depends on the mesh: "
    "a fully fixed face is stiffer than a real support and creates a local "
    "stress concentration. Compare with the stress away from the fixed faces.",
    "Uniform pressure on one face; cp,net and the national annex values are "
    "the user's responsibility. No load or partial factor is applied to the "
    "pressure: give the design pressure you want to check.",
)


@dataclass
class Limits:
    """gamma_m: partial factor on the yield strength (stress limit
    fy / gamma_m). 1.0 by default: choose the value of the design standard
    that applies (e.g. gamma_M1 of EN 1999-1-1 or gamma_M0 of EN 1993-1-1
    and their national annexes).
    span_mm: reference length L of the deflection limit L / n, mm. None:
    the deflection is reported without a limit (status "info").
    deflection_ratio: n of L / n. 200 by default: a common choice, not a
    rule of any standard; set the value agreed for your part."""

    gamma_m: float = 1.0
    span_mm: Optional[float] = None
    deflection_ratio: float = 200.0

    def __post_init__(self):
        for name in ("gamma_m", "deflection_ratio"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                    or v <= 0:
                raise ValueError("%s must be a number > 0, got %r" % (name, v))
        if self.span_mm is not None:
            v = self.span_mm
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                    or v <= 0:
                raise ValueError("span_mm must be a number > 0 or None, got %r" % (v,))

    def stress_limit(self, mat):
        return mat.yield_strength_mpa / self.gamma_m

    def deflection_limit(self):
        if self.span_mm is None:
            return None
        return self.span_mm / self.deflection_ratio


@dataclass
class FeaResults:
    """Raw results of the finite element run (filled by the adapter)."""

    max_von_mises_mpa: float
    max_von_mises_at: Optional[Point]
    max_displacement_mm: float
    max_displacement_at: Optional[Point]
    max_displacement_vector: Optional[Point] = None
    away_von_mises_mpa: Optional[float] = None   # max away from fixed faces
    away_von_mises_at: Optional[Point] = None
    away_distance_mm: Optional[float] = None
    node_count: int = 0
    element_count: int = 0
    mesh_size_mm: Optional[float] = None
    loaded_area_mm2: Optional[float] = None
    pressure_force_n: Optional[float] = None
    self_weight_n: Optional[float] = None
    volume_mm3: Optional[float] = None


def evaluate(results, mat, limits=None, pressure_pa=None, self_weight=False, wind=None,
             source=""):
    """Build the Report from FEA results, a Material and Limits."""
    if limits is None:
        limits = Limits()
    if not isinstance(mat, Material):
        raise TypeError("mat must be a Material")
    checks = []
    s_lim = limits.stress_limit(mat)
    s_max = results.max_von_mises_mpa
    s_status = "ok" if s_max <= s_lim else "fail"
    msg = ("fy = %g MPa (%s), gamma_M = %g (user choice, shown in the limit)"
           % (mat.yield_strength_mpa, mat.name, limits.gamma_m))
    if s_status == "fail" and results.away_von_mises_mpa is not None \
            and results.away_von_mises_mpa <= s_lim:
        msg += ("; the stress away from the fixed faces passes: the peak may be a "
                "support singularity, refine the mesh or model the support")
    checks.append(Check("Max von Mises stress", s_max, "MPa", s_lim, s_status, msg,
                        results.max_von_mises_at, "fy / gamma_M; " + mat.source))
    if results.away_von_mises_mpa is not None:
        checks.append(Check(
            "Max von Mises away from fixed faces", results.away_von_mises_mpa, "MPa", s_lim,
            "info",
            "nodes farther than %g mm from every fixed face" % results.away_distance_mm,
            results.away_von_mises_at, "for comparison only"))
    d_lim = limits.deflection_limit()
    d_max = results.max_displacement_mm
    if d_lim is None:
        checks.append(Check("Max deflection", d_max, "mm", None, "info",
                             "no span L given: no deflection limit",
                             results.max_displacement_at, "-"))
    else:
        checks.append(Check(
            "Max deflection", d_max, "mm", d_lim, "ok" if d_max <= d_lim else "fail",
            "limit L / n = %g / %g (n is a user choice, not a rule of a standard)"
            % (limits.span_mm, limits.deflection_ratio),
            results.max_displacement_at, "L / n, user choice"))
    report = Report(checks=checks, material=mat, limits=limits, results=results,
                    pressure_pa=pressure_pa, self_weight=self_weight, wind=wind, source=source,
                    reservations=list(RESERVATIONS))
    return report
