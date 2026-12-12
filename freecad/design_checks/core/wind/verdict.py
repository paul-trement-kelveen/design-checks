# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Verdict of the wind tool: maximum von Mises stress against fy / gamma_M
and maximum deflection against L / n (Limits and the checks themselves are
shared with the other finite element tools: core/fem.py)."""

from dataclasses import dataclass
from typing import Optional, Tuple

from ..fem import Limits, deflection_check, stress_checks
from .materials import Material
from .report import Report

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
    checks = stress_checks(results.max_von_mises_mpa, results.max_von_mises_at,
                           results.away_von_mises_mpa, results.away_von_mises_at,
                           results.away_distance_mm, mat, limits)
    checks.append(deflection_check("Max deflection", results.max_displacement_mm,
                                   results.max_displacement_at, limits))
    report = Report(checks=checks, material=mat, limits=limits, results=results,
                    pressure_pa=pressure_pa, self_weight=self_weight, wind=wind, source=source,
                    reservations=list(RESERVATIONS))
    return report
