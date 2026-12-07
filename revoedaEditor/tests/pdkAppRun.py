# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Run the application on one kit and report what its checks say, as JSON.

Run as ``python pdkAppRun.py <kit>`` with ``HOME`` pointing at an empty folder.
A kit is chosen once per process, so each kit needs its own run;
``test_pdk_app.py`` starts them. The script builds a project that selects the
kit, draws the test inverter in a layout editor, runs the rule check and the
layout versus schematic panel on it, then clears the layout, creates the
cells from the schematic and repeats the comparison on those.
"""

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
sys.path.insert(0, str(SOURCE))
sys.path.insert(0, str(HERE))

import test_pdk_agnostic as cases  # noqa: E402

kit = sys.argv[1]
spec = cases.KITS[kit]
kitPath = spec["path"]
dims = spec["dims"]
deviceLibrary = next(p for p in kitPath.iterdir() if (p / "reveda.lib").exists())
example = json.loads((kitPath / "config.json").read_text())["example"]
nmos, pmos = example["nmos"], example["pmos"]
unit = "u" if "u " in spec["netlist"] or "u\n" in spec["netlist"] else ""
wn, wp, gate = (f"{v / 1000:g}{unit}" for v in (4 * dims["c"], 8 * dims["c"], dims["L"]))

project = Path(os.environ["HOME"]) / "project"
work = project / "libraries" / "work"
cell = work / "inv"
cell.mkdir(parents=True)
(work / "reveda.lib").write_text("")
starter = SOURCE / "revoedaEditor" / "resources" / "starterProjects" / "ihp_inverter_demo"
schematic = json.loads((starter / "ihp_demo" / "inv" / "schematic.json").read_text())
for item in schematic:
    if item.get("type") == "sys":
        isP = "pmos" in item["cell"]
        item["lib"], item["cell"] = deviceLibrary.name, pmos if isP else nmos
        item["ld"] = {"@instName": item["ld"]["@instName"], "@w": [wp if isP else wn, True],
                      "@l": [gate, True], "@m": ["1", True]}
(cell / "schematic.json").write_text(json.dumps(schematic))
(cell / "layout.json").write_text(json.dumps(
    [{"viewType": "layout", "schemaVersion": "1.0"}, {"snapGrid": [0.005, 0.005]}]))
(project / ".env").write_text(f"REVOEDA_PDK_PATH={kitPath}\nREVOEDA_PLUGIN_PATH=plugins\n")
(project / "library.json").write_text(json.dumps(
    {"libdefs": {deviceLibrary.name: str(deviceLibrary), "work": str(work)}}))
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

import revoedaEditor.common.layoutShapes as lshp  # noqa: E402
import revoedaEditor.features.sdl as sdl  # noqa: E402
import revoedaEditor.gui.layoutDrc as ldrc  # noqa: E402
import revoedaEditor.gui.layoutLvs as llvs  # noqa: E402
import revoedaEditor.gui.layoutPex as lpex  # noqa: E402
from revoedaEditor.backend.pdkLoader import _get_pdk_path, importPDKModule  # noqa: E402

result: dict = {"kit": _get_pdk_path().name}
result["fileMenu"] = [a.text() for a in mainWindow.menuFile.actions() if a.text()]
result["examples"] = [a.text() for a in mainWindow.examplesMenu.actions()]
browser = mainWindow.libraryBrowser.designView
root = browser.libraryModel.invisibleRootItem()
views = {}
for i in range(root.rowCount()):
    library = root.child(i)
    for j in range(library.rowCount()):
        cellItem = library.child(j)
        for k in range(cellItem.rowCount()):
            views[(library.text(), cellItem.text(), cellItem.child(k).text())] = cellItem.child(k)
browser.openView(views[("work", "inv", "layout")])
pump(1.5)
editor = next(w for key, w in mainWindow.openViews.items() if key.viewName == "layout")
scene = editor.centralW.scene
result["checkMenu"] = [action.text() for action in editor.menuCheck.actions()]
layers = {f"{layer.name}.{layer.purpose}": layer
          for layer in importPDKModule("layoutLayers").pdkAllLayers}


def clear() -> None:
    for item in list(scene.items()):
        if item.parentItem() is None and isinstance(
                item, (lshp.layoutRect, lshp.layoutPin, lshp.layoutInstance)):
            scene.removeItem(item)


def draw(dropDeviceDiffusion: bool = False, **changes) -> None:
    shapes, pins, _wn, _wp = cases.inverter(kit, **changes)
    if dropDeviceDiffusion:
        active = spec["layers"]["active"]
        shapes[active] = shapes[active][2:]
    for name, polygons in shapes.items():
        for polygon in polygons:
            (x0, y0), (x1, y1) = polygon.bounding_box()
            scene.addUndoStack(lshp.layoutRect(
                QPoint(int(x0), int(y0)), QPoint(int(x1), int(y1)), layers[name]))
    for name, layer, x, y in pins:
        scene.addUndoStack(lshp.layoutPin(
            QPoint(int(x - 40), int(y - 40)), QPoint(int(x + 40), int(y + 40)),
            name, "Inout", "Signal", layers[layer]))


def ruleCheck() -> dict:
    editor.designRuleCheckAction.trigger()
    pump(0.4)
    violations, checked = editor._drcPanel.lastResult
    return {"rules": len(checked), "violations": sorted({v.rule for v in violations}),
            "markers": len(editor._drcPanel.markers)}


def compare() -> dict:
    editor.layoutVersusSchematicAction.trigger()
    pump(0.5)
    panel = editor._lvsPanel
    outcome = panel.lastResult
    if outcome is None:
        return {"matched": False, "summary": panel.summary.text(), "problems": [], "devices": []}
    return {"matched": outcome.matched, "summary": outcome.summary, "problems": outcome.problems,
            "devices": sorted([a.model, round(a.width, 3), round(a.length, 3)]
                              for a, _b in outcome.devicePairs if a is not None)}


def extracted() -> list:
    netlist = llvs.extractScene(scene)
    return sorted([d.model, round(d.width, 3), round(d.length, 3)] for d in netlist.devices)


# 1. the inverter drawn shape by shape
drawn: dict = {}
draw()
drawn["clean"] = {"rules": ruleCheck(), "lvs": compare()}
clear()
draw(polyWidth=dims["L"] - 30)
drawn["narrowGate"] = ruleCheck()
clear()
draw(bridge=True)
drawn["short"] = compare()
clear()
draw(gateContact=False)
drawn["open"] = compare()
clear()
result["drawn"] = drawn

# 2. cells created from the schematic
result["loaded"] = sdl.updateFromSchematicClick(editor)
pump(1.0)
cells = sorted((item for item in scene.items() if isinstance(item, lshp.layoutPcell)),
               key=lambda item: item.cellName)
result["cells"] = [[c.cellName, c.instanceName, str(c.width), str(c.length)] for c in cells]
alone = {}
for item in cells:
    others = [other for other in cells if other is not item]
    for other in others:
        scene.removeItem(other)
    alone[item.cellName] = {"rules": ruleCheck(), "devices": extracted()}
    for other in others:
        scene.addItem(other)
result["alone"] = alone
pTop = 4 * dims["c"] + 4 * dims["s"] + 2 * dims["we"]
for item in cells:
    item.setPos(0, pTop if item.cellName == pmos else 0)
draw(dropDeviceDiffusion=True)
result["wired"] = compare()
if lpex.techPath() is not None:
    wiring = lpex.extractEditor(editor)
    result["parasitics"] = {
        "matched": wiring.matched, "devices": wiring.devices,
        "ground": {net: round(value, 4) for net, value in wiring.ground.items()},
        "coupling": round(sum(wiring.coupling.values()), 4),
        "resistors": dict(wiring.resistors), "text": wiring.path.read_text()}
pCell = next(item for item in cells if item.cellName == pmos)
pCell(f"2.0{unit}", gate)
result["resized"] = compare()

print("RESULT " + json.dumps(result))
sys.stdout.flush()
os._exit(0)
