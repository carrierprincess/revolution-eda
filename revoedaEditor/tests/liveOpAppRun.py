# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Open the SKY130 example's ring oscillator bench, keep its operating point
on the drawing through an edit, drag the schematic with the middle button,
and report as JSON. Run with ``HOME`` pointing at an empty folder."""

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
project = kits.exampleProject(Path.home() / "revoeda_projects", kit, SOURCE)
os.chdir(project)

import revoeda  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent, QUndoCommand  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import revoedaEditor.checks.runBench as runBench  # noqa: E402

app = revoeda.revoedaApp(sys.argv, projectDir=project, showSplash=False)
window = app.appMainW
window.show()
runBench._pump(2.0)
editor = runBench._open(window, "work", "tb_ring5en", "schematic")
frame = next(s for s in window.centralW.mdiArea.subWindowList() if s.widget() is editor)
window.centralW.mdiArea.setActiveSubWindow(frame)
runBench._pump(0.3)
scene = editor.centralW.scene
view = editor.centralW.view
report = {}

# --- drag with the middle button ---
view.scale(3, 3)
runBench._pump(0.2)


def mouse(kind, pos, button, buttons):
    event = QMouseEvent(kind, QPointF(pos), QPointF(view.viewport().mapToGlobal(pos)),
                        button, buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(view.viewport(), event)


middle = Qt.MouseButton.MiddleButton
grabbed = view.mapToScene(QPoint(200, 200))
undoBefore = scene.undoStack.index()
mouse(QEvent.Type.MouseButtonPress, QPoint(200, 200), middle, middle)
report["handWhileHeld"] = view.viewport().cursor().shape() == Qt.CursorShape.ClosedHandCursor
mouse(QEvent.Type.MouseMove, QPoint(260, 320), Qt.MouseButton.NoButton, middle)
mouse(QEvent.Type.MouseButtonRelease, QPoint(260, 320), middle, Qt.MouseButton.NoButton)
dropped = view.mapToScene(QPoint(260, 320))
report["dragOffset"] = [dropped.x() - grabbed.x(), dropped.y() - grabbed.y()]
report["cursorBack"] = view.viewport().cursor().shape() != Qt.CursorShape.ClosedHandCursor
report["dragEdits"] = scene.undoStack.index() - undoBefore

# --- the operating point on the drawing ---
window.quickRunSimAction.trigger()
runBench._pump(1.0)
bench = window._simWindows[-1]
end = time.time() + 120
while time.time() < end:
    runBench._pump(0.25)
    line = bench.statusLine.text()
    if line.startswith(("Not run", "Simulator exited")) or (
            line.startswith(runBench.FINISHED) and bench.activeProcess is None
            and not getattr(bench, "_cornerProcesses", [])):
        break
report["run"] = bench.statusLine.text()
rawBefore = bench.lastNetlistPath.with_suffix(".raw").stat().st_mtime


def settle():
    end = time.time() + 60
    runBench._pump(0.7)
    while time.time() < end and bench._opProcess is not None:
        runBench._pump(0.05)
    runBench._pump(0.2)


bench.liveToggle.setChecked(True)
settle()
report["status"] = bench.statusLine.text()
items = list(scene._dcAnnotationItems)
report["labels"] = sorted(item.childItems()[1].text() for item in items)
boxes = [item.sceneBoundingRect() for item in items]
report["overlaps"] = sum(1 for a in range(len(boxes)) for b in range(a)
                         if boxes[a].intersects(boxes[b]))
scene.undoStack.push(QUndoCommand("edit"))
report["staleAfterEdit"] = bool(scene._dcAnnotationsStale)
report["dimmed"] = [round(item.opacity(), 2) for item in items if item.scene() is scene]
settle()
report["staleAfterSolve"] = bool(scene._dcAnnotationsStale)
report["fresh"] = [round(item.opacity(), 2) for item in scene._dcAnnotationItems]
report["fullRunUntouched"] = bench.lastNetlistPath.with_suffix(".raw").stat().st_mtime == rawBefore
bench.liveToggle.setChecked(False)
scene.undoStack.push(QUndoCommand("edit"))
runBench._pump(1.2)
report["offStaysStale"] = bool(scene._dcAnnotationsStale) and bench._opProcess is None
print("REPORT " + json.dumps(report), flush=True)
os._exit(0)
