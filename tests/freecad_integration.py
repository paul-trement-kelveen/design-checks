# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Integration test of the five tools in FreeCAD, console only.

Run from the repository root:

    "C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" tests/freecad_integration.py

1. Extrusion: builds with Part a tube with rounded corners and a U channel
   (both extruded, to exercise the end face detection), plus a face and a
   sketch, calls check() and compares with hand-computed values.
2. Wind: builds rectangular cantilever beams, runs check() (Gmsh +
   CalculiX) and compares the tip deflection and the bending stress with
   Euler-Bernoulli beam theory (tolerance 10 %).
3. Thermal (acceptance 10 %, 0.5 % for the free bar), aluminium E = 70 GPa,
   nu = 0.3, alpha = 23e-6 /K:
   - free bar, no fixed face, uniform dT: elongation dL = alpha L dT, and
     no stress from the minimal supports;
   - bar held at both ends, uniform dT: sigma = E alpha dT in the middle
     third. Near the fixed faces the state is not uniaxial: a fixed face
     also blocks the lateral expansion of the bar (thermal alpha dT and
     Poisson), so sigma_y and sigma_z appear there and the von Mises peak at
     the edges of the fixed faces is mesh dependent; it fades within about
     one section depth (Saint-Venant);
   - cantilever plate, faces at +dT/2 and -dT/2: linear temperature
     through the thickness, curvature alpha dT / h, tip deflection
     kappa L^2 / 2;
   - bi-metal cantilever (aluminium under steel, bonded): Timoshenko's
     curvature, tip deflection kappa L^2 / 2.
4. Torsion: solid circular shaft (theta = T L / (G J), tau = T r / J,
   acceptance 10 %), thin closed rectangular tube (Bredt: twist, and shear
   stress in the middle of the long walls; acceptance 5 % on the twist,
   10 % on the stress, with few elements across the 1.5 mm wall), and a longer,
   thicker tube slit along its length, which must be at least 5 times more
   flexible than the same tube closed (Bredt); no theory is asserted for
   the open tube: both ends are held against warping.
5. Cost: builds an App::Part holding an extruded bar (rotated), a sheet
   with a hole, 4 screws as App::Link instances (one plain link and one
   link array of 3) and an unassigned spacer; assigns materials, processes
   and the purchased part; estimates; compares masses and costs with
   hand-computed values; saves the FCStd file, reopens it and checks that
   the assignments persisted. Prices are arbitrary test values, not real
   prices.

Prints "INTEGRATION OK" or raises; exits with os._exit(code). Never
imports FreeCADGui or Qt widgets. The environment variable
DESIGN_CHECKS_SECTIONS (comma separated: extrusion, wind, thermal, torsion,
cost) runs some sections only; the last line then names them.
"""

import math
import os
import shutil
import sys
import traceback

TOLERANCE = 0.10  # relative, default of close_rel (each gap below passes its own)
# closed thin-walled tube against Bredt: the formula itself is about 3 % off at
# t / b = 0.0375 (the gap halves with the wall, see README)
BREDT_TOLERANCE = 0.05

COST_DATA = {
    "format_version": 1,
    "note": "test values, not real prices",
    "currency": "EUR",
    "default_batch_size": 50,
    "materials": [
        {"name": "Aluminium", "density_kg_m3": 2700, "price_per_kg": 2.0, "scrap_rate": 0.1},
        {"name": "Steel", "density_kg_m3": 7850, "price_per_kg": 1.0, "scrap_rate": 0.2},
    ],
    "processes": [
        {"name": "Extrusion", "model": "per_metre", "rate": 1.0, "setup_cost": 100.0},
        {"name": "Coating", "model": "per_kg", "rate": 3.0},
        {"name": "Laser", "model": "per_cut_metre", "rate": 2.0, "setup_cost": 10.0},
        {"name": "Bending", "model": "per_hour", "rate": 10.0, "hours": 0.2},
        {"name": "Fitting", "model": "per_part", "rate": 0.5},
    ],
    "purchased_parts": [
        {"reference": "SCREW", "mass_kg": 0.01,
         "price_breaks": [{"min_quantity": 1, "unit_price": 1.0},
                          {"min_quantity": 100, "unit_price": 0.5},
                          {"min_quantity": 1000, "unit_price": 0.2}]},
    ],
}


def _repo_root():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        return os.path.dirname(here)
    except NameError:
        return os.getcwd()


def _setup_path():
    import freecad  # FreeCAD's namespace package
    ns = os.path.join(_repo_root(), "freecad")
    # the repository first: an installed copy in the user's Mod folder must not be the one tested
    while ns in list(freecad.__path__):
        freecad.__path__.remove(ns)
    freecad.__path__.insert(0, ns)
    # FreeCAD may have imported an installed copy at startup: forget it
    for name in [m for m in sys.modules
                 if m == "freecad.design_checks" or m.startswith("freecad.design_checks.")]:
        del sys.modules[name]
    import freecad.design_checks as dc
    where = os.path.dirname(os.path.abspath(dc.__file__))
    if os.path.normcase(where) != os.path.normcase(os.path.join(ns, "design_checks")):
        raise AssertionError("testing %s, not the repository" % where)
    print("Testing %s" % where)


def close(name, got, want, tol=1e-9):
    if got is None or abs(got - want) > tol:
        raise AssertionError("%s: got %r, expected %r (tolerance %g)" % (name, got, want, tol))
    print("  %-44s %12.6f  expected %12.6f" % (name, got, want))


def close_rel(name, got, want, tol=TOLERANCE):
    gap = (got - want) / want
    print("  %-44s %10.4f  theory %10.4f  gap %+6.2f %%" % (name, got, want, 100 * gap))
    if abs(gap) > tol:
        raise AssertionError("%s: got %r, expected %r (relative tolerance %g)"
                             % (name, got, want, tol))
    return gap


def equal(name, got, want):
    if got != want:
        raise AssertionError("%s: got %r, expected %r" % (name, got, want))
    print("  %-44s %12s  expected %12s" % (name, got, want))


# ===========================================================================
# Extrusion
# ===========================================================================

def rounded_rect_wire(w, h, r, x0=0.0, y0=0.0):
    import FreeCAD as App
    import Part
    V = App.Vector
    Z = V(0, 0, 1)
    c = [(x0 + w - r, y0 + r, 270), (x0 + w - r, y0 + h - r, 0),
         (x0 + r, y0 + h - r, 90), (x0 + r, y0 + r, 180)]
    edges = []
    for k, (cx, cy, a0) in enumerate(c):
        edges.append(Part.makeCircle(r, V(cx, cy, 0), Z, a0, a0 + 90))
        nx, ny, na = c[(k + 1) % 4]
        a1 = math.radians(a0 + 90)
        p = V(cx + r * math.cos(a1), cy + r * math.sin(a1), 0)
        a2 = math.radians(na)
        q = V(nx + r * math.cos(a2), ny + r * math.sin(a2), 0)
        edges.append(Part.LineSegment(p, q).toShape())
    return Part.Wire(Part.__sortEdges__(edges))


def extrusion_rounded_tube():
    import FreeCAD as App
    import Part
    from freecad.design_checks.extrusion import check
    print("Tube 40 x 20, wall 2, outer R3 / inner R1, extruded 1000 mm:")
    outer = rounded_rect_wire(40, 20, 3.0)
    inner = rounded_rect_wire(36, 16, 1.0, 2, 2)
    face = Part.makeFace([outer, inner], "Part::FaceMakerBullseye")
    solid = face.extrude(App.Vector(0, 0, 1000))
    r = check(solid)
    m = r.measures
    area = (800 - (4 - math.pi) * 9) - (576 - (4 - math.pi) * 1)
    close("area (mm2)", m["area"].value, area, 0.26)
    perim = (120 - 8 * 3 + 2 * math.pi * 3) + (104 - 8 * 1 + 2 * math.pi * 1)
    close("perimeter (mm)", m["perimeter"].value, perim, 0.05)
    close("mass per metre (kg/m)", m["mass_per_length"].value, area * 1e-6 * 2700, 1e-3)
    close("bar mass 6 m (kg)", m["bar_mass"].value, area * 1e-6 * 2700 * 6, 5e-3)
    ccd = 2 * (math.hypot(17, 7) + 3)
    close("circumscribing diameter (mm)", m["ccd"].value, ccd, 0.03)
    equal("cavities", int(m["cavities"].value), 1)
    equal("classification", r.classification, "hollow")
    close("min wall (mm)", m["min_wall"].value, 2.0, 0.02)
    close("max wall (mm)", m["max_wall"].value, 2.0, 0.02)
    cr = r.corner_radii
    close("min concave radius (mm)", cr.min_concave_radius_mm, 1.0, 1e-9)
    close("min convex radius (mm)", cr.min_convex_radius_mm, 3.0, 1e-9)
    # Default limits: CCD 42.77 on the hollow curve, 1.29 + 0.26 x 2.77 / 11.
    c = r.check_named("Minimum wall")
    close("min wall limit, hollow curve (mm)", c.limit, 1.29 + 0.26 * (ccd - 40) / 11, 0.002)
    equal("min wall status", c.status, "ok")
    equal("inside radius status (R1 >= 0.381)",
          r.check_named("Min inside (concave) corner radius").status, "ok")
    equal("outside radius status (R3 >= 0.508)",
          r.check_named("Min outside (convex) corner radius").status, "ok")
    equal("sharp concave corners", len(cr.sharp_concave_corners), 0)
    equal("sharp convex corners", len(cr.sharp_convex_corners), 0)
    # The end face lies in z = 0 or z = 1000, its normal along z.
    n = r.frame["normal"]
    close("frame normal |z|", abs(n[2]), 1.0, 1e-9)
    x, y, z = r.to_global(m["min_wall"].location)
    if not (-0.1 <= x <= 40.1 and -0.1 <= y <= 20.1):
        raise AssertionError("min wall location off the section: %r" % ((x, y, z),))
    return r


def extrusion_u_channel():
    import FreeCAD as App
    import Part
    from freecad.design_checks.extrusion import check
    print("U 40 x 30, wall 3, extruded 500 mm along x, placed off origin:")
    pts = [(0, 0), (40, 0), (40, 30), (37, 30), (37, 3), (3, 3), (3, 30), (0, 30)]
    # Profile in the YZ plane, extruded along X.
    poly = Part.makePolygon([App.Vector(5, y + 10, z - 4) for y, z in pts + [pts[0]]])
    face = Part.Face(poly)
    solid = face.extrude(App.Vector(500, 0, 0))
    r = check(solid)
    m = r.measures
    close("area (mm2)", m["area"].value, 1200 - 918, 1e-6)
    close("perimeter (mm)", m["perimeter"].value, 194, 1e-6)
    close("circumscribing diameter (mm)", m["ccd"].value, 50, 1e-6)
    equal("cavities", int(m["cavities"].value), 0)
    close("min wall (mm)", m["min_wall"].value, 3.0, 1e-6)
    close("max wall (mm)", m["max_wall"].value, 3.0, 1e-6)
    equal("open pockets", len(r.pockets), 1)
    p = r.pockets[0]
    close("pocket area (mm2)", p.area_mm2, 918, 1e-6)
    close("pocket mouth (mm)", p.mouth_mm, 34, 1e-6)
    close("pocket narrowest opening (mm)", p.gap_mm, 34, 1e-6)
    close("pocket depth (mm)", p.depth_mm, 27, 1e-6)
    close("aspect ratio", p.aspect_ratio, 918 / 34.0 ** 2, 1e-9)
    equal("classification (default limits)", r.classification, "solid")
    cr = r.corner_radii
    equal("sharp convex corners", len(cr.sharp_convex_corners), 6)
    equal("sharp concave corners", len(cr.sharp_concave_corners), 2)
    equal("min concave radius (no arc)", cr.min_concave_radius_mm, None)
    c = r.check_named("Min inside (concave) corner radius")
    close("inside radius check value", c.value, 0.0, 0)
    equal("inside radius status (sharp)", c.status, "warning")
    close("frame normal |x|", abs(r.frame["normal"][0]), 1.0, 1e-9)
    # A sharp concave corner maps back to (5, 13, -1) or (5, 47, -1).
    gx, gy, gz = r.to_global(cr.sharp_concave_corners[0])
    if not (abs(gx - 5) < 1e-6 and abs(gz + 1) < 1e-6 and min(abs(gy - 13), abs(gy - 47)) < 1e-6):
        raise AssertionError("concave corner maps to %r" % ((gx, gy, gz),))
    print("  concave corner back in 3D           (%g, %g, %g)" % (gx, gy, gz))

    # Same U given directly as a face: empty limits, other alloys.
    from freecad.design_checks.extrusion import Limits
    r2 = check(face, limits=Limits())
    equal("classification (empty limits)", r2.classification, "undetermined")
    equal("statuses (empty limits)", {c.status for c in r2.checks}, {"info"})
    r3 = check(face, alloy="6082")
    close("min wall limit x 1.25 (6082)", r3.check_named("Minimum wall").limit,
          1.25 * r.check_named("Minimum wall").limit, 1e-9)
    try:
        check(face, alloy="7075")
    except ValueError as exc:
        print("  unknown alloy rejected                %s" % exc)
    else:
        raise AssertionError("alloy 7075 accepted")


def extrusion_sketch():
    import FreeCAD as App
    import Part
    from freecad.design_checks.extrusion import check
    print("Sketch: rectangular tube 40 x 20, wall 2:")
    doc = App.newDocument("DesignChecksExtrusion")
    try:
        sk = doc.addObject("Sketcher::SketchObject", "Profile")
        V = App.Vector
        for ring in ([(0, 0), (40, 0), (40, 20), (0, 20)], [(2, 2), (38, 2), (38, 18), (2, 18)]):
            for i in range(4):
                a, b = ring[i], ring[(i + 1) % 4]
                sk.addGeometry(Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)), False)
        doc.recompute()
        r = check(sk)
        m = r.measures
        close("area (mm2)", m["area"].value, 224, 1e-6)
        equal("cavities", int(m["cavities"].value), 1)
        close("min wall (mm)", m["min_wall"].value, 2.0, 1e-6)
        equal("source label", r.source, "Profile")
    finally:
        App.closeDocument(doc.Name)


# ===========================================================================
# Wind
# ===========================================================================

def beam(length, width, height):
    """Box along x from 0 to length; Face1 is the end at x = 0 (fixed),
    Face6 the top face (normal +z)."""
    import FreeCAD as App
    import Part
    shape = Part.makeBox(length, width, height)
    f1, f6 = shape.Faces[0], shape.Faces[5]
    assert abs(f1.CenterOfMass.x) < 1e-9 and f1.normalAt(0, 0).x < -0.99
    assert abs(f6.CenterOfMass.z - height) < 1e-9 and f6.normalAt(0, 0).z > 0.99
    assert App.Vector(f6.normalAt(0, 0)).z > 0
    return shape


def wind_pressure_cantilever(gaps):
    from freecad.design_checks.wind import Limits, Material, check, peak_velocity_pressure
    L, b, h = 500.0, 50.0, 20.0
    mat = Material("test aluminium", 70000.0, 0.3, 2700.0, 150.0, "test")
    p = 10000.0                      # Pa = 0.01 N/mm2
    q = p * 1e-6 * b                 # N/mm along the beam
    I = b * h ** 3 / 12.0            # mm4
    W = b * h ** 2 / 6.0             # mm3
    E = mat.youngs_modulus_mpa
    print("Cantilever %g x %g x %g mm, uniform pressure %g Pa on the top face:" % (L, b, h, p))
    r = check(beam(L, b, h), ["Face1"], "Face6", p, mat,
              limits=Limits(span_mm=L, deflection_ratio=200.0))
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res.node_count, res.element_count, res.mesh_size_mm))
    # Tip deflection q L^4 / (8 E I) (shear deflection < 0.2 % here).
    gaps["pressure deflection"] = close_rel(
        "tip deflection (mm)", res.max_displacement_mm, q * L ** 4 / (8 * E * I), 0.02)
    if not res.max_displacement_vector[2] < 0:
        raise AssertionError("positive pressure on the top face must push the beam down")
    print("  tip moves down (uz = %.4f mm)" % res.max_displacement_vector[2])
    # Bending stress q (L - x)^2 / 2 / W at the section of the reported
    # maximum away from the fixed face.
    x = res.away_von_mises_at[0]
    gaps["pressure stress"] = close_rel(
        "stress away from fixed face (MPa) at x=%.0f" % x, res.away_von_mises_mpa,
        q * (L - x) ** 2 / 2.0 / W, 0.02)
    peak_gap = res.max_von_mises_mpa / (q * L ** 2 / 2.0 / W) - 1.0
    print("  %-44s %10.4f  root theory %8.4f  gap %+6.2f %% (mesh dependent)"
          % ("peak von Mises (MPa)", res.max_von_mises_mpa, q * L ** 2 / 2.0 / W,
             100 * peak_gap))
    gaps["peak stress (root)"] = peak_gap
    close_rel("resultant of the pressure (N)", res.pressure_force_n, q * L, 1e-9)
    equal("deflection limit L/200 (mm)", r.check_named("Max deflection").limit, 2.5)
    equal("stress limit fy/gamma_M (MPa)", r.check_named("Max von Mises stress").limit, 150.0)
    equal("overall status", r.status, "ok")

    # Same beam, suction from a WindPressure: the beam must go up, and with
    # a tight deflection limit (L/5000) the verdict must fail.
    wind = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", cp_net=-1.0)
    r2 = check(beam(L, b, h), [1], 6, wind, "6060",
               limits=Limits(span_mm=L, deflection_ratio=5000.0))
    up = r2.results.max_displacement_vector[2]
    if not up > 0:
        raise AssertionError("suction must lift the beam")
    expected = abs(wind.net_pressure) * 1e-6 * b * L ** 4 / (8 * E * I)
    close_rel("suction tip deflection (mm)", r2.results.max_displacement_mm, expected, 0.02)
    equal("suction verdict with L/5000", r2.check_named("Max deflection").status, "fail")
    print("")
    print(r2.to_text())
    print("")


def wind_self_weight(gaps):
    from freecad.design_checks.wind import Limits, Material, check
    from freecad.design_checks.wind.fea import GRAVITY
    L, b, h = 1000.0, 50.0, 20.0
    mat = Material("test aluminium", 70000.0, 0.3, 2700.0, 150.0, "test")
    q = mat.density_kg_m3 * (b * h * 1e-6) * GRAVITY * 1e-3   # N/mm
    I = b * h ** 3 / 12.0
    W = b * h ** 2 / 6.0
    E = mat.youngs_modulus_mpa
    print("Cantilever %g x %g x %g mm, self weight only (q = %.5f N/mm):" % (L, b, h, q))
    r = check(beam(L, b, h), ["Face1"], None, 0.0, mat, limits=Limits(),
              self_weight=True)
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res.node_count, res.element_count, res.mesh_size_mm))
    close_rel("self weight (N)", res.self_weight_n, q * L, 1e-9)
    gaps["self weight deflection"] = close_rel(
        "tip deflection (mm)", res.max_displacement_mm, q * L ** 4 / (8 * E * I), 0.015)
    x = res.away_von_mises_at[0]
    gaps["self weight stress"] = close_rel(
        "stress away from fixed face (MPa) at x=%.0f" % x, res.away_von_mises_mpa,
        q * (L - x) ** 2 / 2.0 / W, 0.015)
    equal("deflection status without span", r.check_named("Max deflection").status, "info")


def wind_errors():
    from freecad.design_checks.wind import check
    print("Input errors:")
    for args, what in (((["Face6"], "Face6", 1000.0), "loaded face also fixed"),
                       (([], "Face6", 1000.0), "no fixed face"),
                       ((["Face1"], "Face9", 1000.0), "face index out of range"),
                       ((["Face1"], "Face6", 0.0), "no load")):
        try:
            check(beam(100, 10, 10), *args, "6060")
        except ValueError as exc:
            print("  %-30s rejected: %s" % (what, exc))
        else:
            raise AssertionError("%s accepted" % what)


# ===========================================================================
# Thermal
# ===========================================================================
#
# Acceptance: about twice the gap measured on FreeCAD 1.0, 1.1 and 26.3
# (5 % for gaps near 2.5 %), and 0.5 % for the free expansion of a bar,
# exact up to the solver precision.

def _alu():
    from freecad.design_checks.thermal import Material
    return Material("test aluminium", 70000.0, 0.3, 2700.0, 150.0, "test",
                    thermal_expansion_per_k=23e-6, thermal_conductivity_w_mk=200.0)


def _steel():
    from freecad.design_checks.thermal import Material
    return Material("test steel", 210000.0, 0.3, 7850.0, 235.0, "test",
                    thermal_expansion_per_k=12e-6, thermal_conductivity_w_mk=50.0)


def face_where(shape, test):
    """"FaceN" of the single face of shape whose centre of mass passes test."""
    found = ["Face%d" % (i + 1) for i, f in enumerate(shape.Faces) if test(f.CenterOfMass)]
    if len(found) != 1:
        raise AssertionError("expected one face, found %r" % found)
    return found[0]


def _nodal(report):
    """(points, von Mises, displacement vectors) of a report kept with its
    FEM document."""
    from freecad.design_checks.fem import Nodal
    doc = report.document
    result = [o for o in doc.Objects if o.isDerivedFrom("Fem::FemResultObject")][0]
    mesh = [o for o in doc.Objects if o.isDerivedFrom("Fem::FemMeshObject")][0].FemMesh
    n = Nodal(mesh, result)
    return n.points, n.von_mises, n.vectors


def _close_kept(report):
    import FreeCAD as App
    try:
        App.closeDocument(report.document.Name)
    except Exception:
        pass


def thermal_free_bar(gaps):
    from freecad.design_checks.thermal import check, free_elongation
    L, b, h, dT = 200.0, 20.0, 10.0, 50.0
    mat = _alu()
    print("Free bar %g x %g x %g mm, uniform dT = %g K, no fixed face:" % (L, b, h, dT))
    r = check(beam(L, b, h), [], mat, 20.0, final_temperature_c=20.0 + dT)
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res.node_count, res.element_count, res.mesh_size_mm))
    for line in res.supports:
        print("  support: " + line)
    want = free_elongation(23e-6, L, dT)
    gaps["free bar dL"] = close_rel("elongation along x (mm)",
                                    r.check_named("Max elongation (x)").value, want, 0.005)
    # rigid motion removed: dL from the centre, alpha dT times the half diagonal
    half_diag = math.sqrt((L / 2) ** 2 + (b / 2) ** 2 + (h / 2) ** 2)
    close_rel("max displacement from the centre (mm)", res.max_displacement_mm,
              23e-6 * dT * half_diag, 0.01)
    s_ref = 70000.0 * 23e-6 * dT
    print("  %-44s %10.4f  (E alpha dT = %.1f MPa: the supports add no stress)"
          % ("max von Mises (MPa)", res.max_von_mises_mpa, s_ref))
    if res.max_von_mises_mpa > 0.01 * s_ref:
        raise AssertionError("minimal supports created stress")
    equal("overall status", r.status, "ok")


def thermal_free_round_bar(gaps):
    """A full cylinder has only 2 vertices: the minimal supports are taken
    on mesh nodes."""
    import Part
    from freecad.design_checks.thermal import check, free_elongation
    d, L, dT = 20.0, 200.0, 50.0
    print("Free round bar d = %g mm, L = %g mm, uniform dT = %g K, no fixed face:"
          % (d, L, dT))
    r = check(Part.makeCylinder(d / 2, L), [], _alu(), 20.0, final_temperature_c=20.0 + dT,
              mesh_size_mm=6.0)
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res.node_count, res.element_count, res.mesh_size_mm))
    for line in res.supports:
        print("  support: " + line)
    gaps["free round bar dL"] = close_rel(
        "elongation along z (mm)", r.check_named("Max elongation (z)").value,
        free_elongation(23e-6, L, dT), 0.005)
    if res.max_von_mises_mpa > 0.01 * 70000.0 * 23e-6 * dT:
        raise AssertionError("minimal supports created stress")
    equal("overall status", r.status, "ok")


def thermal_held_bar(gaps):
    from freecad.design_checks.thermal import check, restrained_stress
    L, b, h, dT = 200.0, 20.0, 10.0, 50.0
    mat = _alu()
    print("Bar %g x %g x %g mm held at both ends, uniform dT = %g K:" % (L, b, h, dT))
    shape = beam(L, b, h)
    ends = [face_where(shape, lambda c: abs(c.x) < 1e-9),
            face_where(shape, lambda c: abs(c.x - L) < 1e-9)]
    r = check(shape, ends, mat, 20.0, final_temperature_c=20.0 + dT, keep_document=True)
    try:
        res = r.results
        print("  mesh: %d nodes, %d elements, size %g mm"
              % (res.node_count, res.element_count, res.mesh_size_mm))
        points, vm, _vec = _nodal(r)
        mid = [s for p, s in zip(points, vm) if abs(p[0] - L / 2) <= L / 6]
        want = abs(restrained_stress(70000.0, 23e-6, dT))
        gaps["held bar stress"] = close_rel(
            "mean von Mises, middle third (MPa)", sum(mid) / len(mid), want, 0.05)
        print("  %-44s %10.4f  (peak at a fixed face edge: triaxial, mesh dependent)"
              % ("peak von Mises (MPa)", res.max_von_mises_mpa))
        print("  %-44s %10.4f  displacement of the middle, theory 0"
              % ("max displacement (mm)", res.max_displacement_mm))
        # Fixed faces: the verdict is the stress away from them (91 MPa, ok);
        # the peak next to the ideal fixed faces alone is a warning.
        away = r.check_named("Max von Mises away from fixed faces")
        print("  %-44s %10.4f" % ("von Mises away from the fixed faces (MPa)", away.value))
        equal("away stress verdict (fy 150 MPa)", away.status,
              "ok" if away.value <= 150.0 else "fail")
        equal("peak stress status", r.check_named("Max von Mises stress").status,
              "warning" if res.max_von_mises_mpa > 150.0 >= away.value else "?")
        equal("overall status", r.status, "warning")
    finally:
        _close_kept(r)


def thermal_gradient_plate(gaps):
    from freecad.design_checks.thermal import Limits, cantilever_deflection, check, \
        gradient_curvature
    L, b, h, dT = 200.0, 20.0, 4.0, 20.0
    mat = _alu()
    print("Cantilever plate %g x %g x %g mm, top face +%g K, bottom face -%g K:"
          % (L, b, h, dT / 2, dT / 2))
    shape = beam(L, b, h)
    top = face_where(shape, lambda c: abs(c.z - h) < 1e-9)
    bottom = face_where(shape, lambda c: abs(c.z) < 1e-9)
    r = check(shape, ["Face1"], mat, 20.0,
              face_temperatures=[(top, 20.0 + dT / 2), (bottom, 20.0 - dT / 2)],
              limits=Limits(span_mm=L, deflection_ratio=200.0), mesh_size_mm=5.0)
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res.node_count, res.element_count, res.mesh_size_mm))
    close("lowest node temperature (degC)", res.temperature_min_c, 20.0 - dT / 2, 1e-6)
    close("highest node temperature (degC)", res.temperature_max_c, 20.0 + dT / 2, 1e-6)
    kappa = gradient_curvature(23e-6, dT, h)
    gaps["gradient deflection"] = close_rel(
        "bending deflection (mm)", r.check_named("Bending deflection").value,
        cantilever_deflection(kappa, L), 0.05)
    if not res.bending_at[0] > 0.9 * L:
        raise AssertionError("largest deflection not at the tip: %r" % (res.bending_at,))
    up = res.max_displacement_vector[2]
    if not up < 0:
        raise AssertionError("a hotter top face must bend the plate down")
    print("  tip moves down (uz = %.4f mm), towards the cold face" % up)
    print("  %-44s %10.4f  (a free plate has none; here the clamp holds the root)"
          % ("von Mises away from the clamp (MPa)", res.away_von_mises_mpa))


def thermal_bimetal(gaps):
    from freecad.design_checks.thermal import bimetal_curvature, cantilever_deflection, check
    import FreeCAD as App
    import Part
    L, b, t, dT = 200.0, 20.0, 2.0, 50.0
    print("Bi-metal cantilever %g x %g mm, aluminium %g mm under steel %g mm, dT = %g K:"
          % (L, b, t, t, dT))
    alu = Part.makeBox(L, b, t)
    steel = Part.makeBox(L, b, t, App.Vector(0, 0, t))
    fixed = [(0, face_where(alu, lambda c: abs(c.x) < 1e-9)),
             (1, face_where(steel, lambda c: abs(c.x) < 1e-9))]
    r = check([alu, steel], fixed, [_alu(), _steel()], 20.0, final_temperature_c=20.0 + dT,
              mesh_size_mm=5.0)
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm, %d solids"
          % (res.node_count, res.element_count, res.mesh_size_mm, res.solid_count))
    # Timoshenko: layer 1 = steel (expands less), layer 2 = aluminium.
    kappa = bimetal_curvature(12e-6, 23e-6, 210000.0, 70000.0, t, t, dT)
    uz = res.max_displacement_vector[2]
    gaps["bimetal deflection"] = close_rel("tip deflection uz (mm)", uz,
                                           cantilever_deflection(kappa, L), 0.05)
    print("  tip moves up, towards the steel (less expansion)")
    equal("materials in the report", [m.name for m in r.materials],
          ["test aluminium", "test steel"])


def thermal_errors():
    from freecad.design_checks.thermal import Material, check
    print("Input errors:")
    no_alpha = Material("no alpha", 70000.0, 0.3, 2700.0, 150.0)
    import FreeCAD as App
    import Part
    for args, kwargs, what in (
            ((["Face1"], _alu(), 20.0), {}, "no temperature"),
            ((["Face1"], _alu(), 20.0), {"final_temperature_c": 50.0,
                                         "face_temperatures": [("Face6", 30.0)]}, "both cases"),
            ((["Face1"], no_alpha, 20.0), {"final_temperature_c": 50.0}, "no thermal values"),
            ((["Face1"], _alu(), 20.0), {"face_temperatures": [("Face6", 30.0),
                                                                ("Face6", 10.0)]},
             "two temperatures on a face")):
        try:
            check(beam(100, 10, 10), *args, **kwargs)
        except ValueError as exc:
            print("  %-30s rejected: %s" % (what, exc))
        else:
            raise AssertionError("%s accepted" % what)
    try:
        check([Part.makeBox(10, 10, 10), Part.makeBox(10, 10, 10, App.Vector(5, 0, 0))], [],
              _alu(), 20.0, final_temperature_c=50.0)
    except ValueError as exc:
        print("  %-30s rejected: %s" % ("overlapping parts", exc))
    else:
        raise AssertionError("overlapping parts accepted")


# ===========================================================================
# Torsion
# ===========================================================================
#
# Acceptance: about twice the gap measured on FreeCAD 1.0, 1.1 and 26.3
# (0.5 % for the exact shaft twist); the open (slit) tube must be at least
# 5 times more flexible than the closed one.

def torsion_shaft(gaps):
    import Part
    from freecad.design_checks.torsion import (Material, check, circular_polar_moment,
                                               circular_shear_stress, shear_modulus, twist)
    d, L, T = 20.0, 100.0, 100.0          # mm, mm, N.m
    mat = Material("test steel", 210000.0, 0.3, 7850.0, 235.0, "test")
    print("Solid circular shaft d = %g mm, L = %g mm, torque %g N.m:" % (d, L, T))
    shape = Part.makeCylinder(d / 2, L)
    bottom = face_where(shape, lambda c: abs(c.z) < 1e-9)
    top = face_where(shape, lambda c: abs(c.z - L) < 1e-9)
    r = check(shape, [bottom], top, T, mat, mesh_size_mm=4.0)
    res = r.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res.node_count, res.element_count, res.mesh_size_mm))
    G = shear_modulus(210000.0, 0.3)
    J = circular_polar_moment(d)
    theta = twist(T * 1000.0, L, G, J)
    gaps["shaft twist"] = close_rel("twist angle (deg)", res.twist_deg, math.degrees(theta),
                                    0.005)
    close_rel("twist per metre (deg/m)", res.twist_deg_per_m,
              math.degrees(theta) / (L / 1000.0), 0.005)
    gaps["shaft shear stress"] = close_rel(
        "shear stress away from the ends (MPa)",
        r.check_named("Shear stress (von Mises / sqrt 3)").value,
        circular_shear_stress(T * 1000.0, d / 2, J), 0.04)
    close_rel("torsional stiffness (N.m/rad)", res.stiffness_nm_per_rad,
              G * J / L / 1000.0, 0.005)
    if not res.twist_rad > 0:
        raise AssertionError("a positive torque must turn the face positively")
    equal("overall status", r.status, "ok")
    print("")
    print(r.to_text())
    print("")


def _tube(b, h, t, L, slit=None):
    import FreeCAD as App
    import Part
    shape = Part.makeBox(b, h, L).cut(Part.makeBox(b - 2 * t, h - 2 * t, L,
                                                   App.Vector(t, t, 0)))
    if slit:
        shape = shape.cut(Part.makeBox(slit, 2 * t, L, App.Vector((b - slit) / 2, -t / 2, 0)))
    solids = shape.Solids
    assert len(solids) == 1
    return solids[0]


def torsion_tubes(gaps):
    from freecad.design_checks.torsion import (Material, bredt_rectangular, bredt_shear_stress,
                                               check, open_thin_walled_constant,
                                               shear_modulus, twist)
    # Closed tube: thin wall (t / b = 0.0375), short (no end effect was
    # found: doubling L does not change the gap), mesh 6 mm (converged to
    # about 0.4 point). The gap left is the thin-wall formula itself: it
    # halves with the wall thickness (see README).
    b, h, t, L, size = 40.0, 30.0, 1.5, 100.0, 6.0
    mat = Material("test aluminium", 70000.0, 0.3, 2700.0, 150.0, "test")
    G = shear_modulus(70000.0, 0.3)
    print("Closed rectangular tube %g x %g x %g mm, L = %g mm, torque 50 N.m:" % (b, h, t, L))
    tube = _tube(b, h, t, L)
    ends = (face_where(tube, lambda c: abs(c.z) < 1e-9),
            face_where(tube, lambda c: abs(c.z - L) < 1e-9))
    r = check(tube, [ends[0]], ends[1], 50.0, mat, mesh_size_mm=size, keep_document=True)
    try:
        res = r.results
        print("  mesh: %d nodes, %d elements, size %g mm"
              % (res.node_count, res.element_count, res.mesh_size_mm))
        J, Am = bredt_rectangular(b, h, t)
        theta = twist(50e3, L, G, J)
        gaps["Bredt twist"] = close_rel("twist angle (deg)", res.twist_deg, math.degrees(theta),
                                        tol=BREDT_TOLERANCE)
        points, vm, _v = _nodal(r)
        # middle of the long walls (y = 0 and y = h), middle of the length
        sample = [s for p, s in zip(points, vm)
                  if abs(p[2] - L / 2) <= 2 * size and abs(p[0] - b / 2) <= 8.0
                  and (p[1] <= t + 1e-6 or p[1] >= h - t - 1e-6)]
        tau = sum(sample) / len(sample) / math.sqrt(3.0)
        gaps["Bredt shear stress"] = close_rel(
            "shear stress, middle of the long walls (MPa)", tau,
            bredt_shear_stress(50e3, Am, t))   # 10 %: few elements across the wall
    finally:
        _close_kept(r)

    # Open section: long tube with a 3 mm wall, so that the warping held at
    # both ends does not hide the loss of the closed cell; compared with the
    # Bredt stiffness of the same tube closed.
    t, L, size = 3.0, 300.0, 10.0
    k_closed = G * bredt_rectangular(b, h, t)[0] / L / 1000.0
    print("Tube %g x %g x %g mm, L = %g mm, slit along its length (open section, 1 mm slit), "
          "torque 5 N.m:" % (b, h, t, L))
    slit = _tube(b, h, t, L, slit=1.0)
    ends = (face_where(slit, lambda c: abs(c.z) < 1e-9),
            face_where(slit, lambda c: abs(c.z - L) < 1e-9))
    r2 = check(slit, [ends[0]], ends[1], 5.0, mat, mesh_size_mm=size)
    res2 = r2.results
    print("  mesh: %d nodes, %d elements, size %g mm"
          % (res2.node_count, res2.element_count, res2.mesh_size_mm))
    k_open = res2.stiffness_nm_per_rad
    s = 2.0 * ((b - t) + (h - t)) - 1.0
    k_sv = G * open_thin_walled_constant(s, t) / L / 1000.0
    print("  %-44s %10.2f  closed (Bredt) %10.2f  ratio %.1f"
          % ("torsional stiffness, open (N.m/rad)", k_open, k_closed, k_closed / k_open))
    print("  %-44s %10.2f  (free warping; both ends here are held against warping)"
          % ("Saint-Venant open section G.J/L (N.m/rad)", k_sv))
    gaps["open / closed stiffness"] = k_open / k_closed
    if not k_closed > 5.0 * k_open:
        raise AssertionError("the slit tube is not clearly more flexible than the closed one")
    if not k_open > k_sv:
        raise AssertionError("restrained warping must stiffen the open tube")


def torsion_errors():
    from freecad.design_checks.torsion import check
    print("Input errors:")
    for args, what in ((([], "Face2", 10.0), "no fixed face"),
                       ((["Face1"], "Face1", 10.0), "loaded face also fixed"),
                       ((["Face1"], "Face2", 0.0), "zero torque")):
        try:
            check(beam(100, 10, 10), *args, "S235")
        except ValueError as exc:
            print("  %-30s rejected: %s" % (what, exc))
        else:
            raise AssertionError("%s accepted" % what)


# ===========================================================================
# Cost
# ===========================================================================

# Hand computations (batch 50) -----------------------------------------------
BAR_V = 500.0 * 40.0 * 20.0                          # mm3
BAR_MASS = BAR_V * 1e-9 * 2700                       # 1.08 kg
BAR_MAT = BAR_MASS / (1 - 0.1) * 2.0                 # 2.4
BAR_EXTR = 0.5 * 1.0 + 100.0 / 50                    # 0.5 m + setup
BAR_COAT = BAR_MASS * 3.0
BAR = BAR_MAT + BAR_EXTR + BAR_COAT                  # 8.14

PLATE_V = (100.0 * 50.0 - math.pi * 5.0 ** 2) * 2.0  # 100 x 50 x 2 with a hole d10
PLATE_MASS = PLATE_V * 1e-9 * 7850
PLATE_MAT = PLATE_MASS / (1 - 0.2) * 1.0
PLATE_CUT_M = (300.0 + 2 * math.pi * 5.0) / 1000.0   # outer + hole perimeters
PLATE_LASER = PLATE_CUT_M * 2.0 + 10.0 / 50
PLATE_BEND = 10.0 * 0.1                              # CostHours = 0.1 overrides 0.2
PLATE = PLATE_MAT + PLATE_LASER + PLATE_BEND

SCREW = 4 * 0.5 + 4 * 0.5    # 200 ordered -> break 100 at 0.5; fitting 0.5 each


def build(doc):
    import FreeCAD as App
    import Part
    from freecad.design_checks.cost import assign
    V = App.Vector
    asm = doc.addObject("App::Part", "Assembly")

    bar = doc.addObject("Part::Box", "Bar")
    bar.Length, bar.Width, bar.Height = 500, 40, 20
    bar.Placement = App.Placement(V(10, 20, 30), App.Rotation(V(0, 0, 1), 90))
    asm.addObject(bar)
    assign(bar, material="Aluminium", processes=["Extrusion", "Coating"])

    outer = Part.makePolygon([V(0, 0, 0), V(100, 0, 0), V(100, 50, 0), V(0, 50, 0), V(0, 0, 0)])
    hole = Part.Wire(Part.makeCircle(5.0, V(50, 25, 0), V(0, 0, 1)))
    face = Part.makeFace([outer, hole], "Part::FaceMakerBullseye")
    plate = doc.addObject("Part::Feature", "Plate")
    plate.Shape = face.extrude(V(0, 0, 2))
    asm.addObject(plate)
    assign(plate, material="Steel", processes=["Laser", "Bending"], hours=0.1)

    screw = doc.addObject("Part::Cylinder", "Screw")
    screw.Radius, screw.Height = 3, 20
    assign(screw, purchased="SCREW", processes=["Fitting"])
    one = doc.addObject("App::Link", "ScrewLink")
    one.LinkedObject = screw
    asm.addObject(one)
    three = doc.addObject("App::Link", "ScrewArray")
    three.LinkedObject = screw
    three.ElementCount = 3
    asm.addObject(three)

    spacer = doc.addObject("Part::Box", "Spacer")
    spacer.Length = spacer.Width = spacer.Height = 10
    asm.addObject(spacer)
    doc.recompute()
    return asm


def check_report(r, label):
    print("%s:" % label)
    equal("lines", sorted(ln.label for ln in r.lines), ["Bar", "Plate", "Screw", "Spacer"])
    bar = r.line_named("Bar")
    close("bar mass (kg)", bar.unit_mass_kg, BAR_MASS)
    close("bar material cost", bar.material_cost, BAR_MAT)
    i = [x for x in bar.items if x.name == "Extrusion"][0]
    close("bar extruded length, local box (m)", i.driver, 0.5)
    close("bar total", bar.total_cost, BAR)
    plate = r.line_named("Plate")
    close("plate mass (kg)", plate.unit_mass_kg, PLATE_MASS)
    i = [x for x in plate.items if x.name == "Laser"][0]
    close("plate cut length (m)", i.driver, PLATE_CUT_M, 1e-7)
    close("plate laser cost", i.line_cost, PLATE_LASER, 1e-7)
    i = [x for x in plate.items if x.name == "Bending"][0]
    close("plate bending (CostHours 0.1)", i.line_cost, PLATE_BEND)
    close("plate total", plate.total_cost, PLATE, 1e-7)
    screw = r.line_named("Screw")
    equal("screw quantity (1 link + array of 3)", screw.quantity, 4)
    close("screw total mass (kg)", screw.total_mass_kg, 0.04)
    close("screw line cost", screw.total_cost, SCREW)
    spacer = r.line_named("Spacer")
    equal("spacer status", spacer.status, "unassigned")
    equal("spacer cost", spacer.total_cost, None)
    equal("complete", r.complete, False)
    close("assembly total", r.total_cost, BAR + PLATE + SCREW, 1e-7)
    close("assembly mass (kg)", r.total_mass_kg, BAR_MASS + PLATE_MASS + 0.04, 1e-9)


def cost_assembly():
    import FreeCAD as App
    from freecad.design_checks.cost import estimate, parse_data
    from freecad.design_checks.cost.adapter import read_assignment
    data = parse_data(COST_DATA)
    out_dir = os.path.join(_repo_root(), "tests", "_output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "cost_assembly.FCStd")
    doc = App.newDocument("DesignChecksCost")
    try:
        build(doc)
        r = estimate(doc, data, batch_size=50)
        check_report(r, "Document, batch 50")
        r_sel = estimate([doc.getObject("Assembly")], data, batch_size=50)
        close("same total from the App::Part", r_sel.total_cost, r.total_cost, 1e-12)
        r300 = estimate(doc, data, batch_size=300)
        close("screw line at batch 300 (1200 ordered)", r300.line_named("Screw").total_cost,
              4 * 0.2 + 4 * 0.5)
        csv_text = r.to_csv()
        equal("CSV rows (4 lines + total)", len(csv_text.strip().splitlines()), 6)
        doc.saveAs(path)
    finally:
        App.closeDocument(doc.Name)

    print("Reopened %s:" % os.path.basename(path))
    doc = App.openDocument(path)
    try:
        a = read_assignment(doc.getObject("Plate"))
        equal("Plate material", a["material"], "Steel")
        equal("Plate processes", a["processes"], ("Laser", "Bending"))
        close("Plate hours", a["hours"], 0.1)
        equal("Screw purchased part", read_assignment(doc.getObject("Screw"))["purchased"],
              "SCREW")
        equal("property group", doc.getObject("Bar").getGroupOfProperty("CostMaterial"), "Cost")
        check_report(estimate(doc, data, batch_size=50), "Reopened document, batch 50")
    finally:
        App.closeDocument(doc.Name)
        shutil.rmtree(out_dir, ignore_errors=True)


def cost_consumed_and_expressions():
    import FreeCAD as App
    from freecad.design_checks.cost import assign, estimate, parse_data
    print("Boolean inputs and expression references:")
    data = parse_data(COST_DATA)
    doc = App.newDocument("DesignChecksBoolean")
    try:
        base = doc.addObject("Part::Box", "Base")
        base.Length, base.Width, base.Height = 100, 10, 10
        tool = doc.addObject("Part::Box", "Tool")
        tool.Length = tool.Width = tool.Height = 5
        cut = doc.addObject("Part::Cut", "Notched")
        cut.Base, cut.Tool = base, tool
        assign(cut, material="Aluminium")
        # A second part whose length follows "Notched" by expression:
        # the reference must not hide "Notched".
        other = doc.addObject("Part::Box", "Other")
        other.setExpression("Length", "Notched.Placement.Base.x + 50 mm")
        assign(other, material="Aluminium")
        doc.recompute()
        r = estimate(doc, data)
        equal("lines", sorted(ln.label for ln in r.lines), ["Notched", "Other"])
        close("notched mass (kg)", r.line_named("Notched").unit_mass_kg,
              (100 * 10 * 10 - 125) * 1e-9 * 2700)
        equal("statuses", [(ln.label, ln.status, ln.message) for ln in r.lines],
              [("Notched", "ok", ""), ("Other", "ok", "")])
    finally:
        App.closeDocument(doc.Name)


def cost_link_array_and_clone():
    import FreeCAD as App
    from freecad.design_checks.cost import assign, estimate, parse_data
    print("Link array carrying the assignment, Draft clone of an assigned part:")
    data = parse_data(COST_DATA)
    doc = App.newDocument("DesignChecksLinks")
    try:
        box = doc.addObject("Part::Box", "Box")
        box.Length, box.Width, box.Height = 100, 10, 10
        link = doc.addObject("App::Link", "Array")
        link.LinkedObject = box
        link.ElementCount = 3
        doc.recompute()
        assign(link, material="Aluminium")
        r = estimate(doc, data)
        ln = r.line_named("Array")
        # one element measured, 3 counted (the link shape holds the 3 elements)
        equal("array quantity", ln.quantity, 3)
        close("array unit mass (kg)", ln.unit_mass_kg, 100 * 10 * 10 * 1e-9 * 2700)
        close("array total mass (kg)", ln.total_mass_kg, 3 * 100 * 10 * 10 * 1e-9 * 2700)
    finally:
        App.closeDocument(doc.Name)
    doc = App.newDocument("DesignChecksClone")
    try:
        import Draft
        box = doc.addObject("Part::Box", "Box")
        box.Length, box.Width, box.Height = 100, 10, 10
        doc.recompute()
        assign(box, material="Aluminium")
        clone = Draft.make_clone(box)
        clone.Placement.Base = App.Vector(0, 50, 0)
        doc.recompute()
        r = estimate(doc, data)
        # the clone is a part of its own; its original stays costed
        equal("clone lines", sorted((ln.label, ln.status) for ln in r.lines),
              sorted([("Box", "ok"), (clone.Label, "unassigned")]))
    finally:
        App.closeDocument(doc.Name)


def _own_temp_dirs():
    import tempfile
    root = tempfile.gettempdir()
    return {n for n in os.listdir(root) if n.startswith("designchecks_")}


def fem_leaves_user_document():
    """A check runs in a hidden document of its own: the user's document
    keeps its objects and is not marked modified, the active document comes
    back and the temporary folder is removed, also when the analysis
    document cannot be created."""
    import FreeCAD as App
    import Part
    from freecad.design_checks import compat
    from freecad.design_checks.fem import FemRun
    from freecad.design_checks.torsion import Material, check
    print("User document after a check:")
    out_dir = os.path.join(_repo_root(), "tests", "_output")
    os.makedirs(out_dir, exist_ok=True)
    doc = App.newDocument("DesignChecksUser")
    try:
        shaft = doc.addObject("Part::Feature", "Shaft")
        shaft.Shape = Part.makeCylinder(10, 100)
        doc.recompute()
        doc.saveAs(os.path.join(out_dir, "user_document.FCStd"))
        App.setActiveDocument(doc.Name)
        names = [o.Name for o in doc.Objects]
        before = _own_temp_dirs()
        bottom = face_where(shaft.Shape, lambda c: abs(c.z) < 1e-9)
        top = face_where(shaft.Shape, lambda c: abs(c.z - 100) < 1e-9)
        check(shaft, [bottom], top, 10.0, Material("s", 210000.0, 0.3, 7850.0, 235.0, "t"),
              mesh_size_mm=8.0)
        equal("objects of the user document", [o.Name for o in doc.Objects], names)
        if hasattr(doc, "Modified"):
            equal("user document modified", bool(doc.Modified), False)
        equal("objects touched", [o.Name for o in doc.Objects if "Touched" in o.State], [])
        equal("active document", App.ActiveDocument.Name, doc.Name)
        equal("documents open", sorted(App.listDocuments()), [doc.Name])
        equal("temporary folders left", sorted(_own_temp_dirs() - before), [])
    finally:
        App.closeDocument(doc.Name)
    # the analysis document cannot be created: the folder must go too
    before = _own_temp_dirs()
    keep = compat.new_document

    def broken(_name):
        raise RuntimeError("no document (test)")
    compat.new_document = broken
    try:
        FemRun(Part.makeBox(1, 1, 1))
        raise AssertionError("FemRun must fail without its document")
    except RuntimeError as exc:
        if "no document (test)" not in str(exc):
            raise
    finally:
        compat.new_document = keep
    equal("temporary folders left on failure", sorted(_own_temp_dirs() - before), [])


def main():
    _setup_path()
    import FreeCAD as App
    print("FreeCAD %s" % ".".join(App.Version()[:3]))
    only = [s.strip() for s in os.environ.get("DESIGN_CHECKS_SECTIONS", "").split(",")
            if s.strip()]

    def wanted(section):
        return not only or section in only

    if wanted("extrusion"):
        print("== Extrusion")
        extrusion_rounded_tube()
        extrusion_u_channel()
        extrusion_sketch()
    if wanted("wind"):
        print("== Wind")
        gaps = {}
        wind_errors()
        wind_pressure_cantilever(gaps)
        wind_self_weight(gaps)
        print("Gaps to beam theory:")
        for k, v in gaps.items():
            print("  %-28s %+6.2f %%" % (k, 100 * v))
    if wanted("thermal"):
        print("== Thermal")
        gaps = {}
        thermal_errors()
        thermal_free_bar(gaps)
        thermal_free_round_bar(gaps)
        thermal_held_bar(gaps)
        thermal_gradient_plate(gaps)
        thermal_bimetal(gaps)
        print("Gaps to theory (thermal):")
        for k, v in gaps.items():
            print("  %-28s %+6.2f %%" % (k, 100 * v))
    if wanted("torsion"):
        print("== Torsion")
        gaps = {}
        torsion_errors()
        torsion_shaft(gaps)
        torsion_tubes(gaps)
        fem_leaves_user_document()
        print("Gaps to theory (torsion):")
        for k, v in gaps.items():
            if k == "open / closed stiffness":
                print("  %-28s %6.4f (ratio)" % (k, v))
            else:
                print("  %-28s %+6.2f %%" % (k, 100 * v))
    if wanted("cost"):
        print("== Cost")
        cost_assembly()
        cost_consumed_and_expressions()
        cost_link_array_and_clone()
    print("INTEGRATION OK" + (" (sections: %s)" % ", ".join(only) if only else ""))


# freecadcmd does not always run scripts as "__main__": run unconditionally
# (this file is not collected by unittest discovery: its name does not
# start with "test").
_code = 0
try:
    main()
except Exception:
    traceback.print_exc()
    _code = 1
sys.stdout.flush()
sys.stderr.flush()
os._exit(_code)
