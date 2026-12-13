# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Wind check: command and task panel (imported in GUI mode only).

The materials and the terrain categories come from the data files in use
(preferences, else the files shipped with the extension)."""

import FreeCAD as App

from .. import bridge
from .. import fem_gui as fg
from .. import gui_common as ui
from ..core.wind import Limits, Material
from ..core.wind import peak_velocity_pressure
from . import ICON_PATH, check, materials, wind_parameters

QtWidgets = ui.QtWidgets
TOOL = "Wind check"

_CUSTOM = fg.CUSTOM
_GRAVITY = {"-Z": (0, 0, -1), "-Y": (0, -1, 0), "-X": (-1, 0, 0),
            "+Z": (0, 0, 1), "+Y": (0, 1, 0), "+X": (1, 0, 0)}


_spin = fg.spin


class WindCheckTaskPanel(ui.ResultPanel):
    """Inputs (faces, pressure, material, limits) and results in one panel."""

    def __init__(self):
        super().__init__(TOOL, ICON_PATH)
        self.obj = None
        self.fixed = []
        self.loaded = None
        self.report = None
        self.marker = ui.Marker()
        self.materials = materials().materials
        self.params = wind_parameters()
        layout = self.layout
        layout.addWidget(self._faces_group())
        layout.addWidget(self._pressure_group())
        layout.addWidget(self._material_group())
        layout.addWidget(self._limits_group())
        layout.addWidget(ui.button("Run check", self._run))
        self.head = ui.detail_label()
        layout.addWidget(self.head)
        self.table = ui.check_table()
        self.table.cellClicked.connect(self._on_click)
        layout.addWidget(self.table)
        self.note = ui.detail_label()
        layout.addWidget(self.note)
        self.print_button = ui.button("Print report to the Report view", self._print,
                                      enabled=False)
        layout.addWidget(self.print_button)
        self._update_wind()
        self._material_changed()

    # --- input groups -------------------------------------------------

    def _faces_group(self):
        box = QtWidgets.QGroupBox("Faces")
        grid = QtWidgets.QGridLayout(box)
        self.fixed_label = QtWidgets.QLabel("Fixed: none")
        self.fixed_label.setWordWrap(True)
        self.loaded_label = QtWidgets.QLabel("Loaded: none")
        self.loaded_label.setWordWrap(True)
        add_fixed = QtWidgets.QPushButton("Add selected as fixed")
        add_fixed.clicked.connect(self._add_fixed)
        set_loaded = QtWidgets.QPushButton("Set selected as loaded")
        set_loaded.clicked.connect(self._set_loaded)
        clear = QtWidgets.QPushButton("Clear")
        clear.clicked.connect(self._clear_faces)
        grid.addWidget(self.fixed_label, 0, 0)
        grid.addWidget(add_fixed, 0, 1)
        grid.addWidget(self.loaded_label, 1, 0)
        grid.addWidget(set_loaded, 1, 1)
        grid.addWidget(clear, 2, 1)
        return box

    def _pressure_group(self):
        box = QtWidgets.QGroupBox("Pressure")
        form = QtWidgets.QFormLayout(box)
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["Net pressure given", "EN 1991-1-4 peak pressure x cp,net"])
        self.mode.currentIndexChanged.connect(self._update_wind)
        form.addRow(self.mode)
        self.direct = _spin(1000.0, -1e6, 1e6, 1, "Pa")
        self.direct.setToolTip("> 0 pushes on the loaded face, < 0 suction")
        form.addRow("Net pressure", self.direct)
        self.terrain = QtWidgets.QComboBox()
        self.terrain.addItems(list(self.params.terrain_categories))
        if "II" in self.params.terrain_categories:
            self.terrain.setCurrentText("II")
        self.z = _spin(10.0, 0.1, 200.0, 2, "m")
        self.vb0 = _spin(26.0, 1.0, 100.0, 2, "m/s")
        prm = self.params
        self.cdir = _spin(prm.c_dir, 0.01, 2.0, 3)
        self.cseason = _spin(prm.c_season, 0.01, 2.0, 3)
        self.co = _spin(prm.c_o, 0.01, 3.0, 3)
        # kI follows the terrain category (its "k_i" in the data file, else
        # parameters.k_i) as long as the user has not typed another value.
        self._ki_default = prm.category_k_i(self.terrain.currentText())
        self.ki = _spin(self._ki_default, 0.01, 3.0, 4)
        self.ki.setToolTip("Turbulence factor kI. Default: the value of the terrain category "
                           "in the wind data file; a value you type is kept when the "
                           "terrain changes.")
        self.rho = _spin(prm.rho_air, 0.5, 2.0, 3, "kg/m3")
        self.cp = _spin(1.0, -10.0, 10.0, 3)
        self.cp.setToolTip("Net pressure coefficient of the element (EN 1991-1-4 "
                           "section 7). Not guessed by the tool.")
        self.wind_widgets = []
        for label, w in (("Terrain category", self.terrain), ("Height z", self.z),
                         ("vb,0", self.vb0), ("cdir", self.cdir), ("cseason", self.cseason),
                         ("co(z)", self.co), ("kI", self.ki), ("Air density", self.rho),
                         ("cp,net (yours)", self.cp)):
            form.addRow(label, w)
            self.wind_widgets.append(w)
            if w is self.terrain:
                w.currentIndexChanged.connect(self._terrain_changed)
            elif isinstance(w, QtWidgets.QComboBox):
                w.currentIndexChanged.connect(self._update_wind)
            else:
                w.valueChanged.connect(self._update_wind)
        self.wind_label = QtWidgets.QLabel("")
        self.wind_label.setWordWrap(True)
        form.addRow(self.wind_label)
        self.self_weight = QtWidgets.QCheckBox("Add self weight, gravity towards")
        self.gravity = QtWidgets.QComboBox()
        self.gravity.addItems(list(_GRAVITY))
        form.addRow(self.self_weight, self.gravity)
        return box

    def _material_group(self):
        box = QtWidgets.QGroupBox("Material")
        form = QtWidgets.QFormLayout(box)
        self.material = QtWidgets.QComboBox()
        self.material.addItems(list(self.materials) + [_CUSTOM])
        self.material.currentIndexChanged.connect(self._material_changed)
        form.addRow(self.material)
        self.e = _spin(70000.0, 1.0, 1e7, 0, "MPa")
        self.nu = _spin(0.3, 0.0, 0.499, 3)
        self.density = _spin(2700.0, 1.0, 1e5, 0, "kg/m3")
        self.fy = _spin(150.0, 0.1, 1e5, 1, "MPa")
        for label, w in (("E", self.e), ("Poisson ratio", self.nu), ("Density", self.density),
                         ("fy (f0)", self.fy)):
            form.addRow(label, w)
        self.material_source = QtWidgets.QLabel("")
        self.material_source.setWordWrap(True)
        form.addRow(self.material_source)
        return box

    def _limits_group(self):
        box = QtWidgets.QGroupBox("Limits and mesh")
        form = QtWidgets.QFormLayout(box)
        self.gamma = _spin(1.0, 0.5, 5.0, 3)
        self.gamma.setToolTip("Partial factor gamma_M: stress limit fy / gamma_M")
        self.span = _spin(0.0, 0.0, 1e6, 1, "mm")
        self.span.setToolTip("Reference length L of the deflection limit L / n; 0: no limit")
        self.ratio = _spin(200.0, 1.0, 1e5, 0)
        self.ratio.setToolTip("n of L / n: your choice, not a rule of a standard")
        self.mesh = _spin(0.0, 0.0, 1e5, 2, "mm")
        self.mesh.setToolTip("Maximum element size; 0: automatic")
        form.addRow("gamma_M", self.gamma)
        form.addRow("Span L (0: none)", self.span)
        form.addRow("n of L / n", self.ratio)
        form.addRow("Mesh size (0: auto)", self.mesh)
        return box

    # --- input handlers -----------------------------------------------

    def _add_fixed(self):
        try:
            obj, faces = bridge.selected_faces()
        except ValueError as exc:
            self.head.setText(str(exc))
            return
        if self.obj is not None and obj is not self.obj:
            self.head.setText("The faces must belong to %s." % self.obj.Label)
            return
        self.obj = obj
        for f in faces:
            if f not in self.fixed:
                self.fixed.append(f)
        self._show_faces()

    def _set_loaded(self):
        try:
            obj, faces = bridge.selected_faces()
        except ValueError as exc:
            self.head.setText(str(exc))
            return
        if self.obj is not None and obj is not self.obj:
            self.head.setText("The faces must belong to %s." % self.obj.Label)
            return
        if len(faces) != 1:
            self.head.setText("Select exactly one loaded face.")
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
        self.head.setText("")

    def _ki_is_default(self):
        # the spin box keeps 4 decimals: compare at that precision
        return abs(self.ki.value() - round(self._ki_default, 4)) < 0.5e-4

    def _terrain_changed(self, *_args):
        """kI takes the value of the new category, unless the user changed it."""
        new_default = self.params.category_k_i(self.terrain.currentText())
        if self._ki_is_default():
            self.ki.blockSignals(True)
            self.ki.setValue(new_default)
            self.ki.blockSignals(False)
        self._ki_default = new_default
        self._update_wind()

    def _wind(self):
        # kI left at the category value: None, so that the exact value of the
        # data file is used and its origin noted in the result.
        k_i = None if self._ki_is_default() else self.ki.value()
        return peak_velocity_pressure(
            z=self.z.value(), vb0=self.vb0.value(), terrain=self.terrain.currentText(),
            cdir=self.cdir.value(), cseason=self.cseason.value(), co=self.co.value(),
            k_i=k_i, rho=self.rho.value(), cp_net=self.cp.value(),
            parameters=self.params)

    def _update_wind(self, *_args):
        use_wind = self.mode.currentIndex() == 1
        self.direct.setEnabled(not use_wind)
        for w in self.wind_widgets:
            w.setEnabled(use_wind)
        if not use_wind:
            self.wind_label.setText("")
            return
        try:
            w = self._wind()
            text = "qp(z) = %.1f Pa (kI = %g), net pressure = %.1f Pa" % (
                w.qp, w.k_i, w.net_pressure)
            if w.notes:
                text += "<br>" + "<br>".join(w.notes)
        except ValueError as exc:
            text = str(exc)
        self.wind_label.setText(text)

    def _material_changed(self, *_args):
        name = self.material.currentText()
        custom = name == _CUSTOM
        for w in (self.e, self.nu, self.density, self.fy):
            w.setEnabled(custom)
        if custom:
            self.material_source.setText("Values given by the user")
            return
        m = self.materials[name]
        self.e.setValue(m.youngs_modulus_mpa)
        self.nu.setValue(m.poisson_ratio)
        self.density.setValue(m.density_kg_m3)
        self.fy.setValue(m.yield_strength_mpa)
        self.material_source.setText("Source: " + m.source)

    def _selected_material(self):
        name = self.material.currentText()
        if name != _CUSTOM:
            return self.materials[name]
        return Material("custom", self.e.value(), self.nu.value(), self.density.value(),
                        self.fy.value(), "user")

    # --- run and results ----------------------------------------------

    def _run(self):
        try:
            if self.obj is None or not self.fixed:
                raise ValueError("Add at least one fixed face.")
            if self.mode.currentIndex() == 1:
                pressure = self._wind()
            else:
                pressure = self.direct.value()
            span = self.span.value() or None
            limits = Limits(gamma_m=self.gamma.value(), span_mm=span,
                            deflection_ratio=self.ratio.value())
            with ui.wait_cursor():
                report = check(self.obj, self.fixed, self.loaded, pressure,
                               self._selected_material(), limits=limits,
                               self_weight=self.self_weight.isChecked(),
                               gravity_direction=_GRAVITY[self.gravity.currentText()],
                               mesh_size_mm=self.mesh.value() or None)
        except Exception as exc:
            ui.warn(TOOL, exc)
            return
        self._show(report)

    def _show(self, report):
        self.report = report
        self.marker.remove()
        self.head.setText("<b>%s</b><br>Overall status: %s<br>Pressure: %s Pa%s"
                          % (report.source or "Part", report.status,
                             ui.fmt(report.pressure_pa),
                             " + self weight" if report.self_weight else ""))
        ui.fill_check_table(self.table, report.checks)
        self.note.setText("Linear elastic check only: no buckling, fatigue or dynamic "
                          "effect. Peak stress at fixed faces depends on the mesh. "
                          "Print the report for the full reservations.")
        self.print_button.setEnabled(True)

    def _on_click(self, row, _col):
        if self.report is None:
            return
        c = self.report.checks[row]
        self.note.setText(ui.check_detail(c))
        if c.location is None:
            self.marker.remove()
            return
        ui.show_marker(self.marker, c.location, TOOL)

    def _print(self):
        if self.report is not None:
            ui.print_to_report_view(self.report.to_text())


class WindCheckCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Wind check",
            "ToolTip": "Check that a solid withstands a uniform wind pressure on one face "
                       "(Gmsh + CalculiX, linear elastic).",
        }

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        if ui.busy(TOOL):
            return
        try:
            panel = WindCheckTaskPanel()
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


COMMANDS = {"DesignChecks_Wind": WindCheckCommand()}
