# Design Checks

A FreeCAD workbench with five first-pass engineering checks of a part:

| Tool | What it does |
|---|---|
| **Extrusion check** | Measures the cross-section of an extruded aluminium profile (area, mass, circumscribing circle, walls, open pockets, corner radii) and grades it against published design guides or your own limits. |
| **Wind check** | Checks that a solid part withstands a uniform wind pressure on one face: pressure from EN 1991-1-4 or given directly, linear elastic FEM (Gmsh + CalculiX), verdict on von Mises stress against `fy / gamma_M` and on deflection against `L / n`. |
| **Thermal check** | Deformation and stress of a part, or of bonded parts of different materials, under a uniform temperature change or temperatures imposed on 2 faces (steady conduction then deformation, CalculiX). Solar radiation is not computed. |
| **Torsion check** | Twist angle (deg and deg/m), stress and torsional stiffness (N.m/rad) of a solid under a torque on one face (Gmsh + CalculiX). |
| **Cost check** | Mass and estimated cost price of a part or an assembly from a cost data file of your own: materials with scrap rate, processes with simple explicit cost models, purchased parts with price breaks. |

Every result says where its limit or its value comes from. The reference
values are not in the code: they are JSON data files shipped with the
extension, each value with its source, and you can point each tool at a
file of your own.

These are first passes, not substitutes for the extruder's rules, a
structural design by a qualified engineer or a supplier's quote.

## Status and known limits

Version 0.1.0, first public release. Tested on FreeCAD 1.1 and 26.3 (the
automated tests also pass on 1.0), on Windows only; Linux and macOS have
not been tried.

- **Editions of the standards.** The shipped reference values were read in
  EN 1991-1-1:2002, EN 1991-1-4:2005+A1:2010, EN 1993-1-1:2005,
  EN 1993-1-2:2005, EN 1993-1-4:2006, EN 1999-1-1:2007+A1:2009 and
  EN 1999-1-2:2007. Later editions exist (2023 and 2024 for some parts) and
  were not read; national annexes are not included. Check the values
  against the edition and the annex that apply to your project, or point
  the tools at a file of your own.
- **Stainless steel 1.4301.** Its density, thermal expansion and thermal
  conductivity come from a steel producer's data sheet that quotes
  EN 10088-1, not from the standard itself.
- **Finite element checks.** Linear elastic, small displacement, one load
  case at a time, no buckling, no fatigue. See "Accuracy of the finite
  element checks" for the measured differences against closed-form theory.

## Installation

With the Addon Manager: in `Edit > Preferences > Addon Manager`, add
`https://github.com/paul-trement-kelveen/design-checks` with the branch
`main` to the custom repositories, install "design-checks" from the Addon
Manager and restart FreeCAD. (The installation was tested by driving the
Addon Manager's own installer from a script, on FreeCAD 1.1 and 26.3 with an
empty user profile; the same path through its window was not clicked. The
extension is not in the FreeCAD addon catalogue.)

Or manually: copy or link this folder into the `Mod` folder of your FreeCAD
user data directory, so that `package.xml` ends up at
`Mod/design-checks/package.xml` (`Help > About FreeCAD > Copy to clipboard`
shows the user data path). Restart FreeCAD: the "Design Checks" workbench
appears in the workbench list.

Requirements: FreeCAD 1.1 or later with the FEM workbench. The wind,
thermal and torsion checks need the Gmsh and CalculiX (`ccx`) binaries shipped with FreeCAD (on
Windows they are in FreeCAD's `bin` folder; elsewhere set their paths in
the FEM preferences if FreeCAD does not find them). No extra Python
package.

## The workbench

Menu `Design Checks` and one toolbar per tool:

| Command | Tool |
|---|---|
| Check extrusion profile | Extrusion |
| Wind check | Wind |
| Thermal check | Thermal |
| Torsion check | Torsion |
| Choose cost data file... / Assign cost data / Estimate cost | Cost |
| Data files... | all: the data file each tool reads |

Each command opens a task panel. The result panels share the same layout:
a table (status first; hover a row for its note and source), a detail zone
under the table filled when a row is clicked (and, for rows with a
location, a red marker in the 3D view, removed when the panel closes), and
a button that prints the full text report to the Report view.

A command does not open while another tool has a task dialog open (a sketch
being edited, for instance): it asks you to finish that one first.

## Extrusion check

Select a planar face, a prismatic solid (its end face is found
automatically) or a closed sketch, then run `Check extrusion profile`. The
command uses the extrusion limits data file and the alloy 6060.

It reports: area, perimeter (outer contour plus holes), mass per metre,
bar mass and shape factor; the circumscribing circle; closed cavities and
the classification solid / semi-hollow classified as hollow / hollow; the
minimum and maximum wall and their ratio; the open pockets (area, mouth,
narrowest opening, depth, aspect ratio area / gap^2); fillet radii and
sharp corners. Statuses: `ok`, `warning`, `fail`, `info`.

```python
from freecad.design_checks.extrusion import check, Limits, default_limits, load_limits

report = check(obj)                      # face, solid, sketch, object or Part.Shape
print(report.to_text())                  # limits of the data file, alloy 6060
data = report.to_dict()                  # JSON serialisable
report = check(obj, alloy="6082")        # minimum wall curves x 1.25
report = check(obj, limits=Limits())     # measurements only, every check "info"
limits = default_limits()                # shipped values (a new object each call)
limits.max_wall_ratio = 1.8
report = check(obj, limits=limits, density=2700.0, bar_length_m=6.0)
limits = load_limits("my_limits.json")   # a file of your own
```

Other arguments of `check`: `deflection` (chord deflection in mm used to
discretise curved edges, default 0.01) and `options` (algorithm
parameters: sample step, angular tolerances, pocket tolerances; not
manufacturing limits). The engine also works without FreeCAD, on polygons:
`freecad.design_checks.core.extrusion.analyze(outer, holes, limits=...)`
(empty limits when `limits` is None). Locations are in the section plane;
`report.to_global((x, y))` gives the 3D point.

Methods, briefly: shoelace area; smallest enclosing circle (Welzl); wall
thickness by the largest disc tangent to the boundary at samples along it,
kept only when its other contact is nearly opposite and not a re-entrant
corner (no inflated values at junctions or wall ends); pockets from the
convex hull, narrowest opening by head-on rays; radii and sharp corners
measured on the exact edges. Known limits: strongly tapered fins and walls
shorter than their thickness are not measured; fillets below about 0.3 mm
behave as sharp corners; the wall ratio is global (the source speaks of
adjacent walls, so it may warn where the adjacent walls are fine); the
manual defines neither a "deep" channel nor a lower bound between solid
and semi-hollow; Table 3 applies to symmetrical semi-hollows only.

## Wind check

1. Select the fixed face(s) of the solid and run `Wind check`; the panel
   opens with them as fixed faces ("Add selected as fixed" adds more).
2. Select the face that takes the wind: "Set selected as loaded".
3. Pressure: a net pressure in Pa (positive pushes on the face, negative is
   suction), or "EN 1991-1-4 peak pressure x cp,net" with the terrain
   category, height, `vb,0`, the factors and **your** `cp,net`.
4. Optionally the self weight and its direction; the material (from the
   materials data file, or "Custom material"), `gamma_M`, the span `L`
   (0: no deflection limit), `n` and the mesh size (0: automatic).
5. "Run check". The analysis runs in a temporary hidden document, closed
   at the end: your document is not modified.

```python
from freecad.design_checks.wind import check, Limits, Material, peak_velocity_pressure

wind = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", cp_net=1.2)
report = check(obj, fixed_faces=["Face1"], loaded_face="Face6", pressure_pa=wind,
               material="6060",            # name or alias of the materials file, or Material(...)
               limits=Limits(gamma_m=1.1, span_mm=500.0, deflection_ratio=200.0))
print(report.to_text(), report.status)
```

Other options of `check()`: `self_weight`, `gravity_direction` (default
`(0, 0, -1)`), `mesh_size_mm` (default: half the smallest side of the
bounding box, not finer than 1/60 of its diagonal), `away_distance_mm`
(default `2 x mesh size`), `work_dir`, `keep_document`. Self weight only:
`check(obj, ["Face1"], None, 0.0, "S235", self_weight=True)`.

Peak velocity pressure (EN 1991-1-4:2005 section 4): `vb = cdir . cseason
. vb,0` (4.1), `kr = 0.19 (z0 / z0,II)^0.07` (4.5), `cr(z) = kr ln(z / z0)`
(4.4), `vm = cr . co . vb` (4.3), `Iv = kI / (co ln(z / z0))` (4.7),
`qp = [1 + 7 Iv] . 1/2 . rho . vm^2` (4.8); `cr` and `Iv` at `zmin` below
`zmin` (`strict=True` rejects such a height); heights above `zmax` are
rejected. Terrain categories and the default factors come from the wind
terrain data file (shipped: the recommended values of the standard).
**National annexes change these values**; `vb,0` and `cp,net` are always
yours. In `peak_velocity_pressure`, a factor left to None takes the value
of the data file; for `kI`, a terrain category of the file may give its
own `k_i` (the French annex makes `kI` depend on `z0`), which then replaces
the file's `parameters.k_i` for that category, and the result notes it. In
the panel, the `kI` box takes the value of the terrain category chosen; a
value you typed yourself is kept when you change the category.

What it does not do: linear elastic, small displacement, static analysis
only; no buckling, fatigue, dynamic effect, plasticity, contact,
connection or weld check. The peak stress at a fixed face depends on the
mesh (a fully fixed face is stiffer than any real support): the report
also gives the maximum stress away from the fixed faces, for comparison;
the verdict uses the peak. No load or partial factor is applied to the
pressure. A thin part may get a single element across its thickness with
the automatic mesh: refine and check convergence.

Accuracy (integration test, Euler-Bernoulli beam theory, aluminium
cantilevers, automatic mesh): 500 x 50 x 20 mm under 10 kPa: tip
deflection -0.85 %, bending stress 20 mm from the fixed end -0.83 %, peak
von Mises at the fixed end -4.44 % (mesh dependent); 1000 x 50 x 20 mm
under self weight: deflection -0.61 %, stress -0.64 %.

## Thermal check

Deformation and stress of a part, or of several bonded parts of different
materials, under a temperature change. Two cases:

- **Uniform temperature change**: the whole part goes from the reference
  temperature (stress free, as assembled) to the final temperature.
- **Temperatures on two faces**: each of 2 faces is held at its
  temperature, every other face is adiabatic; CalculiX solves the steady
  conduction, then the deformation (coupled thermo-mechanical analysis).

**Solar radiation, convection and radiation exchanges are NOT computed**:
the temperatures are yours (measured, or from a separate thermal study).

1. Select the part(s) or the fixed face(s) and run `Thermal check`. Each
   part has its own material (materials data file, or the custom values).
2. Fixed faces: fully fixed. **No fixed face** means free expansion: the
   tool holds the part on 3 nodes of the mesh (A: the node with the
   smallest x, then the smallest y, then the smallest z, held along x, y
   and z; B: the node farthest from A, held along the 2 axes other than the
   main direction of AB; C: the node farthest from the line AB, held along
   1 axis). Mesh nodes, not vertices: a full cylinder has only 2 vertices. These 6 blocked components only stop the rigid body
   motions (statically determinate: a free expansion needs no reaction, so
   they add no stress), and the displacements are reported after removing
   the best-fit rigid motion about the centre of the nodes.
3. Temperatures, `gamma_M`, span `L` and `n` (0: no limit), mesh size;
   "Run check".

```python
from freecad.design_checks.thermal import check, Limits

report = check(obj, ["Face1", "Face2"], "6060", reference_temperature_c=20.0,
               final_temperature_c=70.0)                       # uniform change
report = check(obj, ["Face1"], "6060", 20.0,
               face_temperatures=[("Face6", 60.0), ("Face5", 20.0)],
               limits=Limits(span_mm=500.0, deflection_ratio=200.0))
report = check([alu, steel], [(0, "Face1")], ["6060", "S235"], 20.0,
               final_temperature_c=70.0)                       # bonded parts
print(report.to_text(), report.status)
```

With several parts, a face is `(part index, face)` or a `Part.Face`; the
parts must touch without a common volume, they are fused into one
conforming mesh and perfectly bonded (no slip, no adhesive layer).

Results: max von Mises and max von Mises away from the fixed faces,
against `fy / gamma_M` (the lowest `fy` governing with several materials);
max displacement (verdict `L / n` in the uniform case); bending
deflection (largest displacement along the normal of face 1, which must be
planar; verdict `L / n` in the face case); largest change of the bounding
box along x, y or z (with `alpha L dT` for comparison, one material,
uniform case); lowest and highest node temperatures (face case).

Stress verdict with fixed faces. A fully fixed face also blocks the
lateral thermal expansion of the part, which no real fixing does
completely: the stress next to it is an artefact of the ideal support
(248 MPa next to the fixed faces of the held bar of the integration test,
against 80.5 MPa in theory and 91 MPa away from them). So, in the thermal
check only, when there are fixed faces:

| Stress away from the fixed faces | Peak | "Away" row | "Max von Mises stress" row |
|---|---|---|---|
| within the limit | within the limit | ok | ok |
| within the limit | above the limit | ok | **warning**: "peak next to an ideal fixed face: lateral expansion is fully blocked there, check the real fixing" |
| above the limit | above the limit | fail | fail |

The overall status follows (warning, not fail, in the second line). The
peak is always shown. Without fixed face (free expansion on minimal
supports) the peak keeps the verdict, as in the wind and torsion checks.

What it does not do: linear elastic, small displacement, steady state,
properties constant with the temperature (room temperature values); no
buckling check (a part held at both ends and heated is compressed), no
creep, no fatigue. The peak stress at the edges of fixed faces and at the
free edge of a bonded interface is singular and depends on the mesh; a
singular stress at an interface edge far from the fixed faces is in the
"away" value and keeps the verdict.

## Torsion check

Twist angle, stress and torsional stiffness of a solid under a torque.

1. Select the fixed face(s) and run `Torsion check`; select the loaded face
   and "Set selected as loaded".
2. Torque in N.m (positive by the right-hand rule) and its axis: by default
   the normal of the loaded face, through its centre of mass.
3. Material, `gamma_M`, `L` and `n`, mesh size; "Run check".

```python
from freecad.design_checks.torsion import check
report = check(obj, ["Face1"], "Face2", torque_nm=100.0, material="S235")
r = report.results
print(r.twist_deg, r.twist_deg_per_m, r.stiffness_nm_per_rad, report.status)
```

The loaded face is a rigid body (CalculiX rigid body constraint) carrying
the moment. The twist angle is the least-squares rotation of the loaded
face's nodes about the axis direction; the length for degrees per metre is
the distance along the axis between the loaded face and the area-weighted
centre of the fixed faces; stiffness = torque / angle (and its `G.J`
equivalent). Max von Mises (verdict `fy / gamma_M`), max von Mises away
from the fixed and loaded faces, and the shear stress `sigma_vM / sqrt 3`
(exact in pure shear, as in a shaft away from its ends); max displacement,
with `L / n` if `L` is given.

What it does not do: linear elastic, small displacement, static. Both ends
are restrained against warping (fixed faces, rigid loaded face): an open
section (channel, angle, slit tube) comes out stiffer than its free warping
(Saint-Venant) value, much more so for a short part; this is the right
answer for a part welded or clamped at both ends, not for free ends. No
buckling (lateral-torsional, local), fatigue or dynamic check.

## Accuracy of the finite element checks

Integration test (`tests/freecad_integration.py`, thresholds about twice the
gaps measured), same values on FreeCAD
1.0.1, 1.1.0 and 26.3.0 except where noted. Aluminium: E = 70 GPa, nu = 0.3,
alpha = 23e-6 /K; steel: E = 210 GPa, alpha = 12e-6 /K.

| Case | Theory | Gap | Threshold |
|---|---|---|---|
| Wind: cantilever 500 x 50 x 20 mm, 10 kPa | Euler-Bernoulli deflection, stress, peak | -0.85 %, -0.83 %, -4.44 % | 2 %, 2 %, none (mesh dependent) |
| Wind: cantilever 1000 x 50 x 20 mm, self weight | deflection, stress | -0.61 %, -0.64 % | 1.5 % |
| Free bar 200 x 20 x 10 mm, dT = 50 K, no fixed face | `dL = alpha L dT` | +0.00 % (von Mises 0) | 0.5 % |
| Free round bar d = 20 mm, L = 200 mm, dT = 50 K, no fixed face (supports on mesh nodes) | `dL = alpha L dT` | +0.00 % (von Mises 0) | 0.5 % |
| Same bar held at both ends | `sigma = E alpha dT` (mean, middle third) | +2.19 % | 5 % |
| Cantilever plate 200 x 20 x 4 mm, faces +10 K / -10 K | `kappa = alpha dT / h`, tip `kappa L^2 / 2` | +2.46 % | 5 % |
| Bi-metal cantilever, aluminium 2 mm under steel 2 mm, 200 mm, dT = 50 K | Timoshenko (1925), tip `kappa L^2 / 2` | +2.41 % (+2.42 % on 1.0) | 5 % |
| Steel shaft d = 20 mm, L = 100 mm, 100 N.m | `theta = T L / (G J)`, `tau = T r / J` | +0.00 %, +1.74 % (+1.76 % on 26.3) | 0.5 %, 4 % |
| Aluminium tube 40 x 30 x 1.5 mm, L = 100 mm, 50 N.m, mesh 6 mm | Bredt: twist, shear stress mid long wall | -3.78 %, -4.71 % | 5 %, 10 % |
| Tube 40 x 30 x 3 mm, L = 300 mm, slit along its length | stiffness against Bredt closed | 0.1723 (5.8 times more flexible) | below 0.2 |

Notes. Held bar: in the middle the state is uniaxial; near each fixed face
the face also blocks the lateral expansion of the bar (its own `alpha dT`
plus the Poisson effect of the axial compression), so transverse stresses
appear, and the von Mises peak at the edges of the fixed faces (248 MPa
against 80.5 MPa) is a mesh-dependent singularity that fades within about
one section depth (Saint-Venant's principle). Bi-metal and gradient plate:
the formulas are beam formulas (no width effect); the solid strip, 20 mm
wide, curves about 2.5 % more. Shear stress of the thin tube: few
elements across the 1.5 mm wall, hence the wider threshold.

Closed tube, origin of the twist gap (FreeCAD 1.1; the solid model is
stiffer than Bredt):

| Tube 40 x 30 mm | Mesh | Nodes | Gap to Bredt |
|---|---|---|---|
| t = 3 mm, L = 300 mm (first case tried) | 10 mm | 5 807 | -6.28 % |
| wall halved: t = 1.5 mm, L = 300 mm | 10 mm | 6 154 | -4.80 % |
| length doubled: t = 3 mm, L = 600 mm | 12 mm | 7 921 | -6.59 % (-6.78 % at L = 300 mm, same mesh) |
| t = 3 mm, L = 100 mm | 10 / 6 / 4 / 3 mm | 2 146 to 24 607 | -7.15 / -6.25 / -6.14 / -6.03 % |
| t = 1.5 mm, L = 100 mm | 10 / 6 / 4.5 mm | 2 189 to 11 390 | -5.63 / -3.78 / -3.37 % |

Doubling the length does not change the gap: the warping held at the
ends is not the cause (the twist is proportional to the length). The mesh
converges at about -6.0 % for t = 3 mm and about -3.2 % for t = 1.5 mm:
the converged gap halves with the wall, so it is the thin-wall formula
itself. Bredt's shear flow follows the mid line; in the solid, the flow
cuts the corners along the inner sharp corners, a shorter path (the gap
matches a shortening of about 0.6 t per corner), and the walls are not thin (t / b = 0.075 and 0.0375).
The twist reading, the mid line (`Am = (b - t)(h - t)`, `s = 2 (b - t + h -
t)`) and G were checked and are not in cause. The integration keeps the
thin, short tube at mesh 6 mm with a 5 % threshold on the twist.

Slit tube: no theory is
asserted, the ends being held against warping; its free warping
Saint-Venant stiffness `G s t^3 / (3 L)` would be about 102 N.m/rad, against
about 1 450 N.m/rad computed with warping held. Meshes of the
integration test stay below 6 500 nodes.

## Cost check

1. `Choose cost data file...` (or `Data files...`): pick your JSON file;
   it is checked at once. Without a choice, the example file shipped with
   the extension is used: **its prices are placeholders, not real prices**.
2. Select objects and run `Assign cost data`: a material or a purchased
   part, the processes (tick, drag to reorder), optional overrides of the
   extruded length, cut length and hours per part (0 = automatic). The
   assignment is stored in the objects (property group "Cost":
   `CostMaterial`, `CostProcesses`, `CostPurchasedPart`,
   `CostExtrusionLength`, `CostCutLength`, `CostHours`), so it is saved in
   the FCStd file.
3. `Estimate cost`: the selection (with its contents) or the whole
   document. Table, totals per assembly and per batch, breakdown, details
   on click (and the object is selected), "Recalculate" with another batch
   size, "Export CSV...", "Print to Report view".

```python
from freecad.design_checks.cost import assign, estimate
assign(doc.getObject("Bar"), material="Aluminium", processes=["Extrusion", "Coating"])
assign(doc.getObject("Screw"), purchased="SCREW-EXAMPLE")
report = estimate(doc, "my_costs.json", batch_size=100)   # data None: file in use
print(report.to_text()); csv_text = report.to_csv()
```

Cost models (amounts per assembly; `q` quantity per assembly, `B` batch
size): material = net mass / (1 - scrap_rate) x price_per_kg (net mass =
volume x density); purchased part = unit price of the break for q x B
units; processes `per_kg` (net mass), `per_metre` (`CostExtrusionLength`,
else the largest bounding box dimension in the part's own coordinates),
`per_cut_metre` (`CostCutLength`, else the perimeter of the largest planar
face, holes included), `per_part`, `per_hour` (`CostHours`, else the
process hours); a setup cost adds `setup_cost / B` per line. Unassigned or
faulty lines are reported and left out of the totals, which are then
flagged incomplete. The document walk follows App::Part, groups and
App::Link (link arrays count `ElementCount`; an assignment on a link array
is measured on one element); inputs of a shape feature and
link targets are counted through the feature or the links. Known limits:
one density per part; hidden parts and hidden link elements are counted; a
container and one of its members selected together count the member
twice; a Draft clone is its own part (its original stays one too).

## Data files

Shipped in `freecad/design_checks/data/`:

| File | Content | Used by |
|---|---|---|
| `extrusion_limits.json` | limits of the extrusion check: Australian Aluminium Council *Aluminium Extrusion Manual* (2023) and Aluminum Extruders Council *Extrusion Design Tips* | extrusion |
| `materials.json` | E, nu, density, yield strength, thermal expansion coefficient and thermal conductivity of EN AW-6060 T66, EN AW-6063 T6, S235, 1.4301 (EN 1999-1-1, EN 1999-1-2, EN 1993-1-1, EN 1993-1-2, EN 1993-1-4, EN 1991-1-1, EN 10088-1) | wind, thermal, torsion |
| `wind_terrain.json` | terrain categories (Table 4.1) and recommended values of EN 1991-1-4:2005 | wind |
| `wind_terrain_fr.example.json` | example: terrain categories 0, II, IIIa, IIIb, IV of the French annex NF EN 1991-1-4/NA with `kI` per category, **taken from public reproductions of the annex, not from the annex itself: check before use** | wind (choose it in `Data files...`) |
| `cost.example.json` | example cost data, **placeholder prices, not real prices** | cost |

`Design Checks > Data files...` shows the file each tool reads and lets
you choose your own (it is checked before it is kept) or go back to the
shipped one. The choice is stored in the FreeCAD user parameters,
`BaseApp/Preferences/Mod/DesignChecks/<Tool>`: `Extrusion/LimitsFile`,
`Materials/MaterialsFile`, `Wind/TerrainFile`, `Cost/DataFile`; empty = shipped
file. The script functions use the same files when no limits, material
set or data are given.

Every problem of a file is reported at once, each with the path of the
faulty value (`materials[2].poisson_ratio.value: must be in [0, 0.5), got
0.5`). Repeated JSON keys and unknown keys are errors.

### Reference files (extrusion limits, materials, wind terrain)

Common rules: a top-level `"format"` (the kind of file, below) and
`"format_version": 1`, an optional `"note"`, and every value written
`{"value": ..., "source": "..."}` with a non-empty source. Start from the
shipped file.

`design-checks/materials`:

```json
{"format": "design-checks/materials", "format_version": 1,
 "materials": [
   {"name": "My alloy", "aliases": ["mine"], "source": "short reference shown in reports",
    "youngs_modulus_mpa": {"value": 70000.0, "source": "..."},
    "poisson_ratio": {"value": 0.3, "source": "..."},
    "density_kg_m3": {"value": 2700.0, "source": "..."},
    "yield_strength_mpa": {"value": 140.0, "source": "..."},
    "thermal_expansion_per_k": {"value": 2.3e-05, "source": "..."},
    "thermal_conductivity_w_mk": {"value": 200.0, "source": "..."}}]}
```

E, density and yield strength > 0, Poisson ratio in [0, 0.5); names and
aliases unique (aliases are matched without case). The 2 thermal values
are optional (> 0 when given); the thermal check refuses a material
without them. Shipped thermal values: alpha 23e-6 /K (aluminium), 12e-6 /K
(S235), 16e-6 /K (1.4301); lambda 191.4, 53.3 and 15 W/(m K), each with
its clause in the file (EN 1999-1-1 3.2.5, EN 1999-1-2 3.3.1.3, EN 1993-1-1
3.2.6, EN 1993-1-2 3.4.1.3; for 1.4301 a producer's data sheet quoting EN
10088-1, as the file says); the other values are unchanged.

`design-checks/wind-terrain`: `terrain_categories`, a list of `{"name",
"description" (optional), "z0_m", "zmin_m", "k_i" (optional)}` (order =
order in the panel), and `parameters` with `z0_II_m`, `z_max_m`,
`rho_air_kg_m3`, `k_i`, `c_dir`, `c_season`, `c_o` (all > 0). The optional
`k_i` of a category (sourced, > 0) is its turbulence factor: it replaces
`parameters.k_i` for that category only; an explicit `k_i` given to
`peak_velocity_pressure` still wins. `wind_terrain_fr.example.json` uses it
for the French annex, `kI = 1 - 2e-4 (log10(z0) + 3)^6` evaluated at each
`z0`, with `rho = 1.225 kg/m3` and no basic wind velocity; its values come
from public reproductions of NF EN 1991-1-4/NA, not from the annex itself
(and `zmin` = 1 m of category 0 from EN 1991-1-4 Table 4.1), as each
source in the file says: check them against the annex before use.

`design-checks/extrusion-limits`: `limits`, an object whose keys are the
fields below, all optional (a missing field gives no limit: status
`info`); `rule_sources`, the short source shown with each check (rules
`shape_factor`, `ccd`, `min_wall`, `wall_ratio`, `slot_aspect_ratio`,
`hollow_aspect_ratio`, `inner_radius`, `outer_radius`); optional
`references`.

| Field | Value | Status |
|---|---|---|
| `max_ccd_mm` | largest circumscribing circle diameter | fail above |
| `very_large_ccd_mm` | very large sections above | warning above |
| `average_ccd_mm` | "average" below, "medium" above | message only |
| `min_economical_ccd_mm` | below the most economical range | warning below |
| `min_wall_curves` | `{curve: [[CCD mm, thickness mm], ...]}`, curves `hollows_and_semi_hollows`, `deep_channels`, `medium_deep_channels_angles_flats`; linear interpolation, first thickness below the first point, no limit beyond the last | warning |
| `alloy_factors` | `{alloy: factor}` on the curve thickness; an alloy missing from the table is an error | |
| `small_press_wall_mm` | note below | |
| `max_wall_ratio` | thickest / thinnest wall | warning above |
| `max_slot_aspect_ratio`, `small_gap_mm` | pocket aspect ratio; note below the gap | warning above |
| `hollow_aspect_ratio` | tiers `[[gap_max_mm or null, ratio], ...]`; above, the pocket is classified as a hollow | warning |
| `min_inner_radius_mm`, `min_outer_radius_mm` | corner radii, sharp = 0 | warning below |
| `shape_factor_typical` | `[low, high]`, quoted in the message | info |

Shipped extrusion values: CCD fail above 375 mm, warning above 250 mm or
below 20 mm, "average" below 150 mm; Graph 1 minimum wall curves (digitised
by hand, about 0.03 mm) with factor 1.25 for 6005A, 6061, 6351, 6082; note
below 1.20 mm; wall ratio 2.0; pocket aspect ratio 3.0, note below a 3 mm
gap; hollow tiers 2.0 / 2.5 / 3.0 / 4.0 for gaps up to 1.5 / 3 / 6 mm /
beyond; inside radius 0.381 mm (0.015 in), outside 0.508 mm (0.020 in);
typical shape factor 50 to 500. Each value's page and quote are in the
file.

### Cost data file

UTF-8 JSON, format version 1. It
has no per-value source field: write sources in the notes, as the example
does.

| Key | Type and rule |
|---|---|
| `format_version` | required, `1` |
| `currency` | required, non-empty string, a label only |
| `default_batch_size` | required, integer >= 1 |
| `note` | optional string |
| `materials[]` | `name` (unique), `density_kg_m3` > 0, `price_per_kg` >= 0, `scrap_rate` in [0, 1), optional `note` |
| `processes[]` | `name` (unique), `model` (`per_kg`, `per_metre`, `per_cut_metre`, `per_part`, `per_hour`), `rate` >= 0, optional `setup_cost` >= 0, `hours` > 0 (required for `per_hour`, refused otherwise), optional `note` |
| `purchased_parts[]` | `reference` (unique), `mass_kg` >= 0, `price_breaks` (non-empty, first `min_quantity` = 1, strictly increasing integers, `unit_price` >= 0), optional `description`, `note` |

## Layout

```
package.xml, LICENSE, README.md
freecad/design_checks/
  __init__.py          version, icon and data paths; no FreeCAD import
  init_gui.py, gui.py  workbench, command registration, "Data files" panel
  compat.py            every difference between FreeCAD releases (detected by API)
  bridge.py            reading solids, faces and the selection
  gui_common.py        task panel, result table, detail zone, marker, data file row
  preferences.py       which data file each tool reads
  core/                pure Python, standard library only
    report.py          statuses, Check, text table (shared)
    datafiles.py       JSON reading and checking (shared)
    fem.py             limits, stress and deflection verdicts, nodal algebra (FEM tools)
    extrusion/  wind/  thermal/  torsion/  cost/   the engine of each tool
  fem.py, fem_gui.py   analysis document, meshing, solving, nodal results; panel bricks
  extrusion/  wind/  thermal/  torsion/  cost/     FreeCAD side of each tool: API, adapter, panel
  data/                the JSON data files
  resources/icons/
tests/                 unit tests, freecad_integration.py, run_all.py
```

`compat.py` holds the differences found between FreeCAD 1.0, 1.1 and 26.3:
the CalculiX solver's `GeometricalNonlinearity` (enumeration or boolean),
the Gmsh tool's working folder (`WorkingDirectory` property) and
preparation (`get_tmp_file_paths` signature), the name of the Gmsh input
file attribute, hidden temporary documents, the location of `QtWidgets`,
the initial temperature property (`initialTemperature` in 1.0 and 1.1,
`InitialTemperature` in 26.3), the thermo-mechanical solver settings
(`ThermoMechType` absent in 1.0) and the rigid body constraint used by the
torsion check. All of them write the reference node of a rigid body with
the full float repr, which CalculiX (20 characters per field) cannot read
for a value such as 1.7763568394002505e-15: the coordinates are rounded to
1e-6 mm before. FreeCAD 1.0 writes `*EXPANSION` without `ZERO`: with a
constant alpha the thermal strain is the same.

## Tests

Unit tests (pure Python, no FreeCAD needed; FreeCAD's Python works):

```
"C:/Program Files/FreeCAD 1.1/bin/python.exe" -m unittest discover -s tests -t .
```

(`-m unittest discover -s tests`, without `-t .`, works too: each test module
first makes `freecad.design_checks` the copy of this repository, never an
installed one.)

Integration test of the five tools (FreeCAD console, no GUI), from the
repository root; it prints the gaps to theory (see "Accuracy of the finite
element checks") and `INTEGRATION OK`. It also checks that a calculation
leaves the user's document as it was (same objects, none touched, active
document back) and removes its temporary folder, even when the analysis
document cannot be created:

```
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" tests/freecad_integration.py
```

Both on every FreeCAD found (one at a time), with a summary table and a
table of the thermal and torsion gaps per version:

```
python tests/run_all.py [--timeout 400] [--logs FOLDER] [FREECAD_BIN_DIR ...]
```

Versions tried, on Windows: FreeCAD 1.0.x, 1.1.0 and 26.3.0 (unit tests
and integration test pass on all three, with the same gaps to theory
within 0.02 point), and the workbench interface with 1.1.0 and 26.3.0: the thermal and
torsion panels were driven by a script, including 2 bonded parts
(aluminium and steel) with the material of each chosen in the thermal
panel; their values are those of the integration test (bi-metal tip
deflection 3.8995 mm on both). With the 26.3.0 Windows build tested,
the bundled `gmsh.exe` did not start (a DLL was missing); the wind check
ran with the FEM preference pointing to another Gmsh binary. The package
metadata asks for FreeCAD 1.1 or later, the oldest release whose interface
was tried.

## License

Copyright (C) 2026 Paul Trément

LGPL-2.1-or-later, see `LICENSE`.
