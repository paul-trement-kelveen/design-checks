# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Reading FreeCAD solids and faces, and the current selection, for all
the tools (each tool's adapter and fem.py also use FreeCAD for their own
work).

Shape functions import FreeCAD and Part only (console-safe); the
selection functions import FreeCADGui when called.
"""

import FreeCAD as App
import Part


# ---------------------------------------------------------------------------
# Solids and shapes
# ---------------------------------------------------------------------------

def single_solid(obj):
    """Return (solid, label) for a document object, a Part.Shape or a
    (object, sub-element) selection. The shape must hold exactly one solid."""
    label = ""
    shape = None
    if hasattr(obj, "Shape") and not isinstance(obj, Part.Shape):
        shape = obj.Shape
        label = getattr(obj, "Label", "")
    elif isinstance(obj, Part.Shape):
        shape = obj
    if shape is None or shape.isNull():
        raise ValueError("expected a solid, a Part.Shape or a document object with a Shape")
    if len(shape.Solids) != 1:
        raise ValueError("the shape must contain exactly one solid (found %d)"
                         % len(shape.Solids))
    if shape.ShapeType != "Solid":
        shape = shape.Solids[0]
    return shape, label


def object_shape(obj):
    """(shape, label) of a document object or a Part.Shape (label "" for a
    shape). Raises TypeError when the object has no shape."""
    if isinstance(obj, Part.Shape):
        return obj, ""
    label = getattr(obj, "Label", "") or getattr(obj, "Name", "")
    shape = getattr(obj, "Shape", None)
    if shape is None:
        raise TypeError("object %r has no shape" % label)
    return shape, label


def local_shape(obj):
    """Shape of obj in its own coordinates (placement removed), or None."""
    try:
        shape = Part.getShape(obj, "", transform=False)
    except Exception:
        shape = getattr(obj, "Shape", None)
        if shape is not None:
            shape = shape.copy()
            shape.Placement = App.Placement()
    if shape is None or shape.isNull():
        return None
    return shape


def has_solid(obj):
    """True when obj has a non-empty shape holding at least one solid."""
    shape = getattr(obj, "Shape", None)
    try:
        return shape is not None and not shape.isNull() and bool(shape.Solids)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Faces
# ---------------------------------------------------------------------------

def is_planar(face):
    if isinstance(face.Surface, Part.Plane):
        return True
    try:
        return face.findPlane() is not None
    except Exception:
        return False


def face_normal(face):
    """Unit normal of a planar face at the middle of its parameter range."""
    try:
        u0, u1, v0, v1 = face.ParameterRange
        n = face.normalAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
    except Exception:
        n = face.findPlane().Axis
    return App.Vector(n).normalize()


def largest_planar_face(shape):
    """The planar face of largest area of shape, or None."""
    best = None
    for f in shape.Faces:
        if is_planar(f) and (best is None or f.Area > best.Area):
            best = f
    return best


def face_name(shape, ref):
    """Return the "FaceN" name of `ref` in `shape`. `ref` may be an int
    (1-based index), a "FaceN" string or a Part.Face of that shape."""
    n = len(shape.Faces)
    if isinstance(ref, bool):
        raise ValueError("invalid face reference %r" % (ref,))
    if isinstance(ref, int):
        index = ref
    elif isinstance(ref, str):
        text = ref.strip()
        if not text.startswith("Face") or not text[4:].isdigit():
            raise ValueError("invalid face name %r (expected 'Face<N>')" % ref)
        index = int(text[4:])
    elif isinstance(ref, Part.Face):
        for i, f in enumerate(shape.Faces):
            if f.isSame(ref):
                return "Face%d" % (i + 1)
        # Same geometry in a copied shape: match area and centre of mass.
        tol = 1e-6 * max(1.0, shape.BoundBox.DiagonalLength)
        for i, f in enumerate(shape.Faces):
            if abs(f.Area - ref.Area) <= tol * max(1.0, ref.Area) ** 0.5 and \
                    f.CenterOfMass.distanceToPoint(ref.CenterOfMass) <= tol:
                return "Face%d" % (i + 1)
        raise ValueError("face not found in the solid")
    else:
        raise ValueError("invalid face reference %r" % (ref,))
    if not 1 <= index <= n:
        raise ValueError("face index %d out of range 1..%d" % (index, n))
    return "Face%d" % index


def face_by_name(shape, name):
    """The Part.Face of a "FaceN" name."""
    return shape.Faces[int(name[4:]) - 1]


# ---------------------------------------------------------------------------
# Assemblies of solids (one material per solid)
# ---------------------------------------------------------------------------

def assembly(parts):
    """Fuse several one-solid parts into one compound whose solids share
    their contact faces (general fuse), for a conformal mesh. `parts`:
    document objects or Part.Shapes, each holding exactly one solid.

    Returns (shape, labels, solids): `shape` a compound whose "SolidN" is
    the N-th part, `labels` the part labels, `solids` the input solids.
    Parts that overlap (a common volume) are refused: a volume of two
    materials has no meaning."""
    solids, labels = [], []
    for p in parts:
        s, label = single_solid(p)
        solids.append(s)
        labels.append(label)
    if len(solids) == 1:
        return solids[0], labels, solids
    fused, pieces = solids[0].generalFuse(solids[1:])
    out = []
    for i, group in enumerate(pieces):
        found = [g for g in group if g.ShapeType == "Solid"]
        if len(found) != 1:
            raise ValueError("part %d (%s) overlaps another part: the parts must touch "
                             "without a common volume" % (i + 1, labels[i] or "shape"))
        out.append(found[0])
    total = sum(s.Volume for s in solids)
    if abs(sum(s.Volume for s in out) - total) > 1e-6 * total:
        raise ValueError("the parts overlap: they must touch without a common volume")
    return Part.makeCompound(out), labels, solids


def _on_face(face, piece, tol):
    """True when `piece` (a face) lies on `face`: its vertices and its
    centre of mass are on it."""
    pts = [v.Point for v in piece.Vertexes] + [piece.CenterOfMass]
    return all(face.distToShape(Part.Vertex(p))[0] <= tol for p in pts)


def matching_faces(shape, face):
    """"FaceN" names of the faces of `shape` that are `face` or pieces of
    it (a face of an input part may be cut by the general fuse where
    another part touches it). Raises ValueError when none is found."""
    tol = 1e-6 * max(1.0, shape.BoundBox.DiagonalLength)
    names = []
    area = 0.0
    for i, f in enumerate(shape.Faces):
        if f.isSame(face):
            return ["Face%d" % (i + 1)]
        if not f.BoundBox.intersect(face.BoundBox):
            continue
        if f.Area <= face.Area * (1 + 1e-9) + tol and _on_face(face, f, tol):
            names.append("Face%d" % (i + 1))
            area += f.Area
    if not names or abs(area - face.Area) > 1e-6 * max(1.0, face.Area):
        raise ValueError("face not found in the assembly of the parts")
    return names


def assembly_face_names(shape, solids, ref):
    """Names of the faces of the assembly `shape` for a reference: a
    (part index from 0, face) pair, the face being a "FaceN" name, a
    1-based index or a Part.Face of that part; a Part.Face; or a "FaceN"
    name or a 1-based index of the assembly itself."""
    if isinstance(ref, tuple) and len(ref) == 2:
        index, face_ref = ref
        if isinstance(index, bool) or not isinstance(index, int) or \
                not 0 <= index < len(solids):
            raise ValueError("invalid part index %r" % (index,))
        part = solids[index]
        face = face_by_name(part, face_name(part, face_ref))
        return matching_faces(shape, face)
    if isinstance(ref, Part.Face):
        return matching_faces(shape, ref)
    return [face_name(shape, ref)]


# ---------------------------------------------------------------------------
# Selection (GUI)
# ---------------------------------------------------------------------------

def selected_objects():
    """Selected document objects (empty list when none)."""
    import FreeCADGui as Gui
    return list(Gui.Selection.getSelection())


def selected_faces():
    """Return (object, [face names]) of the current selection. All faces
    must belong to one object."""
    import FreeCADGui as Gui
    sel = Gui.Selection.getSelectionEx()
    obj = None
    faces = []
    for s in sel:
        names = [n for n in s.SubElementNames if n.startswith("Face")]
        if not names:
            continue
        if obj is not None and s.Object is not obj:
            raise ValueError("Select faces of a single solid.")
        obj = s.Object
        faces.extend(names)
    if obj is None:
        raise ValueError("Select one or more faces of the solid in the 3D view.")
    return obj, faces


def selected_face_or_object(empty_message):
    """(target, label): the first selected face sub-element if any (label
    "Object.FaceN"), else the first selected object."""
    import FreeCADGui as Gui
    sel = Gui.Selection.getSelectionEx()
    if not sel:
        raise ValueError(empty_message)
    first = sel[0]
    for sub in first.SubObjects:
        if getattr(sub, "ShapeType", "") == "Face":
            return sub, "%s.%s" % (first.Object.Label, first.SubElementNames[0])
    return first.Object, first.Object.Label


def select_object(document_name, object_name):
    """Make one object the selection (ignored when it no longer exists)."""
    import FreeCADGui as Gui
    try:
        obj = App.getDocument(document_name).getObject(object_name)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(obj)
    except Exception:
        pass
