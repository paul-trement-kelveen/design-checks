# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Hand formulas of torsion (references of the integration test).

Units: mm, N.mm, MPa (N/mm2), rad. A torque in N.m is 1000 N.mm.
"""

import math

BREDT = "Bredt-Batho formula for closed thin-walled sections"


def _positive(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or value <= 0:
        raise ValueError("%s must be a finite number > 0, got %r" % (name, value))
    return float(value)


def shear_modulus(youngs_modulus, poisson_ratio):
    """G = E / (2 (1 + nu)), isotropic material, -1 < nu < 0.5 (the bounds
    of a stable isotropic solid)."""
    nu = poisson_ratio
    if isinstance(nu, bool) or not isinstance(nu, (int, float)) or not -1.0 < nu < 0.5:
        raise ValueError("poisson_ratio must be a number in (-1, 0.5), got %r" % (nu,))
    return _positive("E", youngs_modulus) / (2.0 * (1.0 + float(nu)))


def circular_polar_moment(diameter):
    """Polar second moment of area of a solid circular section:
    J = pi d^4 / 32 (mm4)."""
    return math.pi * _positive("diameter", diameter) ** 4 / 32.0


def circular_shear_stress(torque_nmm, radius, polar_moment):
    """Shear stress at radius r of a circular shaft: tau = T r / J (MPa)."""
    return float(torque_nmm) * _positive("radius", radius) / _positive("J", polar_moment)


def twist(torque_nmm, length, shear_mod, torsion_constant):
    """Angle of twist of a prismatic member under a constant torque,
    free warping: theta = T L / (G J) (rad)."""
    return float(torque_nmm) * _positive("length", length) / (
        _positive("G", shear_mod) * _positive("J", torsion_constant))


def bredt_rectangular(width, height, thickness):
    """Closed rectangular thin-walled tube of outer width b, height h and
    uniform wall t, on the wall mid-line (Bredt-Batho):

        Am = (b - t)(h - t),  s = 2 [(b - t) + (h - t)],
        J = 4 Am^2 t / s,      tau = T / (2 Am t).

    Returns (J in mm4, Am in mm2)."""
    b, h, t = _positive("width", width), _positive("height", height), \
        _positive("thickness", thickness)
    if 2.0 * t >= min(b, h):
        raise ValueError("the wall is too thick for the tube")
    am = (b - t) * (h - t)
    s = 2.0 * ((b - t) + (h - t))
    return 4.0 * am * am * t / s, am


def bredt_shear_stress(torque_nmm, enclosed_area, thickness):
    """Shear stress in a closed thin wall: tau = T / (2 Am t) (MPa)."""
    return float(torque_nmm) / (2.0 * _positive("Am", enclosed_area) *
                                _positive("thickness", thickness))


def open_thin_walled_constant(length_of_midline, thickness):
    """Saint-Venant torsion constant of an open thin-walled section of
    uniform wall: J = s t^3 / 3 (mm4). Free warping: a part whose ends are
    held against warping (welded, clamped) is stiffer than this, the more
    so the shorter it is."""
    return _positive("length", length_of_midline) * _positive("thickness", thickness) ** 3 / 3.0


__all__ = ["BREDT", "bredt_rectangular", "bredt_shear_stress", "circular_polar_moment",
           "circular_shear_stress", "open_thin_walled_constant", "shear_modulus", "twist"]
