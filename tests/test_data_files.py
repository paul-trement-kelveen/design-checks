# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""The data files shipped with the extension: same values as the constants
they replace (written out again below), a source for every value, and the
errors reported for a faulty file."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import copy
import json
import os
import tempfile
import unittest

from freecad.design_checks.core import datafiles
from freecad.design_checks.core.cost import load_data
from freecad.design_checks.core.extrusion import (LimitsFileError, default_limits, load_limits,
                                                  parse_limits)
from freecad.design_checks.core.wind import (ALIASES, MATERIALS, MaterialsFileError,
                                             WindFileError, load_materials,
                                             load_wind_parameters, parse_materials,
                                             parse_wind_parameters, peak_velocity_pressure)
from freecad.design_checks.core.wind import wind as wind_module

# --- the values as they were written in the code before ------------------
OLD_GRAPH1 = {
    "hollows_and_semi_hollows": [(33, 1.00), (40, 1.29), (51, 1.55), (62, 1.75), (73, 1.90),
                                 (84, 2.05), (100, 2.26), (150, 2.91), (200, 3.56),
                                 (250, 4.21), (300, 4.86)],
    "deep_channels": [(38, 1.00), (40, 1.05), (51, 1.36), (62, 1.57), (73, 1.74), (84, 1.88),
                      (100, 2.06), (150, 2.60), (200, 3.15), (250, 3.70), (300, 4.24)],
    "medium_deep_channels_angles_flats": [(54, 1.00), (62, 1.29), (73, 1.53), (84, 1.70),
                                          (100, 1.90), (150, 2.36), (200, 2.82), (250, 3.27),
                                          (300, 3.72)],
}
OLD_LIMITS = dict(
    max_ccd_mm=375.0, very_large_ccd_mm=250.0, average_ccd_mm=150.0,
    min_economical_ccd_mm=20.0, min_wall_curves=OLD_GRAPH1,
    alloy_factors={"6060": 1.0, "6063": 1.0, "6005A": 1.25, "6061": 1.25, "6351": 1.25,
                   "6082": 1.25},
    small_press_wall_mm=1.20, max_wall_ratio=2.0, max_slot_aspect_ratio=3.0, small_gap_mm=3.0,
    hollow_aspect_ratio=[(1.5, 2.0), (3.0, 2.5), (6.0, 3.0), (None, 4.0)],
    min_inner_radius_mm=0.381, min_outer_radius_mm=0.508, shape_factor_typical=(50.0, 500.0),
    sources={
        "shape_factor": "AAC manual 2023, p. 10-11, Table 1",
        "ccd": "AAC manual 2023, p. 11 and 22",
        "min_wall": "AAC manual 2023, p. 12, Graph 1 (digitized, about 0.03 mm)",
        "wall_ratio": "AAC manual 2023, p. 23",
        "slot_aspect_ratio": "AAC manual 2023, p. 13",
        "hollow_aspect_ratio": "AAC manual 2023, p. 20, Table 3 (p. 62, Table 12)",
        "inner_radius": "AEC Extrusion Design Tips; AAC manual 2023, p. 13",
        "outer_radius": "AEC Extrusion Design Tips; AAC manual 2023, p. 13",
    },
)
_AL = "EN 1999-1-1 3.2.5 (E, nu, density), Table 3.2b (f0)"
_STEEL = "EN 1993-1-1 3.2.6 (E, nu), Table 3.1 (fy); density 7850 kg/m3 (EN 1991-1-1 Table A.4)"
_STAINLESS = ("EN 1993-1-4 Table 2.1 (fy), 2.1.3 (E, nu); density 7900 kg/m3 "
              "(EN 10088-1 physical properties)")
OLD_MATERIALS = [
    ("EN AW-6060 T66 (extruded, t <= 3 mm)", 70000.0, 0.3, 2700.0, 160.0, _AL),
    ("EN AW-6060 T66 (extruded, 3 < t <= 25 mm)", 70000.0, 0.3, 2700.0, 150.0, _AL),
    ("EN AW-6063 T6 (extruded, t <= 25 mm)", 70000.0, 0.3, 2700.0, 160.0, _AL),
    ("S235 (t <= 40 mm)", 210000.0, 0.3, 7850.0, 235.0, _STEEL),
    ("1.4301 / 304 (hot rolled plate, t <= 75 mm)", 200000.0, 0.3, 7900.0, 210.0, _STAINLESS),
]
OLD_ALIASES = {
    "6060": "EN AW-6060 T66 (extruded, 3 < t <= 25 mm)",
    "6060-T66": "EN AW-6060 T66 (extruded, 3 < t <= 25 mm)",
    "6063": "EN AW-6063 T6 (extruded, t <= 25 mm)",
    "6063-T6": "EN AW-6063 T6 (extruded, t <= 25 mm)",
    "S235": "S235 (t <= 40 mm)",
    "304": "1.4301 / 304 (hot rolled plate, t <= 75 mm)",
    "1.4301": "1.4301 / 304 (hot rolled plate, t <= 75 mm)",
}
OLD_TERRAIN = {"0": (0.003, 1.0), "I": (0.01, 1.0), "II": (0.05, 2.0), "III": (0.3, 5.0),
               "IV": (1.0, 10.0)}


def shipped(name):
    with open(datafiles.default_path(name), encoding="utf-8") as f:
        return json.load(f)


def write_temp(obj):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(obj if isinstance(obj, str) else json.dumps(obj))
    return path


class SameValuesAsBefore(unittest.TestCase):

    def test_extrusion_limits(self):
        lim = default_limits()
        for name, old in OLD_LIMITS.items():
            self.assertEqual(getattr(lim, name), old, name)
        self.assertEqual([type(v[0]) for v in lim.min_wall_curves["deep_channels"]],
                         [int] * 11)
        # a new object at each call: changing one does not change the defaults
        lim.max_wall_ratio = 1.5
        self.assertEqual(default_limits().max_wall_ratio, 2.0)

    def test_materials(self):
        self.assertEqual(list(MATERIALS), [m[0] for m in OLD_MATERIALS])
        for name, e, nu, rho, fy, src in OLD_MATERIALS:
            m = MATERIALS[name]
            self.assertEqual((m.name, m.youngs_modulus_mpa, m.poisson_ratio, m.density_kg_m3,
                              m.yield_strength_mpa, m.source), (name, e, nu, rho, fy, src))
        self.assertEqual(ALIASES, OLD_ALIASES)

    def test_wind_terrain(self):
        self.assertEqual(wind_module.TERRAIN_CATEGORIES, OLD_TERRAIN)
        self.assertEqual(list(wind_module.TERRAIN_CATEGORIES), ["0", "I", "II", "III", "IV"])
        self.assertEqual((wind_module.Z0_II, wind_module.Z_MAX, wind_module.RHO_AIR,
                          wind_module.K_I, wind_module.C_DIR, wind_module.C_SEASON,
                          wind_module.C_O), (0.05, 200.0, 1.25, 1.0, 1.0, 1.0, 1.0))

    def test_cost_example(self):
        d = load_data()
        self.assertEqual((d.currency, d.default_batch_size), ("EUR", 100))
        self.assertEqual({k: (m.density_kg_m3, m.price_per_kg, m.scrap_rate)
                          for k, m in d.materials.items()},
                         {"Aluminium": (2700.0, 2.0, 0.1), "Steel": (7850.0, 1.0, 0.2)})
        self.assertEqual({k: (p.model, p.rate, p.setup_cost, p.hours)
                          for k, p in d.processes.items()},
                         {"Extrusion": ("per_metre", 1.0, 100.0, None),
                          "Laser cutting": ("per_cut_metre", 2.0, 10.0, None),
                          "Coating": ("per_kg", 3.0, 0.0, None),
                          "Inspection": ("per_part", 1.0, 0.0, None),
                          "Bending": ("per_hour", 10.0, 10.0, 0.1)})
        s = d.purchased_parts["SCREW-EXAMPLE"]
        self.assertEqual((s.mass_kg, [(b.min_quantity, b.unit_price) for b in s.price_breaks]),
                         (0.01, [(1, 1.0), (100, 0.5), (1000, 0.2)]))
        for entry in list(d.materials.values()) + list(d.processes.values()) + [s]:
            self.assertIn("not real prices", entry.note)
        self.assertIn("NOT REAL PRICES", d.note)


class EveryValueHasASource(unittest.TestCase):

    def _all_sourced(self, obj, path, found):
        if isinstance(obj, dict):
            if set(obj) == {"value", "source"}:
                self.assertTrue(obj["source"].strip(), path)
                found.append(path)
                return
            for k, v in obj.items():
                self._all_sourced(v, path + "." + k, found)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                self._all_sourced(v, "%s[%d]" % (path, i), found)
        elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
            if not path.endswith("format_version"):
                self.fail("number without a source at %s" % path)

    def test_reference_files(self):
        for name, count in (("extrusion_limits.json", 14), ("materials.json", 30),
                            ("wind_terrain.json", 17)):
            found = []
            self._all_sourced(shipped(name), name, found)
            self.assertEqual(len(found), count, name)

    def test_thermal_values_sourced(self):
        # Every shipped thermal value names the standard it comes from.
        m = load_materials()
        for name in MATERIALS:
            for prop in ("thermal_expansion_per_k", "thermal_conductivity_w_mk"):
                self.assertIn("EN ", m.value_sources[name][prop], (name, prop))

    def test_thermal_values_optional(self):
        raw = shipped("materials.json")
        del raw["materials"][0]["thermal_expansion_per_k"]
        raw["materials"][1]["thermal_conductivity_w_mk"]["value"] = 0.0
        errs = FaultyFiles.errors(self, parse_materials, raw, MaterialsFileError)
        self.assertEqual(len(errs), 1)
        self.assertIn("materials[1].thermal_conductivity_w_mk.value", errs[0])
        raw["materials"][1]["thermal_conductivity_w_mk"]["value"] = 15.0
        ms = parse_materials(raw)
        first = ms.materials["EN AW-6060 T66 (extruded, t <= 3 mm)"]
        self.assertIsNone(first.thermal_expansion_per_k)
        self.assertFalse(first.has_thermal())

    def test_value_sources_kept(self):
        m = load_materials()
        self.assertEqual(m.value_sources["S235 (t <= 40 mm)"]["density_kg_m3"],
                         "EN 1991-1-1 Table A.4")
        w = load_wind_parameters()
        self.assertEqual(w.sources["IV.zmin_m"], "EN 1991-1-4:2005 Table 4.1")
        self.assertEqual(w.descriptions["0"], "sea or coastal area exposed to the open sea")


class UserFiles(unittest.TestCase):

    def test_own_materials_file(self):
        raw = shipped("materials.json")
        raw["materials"] = [copy.deepcopy(raw["materials"][1])]
        raw["materials"][0]["name"] = "My 6060"
        raw["materials"][0]["aliases"] = ["mine"]
        raw["materials"][0]["yield_strength_mpa"] = {"value": 140.0, "source": "my supplier"}
        path = write_temp(raw)
        try:
            ms = load_materials(path)
        finally:
            os.remove(path)
        self.assertEqual(list(ms.materials), ["My 6060"])
        self.assertEqual(ms.get("MINE").yield_strength_mpa, 140.0)
        self.assertEqual(ms.source, path)
        with self.assertRaises(ValueError):
            ms.get("6060")

    def test_own_wind_file(self):
        raw = shipped("wind_terrain.json")
        raw["parameters"]["rho_air_kg_m3"]["value"] = 1.2
        w = parse_wind_parameters(raw)
        a = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", parameters=w)
        b = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", rho=1.2)
        self.assertEqual(a.qp, b.qp)
        # explicit factors still override the file
        c = peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II", rho=1.25, parameters=w)
        self.assertAlmostEqual(c.qp, 993.84, delta=0.01)

    def test_own_limits_file(self):
        raw = shipped("extrusion_limits.json")
        raw["limits"] = {"max_wall_ratio": {"value": 1.8, "source": "my extruder"}}
        lim = parse_limits(raw)
        self.assertEqual(lim.max_wall_ratio, 1.8)
        self.assertIsNone(lim.max_ccd_mm)
        self.assertIsNone(lim.min_wall_curves)
        path = write_temp(raw)
        try:
            self.assertEqual(load_limits(path).max_wall_ratio, 1.8)
        finally:
            os.remove(path)


class FaultyFiles(unittest.TestCase):

    def errors(self, parse, raw, error):
        with self.assertRaises(error) as cm:
            parse(raw)
        return cm.exception.errors

    def assertError(self, errors, *fragments):
        for e in errors:
            if all(f in e for f in fragments):
                return
        self.fail("no error containing %r in %r" % (fragments, errors))

    def test_missing_source(self):
        raw = shipped("materials.json")
        raw["materials"][0]["poisson_ratio"] = {"value": 0.3, "source": " "}
        raw["materials"][1]["density_kg_m3"] = {"value": 2700.0}
        raw["materials"][2]["youngs_modulus_mpa"] = 70000.0
        errs = self.errors(parse_materials, raw, MaterialsFileError)
        self.assertError(errs, "materials[0].poisson_ratio.source", "non-empty")
        self.assertError(errs, "materials[1].density_kg_m3", "missing key 'source'")
        self.assertError(errs, "materials[2].youngs_modulus_mpa", "expected an object")

    def test_bad_values(self):
        raw = shipped("materials.json")
        raw["materials"][0]["poisson_ratio"]["value"] = 0.5
        raw["materials"][1]["yield_strength_mpa"]["value"] = -1
        raw["materials"][4]["aliases"] = ["6063"]
        errs = self.errors(parse_materials, raw, MaterialsFileError)
        self.assertError(errs, "materials[0].poisson_ratio.value", "[0, 0.5)")
        self.assertError(errs, "materials[1].yield_strength_mpa.value", "> 0")
        self.assertError(errs, "duplicate alias '6063'")

    def test_wrong_format(self):
        raw = shipped("wind_terrain.json")
        raw["format"] = "design-checks/materials"
        raw["terrain_categories"][0]["z0_m"]["value"] = "0.003"
        del raw["parameters"]["c_o"]
        errs = self.errors(parse_wind_parameters, raw, WindFileError)
        self.assertError(errs, "format: expected")
        self.assertError(errs, "terrain_categories[0].z0_m.value", "expected a number")
        self.assertError(errs, "parameters", "missing key 'c_o'")

    def test_limits_errors(self):
        raw = shipped("extrusion_limits.json")
        raw["limits"]["hollow_aspect_ratio"]["value"] = [[1.5]]
        raw["limits"]["max_ccd_wrong"] = {"value": 1.0, "source": "x"}
        raw["rule_sources"]["ccdd"] = "x"
        errs = self.errors(parse_limits, raw, LimitsFileError)
        self.assertError(errs, "limits.hollow_aspect_ratio.value")
        self.assertError(errs, "unknown key 'max_ccd_wrong'")
        self.assertError(errs, "rule_sources", "unknown key 'ccdd'")

    def test_zmin_above_z0(self):
        # zmin <= z0 gives ln(z / z0) <= 0 at zmin: negative qp or a division by zero.
        for zmin in (0.5, 1.0):
            raw = shipped("wind_terrain.json")
            cat = [c for c in raw["terrain_categories"] if c["name"] == "IV"][0]
            i = raw["terrain_categories"].index(cat)
            cat["zmin_m"]["value"] = zmin       # z0 = 1 m
            errs = self.errors(parse_wind_parameters, raw, WindFileError)
            self.assertError(errs, "terrain_categories[%d].zmin_m" % i, "greater than z0_m")

    def test_wall_curve_names(self):
        raw = shipped("extrusion_limits.json")
        curves = raw["limits"]["min_wall_curves"]["value"]
        curves["hollow"] = curves.pop("hollows_and_semi_hollows")
        errs = self.errors(parse_limits, raw, LimitsFileError)
        self.assertError(errs, "limits.min_wall_curves", "unknown curve 'hollow'")
        raw = shipped("extrusion_limits.json")
        del raw["limits"]["min_wall_curves"]["value"]["deep_channels"]
        errs = self.errors(parse_limits, raw, LimitsFileError)
        self.assertError(errs, "limits.min_wall_curves", "missing curve 'deep_channels'")

    def test_names_and_aliases_without_case(self):
        raw = shipped("materials.json")
        raw["materials"][4]["aliases"] = ["s235"]                 # alias of S235, other case
        errs = self.errors(parse_materials, raw, MaterialsFileError)
        self.assertError(errs, "materials[4].aliases", "duplicate alias 's235'")
        raw = shipped("materials.json")
        raw["materials"][4]["aliases"] = [raw["materials"][3]["name"].upper()]
        errs = self.errors(parse_materials, raw, MaterialsFileError)
        self.assertError(errs, "materials[4].aliases", "already the name of")
        raw = shipped("materials.json")
        raw["materials"][4]["aliases"] = ["x", "X"]
        errs = self.errors(parse_materials, raw, MaterialsFileError)
        self.assertError(errs, "materials[4].aliases", "duplicate alias 'X'")
        raw = shipped("materials.json")
        raw["materials"][4]["name"] = "6063"                      # an alias of another
        errs = self.errors(parse_materials, raw, MaterialsFileError)
        self.assertError(errs, "materials[4].name", "duplicate '6063'")

    def test_json_problems(self):
        path = write_temp('{"format": "design-checks/materials",\n "format": 1}')
        try:
            with self.assertRaises(MaterialsFileError) as cm:
                load_materials(path)
        finally:
            os.remove(path)
        self.assertIn("duplicate key 'format'", str(cm.exception))
        self.assertIn("invalid materials data in", str(cm.exception))
        with self.assertRaises(WindFileError) as cm:
            load_wind_parameters(os.path.join(datafiles.DATA_DIR, "no_such_file.json"))
        self.assertIn("cannot read", str(cm.exception))
        self.assertTrue(issubclass(LimitsFileError, ValueError))


if __name__ == "__main__":
    unittest.main()
