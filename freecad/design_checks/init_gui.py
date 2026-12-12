# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Workbench registration (loaded by FreeCAD in GUI mode only)."""

import FreeCADGui as Gui

from . import ICON_PATH


class DesignChecksWorkbench(Gui.Workbench):
    MenuText = "Design Checks"
    ToolTip = ("First-pass checks of parts: extrusion profile, wind pressure, temperature "
               "and torsion (FEM), mass and cost")
    Icon = ICON_PATH

    def GetClassName(self):
        return "Gui::PythonWorkbench"

    def Initialize(self):
        from . import gui  # registers the commands
        menu = []
        for name, commands in gui.TOOLBARS:
            self.appendToolbar("Design Checks: " + name, commands)
            menu += commands + ["Separator"]
        self.appendToolbar("Design Checks: data", ["DesignChecks_DataFiles"])
        self.appendMenu("Design Checks", menu + ["DesignChecks_DataFiles"])

    def Activated(self):
        pass

    def Deactivated(self):
        pass


Gui.addWorkbench(DesignChecksWorkbench())
