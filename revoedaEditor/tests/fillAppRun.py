# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Run Check > Generate Fill in the application and report what it did, as JSON.

Run as ``python fillAppRun.py`` with ``HOME`` pointing at an empty folder;
``test_fill_app.py`` starts it. The script builds a project on the SKY130
kit, draws a frame and a wire of first metal in a layout editor, generates
fill, checks the result with the kit's rules, generates again and undoes.
"""

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
sys.path.insert(0, str(SOURCE))

kitPath = SOURCE / "sky130_pdk"
project = Path(os.environ["HOME"]) / "project"
work = project / "libraries" / "work"
cell = work / "pad"
cell.mkdir(parents=True)
(work / "reveda.lib").write_text("")
(cell / "layout.json").write_text(json.dumps(
    [{"viewType": "layout", "schemaVersion": "1.0"}, {"snapGrid": [0.005, 0.005]}]))
(project / ".env").write_text(f"REVOEDA_PDK_PATH={kitPath}\nREVOEDA_PLUGIN_PATH=plugins\n")
(project / "library.json").write_text(json.dumps({"libdefs": {"work": str(work)}}))
os.chdir(project)

import revoeda  # noqa: E402

app = revoeda.revoedaApp([str(SOURCE / "revoeda.py")], projectDir=project, showSplash=False)
mainWindow = app.appMainW
mainWindow.show()


def pump(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()


pump(3.0)

from PySide6.QtCore import QPoint  # noqa: E402

import revoedaEditor.backend.libraryMethods as libm  # noqa: E402
import revoedaEditor.common.drcEngine as drc  # noqa: E402
import revoedaEditor.common.layoutShapes as lshp  # noqa: E402
import revoedaEditor.gui.layoutDrc as ldrc  # noqa: E402
from revoedaEditor.backend.pdkLoader import importPDKModule  # noqa: E402

browser = mainWindow.libraryBrowser.designView
model = browser.libraryModel
browser.openView(libm.getViewItem(libm.getCellItem(libm.getLibItem(model, "work"), "pad"), "layout"))
pump(1.5)
editor = next(w for key, w in mainWindow.openViews.items() if key.viewName == "layout")
scene = editor.centralW.scene
result: dict = {"checkMenu": [action.text() for action in editor.menuCheck.actions()]}
result["runAndPlot"] = [
    (action.iconText(), action.shortcut().toString())
    for action in (mainWindow.quickRunSimAction, mainWindow.quickPlotAction)]
result["toolbarStyle"] = mainWindow.workspaceToolbar.toolButtonStyle().name
result["toolbar"] = [action.iconText() for action in mainWindow.workspaceToolbar.actions()
                     if action.iconText()]
layers = {f"{layer.name}.{layer.purpose}": layer
          for layer in importPDKModule("layoutLayers").pdkAllLayers}
scale = ldrc._unitsPerNm()

# a 100 um frame of first metal with one wire across the middle, in nanometers
SIDE = 100000
DRAWN = [(0, 0, SIDE, 1000), (0, SIDE - 1000, SIDE, SIDE), (0, 0, 1000, SIDE),
         (SIDE - 1000, 0, SIDE, SIDE), (20000, 49900, 80000, 50100)]
for x0, y0, x1, y1 in DRAWN:
    scene.addUndoStack(lshp.layoutRect(
        QPoint(int(x0 * scale), int(y0 * scale)), QPoint(int(x1 * scale), int(y1 * scale)),
        layers["met1.drawing"]))
pump(0.3)


def instances() -> list:
    return [item for item in scene.items() if item.parentItem() is None
            and isinstance(item, lshp.layoutInstance)]


def state() -> dict:
    shapes = ldrc.sceneShapes(scene)
    table = drc.loadRuleTable(ldrc.ruleTablePath())
    violations, _checked = drc.runTable(table, shapes)
    fills = {key: len(polys) for key, polys in shapes.items() if key.endswith(".fill")}
    return {"instances": [(i.cellName, i.instanceName) for i in instances()],
            "fillShapes": fills,
            "violations": sorted({v.rule for v in violations
                                  if not v.rule.startswith("pd.")})}


result["before"] = state()
editor.generateFillAction.trigger()
pump(0.5)
result["message"] = scene.messageLine.text()
result["afterFirst"] = state()
fillCell = libm.getCellItem(libm.getLibItem(model, "work"), "pad_fill")
result["fillCellInLibrary"] = fillCell is not None
result["fillRecords"] = len(json.loads(
    (Path(fillCell.cellPath) / "layout.json").read_text())) - 2 if fillCell is not None else 0

editor.generateFillAction.trigger()
pump(0.5)
result["afterSecond"] = state()
result["cellsNamedFill"] = sorted(
    libm.getLibItem(model, "work").child(i).text()
    for i in range(libm.getLibItem(model, "work").rowCount())
    if "fill" in libm.getLibItem(model, "work").child(i).text())

scene.undoStack.undo()
pump(0.3)
scene.undoStack.undo()
pump(0.3)
result["afterUndo"] = state()

print("RESULT " + json.dumps(result), flush=True)
os._exit(0)
