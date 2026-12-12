# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Torsion check: command and task panel (imported in GUI mode only).

The materials come from the materials data file in use (preferences, else
the file shipped with the extension)."""

import FreeCAD as App

from .. import bridge
from .. import fem_gui as fg
from .. import gui_common as ui
from ..preferences import load
from . import ICON_PATH, check

QtWidgets = ui.QtWidgets
TOOL = "Torsion check"

_AXES = {"Normal of the loaded face": None, "X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0),
         "Z": (0.0, 0.0, 1.0)}


class TorsionCheckTaskPanel(ui.ResultPanel):
    """Faces, torque, material, limits and results in one panel."""

    def __init__(self):
        super().__init__(TOOL, ICON_PATH)
        self.obj = None
        self.fixed = []
        self.loaded = None
        layout = self.layout
        layout.addWidget(self._faces_group())
        layout.addWidget(self._torque_group())
        self.material = fg.MaterialGroup(load("materials").materials)
        layout.addWidget(self.material.widget)
        self.limits = fg.LimitsGroup()
        layout.addWidget(self.limits.widget)
        self.results = fg.ResultArea(
            self, TOOL, self._run,
            "Linear elastic check only. The loaded face turns as one rigid body and the fixed "
            "faces are fully fixed: warping is held at both ends. Print the report for the "
            "full reservations.")

    def _faces_group(self):
        box = QtWidgets.QGroupBox("Faces")
        grid = QtWidgets.QGridLayout(box)
        self.fixed_label = QtWidgets.QLabel("Fixed: none")
        self.fixed_label.setWordWrap(True)
        self.loaded_label = QtWidgets.QLabel("Loaded: none")
        self.loaded_label.setWordWrap(True)
        grid.addWidget(self.fixed_label, 0, 0)
        grid.addWidget(ui.button("Add selected as fixed", self._add_fixed), 0, 1)
        grid.addWidget(self.loaded_label, 1, 0)
        grid.addWidget(ui.button("Set selected as loaded", self._set_loaded), 1, 1)
        grid.addWidget(ui.button("Clear", self._clear_faces), 2, 1)
        return box

    def _torque_group(self):
        box = QtWidgets.QGroupBox("Torque")
        form = QtWidgets.QFormLayout(box)
        self.torque = fg.spin(100.0, -1e7, 1e7, 3, "N.m",
                              "Positive by the right-hand rule about the axis")
        form.addRow("Torque", self.torque)
        self.axis = QtWidgets.QComboBox()
        self.axis.addItems(list(_AXES))
        self.axis.setToolTip("Direction of the torque, through the centre of mass of the "
                             "loaded face")
        form.addRow("Axis", self.axis)
        return box

    def _selection(self):
        obj, faces = bridge.selected_faces()
        if self.obj is not None and obj is not self.obj:
            raise ValueError("The faces must belong to %s." % self.obj.Label)
        return obj, faces

    def _add_fixed(self):
        try:
            obj, faces = self._selection()
        except ValueError as exc:
            self.results.head.setText(str(exc))
            return
        self.obj = obj
        for f in faces:
            if f not in self.fixed:
                self.fixed.append(f)
        self._show_faces()

    def _set_loaded(self):
        try:
            obj, faces = self._selection()
        except ValueError as exc:
            self.results.head.setText(str(exc))
            return
        if len(faces) != 1:
            self.results.head.setText("Select exactly one loaded face.")
            return
        self.obj = obj
        self.loaded = faces[0]
        self._show_faces()

    def _clear_faces(self):
        self.obj = None
        self.fixed = []
        self.loaded = None
        self._show_faces()

    def _show_faces(self):
        prefix = (self.obj.Label + ": ") if self.obj is not None else ""
        self.fixed_label.setText("Fixed: " + (prefix + ", ".join(self.fixed)
                                              if self.fixed else "none"))
        self.loaded_label.setText("Loaded: " + (prefix + self.loaded
                                                if self.loaded else "none"))
        self.results.head.setText("")

    def _run(self):
        try:
            if self.obj is None or not self.fixed:
                raise ValueError("Add at least one fixed face.")
            if self.loaded is None:
                raise ValueError("Set the loaded face.")
            with ui.wait_cursor():
                report = check(self.obj, self.fixed, self.loaded, self.torque.value(),
                               self.material.material(), axis=_AXES[self.axis.currentText()],
                               limits=self.limits.limits(),
                               mesh_size_mm=self.limits.mesh_size())
        except Exception as exc:
            ui.warn(TOOL, exc)
            return
        r = report.results
        self.results.show(report, "Torque %s N.m: twist %s deg, %s deg/m"
                          % (ui.fmt(r.torque_nm), ui.fmt(r.twist_deg),
                             ui.fmt(r.twist_deg_per_m)))


class TorsionCheckCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Torsion check",
            "ToolTip": "Twist angle, stress and torsional stiffness of a solid under a torque "
                       "on one face (Gmsh + CalculiX, linear elastic).",
        }

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        if ui.busy(TOOL):
            return
        try:
            panel = TorsionCheckTaskPanel()
        except ValueError as exc:  # a data file in use is invalid
            ui.warn(TOOL, exc)
            return
        # Pre-fill from the selection: selected faces become fixed faces.
        try:
            obj, faces = bridge.selected_faces()
            panel.obj = obj
            panel.fixed = faces
            panel._show_faces()
        except ValueError:
            pass
        ui.show_panel(panel, TOOL)


COMMANDS = {"DesignChecks_Torsion": TorsionCheckCommand()}
