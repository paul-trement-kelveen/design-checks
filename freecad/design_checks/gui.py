# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Registration of every command of the workbench (GUI mode only), and the
"Data files" panel shared by the tools."""

import FreeCADGui as Gui

from . import ICON_PATH
from . import gui_common as ui
from . import preferences
from .cost import gui as cost_gui
from .extrusion import gui as extrusion_gui
from .thermal import gui as thermal_gui
from .torsion import gui as torsion_gui
from .wind import gui as wind_gui

QtWidgets = ui.QtWidgets


class DataFilesTaskPanel(ui.ResultPanel):
    """One row per data file: the file in use, Browse (a file is checked
    before it is kept) and Default (back to the file shipped with the
    extension)."""

    def __init__(self):
        super().__init__("Design Checks data files", ICON_PATH)
        intro = ui.detail_label()
        intro.setText("Each tool reads its reference values from a JSON file. Choose a "
                      "file of your own with the same layout (see README), or go back to "
                      "the file shipped with the extension.")
        self.layout.addWidget(intro)
        self.rows = {}
        for key, (_group, _param, _file, label) in preferences.FILES.items():
            row = ui.DataFileRow(label + ":", preferences.data_file(key),
                                 lambda path, k=key: self._changed(k, path),
                                 label + " file", default_button=True)
            self.rows[key] = row
            self.layout.addWidget(row)
        self.status = ui.detail_label()
        self.layout.addWidget(self.status)
        self._show_status()

    def _changed(self, key, path):
        if path:
            try:
                preferences.load(key, path)
            except ValueError as exc:
                ui.warn("Design Checks", exc, self.form)
                return
        preferences.set_path(key, "" if path == preferences.default_file(key) else path)
        self.rows[key].set_path(preferences.data_file(key))
        self._show_status()

    def _show_status(self):
        lines = []
        for key, (_g, _p, _f, label) in preferences.FILES.items():
            lines.append("%s: %s" % (label, "shipped file" if preferences.is_default(key)
                                     else "your file"))
        self.status.setText("\n".join(lines))


class DataFilesCommand:
    def GetResources(self):
        return {
            "Pixmap": ICON_PATH,
            "MenuText": "Data files...",
            "ToolTip": "Choose the data files of the tools (extrusion limits, materials, "
                       "wind terrain, cost data) or go back to the shipped files.",
        }

    def IsActive(self):
        return True

    def Activated(self):
        ui.show_panel(DataFilesTaskPanel())


COMMANDS = {}
COMMANDS.update(extrusion_gui.COMMANDS)
COMMANDS.update(wind_gui.COMMANDS)
COMMANDS.update(thermal_gui.COMMANDS)
COMMANDS.update(torsion_gui.COMMANDS)
COMMANDS.update(cost_gui.COMMANDS)
COMMANDS["DesignChecks_DataFiles"] = DataFilesCommand()

for _name, _command in COMMANDS.items():
    Gui.addCommand(_name, _command)

# Toolbars and menu entries, by tool.
TOOLBARS = (
    ("Extrusion", list(extrusion_gui.COMMANDS)),
    ("Wind", list(wind_gui.COMMANDS)),
    ("Thermal", list(thermal_gui.COMMANDS)),
    ("Torsion", list(torsion_gui.COMMANDS)),
    ("Cost", list(cost_gui.COMMANDS)),
)
