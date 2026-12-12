# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Interface bricks of the thermal and torsion panels (imported in GUI mode
only): number boxes, the material group (materials data file or custom
values) and the limits and mesh group."""

from . import gui_common as ui
from .core.fem import Limits
from .core.wind import Material

QtWidgets = ui.QtWidgets

CUSTOM = "Custom material"


def spin(value, minimum, maximum, decimals=3, suffix="", tip=""):
    box = QtWidgets.QDoubleSpinBox()
    box.setDecimals(decimals)
    box.setRange(minimum, maximum)
    box.setValue(value)
    if suffix:
        box.setSuffix(" " + suffix)
    if tip:
        box.setToolTip(tip)
    return box


class CustomMaterialBox:
    """Group with the values of a custom material: E, nu, density, fy and,
    with thermal=True, alpha and lambda. `widget` is the QGroupBox."""

    def __init__(self, title="Custom material", thermal=False):
        self.thermal = thermal
        self.widget = QtWidgets.QGroupBox(title)
        form = QtWidgets.QFormLayout(self.widget)
        self.e = spin(70000.0, 1.0, 1e7, 0, "MPa")
        self.nu = spin(0.3, 0.0, 0.499, 3)
        self.density = spin(2700.0, 1.0, 1e5, 0, "kg/m3")
        self.fy = spin(150.0, 0.1, 1e5, 1, "MPa")
        rows = [("E", self.e), ("Poisson ratio", self.nu), ("Density", self.density),
                ("fy (f0)", self.fy)]
        if thermal:
            self.alpha = spin(23.0, 0.001, 1000.0, 3, "1e-6/K",
                              "Linear thermal expansion coefficient")
            self.conductivity = spin(200.0, 0.001, 1e4, 3, "W/(m K)", "Thermal conductivity")
            rows += [("alpha", self.alpha), ("lambda", self.conductivity)]
        for label, w in rows:
            form.addRow(label, w)
        self.source = QtWidgets.QLabel("")
        self.source.setWordWrap(True)
        form.addRow(self.source)

    def widgets(self):
        out = [self.e, self.nu, self.density, self.fy]
        if self.thermal:
            out += [self.alpha, self.conductivity]
        return out

    def show(self, mat):
        """Show the values of a material of the file (read only), or make
        the boxes editable for a custom material (mat None)."""
        for w in self.widgets():
            w.setEnabled(mat is None)
        if mat is None:
            self.source.setText("Values given by the user")
            return
        self.e.setValue(mat.youngs_modulus_mpa)
        self.nu.setValue(mat.poisson_ratio)
        self.density.setValue(mat.density_kg_m3)
        self.fy.setValue(mat.yield_strength_mpa)
        if self.thermal:
            if mat.thermal_expansion_per_k is not None:
                self.alpha.setValue(mat.thermal_expansion_per_k * 1e6)
            if mat.thermal_conductivity_w_mk is not None:
                self.conductivity.setValue(mat.thermal_conductivity_w_mk)
        text = "Source: " + mat.source
        if self.thermal and not mat.has_thermal():
            text += " (no thermal values in the materials file)"
        self.source.setText(text)

    def material(self, name="custom"):
        kwargs = {}
        if self.thermal:
            kwargs = {"thermal_expansion_per_k": self.alpha.value() * 1e-6,
                      "thermal_conductivity_w_mk": self.conductivity.value()}
        return Material(name, self.e.value(), self.nu.value(), self.density.value(),
                        self.fy.value(), "user", **kwargs)


class MaterialGroup:
    """A materials combo (the materials data file in use, then "Custom
    material") above a CustomMaterialBox showing its values."""

    def __init__(self, materials, thermal=False):
        self.materials = materials
        self.widget = QtWidgets.QGroupBox("Material")
        layout = QtWidgets.QVBoxLayout(self.widget)
        self.combo = QtWidgets.QComboBox()
        self.combo.addItems(list(materials) + [CUSTOM])
        self.combo.currentIndexChanged.connect(self.changed)
        layout.addWidget(self.combo)
        self.values = CustomMaterialBox("Values", thermal)
        layout.addWidget(self.values.widget)
        self.changed()

    def changed(self, *_args):
        name = self.combo.currentText()
        self.values.show(None if name == CUSTOM else self.materials[name])

    def material(self):
        name = self.combo.currentText()
        if name == CUSTOM:
            return self.values.material()
        return self.materials[name]


class LimitsGroup:
    """gamma_M, span L, n of L / n and mesh size."""

    def __init__(self, deflection_tip="Reference length L of the deflection limit L / n; "
                                      "0: no limit"):
        self.widget = QtWidgets.QGroupBox("Limits and mesh")
        form = QtWidgets.QFormLayout(self.widget)
        self.gamma = spin(1.0, 0.5, 5.0, 3, tip="Partial factor gamma_M: stress limit "
                                                 "fy / gamma_M")
        self.span = spin(0.0, 0.0, 1e6, 1, "mm", deflection_tip)
        self.ratio = spin(200.0, 1.0, 1e5, 0, tip="n of L / n: your choice, not a rule of a "
                                                   "standard")
        self.mesh = spin(0.0, 0.0, 1e5, 2, "mm", "Maximum element size; 0: automatic")
        form.addRow("gamma_M", self.gamma)
        form.addRow("Span L (0: none)", self.span)
        form.addRow("n of L / n", self.ratio)
        form.addRow("Mesh size (0: auto)", self.mesh)

    def limits(self):
        return Limits(gamma_m=self.gamma.value(), span_mm=self.span.value() or None,
                      deflection_ratio=self.ratio.value())

    def mesh_size(self):
        return self.mesh.value() or None


class ResultArea:
    """Run button, header, check table, detail zone and print button of a
    finite element panel; `report` is the last report shown."""

    def __init__(self, panel, tool, run, note):
        self.tool = tool
        self.note_text = note
        self.report = None
        self.marker = ui.Marker()
        panel.marker = self.marker
        layout = panel.layout
        layout.addWidget(ui.button("Run check", run))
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

    def show(self, report, head):
        self.report = report
        self.marker.remove()
        self.head.setText("<b>%s</b><br>Overall status: %s<br>%s"
                          % (report.source or "Part", report.status, head))
        ui.fill_check_table(self.table, report.checks)
        self.note.setText(self.note_text)
        self.print_button.setEnabled(True)

    def _on_click(self, row, _col):
        if self.report is None:
            return
        c = self.report.checks[row]
        self.note.setText(ui.check_detail(c))
        if c.location is None:
            self.marker.remove()
            return
        ui.show_marker(self.marker, c.location, self.tool)

    def _print(self):
        if self.report is not None:
            ui.print_to_report_view(self.report.to_text())


def faces_text(prefix, refs):
    """'Fixed: Box.Face1, Box.Face2' from [(object, "FaceN"), ...]."""
    if not refs:
        return prefix + ": none"
    return prefix + ": " + ", ".join("%s.%s" % (o.Label, n) for o, n in refs)


__all__ = ["CUSTOM", "CustomMaterialBox", "LimitsGroup", "MaterialGroup", "ResultArea",
           "faces_text", "spin"]
