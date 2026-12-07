# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Check every SKY130 device cell on its own, report as JSON.

Run as ``python skyDevicesRun.py`` with ``HOME`` pointing at an empty folder.
Starts the application on a project of the SKY130 kit, then places each cell of
the device library alone in a layout at several sizes, and
records its rule violations and the devices extracted from it.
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
deviceLibrary = kitPath / "sky130_fd_pr"

project = Path(os.environ["HOME"]) / "project"
cell = project / "libraries" / "work" / "devices"
cell.mkdir(parents=True)
(cell.parent / "reveda.lib").write_text("")
(cell / "layout.json").write_text(json.dumps(
    [{"viewType": "layout", "schemaVersion": "1.0"}, {"snapGrid": [0.005, 0.005]}]))
(project / ".env").write_text(f"REVOEDA_PDK_PATH={kitPath}\nREVOEDA_PLUGIN_PATH=plugins\n")
(project / "library.json").write_text(json.dumps(
    {"libdefs": {deviceLibrary.name: str(deviceLibrary), "work": str(cell.parent)}}))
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

import revoedaEditor.gui.layoutDrc as ldrc  # noqa: E402
import revoedaEditor.gui.layoutLvs as llvs  # noqa: E402
from revoedaEditor.backend.pdkLoader import importPDKModule  # noqa: E402

browser = mainWindow.libraryBrowser.designView
root = browser.libraryModel.invisibleRootItem()
for i in range(root.rowCount()):
    library = root.child(i)
    for j in range(library.rowCount()):
        for k in range(library.child(j).rowCount()):
            if (library.text(), library.child(j).child(k).text()) == ("work", "layout"):
                browser.openView(library.child(j).child(k))
pump(1.5)
editor = next(w for key, w in mainWindow.openViews.items() if key.viewName == "layout")
scene = editor.centralW.scene
cells = importPDKModule("pcells").pcells

result: dict = {"cells": sorted(cells), "runs": []}


def measure(name, arguments, record):
    item = cells[name]()
    item(*arguments)
    scene.addItem(item)
    pump(0.05)
    violations, checked, _seconds = ldrc.checkScene(scene)
    netlist = llvs.extractScene(scene)
    record.update({
        "cell": name, "rules": len(checked), "violations": sorted({v.rule for v in violations}),
        "problems": [p for p in netlist.problems if "not connected to any" not in p],
        "devices": [[d.model, round(d.width, 3), round(d.length, 3),
                     sorted(zip(d.roles, d.nets))] for d in netlist.devices]})
    scene.removeItem(item)
    return record


for name in sorted(cells):
    if "fet" in name:
        default = cells[name].defaults[1]
        for width, length, fingers in (("0.42", default, 1), ("1.0", default, 1),
                                       ("5.0", "1.0", 1), ("2.0", default, 2),
                                       ("3.0", default, 3), ("8.0", "0.5", 4)):
            result["runs"].append(measure(name, (width, length, str(fingers)), {
                "kind": "mos", "width": width, "length": length, "fingers": fingers}))
    elif name.startswith("res_"):
        for length in ("0.5", "5.0", "25.0"):
            result["runs"].append(measure(name, (length,), {
                "kind": "res", "width": str(cells[name].stripWidth / 1000), "length": length}))
    else:
        for width, length in (("2.0", "2.0"), ("5.0", "5.0"), ("10.0", "30.0")):
            result["runs"].append(measure(name, (width, length), {
                "kind": "cap", "width": width, "length": length}))

print("RESULT " + json.dumps(result))
sys.stdout.flush()
os._exit(0)
