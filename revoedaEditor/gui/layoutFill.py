#    “Commons Clause” License Condition v1.0
#   #
#    The Software is provided to you by the Licensor under the License, as defined
#    below, subject to the following condition.
#
#    Without limiting other conditions in the License, the grant of rights under the
#    License will not include, and the License does not grant to you, the right to
#    Sell the Software.
#
#    For purposes of the foregoing, “Sell” means practicing any or all of the rights
#    granted to you under the License to provide to third parties, for a fee or other
#    consideration (including without limitation fees for hosting) a product or service whose value
#    derives, entirely or substantially, from the functionality of the Software. Any
#    license notice or attribution required by the License must also include this
#    Commons Clause License Condition notice.
#
#   Add-ons and extensions developed for this software may be distributed
#   under their own separate licenses.
#
#    Software: Revolution EDA
#    License: Mozilla Public License 2.0
#    Licensor: Revolution Semiconductor (Registered in the Netherlands)
#

"""Check ▸ Generate Fill: density fill for the cell in a layout editor.

The squares are worked out from the kit's rule table (see ``fillEngine``)
and written to a cell of their own, ``<cell>_fill``, in the same library.
That cell is placed once in the layout, so the fill is one item to select,
hide or delete, and generating again replaces it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import gdstk

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.backend.libBackEnd as libb
import revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.common.drcEngine as drc
import revoedaEditor.common.fillEngine as fillEngine
import revoedaEditor.common.layoutShapes as lshp
import revoedaEditor.gui.layoutDrc as ldrc
import revoedaEditor.gui.progress as prog
from revoedaEditor.backend.pdkLoader import importPDKModule


@dataclass
class FillRun:
    cellName: str = ""
    results: list = field(default_factory=list)
    squares: int = 0
    instance: object = None
    text: str = ""


def kitHasFill() -> bool:
    """Whether the active kit has density rules with a layer to fill on."""
    path = ldrc.ruleTablePath()
    if path is None:
        return False
    try:
        return bool(fillEngine.fillLayers(drc.loadRuleTable(path)))
    except Exception:  # noqa: BLE001 - a table that cannot be read offers no fill
        return False


def fillCellName(editor) -> str:
    return f"{editor.cellName}_fill"


def _fillInstances(scene, name: str) -> list:
    return [item for item in scene.items()
            if item.parentItem() is None and isinstance(item, lshp.layoutInstance)
            and getattr(item, "cellName", "") == name]


def _say(editor, text: str) -> None:
    line = getattr(editor.centralW.scene, "messageLine", None)
    if line is not None:
        line.setText(text)
    logger = getattr(editor, "logger", None)
    if logger is not None:
        logger.info(text)


def generateFill(editor) -> FillRun:
    """Fill the editor's cell and place the fill in it."""
    import revoedaEditor.fileio.importGDS as importGDS

    scene = editor.centralW.scene
    run = FillRun(cellName=fillCellName(editor))
    path = ldrc.ruleTablePath()
    if path is None:
        run.text = "The active PDK has no design rule table, so there is nothing to fill to."
        _say(editor, run.text)
        return run
    table = drc.loadRuleTable(path)
    numbers = {f"{layer.name}.{layer.purpose}": (layer.gdsLayer, layer.datatype)
               for layer in getattr(importPDKModule("layoutLayers"), "pdkAllLayers", [])}
    mainWindow = editor.appMainW
    bar = prog.Progress(mainWindow, "Generating fill")
    scene.undoStack.beginMacro("Generate Fill")
    try:
        # fill made earlier is replaced, not filled around
        for old in _fillInstances(scene, run.cellName):
            scene.deleteUndoStack(old)
        run.results = fillEngine.fill(table, ldrc.sceneShapes(scene), progress=bar)
        lib = gdstk.Library(unit=1e-9, precision=1e-9)
        cell = lib.new_cell(run.cellName)
        for result in run.results:
            number = numbers.get(result.layer.fillKey)
            if number is None:
                continue
            for x0, y0, x1, y1 in result.squares:
                cell.add(gdstk.rectangle((x0, y0), (x1, y1), layer=number[0], datatype=number[1]))
            run.squares += len(result.squares)
        if run.squares:
            model = mainWindow.libraryBrowser.designView.libraryModel
            libItem = libm.getLibItem(model, editor.libName)
            existing = libm.getCellItem(libItem, run.cellName)
            if existing is not None:
                (Path(existing.cellPath) / "layout.json").unlink(missing_ok=True)
            importer = importGDS.gdsImporter(mainWindow, Path(run.cellName), libItem, library=lib)
            importer.mergeMode = True  # the fill cell is reused, never made a second time
            importer.importGDS()
            # the library view was rebuilt: find the cell again
            libItem = libm.getLibItem(model, editor.libName)
            cellItem = libm.getCellItem(libItem, run.cellName)
            viewItem = libm.getViewItem(cellItem, "layout")
            if viewItem is None:
                # a cell made a moment ago may not show its view in the browser yet
                viewItem = libb.viewItem(Path(cellItem.cellPath) / "layout.json")
            instance = scene.instLayout(ddef.viewItemTuple(libItem, cellItem, viewItem))
            if instance is not None:
                instance.instanceName = "FILL"
                scene.addUndoStack(instance)
                run.instance = instance
    finally:
        scene.undoStack.endMacro()
        bar.close()

    if not run.results:
        run.text = "The active PDK has no density rules with a fill layer."
    elif not run.squares:
        run.text = "No fill needed: every layer already covers enough of the layout."
    else:
        outside = sum(result.short + result.over for result in run.results)
        layers = sum(1 for result in run.results if result.squares)
        run.text = (f"Placed {run.squares} fill squares on {layers} layer(s) as {run.cellName}"
                    + ("." if not outside
                       else f"; {outside} density window(s) are still outside the rules."))
    _say(editor, run.text)
    return run
