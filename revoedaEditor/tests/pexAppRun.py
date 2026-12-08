# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Extract the starter inverter's parasitics in the application, report as JSON.

Run as ``python pexAppRun.py`` with ``HOME`` pointing at an empty folder. Opens
the starter project, runs Check > Extract Parasitics on the inverter layout,
then simulates the testbench without, with and again without Post-layout.
"""

import json
import os
import sys
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE))
os.chdir(os.environ["HOME"])
sys.argv = [str(SOURCE / "revoeda.py")]

import revoeda  # noqa: E402

app = revoeda.revoedaApp(sys.argv, showSplash=False)
window = app.appMainW
window.show()


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()


pump(4)
import revoedaEditor.features.sim as sim  # noqa: E402

layout = next(w for key, w in window.openViews.items() if key.viewName == "layout")
out = {"menu": [a.text() for a in layout.menuCheck.actions()]}
layout.extractParasiticsAction.trigger()
pump(0.6)
panel = layout._pexPanel
result = panel.lastResult
out["summary"] = panel.summary.text()
shown = [panel.tree.topLevelItem(i).text(0) for i in range(panel.tree.topLevelItemCount())]
out["rows"] = {net: [result.ground.get(net, 0.0),
                     sum(v for pair, v in result.coupling.items() if net in pair)]
               for net in shown}
out["order"] = shown
out["headline"] = panel.headline.text()
out["shares"] = [panel.tree.itemWidget(panel.tree.topLevelItem(i), 2).format() for i in range(len(shown))]
out["shown"] = {net: panel.tree.topLevelItem(i).text(1) for i, net in enumerate(shown)}
out["matched"] = result.matched
out["file"] = result.path.read_text()
out["views"] = [layout.cellItem.child(i).viewName for i in range(layout.cellItem.rowCount())]
out["resistors"] = dict(result.resistors)


def bench():
    for sub in window.centralW.mdiArea.subWindowList():
        if isinstance(sub.widget(), sim.SimMainWindow):
            return sub.widget()
    return None


def run(first=False):
    if first:
        window.quickRunSimAction.trigger()
    else:
        bench().lastDataset = None
        bench().netlistAndRun()
    for _ in range(240):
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
    crossings = [t[i - 1] + (level - v[i - 1]) * (t[i] - t[i - 1]) / (v[i] - v[i - 1])
                 for i in range(1, len(v)) if (v[i - 1] - level) * (v[i] - level) < 0]
    netlists = [f for f in Path(b._simulationRunDir()).glob("*.cir") if "_core" not in f.name]
    return {"status": b.statusLine.text(), "crossings": crossings[:2],
            "netlist": netlists[0].read_text() if netlists else ""}


out["before"] = run(first=True)
bench().postLayoutCheck.setChecked(True)
out["post"] = run()
panel.resistanceCheck.setChecked(False)  # re-extracts, capacitance only
pump(0.6)
out["capOnly"] = {"summary": panel.summary.text(), "file": panel.lastResult.path.read_text(),
                  "run": run()}
panel.resistanceCheck.setChecked(True)
pump(0.6)
bench().postLayoutCheck.setChecked(False)
out["after"] = run()
print("RESULT " + json.dumps(out))
sys.stdout.flush()
os._exit(0)
