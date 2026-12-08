# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Take an example ring oscillator through the whole flow, report as JSON.

Run as ``python ringAppRun.py [kit folder [cell]]`` with ``HOME`` pointing at an empty
folder. Without a kit it opens the starter project; with one, that kit's
example project. Opens the ``ring5`` layout (five placed inverters), runs the design
rule check, layout versus schematic and parasitic extraction, then simulates
its testbench from the schematic, post-layout, and post-layout without wiring
resistance.
"""

import json
import os
import sys
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE))
os.chdir(os.environ["HOME"])
KIT = sys.argv[1] if len(sys.argv) > 1 else ""
CELL = sys.argv[2] if len(sys.argv) > 2 else "ring5"
LIBRARY = "work" if KIT else "ihp_demo"
sys.argv = [str(SOURCE / "revoeda.py")]
project = None
if KIT:
    import revoedaEditor.backend.kits as kits  # noqa: E402

    kit = next(k for k in kits.availableKits(SOURCE) if k.path.name == KIT)
    project = kits.exampleProject(Path(os.environ["HOME"]) / "projects", kit, SOURCE)
    os.chdir(project)

import revoeda  # noqa: E402

app = revoeda.revoedaApp(sys.argv, projectDir=project, showSplash=False)
window = app.appMainW
window.show()


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()


pump(4)
import revoedaEditor.backend.dataDefinitions as ddef  # noqa: E402
import revoedaEditor.features.sim as sim  # noqa: E402
import revoedaEditor.gui.layoutDrc as ldrc  # noqa: E402


def openView(lib, cell, view):
    libView = window.libraryBrowser.designView
    root = libView.libraryModel.invisibleRootItem()
    for i in range(root.rowCount()):
        if root.child(i).text() != lib:
            continue
        for j in range(root.child(i).rowCount()):
            cellItem = root.child(i).child(j)
            if cellItem.text() != cell:
                continue
            for k in range(cellItem.rowCount()):
                if cellItem.child(k).text() == view:
                    libView.openView(cellItem.child(k))
                    pump(1.0)
                    return window.openViews.get(ddef.viewNameTuple(lib, cell, view))
    raise SystemExit(f"no {lib}/{cell}/{view}")


def subWindow(widget):
    return next(s for s in window.centralW.mdiArea.subWindowList() if s.widget() is widget)


def bench():
    for sub in window.centralW.mdiArea.subWindowList():
        if isinstance(sub.widget(), sim.SimMainWindow):
            return sub.widget()
    return None


def run(first=False):
    if first:
        window.centralW.mdiArea.setActiveSubWindow(subWindow(layout))
        pump(0.3)
        window.quickRunSimAction.trigger()
    else:
        bench().lastDataset = None
        bench().netlistAndRun()
    for _ in range(400):
        pump(0.25)
        b = bench()
        if b is not None and b.lastDataset is not None and b.activeProcess is None \
                and not getattr(b, "_cornerProcesses", []) \
                and not b.statusLine.text().startswith("Repeating"):
            break
    pump(0.5)
    b = bench()
    data = b.lastDataset.primaryRun
    t = [float(x.real) for x in data.vectors[data.indepName]]
    v = [float(x.real) for x in data.vectors[next(k for k in data.vectors
                                                  if k.lower() == "v(vout)")]]
    level = (max(v) + min(v)) / 2
    rises = [t[i - 1] + (level - v[i - 1]) * (t[i] - t[i - 1]) / (v[i] - v[i - 1])
             for i in range(1, len(v)) if v[i - 1] < level <= v[i]]
    periods = [b - a for a, b in zip(rises[1:], rises[2:])]  # skip the start-up cycle
    return {"status": b.statusLine.text(), "design": b.benchState["design"]["cell"],
            "low": min(v), "high": max(v), "cycles": len(rises),
            "firstRise": rises[0] if rises else 0.0,
            "period": sum(periods) / len(periods) if periods else 0.0}


out = {}
layout = openView(LIBRARY, CELL, "layout")
violations, checked, _seconds = ldrc.checkScene(layout.centralW.scene)
out["rulesChecked"] = len(checked)
out["violations"] = [f"{v.rule} {v.box}" for v in violations]
layout.layoutVersusSchematicAction.trigger()
pump(1.0)
out["lvs"] = layout._lvsPanel.summary.text()
layout.extractParasiticsAction.trigger()
pump(1.5)
panel = layout._pexPanel
out["pex"] = panel.summary.text()
found = panel.lastResult
out["rows"] = {net: [found.ground.get(net, 0.0),
                     sum(v for pair, v in found.coupling.items() if net in pair),
                     int(panel.tree.topLevelItem(i).text(3))]
               for i in range(panel.tree.topLevelItemCount())
               for net in [panel.tree.topLevelItem(i).text(0)]}
out["file"] = panel.lastResult.path.read_text()
out["before"] = run(first=True)
bench().postLayoutCheck.setChecked(True)
out["post"] = run()
panel.resistanceCheck.setChecked(False)  # re-extracts, capacitance only
pump(1.5)
out["capOnly"] = run()
print("RESULT " + json.dumps(out))
sys.stdout.flush()
os._exit(0)
