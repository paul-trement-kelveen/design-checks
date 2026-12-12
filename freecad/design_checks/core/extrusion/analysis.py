# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Measurements of an extrusion cross-section given as polygons.

Pure Python, standard library only. See README.md for the method of each
measurement and its known limits.
"""

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .geometry import (INF, SegmentGrid, clean_ring, convex_hull_indices,
                       distance_to_line, min_enclosing_circle, oriented,
                       ring_perimeter, signed_area)
from .limits import (CURVE_DEEP, CURVE_HOLLOW, CURVE_MEDIUM, Limits, interpolate_curve,
                     lookup_tier)
from .report import Check, CornerRadii, Measure, Pocket, Report


@dataclass
class Options:
    """Algorithm parameters (not manufacturing limits).

    sample_step_mm:
        Spacing of the wall thickness samples along the boundary. Every
        edge between two sharp corners (straight edge or discretised
        curve) gets at least one sample. Also used along pocket walls.
    opposite_tol_deg:
        A wall sample is kept only if the second contact of its inscribed
        disc is within this angle of the point diametrically opposite the
        sample. Also used for the narrowest opening of pockets (the ray
        must meet the opposite wall within this angle of head-on).
    corner_angle_deg:
        A polygon vertex whose direction change exceeds this angle is a
        corner; below it, it is treated as part of a discretised curve.
    contact_tol:
        Relative tolerance on the disc radius within which a second contact
        still counts (so that a contact diametrically opposite is not lost
        to a side contact a hair closer, as on a finely discretised round
        bar). The reported thickness is always the limiting diameter.
    pocket_min_area_mm2:
        Pockets smaller than this are ignored (discretisation noise).
    pocket_line_tol_mm:
        Contour points closer than this to a convex hull edge are taken as
        lying on it.
    """

    sample_step_mm: float = 0.5
    opposite_tol_deg: float = 15.0
    corner_angle_deg: float = 30.0
    contact_tol: float = 1e-3
    pocket_min_area_mm2: float = 0.01
    pocket_line_tol_mm: float = 1e-6


class Section:
    """Normalised section: outer ring counter-clockwise, holes clockwise.
    With this orientation the material is always on the left of every
    boundary segment."""

    def __init__(self, outer, holes=()):
        self.outer = oriented(clean_ring(outer), True)
        self.holes = [oriented(clean_ring(h), False) for h in holes]
        self.rings = [self.outer] + self.holes

    @property
    def area(self):
        return signed_area(self.outer) + sum(signed_area(h) for h in self.holes)

    @property
    def perimeter(self):
        return sum(ring_perimeter(r) for r in self.rings)


@dataclass
class WallSample:
    point: Tuple[float, float]
    normal: Tuple[float, float]
    thickness: float
    center: Tuple[float, float]
    accepted: bool
    reason: str = ""


# ---------------------------------------------------------------------------
# Wall thickness
# ---------------------------------------------------------------------------

def _segments_and_vertices(section, corner_angle_deg):
    """Flatten the rings into segments.

    Returns (segs, seg_vertices, sharp_reflex, runs):
    - segs: (ax, ay, bx, by) for every boundary segment;
    - seg_vertices: global vertex indices at both ends of each segment;
    - sharp_reflex: per vertex, True for a sharp concave (re-entrant)
      corner of the material;
    - runs: lists of consecutive segment indices between sharp corners
      (a straight edge, or a discretised curve, or a whole smooth ring).
    """
    segs, seg_vertices, sharp_reflex, runs = [], [], [], []
    limit = math.radians(corner_angle_deg)
    for ring in section.rings:
        n = len(ring)
        base = len(sharp_reflex)
        sharp = []
        for i in range(n):
            px, py = ring[i - 1]
            cx, cy = ring[i]
            nx_, ny_ = ring[(i + 1) % n]
            e1x, e1y = cx - px, cy - py
            e2x, e2y = nx_ - cx, ny_ - cy
            turn = math.atan2(e1x * e2y - e1y * e2x, e1x * e2x + e1y * e2y)
            # turn > 0: convex corner for the material (on the left).
            sharp_reflex.append(turn < -limit)
            sharp.append(abs(turn) > limit)
        seg_base = len(segs)
        for i in range(n):
            a, b = ring[i], ring[(i + 1) % n]
            segs.append((a[0], a[1], b[0], b[1]))
            seg_vertices.append((base + i, base + (i + 1) % n))
        starts = [i for i in range(n) if sharp[i]] or [0]
        for k, i0 in enumerate(starts):
            i1 = starts[(k + 1) % len(starts)]
            span = (i1 - i0) % n or n
            runs.append([seg_base + (i0 + m) % n for m in range(span)])
    return segs, seg_vertices, sharp_reflex, runs


def _sample_positions(segs, runs, step):
    """Yield (segment_index, parameter) of the samples: each run between
    sharp corners gets ceil(length / step) samples (at least one), evenly
    spaced by arc length, so that every edge is sampled and a finely
    discretised curve does not multiply the samples."""
    for run in runs:
        lengths = [math.hypot(segs[s][2] - segs[s][0], segs[s][3] - segs[s][1]) for s in run]
        total = sum(lengths)
        if total == 0.0:
            continue
        m = max(1, int(math.ceil(total / step)))
        h = total / m
        k, acc = 0, 0.0
        for s, length in zip(run, lengths):
            if length == 0.0:
                continue
            ts = []
            while k < m and (k + 0.5) * h <= acc + length:
                ts.append(((k + 0.5) * h - acc) / length)
                k += 1
            acc += length
            if not ts:
                continue
            if length < step:
                # Segment of a discretised curve: sample its middle only.
                # Off the middle, the next vertex (a small convex turn)
                # would stop the tangent disc at about d / tan(turn / 2),
                # d being the distance to that vertex: an artefact of the
                # chords, absent at the middle of a regular chord.
                yield s, 0.5
            else:
                for t in ts:
                    yield s, min(max(t, 1e-6), 1.0 - 1e-6)


def wall_samples(section, options=None):
    """Sample the wall thickness along the whole boundary.

    Method (maximal tangent disc): at each sample p, with the inward unit
    normal n, the disc centred on the ray p + r*n and tangent to the
    boundary at p is grown until it touches the boundary elsewhere. Its
    diameter is the local wall thickness. The sample is kept only when
    the contact is roughly diametrically opposite p (within
    opposite_tol_deg) and is not a sharp concave corner. This rejects the
    false values of a plain ray cast near corners: along a wall end, the
    disc is stopped by the adjacent side (contact at 90 degrees, rejected)
    instead of running along the whole wall; near a junction the disc
    touches the re-entrant corner vertex (rejected) instead of giving an
    inflated diagonal.
    """
    opts = options or Options()
    segs, seg_vertices, sharp_reflex, runs = _segments_and_vertices(
        section, opts.corner_angle_deg)
    grid = SegmentGrid(segs)
    cos_tol = math.cos(math.radians(opts.opposite_tol_deg))
    out = []
    for s_idx, t in _sample_positions(segs, runs, opts.sample_step_mm):
        ax, ay, bx, by = segs[s_idx]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        nx, ny = -dy / length, dx / length  # left normal = into the material
        px, py = ax + t * dx, ay + t * dy
        r, contacts = grid.tangent_disc(px, py, nx, ny, s_idx, opts.contact_tol)
        if r == INF or not contacts:
            out.append(WallSample((px, py), (nx, ny), INF, (px, py), False, "no contact"))
            continue
        cx, cy = px + r * nx, py + r * ny
        accepted, reason = False, ""
        for c_seg, c_t in contacts:
            if c_t <= 1e-9 and sharp_reflex[seg_vertices[c_seg][0]]:
                reason = "contact on a concave corner"
                continue
            if c_t >= 1.0 - 1e-9 and sharp_reflex[seg_vertices[c_seg][1]]:
                reason = "contact on a concave corner"
                continue
            qax, qay, qbx, qby = segs[c_seg]
            qx, qy = qax + c_t * (qbx - qax), qay + c_t * (qby - qay)
            if r > 0.0 and ((qx - cx) * nx + (qy - cy) * ny) / r >= cos_tol:
                accepted = True
                break
            reason = "contact not opposite"
        out.append(WallSample((px, py), (nx, ny), 2.0 * r, (cx, cy), accepted,
                              "" if accepted else reason))
    return out


# ---------------------------------------------------------------------------
# Open pockets
# ---------------------------------------------------------------------------

def _pocket_gap(chain, mouth_len, opts):
    """Narrowest opening of a pocket and the void beyond it.

    chain: contour points from one mouth end to the other (material on the
    left, void on the right). Rays are cast from samples on the chain along
    the normal into the void; a hit on the opposite wall roughly head-on is
    a candidate opening. Rays leaving through the mouth are ignored.

    Returns (gap, location, inner_area): inner_area is the area of the void
    beyond the narrowest opening (the part of the pocket cut off by the
    segment sample -> hit, on the side away from the mouth); None when no
    opening is narrower than the mouth (the gap is then the mouth). Among
    equally narrow openings (a neck of constant width) the cut leaving the
    largest inner area is kept, the cautious choice.
    """
    segs = [(chain[i][0], chain[i][1], chain[i + 1][0], chain[i + 1][1])
            for i in range(len(chain) - 1)]
    mouth_idx = len(segs)
    segs.append((chain[-1][0], chain[-1][1], chain[0][0], chain[0][1]))
    grid = SegmentGrid(segs)
    cos_tol = math.cos(math.radians(opts.opposite_tol_deg))
    a, b = chain[0], chain[-1]
    # Runs of segments between sharp corners of the chain.
    limit = math.radians(opts.corner_angle_deg)
    runs, current = [], [0]
    for i in range(1, mouth_idx):
        e1x, e1y = segs[i - 1][2] - segs[i - 1][0], segs[i - 1][3] - segs[i - 1][1]
        e2x, e2y = segs[i][2] - segs[i][0], segs[i][3] - segs[i][1]
        if abs(math.atan2(e1x * e2y - e1y * e2x, e1x * e2x + e1y * e2y)) > limit:
            runs.append(current)
            current = []
        current.append(i)
    runs.append(current)
    cands = []
    for s_idx, t in _sample_positions(segs, runs, opts.sample_step_mm):
        ax, ay, bx, by = segs[s_idx]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        vx, vy = dy / length, -dx / length  # right normal = into the void
        px, py = ax + t * dx, ay + t * dy
        hit_t, hit = grid.ray_cast(px, py, vx, vy, skip=(s_idx,))
        if hit is None or hit == mouth_idx or hit_t >= mouth_len * (1.0 - 1e-9):
            continue
        hax, hay, hbx, hby = segs[hit]
        hl = math.hypot(hbx - hax, hby - hay)
        if hl == 0.0:
            continue
        wx, wy = (hby - hay) / hl, -(hbx - hax) / hl  # void normal of hit wall
        if vx * wx + vy * wy <= -cos_tol:
            cands.append((hit_t, s_idx, (px, py), hit, (px + hit_t * vx, py + hit_t * vy)))
    if not cands:
        return mouth_len, ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0), None
    best = min(c[0] for c in cands)
    best_area, best_loc = -1.0, None
    for t, i, P, j, H in cands:
        if t > best * (1.0 + 1e-9):
            continue
        if i < j:
            poly = [P] + chain[i + 1:j + 1] + [H]
        else:
            poly = [H] + chain[j + 1:i + 1] + [P]
        area = abs(signed_area(poly)) if len(poly) >= 3 else 0.0
        if area > best_area:
            best_area = area
            best_loc = ((P[0] + H[0]) / 2.0, (P[1] + H[1]) / 2.0)
    return best, best_loc, best_area


def find_pockets(section, options=None):
    """Open pockets of the outer contour, i.e. the regions between the
    contour and its convex hull. Each run of contour points that leaves a
    convex hull edge forms one pocket, closed by the hull edge (its mouth).
    """
    opts = options or Options()
    outer = section.outer
    n = len(outer)
    hull = sorted(convex_hull_indices(outer))
    chains = []
    for h in range(len(hull)):
        i0 = hull[h]
        i1 = hull[(h + 1) % len(hull)]
        span = (i1 - i0) % n
        if span <= 1:
            continue
        idx = [(i0 + k) % n for k in range(span + 1)]
        a, b = outer[i0], outer[i1]
        on_line = [distance_to_line(outer[i], a, b) <= opts.pocket_line_tol_mm for i in idx]
        on_line[0] = on_line[-1] = True
        k = 0
        while k < len(idx) - 1:
            if on_line[k] and not on_line[k + 1]:
                e = k + 1
                while not on_line[e]:
                    e += 1
                chains.append([outer[i] for i in idx[k:e + 1]])
                k = e
            else:
                k += 1
    result = []
    for chain in chains:
        area = abs(signed_area(chain))
        if area < opts.pocket_min_area_mm2:
            continue
        a, b = chain[0], chain[-1]
        mouth = math.hypot(b[0] - a[0], b[1] - a[1])
        deepest = max(chain[1:-1], key=lambda p: distance_to_line(p, a, b))
        depth = distance_to_line(deepest, a, b)
        gap, gap_loc, inner = _pocket_gap(chain, mouth, opts)
        if gap <= 0.0 or mouth <= 0.0:
            continue
        ar_mouth = area / (mouth * mouth)
        ar_gap = inner / (gap * gap) if inner is not None else None
        if ar_gap is not None and ar_gap > ar_mouth:
            ar, ar_g = ar_gap, gap
        else:
            ar, ar_g = ar_mouth, mouth
        result.append(Pocket(
            index=len(result) + 1,
            area_mm2=area,
            mouth_mm=mouth,
            gap_mm=gap,
            depth_mm=depth,
            depth_ratio=depth / gap,
            aspect_ratio_mouth=ar_mouth,
            aspect_ratio_gap=ar_gap,
            inner_area_mm2=inner,
            aspect_ratio=ar,
            aspect_gap_mm=ar_g,
            mouth_center=((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0),
            gap_location=gap_loc,
            deepest_point=deepest,
        ))
    return result


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

# Definition of the shape factor in the AAC manual (p. 10): perimeter /
# (area x 0.0027), 0.0027 g/mm3 being the density of aluminium there.
SHAPE_FACTOR_DENSITY_G_MM3 = 0.0027


def _graded(name, value, unit, limit, kind, rule, limits, location=None, message="",
            bad="warning"):
    """kind: "max" (value must not exceed limit) or "min"."""
    src = limits.source(rule)
    if value is None:
        return Check(name, None, unit, limit, "warning",
                     (message + "; " if message else "") + "could not be measured",
                     location, src)
    if limit is None:
        return Check(name, value, unit, None, "info", message, location, src)
    over = value > limit if kind == "max" else value < limit
    return Check(name, value, unit, limit, bad if over else "ok", message, location, src)


def _join(*parts):
    return "; ".join(p for p in parts if p)


def _ccd_check(ccd, center, limits):
    src = limits.source("ccd")
    L = limits
    if all(v is None for v in (L.max_ccd_mm, L.very_large_ccd_mm, L.average_ccd_mm,
                                L.min_economical_ccd_mm)):
        return Check("Circumscribing circle diameter", ccd, "mm", None, "info", "", center, src)
    if L.max_ccd_mm is not None and ccd > L.max_ccd_mm:
        return Check("Circumscribing circle diameter", ccd, "mm", L.max_ccd_mm, "fail",
                     "beyond the very large sections of the manual (up to %g mm)"
                     % L.max_ccd_mm, center, src)
    if L.very_large_ccd_mm is not None and ccd > L.very_large_ccd_mm:
        return Check("Circumscribing circle diameter", ccd, "mm", L.very_large_ccd_mm,
                     "warning", "very large section (above %g mm)" % L.very_large_ccd_mm,
                     center, src)
    if L.min_economical_ccd_mm is not None and ccd < L.min_economical_ccd_mm:
        upper = L.very_large_ccd_mm
        rng = ("%g to %g mm" % (L.min_economical_ccd_mm, upper)) if upper else (
            "from %g mm" % L.min_economical_ccd_mm)
        return Check("Circumscribing circle diameter", ccd, "mm", L.min_economical_ccd_mm,
                     "warning", "below the most economical range (%s)" % rng, center, src)
    size = ""
    if L.average_ccd_mm is not None:
        size = "average section (below %g mm)" % L.average_ccd_mm if ccd < L.average_ccd_mm \
            else "medium section"
    return Check("Circumscribing circle diameter", ccd, "mm",
                 L.very_large_ccd_mm if L.very_large_ccd_mm is not None else L.max_ccd_mm,
                 "ok", size, center, src)


def _min_wall_check(wmin, ccd, hollow_curve, has_pockets, limits, alloy):
    """Minimum wall against the curves of limits.min_wall_curves."""
    name, src = "Minimum wall", limits.source("min_wall")
    value = wmin.thickness if wmin else None
    loc = wmin.center if wmin else None
    curves = limits.min_wall_curves
    if curves is None:
        return _graded(name, value, "mm", None, "min", "min_wall", limits, loc)
    factor = limits.alloy_factor(alloy)
    notes = []
    if factor != 1.0:
        notes.append("alloy %s: curve x %g" % (alloy, factor))
    if (value is not None and limits.small_press_wall_mm is not None
            and value < limits.small_press_wall_mm):
        notes.append("thicknesses below %g mm are for small, specialized presses capable "
                     "of very high die face pressures" % limits.small_press_wall_mm)

    def lim(curve):
        pts = curves.get(curve)
        if not pts:
            return None
        v = interpolate_curve(pts, ccd)
        return None if v is None else v * factor

    if hollow_curve or not has_pockets:
        curve = CURVE_HOLLOW if hollow_curve else CURVE_MEDIUM
        limit = lim(curve)
        if limit is None:
            return Check(name, value, "mm", None, "info",
                         _join("curve %s: CCD %.1f mm beyond the graph" % (curve, ccd), *notes),
                         loc, src)
        msg = _join("curve %s, limit %.3f mm at CCD %.1f mm" % (curve, limit, ccd), *notes)
        return _graded(name, value, "mm", limit, "min", "min_wall", limits, loc, msg)

    # Open pockets, no hollow: between the "medium deep channels, angles
    # and flats" curve and the "deep channels" curve.
    l_med, l_deep = lim(CURVE_MEDIUM), lim(CURVE_DEEP)
    if l_med is None or l_deep is None:
        return Check(name, value, "mm", None, "info",
                     _join("CCD %.1f mm beyond the graph" % ccd, *notes), loc, src)
    base = "curves %s %.3f mm and %s %.3f mm at CCD %.1f mm" % (
        CURVE_MEDIUM, l_med, CURVE_DEEP, l_deep, ccd)
    if value is None:
        return _graded(name, None, "mm", l_deep, "min", "min_wall", limits, loc, base)
    if value < l_med:
        msg = _join(base, "below the %s curve" % CURVE_MEDIUM, *notes)
        return Check(name, value, "mm", l_deep, "warning", msg, loc, src)
    if value < l_deep:
        msg = _join(base, "acceptable only if the channels are not deep; "
                          "the manual does not define deep", *notes)
        return Check(name, value, "mm", l_deep, "warning", msg, loc, src)
    return Check(name, value, "mm", l_deep, "ok", _join(base, *notes), loc, src)


def analyze(outer, holes=(), limits=None, density=2700.0, bar_length_m=6.0,
            options=None, corner_radii=None, alloy="6060"):
    """Measure a section and grade it against `limits`.

    outer, holes: lists of (x, y) in mm (any orientation; arcs already
    discretised). limits: a Limits object; None means Limits() (no limit,
    every check "info"); check() passes default_limits() instead.
    density in kg/m3, bar_length_m in m. corner_radii: an optional
    CornerRadii measured on the exact geometry by the caller. alloy: looked
    up in limits.alloy_factors for the minimum wall.
    """
    limits = limits or Limits()
    opts = options or Options()
    if limits.min_wall_curves is not None:
        limits.alloy_factor(alloy)  # fail early on an unknown alloy
    sec = Section(outer, holes)

    area = sec.area
    perimeter = sec.perimeter
    mass_per_m = area * 1e-6 * density
    bar_mass = mass_per_m * bar_length_m
    # mm / (mm2 x g/mm3) = mm2/g
    shape_factor = perimeter / (area * SHAPE_FACTOR_DENSITY_G_MM3)
    cx, cy, rad = min_enclosing_circle(sec.outer)
    ccd = 2.0 * rad

    samples = wall_samples(sec, opts)
    kept = [s for s in samples if s.accepted]
    wmin = min(kept, key=lambda s: s.thickness) if kept else None
    wmax = max(kept, key=lambda s: s.thickness) if kept else None
    ratio = (wmax.thickness / wmin.thickness) if kept and wmin.thickness > 0 else None

    pockets = find_pockets(sec, opts)
    table = limits.hollow_aspect_ratio
    for p in pockets:
        if table is not None:
            lim, _ = lookup_tier(table, p.aspect_gap_mm)
            p.hollow_class = None if lim is None else p.aspect_ratio > lim

    measures = {
        "area": Measure("area", area, "mm2"),
        "perimeter": Measure("perimeter", perimeter, "mm"),
        "mass_per_length": Measure("mass_per_length", mass_per_m, "kg/m"),
        "bar_mass": Measure("bar_mass", bar_mass, "kg"),
        "shape_factor": Measure("shape_factor", shape_factor, "mm2/g"),
        "ccd": Measure("ccd", ccd, "mm", (cx, cy)),
        "cavities": Measure("cavities", float(len(sec.holes)), ""),
        "min_wall": Measure("min_wall", wmin.thickness if wmin else None, "mm",
                            wmin.center if wmin else None),
        "max_wall": Measure("max_wall", wmax.thickness if wmax else None, "mm",
                            wmax.center if wmax else None),
        "wall_ratio": Measure("wall_ratio", ratio, ""),
        "wall_samples_kept": Measure("wall_samples_kept", float(len(kept)), ""),
        "wall_samples_total": Measure("wall_samples_total", float(len(samples)), ""),
        "open_pockets": Measure("open_pockets", float(len(pockets)), ""),
    }

    # Classification.
    hollow_pockets = [p for p in pockets if p.hollow_class]
    if sec.holes:
        classification = "hollow"
        cls_msg = "at least one closed cavity"
    elif hollow_pockets:
        classification = "semi-hollow classified as hollow"
        cls_msg = "pocket(s) %s exceed the hollow aspect ratio table" % ", ".join(
            str(p.index) for p in hollow_pockets)
    elif pockets and (table is None or any(p.hollow_class is None for p in pockets)):
        classification = "undetermined"
        cls_msg = "open pockets and no hollow aspect ratio table covering them"
    else:
        classification = "solid"
        cls_msg = ("no closed cavity; open pockets listed with their aspect ratio "
                   "(no published lower bound between solid and semi-hollow)"
                   if pockets else "no closed cavity, no open pocket")

    checks: List[Check] = []
    checks.append(Check("Area", area, "mm2", None, "info"))
    checks.append(Check("Perimeter (outer + holes)", perimeter, "mm", None, "info"))
    checks.append(Check("Mass per metre", mass_per_m, "kg/m", None, "info",
                        "density %g kg/m3" % density))
    checks.append(Check("Bar mass", bar_mass, "kg", None, "info",
                        "bar length %g m" % bar_length_m))
    sf_msg = "perimeter / (area x %g)" % SHAPE_FACTOR_DENSITY_G_MM3
    if limits.shape_factor_typical is not None:
        lo, hi = limits.shape_factor_typical
        sf_msg += "; typical values %g to %g, higher is more difficult" % (lo, hi)
    checks.append(Check("Shape factor", shape_factor, "mm2/g", None, "info", sf_msg,
                        None, limits.source("shape_factor")))
    checks.append(Check("Closed cavities", float(len(sec.holes)), "", None, "info"))
    checks.append(Check("Classification: " + classification, None, "", None, "info", cls_msg,
                        None, limits.source("hollow_aspect_ratio") if pockets else ""))

    checks.append(_ccd_check(ccd, (cx, cy), limits))
    checks.append(_min_wall_check(wmin, ccd, bool(sec.holes or hollow_pockets),
                                  bool(pockets), limits, alloy))
    checks.append(Check("Maximum wall", wmax.thickness if wmax else None, "mm", None,
                        "info" if wmax else "warning",
                        "" if wmax else "could not be measured",
                        wmax.center if wmax else None))
    checks.append(_graded("Wall ratio max/min", ratio, "", limits.max_wall_ratio, "max",
                          "wall_ratio", limits, None,
                          "global ratio thickest / thinnest wall; the source speaks of "
                          "adjacent walls, so this overestimates"
                          if limits.max_wall_ratio is not None else ""))

    for p in pockets:
        desc = ("area %.3f mm2, mouth %.3f mm, narrowest opening %.3f mm, depth %.3f mm; "
                "area/mouth^2 %.3f" % (p.area_mm2, p.mouth_mm, p.gap_mm, p.depth_mm,
                                       p.aspect_ratio_mouth))
        if p.aspect_ratio_gap is not None:
            desc += ", void beyond the narrowest opening %.3f mm2 / gap^2 %.3f" % (
                p.inner_area_mm2, p.aspect_ratio_gap)
        checks.append(Check("Pocket %d depth/opening" % p.index, p.depth_ratio, "", None,
                            "info", "no published limit", p.gap_location))
        msg = desc
        if (limits.max_slot_aspect_ratio is not None and limits.small_gap_mm is not None
                and p.gap_mm < limits.small_gap_mm):
            msg += ("; a lower maximum ratio should be used when the gap is less than "
                    "%g mm" % limits.small_gap_mm)
        checks.append(_graded("Pocket %d aspect ratio" % p.index, p.aspect_ratio, "",
                              limits.max_slot_aspect_ratio, "max", "slot_aspect_ratio",
                              limits, p.gap_location, msg))
        if table is not None:
            lim, bound = lookup_tier(table, p.aspect_gap_mm)
            src = limits.source("hollow_aspect_ratio")
            tier = ("gap <= %g mm" % bound) if bound is not None else "largest gaps"
            if lim is None:
                checks.append(Check("Pocket %d hollow class" % p.index, p.aspect_ratio, "",
                                    None, "warning", "gap %.3f mm beyond the table"
                                    % p.aspect_gap_mm, p.gap_location, src))
            else:
                note = ("tier %s (gap %.3f mm); applies to symmetrical semi-hollow areas "
                        "only; asymmetrical ones are determined by negotiation with the "
                        "supplier" % (tier, p.aspect_gap_mm))
                if p.hollow_class:
                    note = "classified as a hollow; " + note
                checks.append(Check("Pocket %d hollow class" % p.index, p.aspect_ratio, "",
                                    lim, "warning" if p.hollow_class else "ok", note,
                                    p.gap_location, src))

    if corner_radii is not None:
        cr = corner_radii
        quote = ("the breaking of a corner by even a 0.5 mm radius is helpful (AAC p. 13)")
        for label, rmin, loc, sharp, lim, rule in (
                ("Min inside (concave) corner radius", cr.min_concave_radius_mm,
                 cr.min_concave_location, cr.sharp_concave_corners,
                 limits.min_inner_radius_mm, "inner_radius"),
                ("Min outside (convex) corner radius", cr.min_convex_radius_mm,
                 cr.min_convex_location, cr.sharp_convex_corners,
                 limits.min_outer_radius_mm, "outer_radius")):
            if sharp:
                value, where = 0.0, sharp[0]
                msg = "%d sharp corner(s)" % len(sharp)
            elif rmin is not None:
                value, where, msg = rmin, loc, ""
            else:
                checks.append(Check(label, None, "mm", lim, "info", "no such corner",
                                    None, limits.source(rule)))
                continue
            if lim is not None:
                msg = _join(msg, quote)
            checks.append(_graded(label, value, "mm", lim, "min", rule, limits, where, msg))

    return Report(classification=classification, measures=measures, pockets=pockets,
                  checks=checks, limits=limits, corner_radii=corner_radii,
                  alloy=str(alloy) if limits.min_wall_curves is not None else "")
