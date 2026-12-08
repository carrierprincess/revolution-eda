# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Use the application with real pointer events, report as JSON.

Run as ``python clickAppRun.py <folder for screenshots> <cell>`` on an X
display with ``xdotool`` available and ``HOME`` pointing at an empty folder.
The pointer opens a layout from the library tree, picks Place From Schematic
and Route All From Schematic from the Create menu, undoes one route from the
Edit menu and puts it back with Route Wire and two clicks on the canvas, runs
Layout vs Schematic from the Check menu, and draws a wire with the path tool,
accepting its dialog with a click. A screenshot is saved at each step.
"""

import json, os, sys, time, shutil, subprocess, faulthandler
faulthandler.dump_traceback_later(110, exit=True)
from pathlib import Path
SOURCE = Path(__file__).resolve().parents[2]; OUT = Path(sys.argv[1]); CELL = sys.argv[2]
sys.path.insert(0, str(SOURCE)); os.chdir(os.environ["HOME"]); sys.argv = [str(SOURCE / "revoeda.py")]
import revoedaEditor.backend.kits as kits
kit = next(k for k in kits.availableKits(SOURCE) if k.path.name == "sky130_pdk")
project = kits.exampleProject(Path(os.environ["HOME"]) / "projects", kit, SOURCE); os.chdir(project)
work = project / "libraries" / "work"; name = CELL + "_auto"
(work / name).mkdir(exist_ok=True); shutil.copy(work / CELL / "schematic.json", work / name / "schematic.json")
(work / name / "layout.json").write_text(json.dumps([{"viewType": "layout", "schemaVersion": "1.0"}, {"snapGrid": [5, 5]}]))
import revoeda
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QPushButton
app = revoeda.revoedaApp(sys.argv, projectDir=project, showSplash=False)
window = app.appMainW; window.move(0, 0); window.resize(1700, 1000); window.show()
def pump(s):
    end = time.time() + s
    while time.time() < end: app.processEvents()
pump(2)
import revoedaEditor.backend.dataDefinitions as ddef, revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.common.layoutShapes as lshp, revoedaEditor.gui.layoutDrc as ldrc, revoedaEditor.gui.layoutRoute as lroute
shots = [0]
def shot(tag):
    shots[0] += 1
    app.primaryScreen().grabWindow(0).save(str(OUT / f"{shots[0]:02d}_{tag}.png"))
def xdo(*args):
    subprocess.run(["xdotool", *map(str, args)], check=True); pump(0.2)
def click(point, times=1):
    xdo("mousemove", point.x(), point.y()); 
    xdo("click", "--repeat", times, "--delay", 90, 1)
log = {}
from PySide6.QtWidgets import QMenuBar
def clean(text): return text.replace("&", "")
def find(menuObj, action):
    """The menu bar on screen, its entry and the entry's action, matched by their text."""
    title, want = clean(menuObj.title()), clean(action.text())
    for bar in app.allWidgets():
        if not (isinstance(bar, QMenuBar) and bar.isVisible()): continue
        for top in bar.actions():
            if clean(top.text()) == title and top.menu() is not None:
                hit = next((a for a in top.menu().actions() if clean(a.text()) == want), None)
                if hit is not None: return bar, top, hit
    raise LookupError(f"{title} > {want} is not on screen")
def menu(editor, menuObj, action, tag):
    bar, top, hit = find(menuObj, action)
    click(bar.mapToGlobal(bar.actionGeometry(top).center()))
    opened = top.menu().isVisible()
    shot(tag + "_menu")
    click(top.menu().mapToGlobal(top.menu().actionGeometry(hit).center()))
    pump(1.0)
    log.setdefault("menus", {})[tag] = [opened, hit is action]
    return opened

# 1. open the layout by double-clicking it in the library tree
holder = window.libraryBrowser.designView; tree = holder.treeView; tree.libraryModel = holder.libraryModel; tree.openView = holder.openView
cellItem = libm.getCellItem(libm.getLibItem(tree.libraryModel, "work"), name)
viewItem = libm.getViewItem(cellItem, "layout")
tree.expand(cellItem.parent().index()); tree.expand(cellItem.index()); tree.scrollTo(viewItem.index()); pump(0.5)
click(tree.viewport().mapToGlobal(tree.visualRect(viewItem.index()).center()), 2); pump(1.2)
editor = window.openViews.get(ddef.viewNameTuple("work", name, "layout"))
log["openedByDoubleClick"] = editor is not None
if editor is None:
    tree.openView(viewItem); pump(2.5); editor = window.openViews.get(ddef.viewNameTuple("work", name, "layout"))
for sub in window.findChildren(type(editor).__mro__[0]) if False else []: pass
scene = editor.centralW.scene; view = editor.centralW.view
shot("opened")

def insts(): return [i for i in scene.items() if i.parentItem() is None and isinstance(i, lshp.layoutInstance)]
def tops(kind): return [i for i in scene.items() if i.parentItem() is None and type(i).__name__ == kind]
def lvsText():
    menu(editor, editor.menuCheck, editor.layoutVersusSchematicAction, "lvs"); pump(1)
    return editor._lvsPanel.summary.text()

# 2. Create > Place From Schematic, by menu clicks
menu(editor, editor.menuCreate, editor.placeRowAction, "place")
log["placed"] = len(insts()); log["placeMessage"] = editor.messageLine.text(); shot("placed")

# 3. Create > Route All From Schematic
menu(editor, editor.menuCreate, editor.routeAllAction, "routeall")
log["routeAllMessage"] = editor.messageLine.text(); log["paths"] = len(tops("layoutPath")); shot("routed")
v, checked, _ = ldrc.checkScene(scene); log["hits"] = sorted({x.rule for x in v})

# 4. Edit > Undo by menu, then Route Wire with two clicks on the canvas
before = len(tops("layoutPath"))
menu(editor, editor.menuEdit, editor.undoAction, "undo")
log["undoRemoved"] = before - len(tops("layoutPath"))
nets = scene.schematicNetPins(); ends = None
groups = lroute.conn.analyzeLayoutItems([i for i in scene.items() if i.parentItem() is None], touchTolerance=1.0)[0]
calls = []
_rw = scene.routeWireAtPoint
def spy(point):
    out = _rw(point); calls.append([point.x(), point.y(), None if out is None else [out.ok, out.message]]); return out
scene.routeWireAtPoint = spy
for net, pins in nets.items():
    islands = {}
    for pin in pins:
        g = scene.groupOfPin(pin)
        if g is not None and lroute._anchor(pin)[1] == "li1": islands.setdefault(id(g), pin)
    if len(islands) >= 2:
        a, b = list(islands.values())[:2]; ends = (net, lroute._anchor(a)[0], lroute._anchor(b)[0]); break
log["openNet"] = ends[0] if ends else None
if ends:
    from PySide6.QtCore import QRectF
    area = QRectF(ends[1], ends[2]).normalized().adjusted(-1500, -1500, 1500, 1500)
    view.fitInView(area, Qt.AspectRatioMode.KeepAspectRatio); pump(0.5)
    menu(editor, editor.menuCreate, editor.routeWireAction, "routewire")
    log["routeWireMode"] = bool(scene.editModes.routeWire)
    for point in ends[1:]:
        click(view.viewport().mapToGlobal(view.mapFromScene(point))); pump(1.0)
        log.setdefault("wireMessages", []).append(editor.messageLine.text())
    log["routeWireMessage"] = editor.messageLine.text(); log["wireCalls"] = calls
    log["wireClicks"] = [(p.x(), p.y(), view.mapFromScene(p).x(), view.mapFromScene(p).y(), view.viewport().width(), view.viewport().height()) for p in ends[1:]]
    print("PART " + json.dumps(log), file=sys.stderr, flush=True)
    log["pathsAfterWire"] = len(tops("layoutPath")); shot("routewire")
    log["wirePaths"] = log["pathsAfterWire"] - (before - log["undoRemoved"])
    v, checked, _ = ldrc.checkScene(scene); log["hitsAfterWire"] = sorted({x.rule for x in v})
    log["lvsAfterWire"] = lvsText()

    # 4b. the same wire again, by way of a bend point, looking before drawing
    scene.undoStack.undo(); pump(0.5)
    view.fitInView(area, Qt.AspectRatioMode.KeepAspectRatio); pump(0.5)
    from PySide6.QtCore import QPoint
    bend = QPoint(min(ends[1].x(), ends[2].x()) - 1200, (ends[1].y() + ends[2].y()) // 2)
    log["bendOnMetal"] = lroute.metalAt(scene, bend)
    def spot(point): return view.viewport().mapToGlobal(view.mapFromScene(point))
    def hover(point):
        target = spot(point); xdo("mousemove", target.x() - 3, target.y()); xdo("mousemove", target.x(), target.y()); pump(1.5)
    menu(editor, editor.menuCreate, editor.routeWireAction, "routewire")
    click(spot(ends[1])); pump(0.5)
    hover(ends[2])
    log["previewBoxes"] = len(scene._routeGhostItems); log["previewMessage"] = editor.messageLine.text()
    log["previewDrew"] = len(tops("layoutPath")); shot("preview")
    click(spot(bend)); pump(0.8)
    log["bendMessage"] = editor.messageLine.text(); log["bendMarks"] = len(scene._routeBendItems)
    hover(ends[2])
    log["bendPreviewBoxes"] = len(scene._routeGhostItems); shot("bendpreview")
    click(spot(ends[2])); pump(1.0)
    log["bendRouteMessage"] = editor.messageLine.text()
    log["bendLeft"] = [len(scene._routeGhostItems), len(scene._routeBendItems)]
    farLeft = min((i.sceneBoundingRect().left() for i in tops("layoutPath")), default=0)
    log["bendReached"] = farLeft <= bend.x() + 200
    v, checked, _ = ldrc.checkScene(scene); log["hitsAfterBend"] = sorted({x.rule for x in v})
    log["lvsAfterBend"] = lvsText(); shot("bendroute")

print("RESULT " + json.dumps(log), flush=True)
# 5. the path tool: Create > Path, accept its dialog with a click, two clicks on the canvas
strip = max((r for r in tops("layoutRect") if r.layer.name == "li1"), key=lambda r: r.rect.width(), default=None)
if strip is not None:
    bar, top, hit = find(editor.menuCreate, editor.createPathAction); m = top.menu()
    click(bar.mapToGlobal(bar.actionGeometry(top).center()))
    xdo("mousemove", *(lambda p: (p.x(), p.y()))(m.mapToGlobal(m.actionGeometry(hit).center())))
    subprocess.Popen(["sh", "-c", "sleep 1.5; xdotool click 1"])  # the dialog blocks: click, then look for it
    from PySide6.QtCore import QTimer
    tries = [0]
    def accept():
        dlg = next((w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()), None)
        tries[0] += 1
        if dlg is None:
            if tries[0] < 16: QTimer.singleShot(500, accept)
            return
        log["pathDialog"] = type(dlg).__name__
        shot("pathdialog")
        ok = dlg.buttonBox.button(QDialogButtonBox.StandardButton.Ok)
        spot = ok.mapToGlobal(ok.rect().center())
        subprocess.Popen(["sh", "-c", f"xdotool mousemove {spot.x()} {spot.y()} click 1"])
    QTimer.singleShot(800, accept)
    pump(3.5)
    stuck = next((w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()), None)
    if stuck is not None: log['pathDialogStuck'] = True; stuck.reject(); pump(0.5)
    log["pathMode"] = bool(scene.editModes.drawPath)
    box = strip.mapRectToScene(strip.rect); start = QPoint(int(box.left()) + 60, int(box.center().y()))
    end = QPoint(start.x() - 1500, start.y())
    count = len(tops("layoutPath"))
    click(view.viewport().mapToGlobal(view.mapFromScene(start))); pump(0.5)
    spot = view.viewport().mapToGlobal(view.mapFromScene(end))
    xdo("mousemove", spot.x() + 40, spot.y()); xdo("mousemove", spot.x(), spot.y()); shot("pathdrag")
    xdo("click", 1); pump(0.5); xdo("key", "Escape"); pump(0.5)
    new = tops("layoutPath")
    log["pathsDrawn"] = len(new) - count
    if len(new) > count:
        path = max(new, key=lambda p: id(p))
        drawn = [p for p in new if abs(p.sceneBoundingRect().center().y() - start.y()) < 200 and p.sceneBoundingRect().left() < box.left() - 500]
        log["handPath"] = [(p.layer.name, p.width, getattr(p, "name", "")) for p in drawn][:2]
    shot("pathdone")
print("RESULT " + json.dumps(log), flush=True)
os._exit(0)
