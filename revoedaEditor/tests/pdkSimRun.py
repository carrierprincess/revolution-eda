# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Simulate an inverter testbench in the application on one kit, report as JSON.

Run as ``python pdkSimRun.py <kit folder name>`` with ``HOME`` pointing at an
empty folder. Opens the kit's example project (File > Open Example), checks its layout
against the rules and the schematic, presses Run Sim and reports the netlist that was
simulated and the output waveform.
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

import revoedaEditor.backend.kits as kits  # noqa: E402

kit = next(k for k in kits.availableKits(SOURCE) if k.name == sys.argv[1])
project = kits.exampleProject(Path(os.environ["HOME"]) / "revoeda_projects", kit, SOURCE)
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

import revoedaEditor.features.sim as sim  # noqa: E402
from revoedaEditor.backend.pdkLoader import _get_pdk_path  # noqa: E402

result: dict = {"kit": _get_pdk_path().name}
browser = mainWindow.libraryBrowser.designView
root = browser.libraryModel.invisibleRootItem()
for i in range(root.rowCount()):
    library = root.child(i)
    for j in range(library.rowCount()):
        cellItem = library.child(j)
        for k in range(cellItem.rowCount()):
            if (library.text(), cellItem.text(), cellItem.child(k).text()) == (
                    "work", "inv", "schematic"):
                browser.openView(cellItem.child(k))
pump(1.5)
result["opened"] = sorted(key.viewName for key in mainWindow.openViews)
layouts = [w for key, w in mainWindow.openViews.items() if key.viewName == "layout"]
if layouts:
    editor = layouts[0]
    editor.designRuleCheckAction.trigger()
    pump(0.4)
    violations, checked = editor._drcPanel.lastResult
    editor.layoutVersusSchematicAction.trigger()
    pump(0.5)
    outcome = editor._lvsPanel.lastResult
    result["layout"] = {
        "rules": len(checked), "violations": sorted({v.rule for v in violations}),
        "summary": editor._lvsPanel.summary.text(),
        "matched": bool(outcome and outcome.matched),
        "devices": sorted([a.model, round(a.width, 3), round(a.length, 3)]
                          for a, _b in (outcome.devicePairs if outcome else []) if a is not None)}
mainWindow.quickRunSimAction.trigger()
bench = None
for _ in range(240):
    pump(0.25)
    benches = [sub.widget() for sub in mainWindow.centralW.mdiArea.subWindowList()
               if isinstance(sub.widget(), sim.SimMainWindow)]
    if benches and benches[0].lastDataset is not None and benches[0].activeProcess is None \
            and not getattr(benches[0], "_cornerProcesses", []) \
            and not benches[0].statusLine.text().startswith("Repeating"):
        bench = benches[0]
        break
result["status"] = benches[0].statusLine.text() if benches else "no bench window opened"
if benches:
    design = benches[0].benchState.get("design", {})
    result["bench"] = [design.get("lib"), design.get("cell")]
    runDir = benches[0]._simulationRunDir()
    netlists = sorted(Path(runDir).glob("*.cir"))
    text = "\n".join(p.read_text(errors="replace") for p in netlists if "_core" not in p.name)
    result["netlist"] = [line for line in text.splitlines()
                         if line.strip() and not line.lstrip().startswith("*")]
if bench is not None:
    run = bench.lastDataset.primaryRun
    result["signals"] = sorted(bench.lastDataset.signalNames())
    if run is not None:
        times = [float(t.real) for t in run.vectors[run.indepName]]
        for name in run.vectors:
            if name.lower() == "v(vout)":
                values = [float(v.real) for v in run.vectors[name]]

                def at(when: float) -> float:
                    index = min(range(len(times)), key=lambda i: abs(times[i] - when))
                    return values[index]

                result["vout"] = {"before": at(0.5e-9), "during": at(4e-9), "after": at(9e-9),
                                  "points": len(values)}
print("RESULT " + json.dumps(result))
sys.stdout.flush()
os._exit(0)
