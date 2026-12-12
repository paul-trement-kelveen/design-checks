# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Extrusion check: command and task panel (imported in GUI mode only)."""

import FreeCAD as App
import FreeCADGui as Gui

from .. import bridge
from .. import gui_common as ui
from ..preferences import load
from . import ICON_PATH, check

TOOL = "Extrusion check"


class ReportTaskPanel(ui.ResultPanel):
    """Task panel listing the checks; clicking a row with a location puts a
    red marker there in the 3D view. The alloy (for the minimum wall) is
    chosen among the alloys of the limits file; changing it checks again."""

    def __init__(self, target, label, limits):
        super().__init__(TOOL, ICON_PATH)
        self.target, self.label, self.limits = target, label, limits
        self.report = None
        self.marker = ui.Marker()
        row = ui.QtWidgets.QHBoxLayout()
        row.addWidget(ui.QtWidgets.QLabel("Alloy:"))
        self.alloy = ui.QtWidgets.QComboBox()
        alloys = limits.alloys() or [limits.default_alloy()]
        self.alloy.addItems(alloys)
        self.alloy.setCurrentIndex(alloys.index(limits.default_alloy()))
        self.alloy.setEnabled(bool(limits.alloys()) and limits.min_wall_curves is not None)
        self.alloy.setToolTip("Alloy factor on the minimum wall curves (limits file)")
        row.addWidget(self.alloy)
        row.addStretch(1)
        self.layout.addLayout(row)
        self.head = ui.QtWidgets.QLabel("")
        self.head.setWordWrap(True)
        self.layout.addWidget(self.head)
        self.table = ui.check_table()
        self.table.cellClicked.connect(self._on_click)
        self.layout.addWidget(self.table)
        self.note = ui.detail_label()
        self.layout.addWidget(self.note)
        self.layout.addWidget(ui.button("Print report to the Report view", self._print))
        self.run()
        self.alloy.currentIndexChanged.connect(lambda *_a: self.run(warn=True))

    def run(self, warn=False):
        """Check the profile with the chosen alloy and show the report."""
        try:
            with ui.wait_cursor():
                report = check(self.target, limits=self.limits,
                               alloy=self.alloy.currentText())
        except Exception as exc:
            if not warn:
                raise
            ui.warn(TOOL, exc)
            return
        report.source = self.label
        self.report = report
        self.marker.remove()
        self.note.setText("")
        self.head.setText(
            "<b>%s</b><br>Classification: %s<br>Overall status: %s%s"
            % (report.source or "Profile", report.classification, report.status,
               ("<br>Alloy: %s" % report.alloy) if report.alloy else ""))
        ui.fill_check_table(self.table, report.checks, no_scroll_bars=True)

    def _on_click(self, row, _col):
        c = self.report.checks[row]
        self.note.setText(ui.check_detail(c))
        if c.location is None:
            self.marker.remove()
            return
        ui.show_marker(self.marker, self.report.to_global(c.location), TOOL)

    def _print(self):
        ui.print_to_report_view(self.report.to_text())


class CheckProfileCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Check extrusion profile",
            "ToolTip": "Measure the selected profile (face, prismatic solid or closed "
                       "sketch) and check it against the extrusion limits.",
        }

    def IsActive(self):
        return App.ActiveDocument is not None and bool(Gui.Selection.getSelection())

    def Activated(self):
        if ui.busy(TOOL):
            return
        try:
            target, label = bridge.selected_face_or_object(
                "Select a face, a prismatic solid or a closed sketch.")
            panel = ReportTaskPanel(target, label, load("extrusion_limits"))
        except Exception as exc:
            ui.warn(TOOL, exc)
            return
        ui.show_panel(panel, TOOL)


COMMANDS = {"DesignChecks_Extrusion": CheckProfileCommand()}
