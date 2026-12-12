# SPDX-License-Identifier: LGPL-2.1-or-later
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
    red marker there in the 3D view."""

    def __init__(self, report):
        super().__init__(TOOL, ICON_PATH)
        self.report = report
        self.marker = ui.Marker()
        head = ui.QtWidgets.QLabel(
            "<b>%s</b><br>Classification: %s<br>Overall status: %s%s"
            % (report.source or "Profile", report.classification, report.status,
               ("<br>Alloy: %s" % report.alloy) if report.alloy else ""))
        head.setWordWrap(True)
        self.layout.addWidget(head)
        self.table = ui.check_table()
        ui.fill_check_table(self.table, report.checks, no_scroll_bars=True)
        self.table.cellClicked.connect(self._on_click)
        self.layout.addWidget(self.table)
        self.note = ui.detail_label()
        self.layout.addWidget(self.note)
        self.layout.addWidget(ui.button("Print report to the Report view", self._print))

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
        try:
            target, label = bridge.selected_face_or_object(
                "Select a face, a prismatic solid or a closed sketch.")
            with ui.wait_cursor():
                report = check(target, limits=load("extrusion_limits"))
            report.source = label
        except Exception as exc:
            ui.warn(TOOL, exc)
            return
        ui.show_panel(ReportTaskPanel(report))


COMMANDS = {"DesignChecks_Extrusion": CheckProfileCommand()}
