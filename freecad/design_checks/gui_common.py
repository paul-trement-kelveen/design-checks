# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Interface bricks shared by the tools (imported in GUI mode only): task
panel, result table, detail zone, 3D marker, data file row."""

import FreeCAD as App
import FreeCADGui as Gui

from .compat import qt
from .core.report import fmt as report_fmt

QtCore, QtGui, QtWidgets = qt()

# Colours of the status text: mid tones that stay readable on light and dark themes.
STATUS_COLORS = {
    "ok": QtGui.QColor(60, 170, 80),
    "info": None,
    "warning": QtGui.QColor(225, 150, 20),
    "fail": QtGui.QColor(220, 60, 60),
}
# Colours of the status of a cost line.
LINE_COLORS = {
    "ok": None,
    "unassigned": QtGui.QColor(225, 150, 20),
    "error": QtGui.QColor(220, 60, 60),
}


# fmt: numbers as in the text reports (4 significant digits below 1e-3, so
# that 0.0004 mm does not show as 0)
fmt = report_fmt


def warn(title, message, parent=None):
    QtWidgets.QMessageBox.warning(parent or Gui.getMainWindow(), title, str(message))


class wait_cursor:
    """Context manager: wait cursor during a computation."""

    def __enter__(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)

    def __exit__(self, *_exc):
        QtWidgets.QApplication.restoreOverrideCursor()
        return False


def print_to_report_view(text):
    App.Console.PrintMessage(text + "\n")


# The task panels of this extension that were shown (to tell them from the
# task dialog of another tool: a sketch, a Pad in progress...).
_SHOWN = []


def _is_open(panel):
    """True while the form of panel is in the task view (its widget is
    deleted or unparented when the dialog closes; FreeCAD 26 also sets the
    form attribute of a closed panel to None)."""
    form = getattr(panel, "form", None)
    if form is None:
        return False
    try:
        return form.parentWidget() is not None
    except RuntimeError:  # C++ object already deleted
        return False


def show_panel(panel, title="Design Checks"):
    """Show panel and return True. A panel of this extension that is open is
    replaced (its 3D marker removed first); the task dialog of another tool
    is never closed: the user is told to finish it and nothing opens
    (returns False)."""
    if busy(title):
        return False
    if Gui.Control.activeDialog():
        ours = [p for p in _SHOWN if _is_open(p)]
        for p in ours:
            if getattr(p, "marker", None) is not None:
                p.marker.remove()
        Gui.Control.closeDialog()
    del _SHOWN[:]
    _SHOWN.append(panel)
    fit_narrow(panel.form)
    Gui.Control.showDialog(panel)
    return True


def fit_narrow(form):
    """Let a panel shrink to the width of the task view: FreeCAD 26 does not
    widen the task view to the minimum width of a panel, so the right part
    of a wide panel was cut off. Combo boxes stop asking for the width of
    their longest item and form rows put the field under its label when the
    row is too wide (no fixed width anywhere)."""
    for combo in form.findChildren(QtWidgets.QComboBox):
        combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
    for layout in form.findChildren(QtWidgets.QFormLayout):
        layout.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)


def foreign_dialog_open():
    """True when a task dialog that is not one of this extension is open."""
    return bool(Gui.Control.activeDialog()) and not any(_is_open(p) for p in _SHOWN)


def busy(title="Design Checks"):
    """When the task dialog of another tool is open, tell the user and
    return True (the command then opens nothing)."""
    if not foreign_dialog_open():
        return False
    warn(title, "Another task is in progress in the Tasks panel (a sketch, a feature being "
                "edited...). Finish it with OK or Cancel, then run the command again.")
    return True


# ---------------------------------------------------------------------------
# Task panels
# ---------------------------------------------------------------------------

class TaskPanel:
    """Base of the task panels: a form with a title, an icon and a vertical
    layout (self.layout). OK and Cancel buttons (FreeCAD's default); both
    close the panel unless accept() / reject() are overridden."""

    def __init__(self, title, icon_path):
        self.marker = None
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(title)
        self.form.setWindowIcon(QtGui.QIcon(icon_path))
        self.layout = QtWidgets.QVBoxLayout(self.form)

    def close_panel(self):
        if self.marker is not None:
            self.marker.remove()
        Gui.Control.closeDialog()
        return True

    def reject(self):
        return self.close_panel()

    def accept(self):
        return self.close_panel()


class ResultPanel(TaskPanel):
    """Task panel showing results: a single Close button."""

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Close


def detail_label():
    """The detail zone under a table: a word-wrapped label."""
    label = QtWidgets.QLabel("")
    label.setWordWrap(True)
    return label


def button(text, callback, enabled=True):
    b = QtWidgets.QPushButton(text)
    b.clicked.connect(callback)
    b.setEnabled(enabled)
    return b


# ---------------------------------------------------------------------------
# Result tables
# ---------------------------------------------------------------------------

def new_table(columns, rows=0):
    """Read-only table, whole rows selected, no row header."""
    table = QtWidgets.QTableWidget(rows, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    table.verticalHeader().setVisible(False)
    return table


def check_table():
    """Table of checks: Status, Check, Value, Limit. The task panel is
    narrow: message and source go in the tooltip and the detail zone."""
    table = new_table(["Status", "Check", "Value", "Limit"])
    table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
    return table


def fill_check_table(table, checks, no_scroll_bars=False):
    """Fill a check_table() with core.report.Check rows and show every row
    without an inner scroll bar (the task view scrolls)."""
    table.setRowCount(len(checks))
    for row, c in enumerate(checks):
        unit = (" " + c.unit) if c.unit else ""
        cells = [c.status, c.name,
                 fmt(c.value) + (unit if c.value is not None else ""),
                 fmt(c.limit) + (unit if c.limit is not None else "")]
        tip = c.message
        if c.source:
            tip = (tip + "\n" if tip else "") + "Source: " + c.source
        if c.location is not None:
            tip = (tip + "\n" if tip else "") + "Click to mark the location in the 3D view."
        for col, text in enumerate(cells):
            item = QtWidgets.QTableWidgetItem(text)
            if tip:
                item.setToolTip(tip)
            color = STATUS_COLORS.get(c.status)
            if col == 0 and color is not None:
                item.setForeground(QtGui.QBrush(color))
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            table.setItem(row, col, item)
    table.resizeColumnsToContents()
    table.resizeRowsToContents()
    table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
    if no_scroll_bars:
        table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    height = table.horizontalHeader().height() + 2 * table.frameWidth()
    height += sum(table.rowHeight(r) for r in range(table.rowCount()))
    table.setMinimumHeight(height)
    if no_scroll_bars:
        table.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)


def check_detail(check):
    """Text of the detail zone for a clicked check."""
    return check.message + ("\nSource: " + check.source if check.source else "")


# ---------------------------------------------------------------------------
# 3D marker
# ---------------------------------------------------------------------------

class Marker:
    """A single point marker in the active 3D view."""

    def __init__(self):
        self.node = None
        self.coords = None
        self.view = None

    def show(self, point):
        from pivy import coin
        if self.node is None:
            view = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
            if view is None or not hasattr(view, "getSceneGraph"):
                return
            self.view = view
            self.node = coin.SoAnnotation()
            color = coin.SoBaseColor()
            color.rgb.setValue(0.9, 0.1, 0.1)
            self.coords = coin.SoCoordinate3()
            marker = coin.SoMarkerSet()
            marker.markerIndex = Gui.getMarkerIndex("CIRCLE_FILLED", 9)
            self.node.addChild(color)
            self.node.addChild(self.coords)
            self.node.addChild(marker)
            view.getSceneGraph().addChild(self.node)
        self.coords.point.setValue(point[0], point[1], point[2])

    def remove(self):
        if self.node is not None and self.view is not None:
            try:
                self.view.getSceneGraph().removeChild(self.node)
            except Exception:
                pass
        self.node = self.coords = self.view = None


def show_marker(marker, point, tool):
    """Show the marker at point; a failure is only a warning (the marker is
    a convenience)."""
    try:
        marker.show(point)
    except Exception as exc:
        App.Console.PrintWarning("%s: cannot show marker: %s\n" % (tool, exc))


# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------

def browse_json(parent, title, current=""):
    path, _ = QtWidgets.QFileDialog.getOpenFileName(
        parent, title, current, "Data file (*.json);;All files (*)")
    return path


class DataFileRow(QtWidgets.QWidget):
    """Read-only path of a data file, a Browse button and, optionally, a
    Default button going back to the file shipped with the extension.
    on_change(path) is called with the chosen path ("" for the default)."""

    def __init__(self, label, path, on_change, title="Data file", default_button=False):
        super().__init__()
        self.on_change = on_change
        self.title = title
        # the label above the path and the buttons: the row fits a narrow task view
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addWidget(QtWidgets.QLabel(label))
        row = QtWidgets.QHBoxLayout()
        column.addLayout(row)
        self.edit = QtWidgets.QLineEdit(path)
        self.edit.setReadOnly(True)
        self.edit.setToolTip(path)
        row.addWidget(self.edit, 1)
        row.addWidget(button("Browse...", self._browse))
        if default_button:
            row.addWidget(button("Default", self._default))

    def set_path(self, path):
        self.edit.setText(path)
        self.edit.setToolTip(path)

    def _browse(self):
        path = browse_json(self, self.title, self.edit.text())
        if path:
            self.on_change(path)

    def _default(self):
        self.on_change("")
