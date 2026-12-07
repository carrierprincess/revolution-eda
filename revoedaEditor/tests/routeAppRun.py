# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Route a missing wire in the application, report as JSON.

Run as ``python routeAppRun.py`` with ``HOME`` pointing at an empty folder.
Opens the SKY130 example's gated ring, takes out the loop's feedback wire and its contacts,
puts it back with Create > Route Wire and again with Route All From Schematic,
and reports the design rule check and layout versus schematic at each step,
then tries a route that would be a short.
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

import revoedaEditor.backend.kits as kits  # noqa: E402

kit = next(k for k in kits.availableKits(SOURCE) if k.path.name == "sky130_pdk")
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
from PySide6.QtCore import QPoint  # noqa: E402

import revoedaEditor.backend.dataDefinitions as ddef  # noqa: E402
import revoedaEditor.backend.libraryMethods as libm  # noqa: E402
import revoedaEditor.common.layoutShapes as lshp  # noqa: E402
import revoedaEditor.gui.layoutDrc as ldrc  # noqa: E402

libView = window.libraryBrowser.designView
cellItem = libm.getCellItem(libm.getLibItem(libView.libraryModel, "work"), "ring5en")
libView.openView(libm.getViewItem(cellItem, "layout"))
pump(2)
editor = window.openViews.get(ddef.viewNameTuple("work", "ring5en", "layout"))
scene = editor.centralW.scene


def state():
    violations, checked, _seconds = ldrc.checkScene(scene)
    editor.layoutVersusSchematicAction.trigger()
    pump(2)
    return {"rules": len(checked), "violations": sorted({v.rule for v in violations}),
            "lvs": editor._lvsPanel.summary.text()}


def box(item):
    rect = item.sceneBoundingRect()
    return rect.left(), rect.top(), rect.right(), rect.bottom()


result = {"before": state()}
# the feedback wire is the widest piece of first metal drawn in the cell itself
feedback = max((item for item in scene.items() if item.parentItem() is None
                and isinstance(item, lshp.layoutRect) and item.layer.name == "met1"),
               key=lambda item: item.sceneBoundingRect().width())
x1, y1, x2, y2 = box(feedback)
# its contacts go with it, or they are left without metal over them
contacts = [item for item in scene.items() if item.parentItem() is None
            and isinstance(item, lshp.layoutRect) and item.layer.name == "mcon"
            and feedback.sceneBoundingRect().contains(item.sceneBoundingRect())]
scene.deleteListUndoStack([feedback] + contacts)
pump(0.5)
result["cut"] = state()

# what the wire joined: the metal left under each of its ends
group = {}
for end, x in (("left", x1 + 150), ("right", x2 - 150)):
    under = [item for item in scene.items(QPoint(round(x), round((y1 + y2) / 2)))
             if getattr(getattr(item, "layer", None), "name", "") in ("li1", "met1")]
    group[end] = [(item.layer.name, box(item)) for item in under]
result["ends"] = {end: len(found) for end, found in group.items()}

editor.routeWireAction.trigger()
pump(0.2)
first = scene.routeWireAtPoint(QPoint(round(x1 + 150), round((y1 + y2) / 2)))
outcome = scene.routeWireAtPoint(QPoint(round(x2 - 150), round((y1 + y2) / 2)))
pump(0.5)
result["route"] = {
    "firstClick": first is None, "ok": outcome.ok, "message": outcome.message,
    "joined": outcome.joined, "liveHits": [v.text() for v in outcome.violations],
    "items": sorted(type(item).__name__ for item in outcome.items),
    "opened": outcome.route.opened if outcome.route else 0}
result["after"] = state()

# take that route back and let Route All find the open net from the schematic
scene.undoStack.undo()
pump(0.5)
result["cutAgain"] = "does not match" in state()["lvs"]
summary = editor.routeAllClick(False)
pump(0.5)
result["all"] = {"routed": summary.routed, "failed": summary.failed,
                 "skipped": sorted(summary.skipped), "message": summary.message}
result["afterAll"] = state()
scene.rebuildFlylines()
result["flylines"] = len(scene._flylines)

# from the supply rail to the ground rail: refused, and nothing drawn
import revoedaEditor.connectivity as conn  # noqa: E402

groups = conn.analyzeLayoutItems([i for i in scene.items() if i.parentItem() is None],
                                 touchTolerance=1.0)[0]


def onRail(name):
    rail = max((s.footprint for g in groups if g.name == name for s in g.shapes
                if s.layer_name == "li1"), key=lambda f: f.x2 - f.x1)
    return QPoint(round(rail.x1 + 200), round((rail.y1 + rail.y2) / 2))


count = len(scene.items())
scene.routeWireAtPoint(onRail("VDD"))
refused = scene.routeWireAtPoint(onRail("VSS"))
result["short"] = {"ok": refused.ok, "message": refused.message,
                   "drawn": len(scene.items()) - count}
print("RESULT " + json.dumps(result), flush=True)
os._exit(0)
