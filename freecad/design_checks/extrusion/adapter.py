# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""From FreeCAD geometry to the measurement engine.

Input: a planar face (with holes), a prismatic solid (its largest planar
end face is used), a closed sketch, a document object holding one of
these, or a Part.Shape. Output: the outer contour and holes as 2D
polygons in the plane of the face, plus what the discretisation loses:
fillet radii and sharp corners measured on the exact edges.

Console-safe: imports FreeCAD and Part only, never FreeCADGui. Shapes and
faces are read through the common bridge (bridge.py).
"""

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import FreeCAD as App
import Part

from ..bridge import face_normal as _face_normal
from ..bridge import is_planar as _is_planar
from ..bridge import object_shape
from ..core.extrusion import CornerRadii

Point = Tuple[float, float]


@dataclass
class SectionData:
    outer: List[Point]
    holes: List[List[Point]]
    corner_radii: CornerRadii
    frame: dict
    label: str = ""
    face: object = field(default=None, repr=False)


# ---------------------------------------------------------------------------
# Finding the profile face
# ---------------------------------------------------------------------------

def end_face_of_solid(shape, rel_tol=1e-3):
    """Largest planar face F of a prismatic solid such that
    area(F) x (extent of the solid along the normal of F) = volume.
    Side faces of a prism fail this test even when they are larger."""
    volume = shape.Volume
    if volume <= 0:
        raise ValueError("the solid has no volume")
    best = None
    for face in shape.Faces:
        if not _is_planar(face):
            continue
        n = _face_normal(face)
        proj = [v.Point.dot(n) for v in shape.Vertexes]
        extent = max(proj) - min(proj)
        if extent <= 0:
            continue
        if abs(face.Area * extent - volume) <= rel_tol * volume:
            if best is None or face.Area > best.Area:
                best = face
    if best is None:
        raise ValueError("no planar end face found: the solid is not a straight prism; "
                         "select the profile face instead")
    return best


def _face_from_wires(shape):
    wires = shape.Wires
    if not wires:
        raise ValueError("no wire found")
    for w in wires:
        if not w.isClosed():
            raise ValueError("the sketch or wire is not closed")
    face = Part.makeFace(wires, "Part::FaceMakerBullseye")
    if face.ShapeType != "Face":
        faces = face.Faces
        if len(faces) != 1:
            raise ValueError("the wires make %d separate faces; expected one profile"
                             % len(faces))
        face = faces[0]
    return face


def profile_face(obj):
    """Return (face, label) for obj (see module docstring)."""
    shape, label = object_shape(obj)
    if shape.isNull():
        raise ValueError("empty shape")
    if shape.ShapeType == "Face":
        face = shape
    elif shape.Solids:
        if len(shape.Solids) != 1:
            raise ValueError("expected one solid, found %d" % len(shape.Solids))
        face = end_face_of_solid(shape.Solids[0])
    elif len(shape.Faces) == 1:
        face = shape.Faces[0]
    elif shape.Faces:
        raise ValueError("several faces: select the profile face")
    else:
        face = _face_from_wires(shape)
    if not _is_planar(face):
        raise ValueError("the profile face is not planar")
    return face, label or "shape"


# ---------------------------------------------------------------------------
# Frame and discretisation
# ---------------------------------------------------------------------------

def _frame(face):
    n = _face_normal(face)
    origin = face.CenterOfMass
    x = App.Vector(1, 0, 0)
    if abs(x.dot(n)) > 0.9:
        x = App.Vector(0, 1, 0)
    x = (x - n * x.dot(n)).normalize()
    y = n.cross(x).normalize()
    return origin, x, y, n


def _to_2d(p, origin, x, y):
    d = p - origin
    return (d.dot(x), d.dot(y))


def _discretize(wire, deflection, origin, x, y):
    pts = wire.discretize(Deflection=deflection)
    return [_to_2d(p, origin, x, y) for p in pts]


# ---------------------------------------------------------------------------
# Corner radii and sharp corners on the exact edges
# ---------------------------------------------------------------------------

def _probe_inside(face, point):
    try:
        return face.isInside(point, 1e-9, True)
    except Exception:
        return False


def _away_tangent(edge, vpoint, tol):
    """Unit tangent of edge at vertex vpoint, pointing along the edge away
    from the vertex."""
    p0 = edge.valueAt(edge.FirstParameter)
    p1 = edge.valueAt(edge.LastParameter)
    if (p0 - vpoint).Length <= (p1 - vpoint).Length:
        t = edge.tangentAt(edge.FirstParameter)
        sign = 1.0
    else:
        t = edge.tangentAt(edge.LastParameter)
        sign = -1.0
    t = App.Vector(t)
    if t.Length < tol:
        return None
    return t.normalize() * sign


def corner_radii(face, origin, x, y, tangent_tol_deg=0.5):
    """Fillet radii from circular arc edges, and sharp corners (two edges
    meeting with different tangents: radius 0). Concave = the void enters
    the material (inner corner); convex = outer corner of the material.
    Full circles (round holes or round bars) are not corners and are
    skipped; non-circular curves (ellipses, B-splines) are not measured."""
    cr = CornerRadii()
    for edge in face.Edges:
        curve = edge.Curve
        if not isinstance(curve, Part.Circle) or edge.isClosed():
            continue
        r = curve.Radius
        mid = edge.valueAt((edge.FirstParameter + edge.LastParameter) / 2.0)
        to_c = curve.Center - mid
        if to_c.Length == 0:
            continue
        delta = max(min(0.1 * r, 0.01), 1e-5)
        convex = _probe_inside(face, mid + to_c.normalize() * delta)
        loc = _to_2d(mid, origin, x, y)
        if convex:
            if cr.min_convex_radius_mm is None or r < cr.min_convex_radius_mm:
                cr.min_convex_radius_mm, cr.min_convex_location = r, loc
        else:
            if cr.min_concave_radius_mm is None or r < cr.min_concave_radius_mm:
                cr.min_concave_radius_mm, cr.min_concave_location = r, loc

    cos_smooth = math.cos(math.radians(180.0 - tangent_tol_deg))
    for v in face.Vertexes:
        edges = face.ancestorsOfType(v, Part.Edge)
        # The same edge may come twice (seam, closed edge): keep distinct.
        uniq = []
        for e in edges:
            if not any(e.isSame(u) for u in uniq):
                uniq.append(e)
        if len(uniq) != 2:
            continue
        lengths = [e.Length for e in uniq]
        tol = 1e-12
        t1 = _away_tangent(uniq[0], v.Point, tol)
        t2 = _away_tangent(uniq[1], v.Point, tol)
        if t1 is None or t2 is None:
            continue
        if t1.dot(t2) <= cos_smooth:
            continue  # tangent edges: smooth
        b = t1 + t2
        if b.Length < 1e-9:
            continue
        delta = max(min(1e-3, 0.01 * min(lengths)), 1e-6)
        convex = _probe_inside(face, v.Point + b.normalize() * delta)
        loc = _to_2d(v.Point, origin, x, y)
        (cr.sharp_convex_corners if convex else cr.sharp_concave_corners).append(loc)
    return cr


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def section_from_object(obj, deflection=0.01):
    """Return SectionData for obj. deflection: chord deflection (mm) used to
    discretise curved edges."""
    if deflection <= 0:
        raise ValueError("deflection must be positive")
    face, label = profile_face(obj)
    origin, x, y, n = _frame(face)
    outer_wire = face.OuterWire
    holes = [w for w in face.Wires if not w.isSame(outer_wire)]
    outer = _discretize(outer_wire, deflection, origin, x, y)
    hole_pts = [_discretize(w, deflection, origin, x, y) for w in holes]
    radii = corner_radii(face, origin, x, y)
    frame = {
        "origin": tuple(origin),
        "x_dir": tuple(x),
        "y_dir": tuple(y),
        "normal": tuple(n),
    }
    return SectionData(outer, hole_pts, radii, frame, label, face)
