# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Cost check: commands and task panels (imported in GUI mode only).

- DesignChecks_CostAssign: record a material, processes or a purchased
  part on the selected objects (properties of the group "Cost").
- DesignChecks_CostEstimate: cost the selection, or the whole active
  document, and show the report in a task panel (table, totals, CSV export).
- DesignChecks_CostData: choose and check the cost data file.

The path of the cost data file is kept in the user parameters
(BaseApp/Preferences/Mod/DesignChecks/Cost/DataFile); when it is empty, the
example file shipped with the extension is used (placeholder prices).
"""

import FreeCAD as App
import FreeCADGui as Gui

from .. import bridge
from .. import gui_common as ui
from .. import preferences
from ..core.cost import DataError, load_data
from ..core.cost.assignment import SEVERAL, edits, merge_assignments
from . import DISCLAIMER, ICON_PATH, estimate
from .adapter import assign, clear_assignment, read_assignment

QtCore, QtGui, QtWidgets = ui.QtCore, ui.QtGui, ui.QtWidgets
TOOL = "Cost check"
KEY = "cost_data"
_COLORS = ui.LINE_COLORS


def _browse(parent, current=""):
    return ui.browse_json(parent, "Cost data file", current)


def _store_path(path):
    preferences.set_path(KEY, "" if path == preferences.default_file(KEY) else path)


def _load(parent):
    """CostData of the file in use (preferences, else the shipped example).
    Returns None and shows the validation errors when the file is invalid."""
    path = preferences.data_file(KEY)
    try:
        return load_data(path)
    except DataError as exc:
        QtWidgets.QMessageBox.warning(parent, TOOL, str(exc))
        return None


def _money(v):
    return "-" if v is None else "%.2f" % v


def _mass(v):
    return "-" if v is None else "%.3f" % v


# ---------------------------------------------------------------------------
# Report panel
# ---------------------------------------------------------------------------

class ReportTaskPanel(ui.ResultPanel):
    # six columns fit the task panel without scrolling; unit mass and the split
    # between material and process costs are in the row details (click a row)
    COLUMNS = ["Part", "Qty", "Material / ref", "kg", "Cost", "Status"]

    def __init__(self, target, data):
        super().__init__("Cost estimate", ICON_PATH)
        self.target = target
        self.data = data
        self.report = None
        layout = self.layout
        self.data_row = ui.DataFileRow("Data file:", preferences.data_file(KEY),
                                       self._data_changed, "Cost data file")
        layout.addWidget(self.data_row)
        # a form row: the field goes under its label when the task view is narrow
        batch_form = QtWidgets.QFormLayout()
        row = QtWidgets.QHBoxLayout()
        self.batch = QtWidgets.QSpinBox()
        self.batch.setRange(1, 10 ** 9)
        self.batch.setValue(data.default_batch_size)
        row.addWidget(self.batch, 1)
        again = QtWidgets.QPushButton("Recalculate")
        again.clicked.connect(self.refresh)
        row.addWidget(again)
        batch_form.addRow("Batch size (assemblies):", row)
        layout.addLayout(batch_form)
        self.table = ui.new_table(self.COLUMNS)
        self.table.cellClicked.connect(self._on_click)
        self.table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        layout.addWidget(self.table)
        self.totals = QtWidgets.QLabel("")
        self.totals.setWordWrap(True)
        layout.addWidget(self.totals)
        self.note = ui.detail_label()
        layout.addWidget(self.note)
        warn = QtWidgets.QLabel("<i>%s</i>" % DISCLAIMER)
        warn.setWordWrap(True)
        layout.addWidget(warn)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(ui.button("Export CSV...", self._export))
        buttons.addWidget(ui.button("Print to Report view", self._print))
        layout.addLayout(buttons)
        self.refresh()

    def _data_changed(self, path):
        try:
            self.data = load_data(path)
        except DataError as exc:
            QtWidgets.QMessageBox.warning(self.form, TOOL, str(exc))
            return
        _store_path(path)
        self.data_row.set_path(path)
        self.refresh()

    def refresh(self):
        try:
            with ui.wait_cursor():
                self.report = estimate(self.target, self.data, self.batch.value())
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self.form, "Cost check", str(exc))
            return
        r = self.report
        self.table.setRowCount(len(r.lines))
        for row, ln in enumerate(r.lines):
            cells = [ln.label, str(ln.quantity), ln.material or "-", _mass(ln.total_mass_kg),
                     _money(ln.total_cost), ln.status]
            tip = "Cost basis: %s" % ln.basis
            if ln.message:
                tip += "\n" + ln.message
            for col, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                item.setToolTip(tip)
                if col in (1, 3, 4):
                    item.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                color = _COLORS.get(ln.status)
                if col == 5 and color is not None:
                    item.setForeground(QtGui.QBrush(color))
                self.table.setItem(row, col, item)
        rows = max(3, min(len(r.lines), 14))
        self.table.setMinimumHeight(self.table.horizontalHeader().height()
                                    + rows * self.table.verticalHeader().defaultSectionSize() + 6)
        c = r.currency
        text = ("<b>Total per assembly: %s %s</b>, %s kg<br>Per batch of %d: %s %s"
                % (_money(r.total_cost), c, _mass(r.total_mass_kg), r.batch_size,
                   _money(r.batch_cost), c))
        if not r.complete:
            text += ("<br><b>Incomplete:</b> %d unassigned, %d in error, not in the totals."
                     % (len(r.unassigned), len(r.errors)))
        posts = ", ".join("%s %.0f %%" % (n, 100 * (s or 0)) for n, _, s in r.breakdown())
        if posts:
            text += "<br>Breakdown: " + posts
        self.totals.setText(text)
        self.note.setText("kg and Cost are per assembly (unit value x quantity). "
                          "Click a row for the unit mass and the cost details.")

    def _on_click(self, row, _col):
        ln = self.report.lines[row]
        lines = ["%s (x%d): %s" % (ln.label, ln.quantity, ln.status)]
        if ln.status == "ok":
            first = ("purchase %s" % _money(ln.purchase_cost) if ln.kind == "purchased"
                     else "material %s" % _money(ln.material_cost))
            lines.append("unit mass %s kg; %s, processes %s, total %s"
                         % (_mass(ln.unit_mass_kg), first, _money(ln.process_cost),
                            _money(ln.total_cost)))
        if ln.message:
            lines.append(ln.message)
        lines += ["%s %s: %s = %s per assembly" % (i.category, i.name, i.explanation,
                                                   _money(i.line_cost)) for i in ln.items]
        self.note.setText("\n".join(lines))
        bridge.select_object(*ln.key.split("#", 1))

    def _export(self):
        if self.report is None:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self.form, "Export CSV", "cost.csv",
                                                        "CSV (*.csv)")
        if not path:
            return
        try:
            self.report.write_csv(path)
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self.form, "Cost check", str(exc))

    def _print(self):
        if self.report is not None:
            ui.print_to_report_view(self.report.to_text())


# ---------------------------------------------------------------------------
# Assignment panel
# ---------------------------------------------------------------------------

class AssignTaskPanel(ui.TaskPanel):
    """Assignment of one or several objects. The panel shows what the
    objects have in common ("(several values)" where they differ) and
    writes back only the fields the user changed."""

    NONE = "(none)"

    def __init__(self, objects, data):
        super().__init__("Cost assignment", ICON_PATH)
        self.objects = objects
        self.data = data
        self.changed = set()
        current = merge_assignments(read_assignment(o) for o in objects)
        layout = self.layout
        names = ", ".join(o.Label for o in objects)
        head = QtWidgets.QLabel("<b>%d object(s):</b> %s" % (len(objects), names))
        head.setWordWrap(True)
        layout.addWidget(head)
        form = QtWidgets.QFormLayout()
        self.material = QtWidgets.QComboBox()
        self.material.addItems([self.NONE] + list(data.materials))
        self._select(self.material, current["material"])
        form.addRow("Material:", self.material)
        self.purchased = QtWidgets.QComboBox()
        self.purchased.addItems([self.NONE] + list(data.purchased_parts))
        self._select(self.purchased, current["purchased"])
        form.addRow("or purchased part:", self.purchased)
        layout.addLayout(form)
        layout.addWidget(QtWidgets.QLabel("Processes (checked ones, in this order):"))
        self.processes = QtWidgets.QListWidget()
        several = current["processes"] == SEVERAL
        shown = [] if several else list(current["processes"])
        if several:
            for o in objects:
                shown += [n for n in read_assignment(o)["processes"] if n not in shown]
            note = QtWidgets.QLabel(
                SEVERAL + ": the objects have different processes; they are kept unless you "
                "change the list, which then replaces them on every object (only the checked "
                "ones).")
            note.setWordWrap(True)
            layout.addWidget(note)
        names = shown + [n for n in data.processes if n not in shown]
        for n in names:
            known = n in data.processes
            item = QtWidgets.QListWidgetItem(n if known else "%s (not in the data file)" % n)
            item.setData(QtCore.Qt.UserRole, n)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            if several:
                state = QtCore.Qt.PartiallyChecked if n in shown else QtCore.Qt.Unchecked
            else:
                state = QtCore.Qt.Checked if n in shown else QtCore.Qt.Unchecked
            item.setCheckState(state)
            if known:
                p = data.processes[n]
                item.setToolTip("model %s, rate %g per %s, setup %g"
                                % (p.model, p.rate, p.unit, p.setup_cost))
            self.processes.addItem(item)
        self.processes.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        layout.addWidget(self.processes)
        over = QtWidgets.QFormLayout()
        self.extrusion = self._spin(current["extrusion_length_mm"], " mm")
        over.addRow("Extruded length (0 = auto):", self.extrusion)
        self.cut = self._spin(current["cut_length_mm"], " mm")
        over.addRow("Cut length (0 = auto):", self.cut)
        self.hours = self._spin(current["hours"], " h", decimals=4)
        over.addRow("Hours per part (0 = data):", self.hours)
        layout.addLayout(over)
        layout.addWidget(ui.button("Remove the cost properties", self._clear))
        # what the user changes (connected after the initial values)
        self.material.currentIndexChanged.connect(self._material_changed)
        self.purchased.currentIndexChanged.connect(self._purchased_changed)
        self.processes.itemChanged.connect(lambda *_a: self.changed.add("processes"))
        self.processes.model().rowsMoved.connect(lambda *_a: self.changed.add("processes"))
        for box, name in ((self.extrusion, "extrusion_length_mm"),
                          (self.cut, "cut_length_mm"), (self.hours, "hours")):
            box.valueChanged.connect(lambda _v, n=name: self.changed.add(n))

    @staticmethod
    def _spin(value, suffix, decimals=3):
        s = QtWidgets.QDoubleSpinBox()
        s.setDecimals(decimals)
        s.setSuffix(suffix)
        if value == SEVERAL:
            # the minimum shows the special text: -1 means "unchanged"
            s.setRange(-1.0, 1e9)
            s.setSpecialValueText(SEVERAL)
            s.setValue(-1.0)
        else:
            s.setRange(0.0, 1e9)
            s.setValue(value or 0.0)
        return s

    def _select(self, combo, name):
        if not name:
            return
        if combo.findText(name) < 0:
            combo.addItem(name)  # keep an assignment unknown to the data file
        combo.setCurrentIndex(combo.findText(name))

    def _material_changed(self, index):
        self.changed.add("material")
        if index > 0 and self.material.currentText() != SEVERAL:
            self.purchased.setCurrentIndex(0)

    def _purchased_changed(self, index):
        self.changed.add("purchased")
        if index > 0 and self.purchased.currentText() != SEVERAL:
            self.material.setCurrentIndex(0)

    def _value(self, combo):
        text = combo.currentText()
        return "" if text == self.NONE else text

    def _checked(self):
        out = []
        for k in range(self.processes.count()):
            item = self.processes.item(k)
            partial = item.checkState() == QtCore.Qt.PartiallyChecked
            if partial and "processes" not in self.changed:
                return SEVERAL
            if item.checkState() == QtCore.Qt.Checked:  # half-checked once edited: not kept
                out.append(item.data(QtCore.Qt.UserRole))
        return out

    @staticmethod
    def _number(box):
        return SEVERAL if box.value() < 0 else box.value()

    def values(self):
        """The values shown in the panel (SEVERAL where left unchanged)."""
        return {"material": self._value(self.material),
                "purchased": self._value(self.purchased), "processes": self._checked(),
                "extrusion_length_mm": self._number(self.extrusion),
                "cut_length_mm": self._number(self.cut), "hours": self._number(self.hours)}

    def _clear(self):
        doc = self.objects[0].Document
        doc.openTransaction("Remove cost properties")
        for o in self.objects:
            clear_assignment(o)
        doc.commitTransaction()
        Gui.Control.closeDialog()

    def accept(self):
        doc = self.objects[0].Document
        doc.openTransaction("Cost assignment")
        try:
            changes = edits(self.changed, self.values())
            for o in self.objects:
                assign(o, **changes)
        except Exception as exc:
            doc.abortTransaction()
            QtWidgets.QMessageBox.warning(self.form, TOOL, str(exc))
            return False
        doc.commitTransaction()
        Gui.Control.closeDialog()
        return True


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

class AssignCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Assign cost data",
            "ToolTip": "Give the selected objects a material and processes, or a "
                       "purchased part reference, from the cost data file.",
        }

    def IsActive(self):
        return App.ActiveDocument is not None and bool(Gui.Selection.getSelection())

    def Activated(self):
        if ui.busy(TOOL):
            return
        data = _load(Gui.getMainWindow())
        if data is not None:
            ui.show_panel(AssignTaskPanel(bridge.selected_objects(), data), TOOL)


class EstimateCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Estimate cost",
            "ToolTip": "Mass and estimated cost price of the selection, or of the whole "
                       "document when nothing is selected.",
        }

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        if ui.busy(TOOL):
            return
        data = _load(Gui.getMainWindow())
        if data is None:
            return
        target = bridge.selected_objects() or App.ActiveDocument
        ui.show_panel(ReportTaskPanel(target, data), TOOL)


class ChooseDataCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Choose cost data file...",
            "ToolTip": "Select and check the JSON file with your materials, processes "
                       "and purchased parts.",
        }

    def IsActive(self):
        return True

    def Activated(self):
        if ui.busy(TOOL):
            return
        path = _browse(Gui.getMainWindow(), preferences.data_file(KEY))
        if not path:
            return
        try:
            data = load_data(path)
        except DataError as exc:
            ui.warn(TOOL, exc)
            return
        _store_path(path)
        App.Console.PrintMessage(
            "Cost check: %s loaded: %d materials, %d processes, %d purchased parts.\n"
            % (path, len(data.materials), len(data.processes), len(data.purchased_parts)))


COMMANDS = {
    "DesignChecks_CostData": ChooseDataCommand(),
    "DesignChecks_CostAssign": AssignCommand(),
    "DesignChecks_CostEstimate": EstimateCommand(),
}
