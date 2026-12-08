# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Place a row from a schematic in the application, report as JSON.

Run as ``python placeAppRun.py`` with ``HOME`` pointing at an empty folder.
Writes a made-up buffer cell and tap cell into the SKY130 example project,
with a schematic of three buffers in a chain and an empty layout, then runs
Create > Place From Schematic twice and Route All From Schematic once. Then
does the same from the schematics of the example's inverter and NAND gate,
which are made of the kit's transistors.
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
import revoedaEditor.backend.dataDefinitions as ddef  # noqa: E402
import revoedaEditor.backend.libraryMethods as libm  # noqa: E402
import revoedaEditor.backend.standardCells as sc  # noqa: E402
import revoedaEditor.common.layoutShapes as lshp  # noqa: E402
import revoedaEditor.gui.layoutDrc as ldrc  # noqa: E402
import revoedaEditor.gui.layoutPlace as lplace  # noqa: E402
from revoedaEditor.backend.pdkLoader import lazyPDKModule  # noqa: E402

layers = lazyPDKModule("layoutLayers").pdkAllLayers


def index(name, purpose):
    return next(i for i, layer in enumerate(layers)
                if layer.name == name and str(layer.purpose) == purpose)


OUTLINE, LI, TEXT = index("prBoundary", "boundary"), index("li1", "drawing"), index("li1", "label")
HEAD = [{"viewType": "layout", "schemaVersion": "1.0"}, {"snapGrid": [5, 5]}]


def rect(layer, x0, y0, x1, y1):
    return {"type": "Rect", "tl": [x0, y0], "br": [x1, y1], "ln": layer}


def label(text, x, y):
    return {"type": "Label", "st": [x, y], "lt": text, "ff": "Arial", "fs": "Regular",
            "fh": "10", "la": "Center", "lo": "R0", "ang": 0.0, "fl": [1, 1], "ln": TEXT}


work = project / "libraries" / "work"
for name in ("blk", "blktap", "chain"):
    (work / name).mkdir(exist_ok=True)
(work / "blk" / "layout.json").write_text(json.dumps(HEAD + [
    rect(OUTLINE, 0, 0, 2000, 2720),
    rect(LI, 300, 1000, 500, 1600), label("A", 400, 1300),
    rect(LI, 1500, 1000, 1700, 1600), label("Y", 1600, 1300)]))
(work / "blktap" / "layout.json").write_text(json.dumps(HEAD + [rect(OUTLINE, 0, 0, 460, 2720)]))
symbol = sc.symbolItems("blk", "blk", [sc.Pin("A", "Input"), sc.Pin("Y", "Output")], "")
symbol = [item for item in symbol if item.get("nam") != "SpiceIncludeLine"]
(work / "blk" / "symbol.json").write_text(json.dumps(symbol))
at = {item["nam"]: item["st"] for item in symbol if item.get("type") == "pin"}


def net(start, dx, name):
    return {"type": "scn", "st": list(start), "end": [start[0] + dx, start[1]],
            "nam": name, "ns": 3}


# the chain runs X3 -> X1 -> X2, so the row's order must come from the wiring
schematic = [{"viewType": "schematic", "schemaVersion": "1.0"},
             {"snapGrid": [10, 10], "snapConnectDistance": 20}]
chain = [("X3", "IN", "n1"), ("X1", "n1", "n2"), ("X2", "n2", "OUT")]
ends = {}
for number, (name, inNet, outNet) in enumerate(chain):
    x = number * 300
    a, y = (x + at["A"][0], at["A"][1]), (x + at["Y"][0], at["Y"][1])
    ends[inNet], ends[outNet] = (a[0] - 40, a[1]), (y[0] + 40, y[1])
    schematic += [
        {"type": "sys", "lib": "work", "cell": "blk", "view": "symbol", "nam": name,
         "ic": number + 1, "ld": {"@instName": [name, True], "@cellName": ["blk", False]},
         "loc": [x, 0], "ang": 0, "ign": 0, "fl": [1, 1]},
        net(a, -40, inNet), net(y, 40, outNet)]
schematic += [
    {"type": "scp", "st": list(ends["IN"]), "pn": "IN", "pd": "Input", "pt": "Signal",
     "ang": 0, "fl": [1.0, 1.0]},
    {"type": "scp", "st": list(ends["OUT"]), "pn": "OUT", "pd": "Output", "pt": "Signal",
     "ang": 0, "fl": [1.0, 1.0]}]
(work / "chain" / "schematic.json").write_text(json.dumps(schematic))
(work / "chain" / "layout.json").write_text(json.dumps(HEAD))

libView = window.libraryBrowser.designView
libView.reworkDesignLibrariesView(libView.libraryModel.libraryDict)
pump(1)
cellItem = libm.getCellItem(libm.getLibItem(libView.libraryModel, "work"), "chain")
libView.openView(libm.getViewItem(cellItem, "layout"))
pump(2)
editor = window.openViews.get(ddef.viewNameTuple("work", "chain", "layout"))
scene = editor.centralW.scene
SETTINGS = {"library": "work", "prefix": "", "tap": "blktap", "tapEvery": 20.0}


def row():
    cells = [item for item in scene.items()
             if item.parentItem() is None and isinstance(item, lshp.layoutInstance)]
    spans = [(item.instanceName, lplace.outline(item)) for item in cells]
    return sorted(([name, box.left(), box.right()] for name, box in spans),
                  key=lambda entry: entry[1])


summary = editor.placeRowClick(False, SETTINGS)
pump(0.5)
result = {"placed": summary.placed, "created": summary.created, "taps": summary.taps,
          "pins": sorted(summary.pins), "width": summary.width, "message": summary.message,
          "row": row(), "flylines": len(scene._flylines)}
again = editor.placeRowClick(False, SETTINGS)
pump(0.5)
result.update(again=row(), againPins=again.pins)
routed = editor.routeAllClick(False)
pump(0.5)
violations, _checked, _seconds = ldrc.checkScene(scene)
scene.rebuildFlylines()
result.update(routed=routed.routed, failed=routed.failed, routeMessage=routed.message,
              violations=sorted({v.rule for v in violations}),
              flylinesAfter=len(scene._flylines))

# transistors: the example's own schematics, each on an empty layout
import shutil  # noqa: E402



def nandN(count):
    """A flat NAND of ``count`` inputs: p-channel devices in parallel, n-channel in series."""
    def stub(x1, y1, x2, y2, name):
        return {"type": "scn", "st": [x1, y1], "end": [x2, y2], "nam": name, "ns": 3}
    def fet(cell, name, ic, x, y, w):
        return {"type": "sys", "lib": "sky130_fd_pr", "cell": cell, "view": "symbol", "nam": name,
                "ic": ic, "ld": {"@instName": [name, True], "@w": [w, True], "@l": ["0.15", True],
                                 "@m": ["1", True]}, "loc": [x, y], "ang": 0, "ign": 0, "fl": [1, 1]}
    items = [{"viewType": "schematic", "schemaVersion": "1.0"},
             {"snapGrid": [10, 10], "snapConnectDistance": 20}]
    for i in range(1, count + 1):
        x = 300 * i
        low = "VSS" if i == count else f"n{i}"
        high = "Y" if i == 1 else f"n{i - 1}"
        items += [fet("pfet_01v8", f"MP{i}", i, x, -160, "1.36"),
                  stub(x - 80, -160, x - 120, -160, f"A{i}"), stub(x + 80, -280, x + 80, -310, "VDD"),
                  stub(x + 80, -40, x + 80, -10, "Y"), stub(x + 79, -160, x + 110, -160, "VDD"),
                  fet("nfet_01v8", f"MN{i}", count + i, x, 300, "0.68"),
                  stub(x - 80, 300, x - 120, 300, f"A{i}"), stub(x + 80, 180, x + 80, 150, high),
                  stub(x + 80, 420, x + 80, 450, low), stub(x + 79, 300, x + 110, 300, "VSS"),
                  {"type": "scp", "st": [x - 120, -160], "pn": f"A{i}", "pd": "Input",
                   "pt": "Signal", "ang": 0, "fl": [1.0, 1.0]}]
    items += [{"type": "scp", "st": [380, -10], "pn": "Y", "pd": "Output", "pt": "Signal",
               "ang": 0, "fl": [1.0, 1.0]},
              {"type": "scp", "st": [380, -310], "pn": "VDD", "pd": "Inout", "pt": "Power",
               "ang": 0, "fl": [1.0, 1.0]},
              {"type": "scp", "st": [300 * count + 80, 450], "pn": "VSS", "pd": "Inout",
               "pt": "Ground", "ang": 0, "fl": [1.0, 1.0]}]
    return items


def ota():
    """A five-transistor amplifier: an n-channel pair on a tail device, a p-channel mirror load."""
    def stub(x1, y1, x2, y2, name):
        return {"type": "scn", "st": [x1, y1], "end": [x2, y2], "nam": name, "ns": 3}
    items = [{"viewType": "schematic", "schemaVersion": "1.0"},
             {"snapGrid": [10, 10], "snapConnectDistance": 20}]
    # name, cell, x, y, width, gate, upper terminal, lower terminal, body
    table = [("M3", "pfet_01v8", 300, -160, "1.36", "x", "VDD", "x", "VDD"),
             ("M4", "pfet_01v8", 600, -160, "1.36", "x", "VDD", "out", "VDD"),
             ("M1", "nfet_01v8", 300, 300, "0.68", "inp", "x", "tail", "VSS"),
             ("M2", "nfet_01v8", 600, 300, "0.68", "inn", "out", "tail", "VSS"),
             ("M5", "nfet_01v8", 450, 700, "0.68", "bias", "tail", "VSS", "VSS")]
    for ic, (name, cell, x, y, w, gate, upper, lower, body) in enumerate(table, 1):
        items += [{"type": "sys", "lib": "sky130_fd_pr", "cell": cell, "view": "symbol",
                   "nam": name, "ic": ic,
                   "ld": {"@instName": [name, True], "@w": [w, True], "@l": ["0.15", True],
                          "@m": ["1", True]}, "loc": [x, y], "ang": 0, "ign": 0, "fl": [1, 1]},
                  stub(x - 80, y, x - 120, y, gate), stub(x + 80, y - 120, x + 80, y - 150, upper),
                  stub(x + 80, y + 120, x + 80, y + 150, lower), stub(x + 79, y, x + 110, y, body)]
    for pin, x, y, way, kind in (("inp", 180, 300, "Input", "Signal"), ("inn", 480, 300, "Input", "Signal"),
                                 ("bias", 330, 700, "Input", "Signal"), ("out", 680, 150, "Output", "Signal"),
                                 ("VDD", 380, -310, "Inout", "Power"), ("VSS", 530, 850, "Inout", "Ground")):
        items.append({"type": "scp", "st": [x, y], "pn": pin, "pd": way, "pt": kind,
                      "ang": 0, "fl": [1.0, 1.0]})
    return items


(work / "ota").mkdir(exist_ok=True)
(work / "ota" / "schematic.json").write_text(json.dumps(ota()))
(work / "nand4").mkdir(exist_ok=True)
(work / "nand4" / "schematic.json").write_text(json.dumps(nandN(4)))
result["gates"] = {}


def offAxis(placedScene, placed):
    """How far each matched pair's midpoint lies from the axis."""
    core = ("diff", "poly", "li1", "licon1")
    byName = {item.instanceName: item for item in placedScene.items()
              if item.parentItem() is None and isinstance(item, lshp.layoutInstance)}
    return [abs((lplace._extent(byName[a], core).center().x()
                 + lplace._extent(byName[b], core).center().x()) / 2 - placed.axis)
            for a, b, _kind in placed.matched]


for source in ("inv", "nand2", "nand4", "ota"):
    name = source + "_auto"
    (work / name).mkdir(exist_ok=True)
    shutil.copy(work / source / "schematic.json", work / name / "schematic.json")
    (work / name / "layout.json").write_text(json.dumps(HEAD))
libView.reworkDesignLibrariesView(libView.libraryModel.libraryDict)
pump(1)
for source in ("inv", "nand2", "nand4", "ota"):
    name = source + "_auto"
    cellItem = libm.getCellItem(libm.getLibItem(libView.libraryModel, "work"), name)
    libView.openView(libm.getViewItem(cellItem, "layout"))
    pump(2)
    gate = window.openViews.get(ddef.viewNameTuple("work", name, "layout"))
    placed = gate.placeRowClick(False)
    pump(0.5)
    afterPlace, _checked, _seconds = ldrc.checkScene(gate.centralW.scene)
    wired = gate.routeAllClick(False)
    pump(0.5)
    afterRoute, _checked, _seconds = ldrc.checkScene(gate.centralW.scene)
    gate.layoutVersusSchematicAction.trigger()
    pump(2)
    result["gates"][source] = {
        "devices": placed.devices, "strips": placed.strips, "gates": placed.gates,
        "shared": placed.shared, "gateStraps": placed.gateStraps,
        "matched": placed.matched, "offAxis": offAxis(gate.centralW.scene, placed),
        "pins": sorted(placed.pins), "placedHits": sorted({v.rule for v in afterPlace}),
        "routed": wired.routed, "failed": wired.failed,
        "wide": sorted(wired.wide), "narrow": sorted(wired.supplies),
        "hits": sorted({v.rule for v in afterRoute}), "lvs": gate._lvsPanel.summary.text()}

# a second try: inside a closed frame, on one layer, the short net's straight
# wire cuts the long net off; the long net gets through only if the short one
# is taken out and routed again around it
import revoedaEditor.common.wireRouter as wr  # noqa: E402
import revoedaEditor.gui.layoutRoute as lroute  # noqa: E402

for name in ("dot", "boxed"):
    (work / name).mkdir(exist_ok=True)
(work / "dot" / "layout.json").write_text(json.dumps(HEAD + [
    rect(LI, -120, -120, 120, 120), label("P", 0, 0)]))
dot = [item for item in sc.symbolItems("dot", "dot", [sc.Pin("P", "Input")], "")
       if item.get("nam") != "SpiceIncludeLine"]
(work / "dot" / "symbol.json").write_text(json.dumps(dot))
px, py = next(item["st"] for item in dot if item.get("type") == "pin")
boxedSchematic = [{"viewType": "schematic", "schemaVersion": "1.0"},
                  {"snapGrid": [10, 10], "snapConnectDistance": 20}]
boxedLayout = list(HEAD)
spots = {"D1": ("short", 0, 0), "D2": ("short", 3000, 0),
         "D3": ("long", 1500, -2000), "D4": ("long", 1500, 2000)}
for number, (name, (netName, x, y)) in enumerate(spots.items()):
    sx = number * 300
    boxedSchematic += [
        {"type": "sys", "lib": "work", "cell": "dot", "view": "symbol", "nam": name,
         "ic": number + 1, "ld": {"@instName": [name, True], "@cellName": ["dot", False]},
         "loc": [sx, 0], "ang": 0, "ign": 0, "fl": [1, 1]},
        net((sx + px, py), -40, netName)]
    boxedLayout.append({"type": "Inst", "lib": "work", "cell": "dot", "view": "layout",
                        "nam": name, "ic": number + 1, "loc": [x, y], "top": [0, 0],
                        "ang": 0, "fl": [1, 1]})
boxedLayout += [rect(LI, -700, -5200, -500, 5200), rect(LI, 3500, -5200, 3700, 5200),
                rect(LI, -700, -5200, 3700, -5000), rect(LI, -700, 5000, 3700, 5200)]
(work / "boxed" / "schematic.json").write_text(json.dumps(boxedSchematic))
(work / "boxed" / "layout.json").write_text(json.dumps(boxedLayout))
libView.reworkDesignLibrariesView(libView.libraryModel.libraryDict)
pump(1)
cellItem = libm.getCellItem(libm.getLibItem(libView.libraryModel, "work"), "boxed")
libView.openView(libm.getViewItem(cellItem, "layout"))
pump(2)
boxed = window.openViews.get(ddef.viewNameTuple("work", "boxed", "layout")).centralW.scene
result["retry"] = {}
for tries in (0, 4):
    mark = boxed.undoStack.index()
    outcome = lroute.routeAll(boxed, wr.Options(topLayer="li1", ripUps=tries))
    hits, _checked, _seconds = ldrc.checkScene(boxed)
    boxed.rebuildFlylines()
    result["retry"][str(tries)] = {
        "routed": outcome.routed, "failed": [name for name, _why in outcome.failed],
        "moved": outcome.moved, "message": outcome.message,
        "hits": sorted({v.rule for v in hits}), "flylines": len(boxed._flylines)}
    if tries == 0:
        while boxed.undoStack.index() > mark:
            boxed.undoStack.undo()

# a wide wire over a wall of other metal: its two vias get two cuts each
from PySide6.QtCore import QPoint  # noqa: E402

(work / "hop").mkdir(exist_ok=True)
(work / "hop" / "layout.json").write_text(json.dumps(list(HEAD) + [
    {"type": "Inst", "lib": "work", "cell": "dot", "view": "layout", "nam": name, "ic": number,
     "loc": [x, 0], "top": [0, 0], "ang": 0, "fl": [1, 1]}
    for number, (name, x) in enumerate((("D1", 0), ("D2", 5000)), 1)]
    + [rect(LI, 2400, -6000, 2600, 6000)]))
libView.reworkDesignLibrariesView(libView.libraryModel.libraryDict)
pump(1)
cellItem = libm.getCellItem(libm.getLibItem(libView.libraryModel, "work"), "hop")
libView.openView(libm.getViewItem(cellItem, "layout"))
pump(2)
hopScene = window.openViews.get(ddef.viewNameTuple("work", "hop", "layout")).centralW.scene
hopped = lroute.routeBetween(hopScene, QPoint(0, 0), QPoint(5000, 0),
                             wr.Options(widen=2.0, doubleCuts=True))
pump(0.5)
hits, _checked, _seconds = ldrc.checkScene(hopScene)
arrays = [item for item in hopScene.items()
          if item.parentItem() is None and isinstance(item, lshp.layoutViaArray)]
result["hop"] = {"ok": hopped.ok, "message": hopped.message,
                 "cuts": sorted([item._xnum, item._ynum] for item in arrays),
                 "widths": sorted({item.width for item in hopped.items
                                   if isinstance(item, lshp.layoutPath)}),
                 "hits": sorted({v.rule for v in hits})}

# folded rows of cells with supply rails: each supply's rails are strapped together
M1, M1TEXT = index("met1", "drawing"), index("met1", "label")


def railLabel(text, x, y):
    return dict(label(text, x, y), ln=M1TEXT)


for name, width in (("pw", 3000), ("pwtap", 460)):
    (work / name).mkdir(exist_ok=True)
    (work / name / "layout.json").write_text(json.dumps(HEAD + [
        rect(OUTLINE, 0, 0, width, 2720),
        rect(M1, 0, -240, width, 240), railLabel("VGND", width // 2, 0),
        rect(M1, 0, 2480, width, 2960), railLabel("VPWR", width // 2, 2720)]))
pw = [item for item in sc.symbolItems(
    "pw", "pw", [sc.Pin("VPWR", "Inout", "Power"), sc.Pin("VGND", "Inout", "Ground")], "")
    if item.get("nam") != "SpiceIncludeLine"]
(work / "pw" / "symbol.json").write_text(json.dumps(pw))
pwAt = {item["nam"]: item["st"] for item in pw if item.get("type") == "pin"}
(work / "rails").mkdir(exist_ok=True)
rails = [{"viewType": "schematic", "schemaVersion": "1.0"},
         {"snapGrid": [10, 10], "snapConnectDistance": 20}]
for number in range(9):
    x = number * 300
    rails.append({"type": "sys", "lib": "work", "cell": "pw", "view": "symbol",
                  "nam": f"X{number + 1}", "ic": number + 1,
                  "ld": {"@instName": [f"X{number + 1}", True], "@cellName": ["pw", False]},
                  "loc": [x, 0], "ang": 0, "ign": 0, "fl": [1, 1]})
    for pinName in ("VPWR", "VGND"):
        rails.append(net((x + pwAt[pinName][0], pwAt[pinName][1]), -40, pinName))
for pinName, kind in (("VPWR", "Power"), ("VGND", "Ground")):
    rails.append({"type": "scp", "st": [pwAt[pinName][0] - 40, pwAt[pinName][1]], "pn": pinName,
                  "pd": "Inout", "pt": kind, "ang": 0, "fl": [1.0, 1.0]})
(work / "rails" / "schematic.json").write_text(json.dumps(rails))
(work / "rails" / "layout.json").write_text(json.dumps(HEAD))
libView.reworkDesignLibrariesView(libView.libraryModel.libraryDict)
pump(1)
cellItem = libm.getCellItem(libm.getLibItem(libView.libraryModel, "work"), "rails")
libView.openView(libm.getViewItem(cellItem, "layout"))
pump(2)
railScene = window.openViews.get(ddef.viewNameTuple("work", "rails", "layout")).centralW.scene
strapped = lplace.placeRow(railScene, {"library": "work", "prefix": "", "tap": "pwtap",
                                       "tapEvery": 20.0})
pump(0.5)
hits, _checked, _seconds = ldrc.checkScene(railScene)
pieces = {}
for netName, pins in railScene.schematicNetPins().items():
    pieces[netName] = len({id(railScene.groupOfPin(pin)) for pin in pins})
strapVias = [(round(item.sceneBoundingRect().left()), round(item.sceneBoundingRect().top()))
             for item in railScene.items()
             if item.parentItem() is None and isinstance(item, lshp.layoutViaArray)]
result["straps"] = {"rows": strapped.rows, "straps": strapped.straps, "pieces": pieces,
                    "vias": len(strapVias), "viaSpots": len(set(strapVias)),
                    "hits": sorted({v.rule for v in hits}), "message": strapped.message,
                    "where": [[v.rule, list(v.box)] for v in hits][:6]}
print("RESULT " + json.dumps(result), flush=True)
os._exit(0)
