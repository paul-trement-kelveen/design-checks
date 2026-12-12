# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""From a FreeCAD document to the costing engine.

- Cost assignments are custom properties of the objects, in the property
  group "Cost", so they are saved in the FCStd file (see PROPERTIES).
- collect_parts() walks a document or a list of objects, follows
  App::Part, groups, assemblies and App::Link (link arrays included),
  counts the instances, and returns one PartInput per distinct part with
  the measures the costing needs (volume, extruded length, cut length).

Console-safe: imports FreeCAD and Part only (through bridge.py, which reads
the shapes), never FreeCADGui.
"""

from ..bridge import has_solid as _has_solid
from ..bridge import largest_planar_face
from ..bridge import local_shape as _local_shape
from ..core.cost import PartInput

GROUP = "Cost"

# name -> (property type, tooltip)
PROPERTIES = {
    "CostMaterial": ("App::PropertyString",
                     "Material name from the cost data file (made part)"),
    "CostProcesses": ("App::PropertyStringList",
                      "Process names from the cost data file, in order"),
    "CostPurchasedPart": ("App::PropertyString",
                          "Reference of a purchased part from the cost data file "
                          "(instead of a material)"),
    "CostExtrusionLength": ("App::PropertyLength",
                            "Extruded length for per_metre processes; "
                            "0 = largest dimension of the bounding box"),
    "CostCutLength": ("App::PropertyLength",
                      "Cut length for per_cut_metre processes; "
                      "0 = perimeter of the largest planar face, holes included"),
    "CostHours": ("App::PropertyFloat",
                  "Hours per part for per_hour processes; 0 = value of the data file"),
}

_LINK_TYPES = ("App::Link", "App::LinkPython", "App::LinkGroup")
# Properties that reference an object without consuming its shape.
_NON_CONSUMING = {"Group", "AttachmentSupport", "Support", "ExpressionEngine"}


# ---------------------------------------------------------------------------
# Assignment (custom properties)
# ---------------------------------------------------------------------------

def _ensure(obj, name):
    if name not in obj.PropertiesList:
        ptype, tip = PROPERTIES[name]
        obj.addProperty(ptype, name, GROUP, tip)


def assign(obj, material=None, processes=None, purchased=None, extrusion_length=None,
           cut_length=None, hours=None):
    """Record a cost assignment on obj. Arguments left to None are not
    changed. Setting a material clears the purchased part and vice versa.
    Lengths in mm, hours per part; 0 means automatic / data file value."""
    if material and purchased:
        raise ValueError("give a material or a purchased part, not both")
    if material is not None:
        _ensure(obj, "CostMaterial")
        obj.CostMaterial = material
        if material and "CostPurchasedPart" in obj.PropertiesList:
            obj.CostPurchasedPart = ""
    if purchased is not None:
        _ensure(obj, "CostPurchasedPart")
        obj.CostPurchasedPart = purchased
        if purchased and "CostMaterial" in obj.PropertiesList:
            obj.CostMaterial = ""
    if processes is not None:
        if isinstance(processes, str):
            processes = [processes]
        _ensure(obj, "CostProcesses")
        obj.CostProcesses = [str(p) for p in processes]
    for name, value in (("CostExtrusionLength", extrusion_length),
                        ("CostCutLength", cut_length), ("CostHours", hours)):
        if value is not None:
            if value < 0:
                raise ValueError("%s must be >= 0" % name)
            _ensure(obj, name)
            setattr(obj, name, value)
    return read_assignment(obj)


def clear_assignment(obj):
    """Remove every Cost property from obj."""
    for name in PROPERTIES:
        if name in obj.PropertiesList:
            obj.removeProperty(name)


def _length(obj, name):
    v = getattr(obj, name, None)
    if v is None:
        return None
    v = float(getattr(v, "Value", v))
    return v if v > 0 else None


def read_assignment(obj):
    """dict(material, processes, purchased, extrusion_length_mm,
    cut_length_mm, hours); empty strings / None when not set."""
    props = obj.PropertiesList
    hours = float(getattr(obj, "CostHours", 0.0) or 0.0) if "CostHours" in props else 0.0
    return {
        "material": (obj.CostMaterial if "CostMaterial" in props else "").strip(),
        "processes": tuple(p.strip() for p in (obj.CostProcesses if "CostProcesses" in props
                                               else []) if p.strip()),
        "purchased": (obj.CostPurchasedPart if "CostPurchasedPart" in props else "").strip(),
        "extrusion_length_mm": _length(obj, "CostExtrusionLength") if
        "CostExtrusionLength" in props else None,
        "cut_length_mm": _length(obj, "CostCutLength") if "CostCutLength" in props else None,
        "hours": hours if hours > 0 else None,
    }


def _assigned(a):
    return bool(a["material"] or a["purchased"] or a["processes"])


# ---------------------------------------------------------------------------
# Walking the document
# ---------------------------------------------------------------------------

def _full(obj):
    return "%s#%s" % (obj.Document.Name, obj.Name)


def _type(obj):
    return getattr(obj, "TypeId", "")


def _is_link(obj):
    return _type(obj) in _LINK_TYPES


def _is_container(obj):
    if _type(obj) == "PartDesign::Body":
        return False
    try:
        return obj.hasExtension("App::GroupExtension")
    except Exception:
        return hasattr(obj, "Group") and _type(obj) in ("App::Part", "App::DocumentObjectGroup")


def _linked(obj):
    target = getattr(obj, "LinkedObject", None)
    if isinstance(target, tuple):
        target = target[0] if target else None
    return target


def _refers(value, obj_key):
    if value is None:
        return False
    if isinstance(value, (list, tuple)):
        return any(_refers(v, obj_key) for v in value)
    if hasattr(value, "Document") and hasattr(value, "Name"):
        try:
            return _full(value) == obj_key
        except Exception:
            return False
    return False


def _is_draft_clone(obj):
    proxy = getattr(obj, "Proxy", None)
    return getattr(proxy, "Type", "") == "Clone"


def _consumed(obj):
    """True when obj is the input of another shape feature (Base or Tool of a
    boolean, base of an extrusion, base feature of a body...): its shape
    is then counted through that feature. Expressions, attachments, groups,
    links, PartDesign features and non-shape objects (drawings, joints) do
    not consume."""
    key = _full(obj)
    for p in obj.InList:
        if _is_link(p) or _is_container(p) or _type(p) == "App::LinkElement":
            continue
        if _is_draft_clone(p):
            continue  # a clone is a part of its own: its original stays a part
        if _type(p).startswith("PartDesign::") and _type(p) != "PartDesign::Body":
            continue
        try:
            if not p.isDerivedFrom("Part::Feature"):
                continue
        except Exception:
            continue
        for name in p.PropertiesList:
            if name in _NON_CONSUMING:
                continue
            try:
                ptype = p.getTypeIdOfProperty(name)
            except Exception:
                continue
            if "Link" not in ptype or "Hidden" in ptype:
                continue
            try:
                if _refers(getattr(p, name), key):
                    return True
            except Exception:
                continue
    return False


class _Walker:
    def __init__(self, needs=None):
        self.parts = {}      # key -> PartInput, in discovery order
        self._targets = {}   # document name -> set of link target keys
        self.needs = needs   # None: measure everything; else callable(PartInput) -> set

    # -- link targets of a document (master copies, counted through links)
    def _link_targets(self, doc):
        if doc.Name not in self._targets:
            targets, elements = set(), set()
            for o in doc.Objects:
                if _is_link(o):
                    t = _linked(o)
                    if t is not None:
                        targets.add(_full(t))
                    for e in (getattr(o, "ElementList", None) or []):
                        elements.add(_full(e))
            self._targets[doc.Name] = (targets, elements)
        return self._targets[doc.Name]

    def skip(self, obj):
        """Objects not walked when met as a root or a group member."""
        if _type(obj) == "App::LinkElement":
            return True
        targets, elements = self._link_targets(obj.Document)
        key = _full(obj)
        return key in targets or key in elements or _consumed(obj)

    def roots(self, doc):
        out = []
        for o in doc.Objects:
            try:
                parent = o.getParentGroup() or o.getParentGeoFeatureGroup()
            except Exception:
                parent = None
            if parent is not None or self.skip(o):
                continue
            out.append(o)
        return out

    def walk(self, obj, mult, stack=()):
        key = _full(obj)
        if key in stack:
            return  # cyclic links
        stack = stack + (key,)
        a = read_assignment(obj)
        count = 1
        if _is_link(obj):
            n = getattr(obj, "ElementCount", 0) or 0
            count = n if n > 0 else 1
        if _assigned(a):
            shape_of = obj
            if _is_link(obj) and count > 1:
                # A link array: its shape holds every element; one element
                # is measured, the quantity counts the elements.
                elements = getattr(obj, "ElementList", None) or []
                shape_of = _linked(obj) or (elements[0] if elements else obj)
            self.leaf(obj, mult * count, a, shape_of)
            return
        if _is_link(obj):
            target = _linked(obj)
            if target is not None:
                self.walk(target, mult * count, stack)
            else:
                for e in (getattr(obj, "ElementList", None) or []):
                    self.walk(e, mult, stack)
            return
        if _is_container(obj):
            for child in obj.Group:
                if not self.skip(child):
                    self.walk(child, mult, stack)
            return
        if _has_solid(obj):
            self.leaf(obj, mult, a)

    def leaf(self, obj, qty, a, shape_of=None):
        """A costed part: obj carries the assignment, shape_of (default obj)
        the shape of one unit."""
        key = _full(obj)
        if key in self.parts:
            self.parts[key].quantity += qty
            return
        p = PartInput(key=key, label=obj.Label, quantity=qty, material=a["material"],
                      processes=a["processes"], purchased=a["purchased"], hours=a["hours"])
        if a["extrusion_length_mm"] is not None:
            p.extrusion_length_mm = a["extrusion_length_mm"]
            p.extrusion_length_source = "given (CostExtrusionLength)"
        if a["cut_length_mm"] is not None:
            p.cut_length_mm = a["cut_length_mm"]
            p.cut_length_source = "given (CostCutLength)"
        _measure(p, shape_of if shape_of is not None else obj,
                 self.needs(p) if self.needs else None)
        self.parts[key] = p


def _measure(p, obj, needs):
    """Fill volume, extruded length and cut length of p. needs: set of
    'volume', 'extrusion', 'cut', or None for all."""
    shape = _local_shape(obj)
    if shape is None:
        if p.material:
            p.problem = "the object has no shape: the volume cannot be measured"
        return
    if needs is None or "volume" in needs:
        if shape.Solids:
            p.volume_mm3 = sum(s.Volume for s in shape.Solids)
        elif p.material:
            p.problem = "the shape has no solid: the volume cannot be measured"
    if p.extrusion_length_mm is None and (needs is None or "extrusion" in needs):
        bb = shape.BoundBox
        p.extrusion_length_mm = max(bb.XLength, bb.YLength, bb.ZLength)
        p.extrusion_length_source = "largest bounding box dimension"
    if p.cut_length_mm is None and (needs is None or "cut" in needs):
        best = largest_planar_face(shape)
        if best is not None:
            p.cut_length_mm = sum(e.Length for e in best.Edges)
            p.cut_length_source = "perimeter of the largest planar face"


def _needs_from(data):
    """Callable returning the measures a part needs, given the data."""
    def needs(p):
        out = {"volume"}
        for name in p.processes:
            proc = data.processes.get(name)
            if proc is None:
                continue
            if proc.model == "per_metre":
                out.add("extrusion")
            elif proc.model == "per_cut_metre":
                out.add("cut")
        return out
    return needs


def _as_list(document_or_objects):
    if hasattr(document_or_objects, "Objects") and hasattr(document_or_objects, "RootObjects"):
        return None
    if isinstance(document_or_objects, (list, tuple, set)):
        return list(document_or_objects)
    return [document_or_objects]


def collect_parts(document_or_objects, data=None):
    """List of PartInput for a document (its top-level parts and assemblies)
    or for objects (each one with its contents). data: optional CostData,
    used only to skip measures no process needs."""
    w = _Walker(_needs_from(data) if data is not None else None)
    objs = _as_list(document_or_objects)
    if objs is None:
        for o in w.roots(document_or_objects):
            w.walk(o, 1)
    else:
        for o in objs:
            w.walk(o, 1)
    return list(w.parts.values())


def describe_source(document_or_objects):
    objs = _as_list(document_or_objects)
    if objs is None:
        return document_or_objects.Label
    return ", ".join(getattr(o, "Label", str(o)) for o in objs)
