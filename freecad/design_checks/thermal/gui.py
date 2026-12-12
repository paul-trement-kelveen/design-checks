# SPDX-License-Identifier: LGPL-2.1-or-later
"""Thermal check: command and task panel (imported in GUI mode only).

The materials come from the materials data file in use (preferences, else
the file shipped with the extension)."""

import FreeCAD as App
import FreeCADGui as Gui

from .. import bridge
from .. import fem_gui as fg
from .. import gui_common as ui
from ..preferences import load
from . import ICON_PATH, check

QtWidgets = ui.QtWidgets
TOOL = "Thermal check"

NOT_COMPUTED = ("Solar radiation and heat exchanges with the air are NOT computed: give the "
                "temperatures yourself (measured, or from a separate thermal study).")


class ThermalCheckTaskPanel(ui.ResultPanel):
    """Parts and their materials, fixed faces, temperatures, limits and
    results in one panel."""

    def __init__(self):
        super().__init__(TOOL, ICON_PATH)
        self.materials = load("materials").materials
        self.parts = []          # document objects, one material each
        self.combos = []         # material combo of each part
        self.fixed = []          # [(object, "FaceN")]
        self.face1 = self.face2 = None
        layout = self.layout
        layout.addWidget(self._parts_group())
        layout.addWidget(self._faces_group())
        layout.addWidget(self._load_group())
        self.custom = fg.CustomMaterialBox("Custom material (rows set to it)", thermal=True)
        self.custom.show(None)
        layout.addWidget(self.custom.widget)
        self.limits = fg.LimitsGroup("Reference length L of the limit L / n on the max "
                                     "displacement (bending deflection with face "
                                     "temperatures); 0: no limit")
        layout.addWidget(self.limits.widget)
        self.results = fg.ResultArea(
            self, TOOL, self._run,
            "Linear elastic, steady state. " + NOT_COMPUTED + " No buckling check. Print the "
            "report for the full reservations.")
        self._mode_changed()

    # --- input groups -------------------------------------------------

    def _parts_group(self):
        box = QtWidgets.QGroupBox("Parts and materials")
        layout = QtWidgets.QVBoxLayout(box)
        self.parts_table = ui.new_table(["Part", "Material"])
        self.parts_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.parts_table)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(ui.button("Add selected objects", self._add_parts))
        row.addWidget(ui.button("Clear", self._clear_parts))
        layout.addLayout(row)
        self.source_label = ui.detail_label()
        layout.addWidget(self.source_label)
        hint = ui.detail_label()
        hint.setText("Several parts of different materials are bonded at their contact "
                     "faces (they must touch without overlapping).")
        layout.addWidget(hint)
        return box

    def _faces_group(self):
        box = QtWidgets.QGroupBox("Fixed faces")
        grid = QtWidgets.QGridLayout(box)
        self.fixed_label = QtWidgets.QLabel(fg.faces_text("Fixed", []))
        self.fixed_label.setWordWrap(True)
        grid.addWidget(self.fixed_label, 0, 0)
        grid.addWidget(ui.button("Add selected as fixed", self._add_fixed), 0, 1)
        grid.addWidget(ui.button("Clear", self._clear_fixed), 1, 1)
        free = ui.detail_label()
        free.setText("No fixed face: free expansion; the tool holds the part on 3 vertices "
                     "that block only its rigid body motions (no stress from them).")
        grid.addWidget(free, 2, 0, 1, 2)
        return box

    def _load_group(self):
        box = QtWidgets.QGroupBox("Temperatures")
        form = QtWidgets.QFormLayout(box)
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["Uniform temperature change", "Temperatures on two faces"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        form.addRow(self.mode)
        self.reference = fg.spin(20.0, -273.0, 2000.0, 2, "degC",
                                 "Temperature at which the part is stress free (as assembled)")
        form.addRow("Reference temperature", self.reference)
        self.final = fg.spin(70.0, -273.0, 2000.0, 2, "degC", "Temperature of the whole part")
        form.addRow("Final temperature", self.final)
        self.face1_label = QtWidgets.QLabel("Face 1: none")
        self.face1_button = ui.button("Set selected as face 1", lambda: self._set_face(1))
        form.addRow(self.face1_label, self.face1_button)
        self.t1 = fg.spin(60.0, -273.0, 2000.0, 2, "degC")
        form.addRow("Face 1 temperature", self.t1)
        self.face2_label = QtWidgets.QLabel("Face 2: none")
        self.face2_button = ui.button("Set selected as face 2", lambda: self._set_face(2))
        form.addRow(self.face2_label, self.face2_button)
        self.t2 = fg.spin(20.0, -273.0, 2000.0, 2, "degC")
        form.addRow("Face 2 temperature", self.t2)
        self.face_widgets = [self.face1_button, self.t1, self.face2_button, self.t2]
        note = ui.detail_label()
        note.setText(NOT_COMPUTED + " With face temperatures, the other faces are adiabatic "
                     "and the conduction is steady.")
        form.addRow(note)
        return box

    # --- input handlers -----------------------------------------------

    def _mode_changed(self, *_args):
        faces = self.mode.currentIndex() == 1
        self.final.setEnabled(not faces)
        for w in self.face_widgets:
            w.setEnabled(faces)

    def _add_part(self, obj):
        if obj in self.parts:
            return
        if not bridge.has_solid(obj) or len(obj.Shape.Solids) != 1:
            raise ValueError("%s must hold exactly one solid." % obj.Label)
        self.parts.append(obj)
        combo = QtWidgets.QComboBox()
        combo.addItems(list(self.materials) + [fg.CUSTOM])
        combo.currentIndexChanged.connect(self._show_sources)
        self.combos.append(combo)
        row = self.parts_table.rowCount()
        self.parts_table.setRowCount(row + 1)
        self.parts_table.setItem(row, 0, QtWidgets.QTableWidgetItem(obj.Label))
        self.parts_table.setCellWidget(row, 1, combo)
        self.parts_table.resizeColumnsToContents()
        self._show_sources()

    def _add_parts(self):
        objs = bridge.selected_objects()
        if not objs:
            self.results.head.setText("Select one or more solids.")
            return
        try:
            for o in objs:
                self._add_part(o)
        except ValueError as exc:
            self.results.head.setText(str(exc))

    def _clear_parts(self):
        self.parts, self.combos = [], []
        self.parts_table.setRowCount(0)
        self._clear_fixed()
        self.face1 = self.face2 = None
        self._show_faces()
        self._show_sources()

    def _show_sources(self, *_args):
        lines = []
        for obj, combo in zip(self.parts, self.combos):
            name = combo.currentText()
            if name == fg.CUSTOM:
                lines.append("%s: custom values below" % obj.Label)
            else:
                m = self.materials[name]
                lines.append("%s: %s" % (obj.Label, m.source if m.has_thermal() else
                                         m.source + " (no thermal values: choose another)"))
        self.source_label.setText("<br>".join(lines))

    def _selected(self):
        """(object, [faces]) of the selection; the object is added to the
        parts when it is not there yet."""
        obj, faces = bridge.selected_faces()
        if obj not in self.parts:
            self._add_part(obj)
        return obj, faces

    def _add_fixed(self):
        try:
            obj, faces = self._selected()
        except ValueError as exc:
            self.results.head.setText(str(exc))
            return
        for f in faces:
            if (obj, f) not in self.fixed:
                self.fixed.append((obj, f))
        self._show_faces()

    def _clear_fixed(self):
        self.fixed = []
        self._show_faces()

    def _set_face(self, which):
        try:
            obj, faces = self._selected()
        except ValueError as exc:
            self.results.head.setText(str(exc))
            return
        if len(faces) != 1:
            self.results.head.setText("Select exactly one face.")
            return
        if which == 1:
            self.face1 = (obj, faces[0])
        else:
            self.face2 = (obj, faces[0])
        self._show_faces()

    def _show_faces(self):
        self.fixed_label.setText(fg.faces_text("Fixed", self.fixed))
        for label, ref, n in ((self.face1_label, self.face1, 1), (self.face2_label,
                                                                   self.face2, 2)):
            label.setText("Face %d: %s" % (n, "%s.%s" % (ref[0].Label, ref[1]) if ref
                                           else "none"))
        self.results.head.setText("")

    # --- run ----------------------------------------------------------

    def _ref(self, ref):
        obj, name = ref
        if len(self.parts) == 1:
            return name
        return (self.parts.index(obj), name)

    def _run(self):
        try:
            if not self.parts:
                raise ValueError("Add the part (select it and click \"Add selected "
                                 "objects\").")
            mats = []
            for combo in self.combos:
                name = combo.currentText()
                mats.append(self.custom.material() if name == fg.CUSTOM
                            else self.materials[name])
            fixed = [self._ref(r) for r in self.fixed]
            kwargs = {}
            if self.mode.currentIndex() == 1:
                if self.face1 is None or self.face2 is None:
                    raise ValueError("Set face 1 and face 2.")
                kwargs["face_temperatures"] = [(self._ref(self.face1), self.t1.value()),
                                               (self._ref(self.face2), self.t2.value())]
                head = ("Face temperatures %s and %s degC, reference %s degC"
                        % (ui.fmt(self.t1.value()), ui.fmt(self.t2.value()),
                           ui.fmt(self.reference.value())))
            else:
                kwargs["final_temperature_c"] = self.final.value()
                head = ("Uniform change from %s to %s degC"
                        % (ui.fmt(self.reference.value()), ui.fmt(self.final.value())))
            solid = self.parts[0] if len(self.parts) == 1 else list(self.parts)
            material = mats[0] if len(mats) == 1 else mats
            with ui.wait_cursor():
                report = check(solid, fixed, material, self.reference.value(),
                               limits=self.limits.limits(),
                               mesh_size_mm=self.limits.mesh_size(), **kwargs)
        except Exception as exc:
            ui.warn(TOOL, exc)
            return
        self.results.show(report, head)


class ThermalCheckCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Thermal check",
            "ToolTip": "Deformation and stress of a part under a temperature change (uniform, "
                       "or temperatures on two faces); several bonded materials allowed "
                       "(Gmsh + CalculiX, linear elastic). Solar radiation is not computed.",
        }

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
        try:
            panel = ThermalCheckTaskPanel()
        except ValueError as exc:  # a data file in use is invalid
            ui.warn(TOOL, exc)
            return
        # Pre-fill from the selection: selected solids become the parts,
        # selected faces fixed faces.
        try:
            obj, faces = bridge.selected_faces()
            panel._add_part(obj)
            panel.fixed = [(obj, f) for f in faces]
            panel._show_faces()
        except ValueError:
            try:
                for o in bridge.selected_objects():
                    if bridge.has_solid(o):
                        panel._add_part(o)
            except ValueError:
                pass
        Gui.Control.showDialog(panel)


COMMANDS = {"DesignChecks_Thermal": ThermalCheckCommand()}
