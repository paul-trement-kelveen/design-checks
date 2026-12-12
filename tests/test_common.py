# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Shared pieces: report helpers, release detection of compat.py (with
stand-in objects, no FreeCAD), preferences outside FreeCAD, and imports
that must not pull FreeCAD in."""

try:  # package tests (discover -s tests -t .) or top-level modules (-s tests)
    from . import _repo  # noqa: F401
except ImportError:
    import _repo  # noqa: F401

import json
import os
import subprocess
import sys
import tempfile
import unittest

from freecad.design_checks import compat, preferences
from freecad.design_checks.core import datafiles
from freecad.design_checks.core.report import (Check, check_notes_lines, check_table_lines,
                                               fmt, worst_status)


class Report(unittest.TestCase):

    def test_status_and_format(self):
        checks = [Check("a", 1.0, "mm", 2.0, "ok"), Check("b", None, "", None, "info")]
        self.assertEqual(worst_status(checks), "ok")
        checks.append(Check("c", 3.0, "mm", 2.0, "warning", "too thick", (1.0, 2.5)))
        self.assertEqual(worst_status(checks), "warning")
        checks.append(Check("d", 3.0, "", 2.0, "fail"))
        self.assertEqual(worst_status(checks), "fail")
        with self.assertRaises(ValueError):
            Check("e", 1.0, "", None, "bad")
        self.assertEqual((fmt(None), fmt(2.50), fmt(1e6), fmt(3, "mm"), fmt(0.0)),
                         ("-", "2.5", "1e+06", "3 mm", "0"))
        table = check_table_lines(checks)
        self.assertTrue(table[0].startswith("Check"))
        self.assertEqual(len(table), 6)
        notes = check_notes_lines(checks)
        self.assertEqual(notes[-1], "- c: too thick at (1, 2.5)")
        self.assertEqual(check_notes_lines(checks[:2]), [])


class _Solver:
    """1.1: an enumeration property, a bool is refused."""

    def __setattr__(self, name, value):
        if not isinstance(value, str):
            raise TypeError("enumeration")
        object.__setattr__(self, name, value)


class _Solver263:
    """26.3: a boolean property, a string is refused."""

    def __setattr__(self, name, value):
        if not isinstance(value, bool):
            raise TypeError("bool expected")
        object.__setattr__(self, name, value)


class _Tool11:
    def __init__(self, mesh):
        self.mesh, self.calls = mesh, []

    def get_tmp_file_paths(self, param_working_dir=None, create=False):
        self.calls.append(("paths", param_working_dir, create))

    def load_properties(self):
        self.calls.append("load")

    def update_mesh_data(self):
        self.calls.append("data")

    def get_gmsh_command(self):
        self.calls.append("command")

    def write_gmsh_input_files(self):
        self.calls.append("write")


class _Tool263(_Tool11):
    def get_tmp_file_paths(self):
        self.calls.append("paths")

    def prepare(self):
        self.calls.append("prepare")


class _Mesh263:
    WorkingDirectory = ""


class _App:
    def __init__(self, accepted):
        self.accepted, self.calls = accepted, []

    def newDocument(self, name, **kwargs):
        self.calls.append(kwargs)
        if set(kwargs) - self.accepted:
            raise TypeError("unexpected keyword")
        return (name, kwargs)


class Compat(unittest.TestCase):

    def test_set_linear(self):
        s = _Solver()
        compat.set_linear(s)
        self.assertEqual(s.GeometricalNonlinearity, "linear")
        s = _Solver263()
        compat.set_linear(s)
        self.assertIs(s.GeometricalNonlinearity, False)

    def test_gmsh_tool_and_prepare(self):
        mesh = object()
        tool = compat.gmsh_tool(mesh, "W", tool_class=_Tool11)
        compat.gmsh_prepare(tool, "W")
        self.assertEqual(tool.calls, ["load", "data", ("paths", "W", False), "command", "write"])
        mesh = _Mesh263()
        tool = compat.gmsh_tool(mesh, "W", tool_class=_Tool263)
        self.assertEqual(mesh.WorkingDirectory, "W")
        compat.gmsh_prepare(tool, "W")
        self.assertEqual(tool.calls, ["prepare"])

    def test_gmsh_input_file(self):
        fd, path = tempfile.mkstemp(suffix=".geo")
        os.close(fd)
        try:
            t = _Tool11(None)
            t.temp_file_geo = path
            self.assertEqual(compat.gmsh_input_file(t), path)
            t = _Tool263(None)
            t.model_file = path
            self.assertEqual(compat.gmsh_input_file(t), path)
        finally:
            os.remove(path)
        t = _Tool263(None)
        t.model_file = path  # removed: not written
        with self.assertRaises(RuntimeError):
            compat.gmsh_input_file(t)

    def test_initial_temperature(self):
        class Init11:
            PropertiesList = ["References", "initialTemperature"]

        class Init263:
            PropertiesList = ["References", "InitialTemperature"]

        a, b = Init11(), Init263()
        compat.set_initial_temperature(a, 293.15)
        compat.set_initial_temperature(b, 293.15)
        self.assertEqual(a.initialTemperature, "293.15 K")
        self.assertEqual(b.InitialTemperature, "293.15 K")
        with self.assertRaises(RuntimeError):
            compat.set_initial_temperature(type("X", (), {"PropertiesList": []})(), 1.0)

    def test_thermomech(self):
        class Solver10:
            pass

        class Solver11(Solver10):
            ThermoMechType = "uncoupled"

        s = Solver10()
        compat.set_thermomech(s)
        self.assertEqual((s.AnalysisType, s.ThermoMechSteadyState), ("thermomech", True))
        self.assertFalse(hasattr(s, "ThermoMechType"))
        s = Solver11()
        compat.set_thermomech(s)
        self.assertEqual(s.ThermoMechType, "coupled")

    def test_rigid_body_detection(self):
        class NoRigidBody:
            pass

        class RigidBody:
            def __init__(self, enums):
                self.PropertiesList = ["MomentX", "MomentY", "MomentZ", "RotationalModeX",
                                       "ReferenceNode", "References"]
                self.enums, self.Name = enums, "RigidBodyProbe"

            def getEnumerationsOfProperty(self, _name):
                return self.enums

        class Fem:
            def __init__(self, enums):
                self.enums = enums

            def makeConstraintRigidBody(self, _doc, _name):
                return RigidBody(self.enums)

        class Doc:
            removed = []

            def removeObject(self, name):
                self.removed.append(name)

        self.assertFalse(compat.has_rigid_body_moment(NoRigidBody(), None))
        self.assertTrue(compat.has_rigid_body_moment(Fem(["Free"]), None))
        doc = Doc()
        self.assertTrue(compat.has_rigid_body_moment(Fem(["Free", "Constraint", "Load"]), doc))
        self.assertFalse(compat.has_rigid_body_moment(Fem(["Free", "Constraint"]), doc))
        self.assertEqual(doc.removed, ["RigidBodyProbe", "RigidBodyProbe"])
        with self.assertRaises(RuntimeError):
            compat.make_rigid_body_moment(doc, [], (0, 0, 0), (0, 0, 1), NoRigidBody())

    def test_result_temperatures(self):
        self.assertEqual(compat.result_temperatures(type("R", (), {"Temperature": [1.0]})()),
                         [1.0])
        self.assertEqual(compat.result_temperatures(object()), [])

    def test_new_document(self):
        self.assertEqual(compat.new_document("D", _App({"hidden", "temp"})),
                         ("D", {"hidden": True, "temp": True}))
        app = _App({"hidden"})
        self.assertEqual(compat.new_document("D", app), ("D", {"hidden": True}))
        self.assertEqual(len(app.calls), 2)
        self.assertEqual(compat.new_document("D", _App(set())), ("D", {}))


class Preferences(unittest.TestCase):

    def test_shipped_files_outside_freecad(self):
        if "FreeCAD" in sys.modules:
            self.skipTest("run inside FreeCAD")
        for key, (_g, _p, filename, _label) in preferences.FILES.items():
            self.assertEqual(preferences.stored_path(key), "")
            self.assertEqual(preferences.data_file(key), datafiles.default_path(filename))
            self.assertTrue(os.path.isfile(preferences.data_file(key)), key)
            self.assertTrue(preferences.is_default(key))
            self.assertIsNotNone(preferences.load(key))
        with self.assertRaises(RuntimeError):
            preferences.set_path("cost_data", "x.json")

    def test_no_freecad_import(self):
        # In a fresh interpreter (this one may already hold FreeCAD): import
        # the package, its core and the 5 tool modules, then list the
        # FreeCAD and Qt modules loaded.
        # FreeCAD's own Python ships a "freecad" package whose __init__
        # imports FreeCAD: what it loads is the baseline, and the repository
        # copy of the extension is put first in the namespace.
        code = (
            "import json, os, sys\n"
            "import freecad\n"
            "before = set(sys.modules)\n"
            "ns = os.path.join(%r, 'freecad')\n"
            "freecad.__path__[:] = [ns] + [p for p in freecad.__path__ if p != ns]\n"
            "import freecad.design_checks, freecad.design_checks.core\n"
            "assert os.path.normcase(freecad.design_checks.__file__).startswith("
            "os.path.normcase(ns)), freecad.design_checks.__file__\n"
            "import freecad.design_checks.cost, freecad.design_checks.extrusion\n"
            "import freecad.design_checks.thermal, freecad.design_checks.torsion\n"
            "import freecad.design_checks.wind\n"
            "bad = ('FreeCAD', 'FreeCADGui', 'Part', 'Fem', 'PySide', 'PySide2', 'PySide6')\n"
            "import json, sys  # again: FreeCAD 26.3's start-up may clear __main__ names\n"
            "new = set(sys.modules) - before\n"
            "print(json.dumps(sorted(m for m in new if m.split('.')[0] in bad)))\n")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = code % root
        exe = sys.executable
        if not exe or "python" not in os.path.basename(exe).lower():
            self.skipTest("no plain Python interpreter to start (%r)" % exe)
        env = dict(os.environ, PYTHONPATH=root)
        out = subprocess.run([exe, "-I", "-c", "import sys; sys.path.insert(0, %r)\n%s"
                              % (root, code)], cwd=root, env=env, capture_output=True,
                             text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout.strip().splitlines()[-1]), [])

    def test_tool_api_uses_data_files(self):
        from freecad.design_checks import wind
        self.assertEqual(wind.get_material("6060").yield_strength_mpa, 150.0)
        r = wind.peak_velocity_pressure(z=10.0, vb0=26.0, terrain="II")
        self.assertAlmostEqual(r.qp, 993.84, delta=0.01)
        from freecad.design_checks import thermal, torsion
        self.assertEqual(thermal.get_material("S235").thermal_expansion_per_k, 12e-6)
        self.assertEqual(torsion.get_material("304").youngs_modulus_mpa, 200000.0)



class PanelNumbers(unittest.TestCase):

    def test_small_values_not_shown_as_zero(self):
        from freecad.design_checks.core.report import fmt
        self.assertEqual(fmt(0.0004), "0.0004")
        self.assertEqual(fmt(1.23456), "1.235")
        # the panels (gui_common needs Qt: read its source) use this fmt
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "freecad", "design_checks", "gui_common.py")
        with open(path, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("from .core.report import fmt as report_fmt", src)
        self.assertNotIn("def fmt(", src)


if __name__ == "__main__":
    unittest.main()
