# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Clean-room native Schematic-Driven Layout (SDL) integration for RevoEDA.

Connects ``layoutEditor`` and ``schematicEditor`` UI actions to core's
``sdlAdapterV1`` scene primitives (``updateFromSchematic``, ``rebuildFlylines``,
``clearFlylines``, ``probeSchematic``, and ``probeLayout``) without any external
or closed-source plugin dependency.
"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QDialog

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.backend.libBackEnd as libb
import revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.backend.libraryModelView as lmview
import revoedaEditor.gui.fileDialogues as fd

FEATURE_NAME = "sdl"
FEATURE_CONFIG: dict = {
    "plugin_name": "NativeSDL",
    "plugin_version": "2.0.0",
    "plugin_api": 2,
    "min_app_version": "2.0.0",
    "license": "MPL-2.0",
    "license_required": False,
    "provides": ["sdl"],
    "requires_core": ["sdlAdapterV1"],
    "menu_items": [
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "UpdateFromSchematic",
            "text": "Update from Schematic...",
            "callback": "updateFromSchematicClick",
            "shortcut": "Ctrl+Shift+U",
            "read_only_safe": False,
            "apply": ["layoutEditor"],
        },
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "ShowFlylines",
            "text": "Show Flylines",
            "callback": "showFlylinesClick",
            "shortcut": "Shift+Y",
            "read_only_safe": True,
            "apply": ["layoutEditor"],
        },
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "ClearFlylines",
            "text": "Clear Flylines",
            "callback": "clearFlylinesClick",
            "read_only_safe": True,
            "apply": ["layoutEditor"],
        },
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "ProbeSchematic",
            "text": "Probe in Schematic",
            "callback": "probeSchematicClick",
            "shortcut": "Ctrl+Shift+P",
            "read_only_safe": True,
            "apply": ["layoutEditor"],
        },
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "ProbeLayout",
            "text": "Probe in Layout",
            "callback": "probeLayoutClick",
            "shortcut": "Ctrl+Shift+P",
            "read_only_safe": True,
            "apply": ["schematicEditor"],
        },
    ],
}


def _findSiblingSchematicTuple(layoutEditorWindow) -> ddef.viewItemTuple | None:
    """Resolve ``<lib>/<cell>/schematic`` automatically when it exists on disk."""
    libName = getattr(layoutEditorWindow, "libName", "")
    cellName = getattr(layoutEditorWindow, "cellName", "")
    libraryDict = getattr(layoutEditorWindow, "libraryDict", {}) or {}
    libDir = libraryDict.get(libName)
    if libDir is None or not cellName:
        return None
    schPath = libDir / cellName / "schematic.json"
    if not schPath.is_file():
        return None
    return ddef.viewItemTuple(
        libb.libraryItem(libDir),
        libb.cellItem(libDir / cellName),
        libb.viewItem(schPath),
    )


def _pickSchematicTuple(layoutEditorWindow,
                        forceDialog: bool = False) -> ddef.viewItemTuple | None:
    """Return the bound or user-selected source schematic ``viewItemTuple``."""
    scene = layoutEditorWindow.centralW.scene
    cached = getattr(scene, "_flylineSource", None)
    if cached is not None and not forceDialog:
        if cached.viewItem.viewPath.is_file():
            return cached

    if not forceDialog:
        # Check if user held Shift/Ctrl to explicitly pick a different schematic
        modifiers = QApplication.keyboardModifiers()
        from PySide6.QtCore import Qt
        if not (modifiers & Qt.KeyboardModifier.ShiftModifier):
            sibling = _findSiblingSchematicTuple(layoutEditorWindow)
            if sibling is not None:
                return sibling

    libraryModel = lmview.schematicViewsModel(layoutEditorWindow.libraryDict)
    dialog = fd.selectCellViewDialog(layoutEditorWindow, libraryModel)
    dialog.libNamesCB.setCurrentText(layoutEditorWindow.libName)
    dialog.cellCB.setCurrentText(layoutEditorWindow.cellName)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None

    libItem = libm.getLibItem(libraryModel, dialog.libNamesCB.currentText())
    cellItem = libm.getCellItem(libItem, dialog.cellCB.currentText())
    viewItem = libm.getViewItem(cellItem, dialog.viewCB.currentText())
    if not (libItem and cellItem and viewItem):
        return None
    return ddef.viewItemTuple(libItem, cellItem, viewItem)


def _ensureSiblingEditorOpen(editorWindow, targetViewName: str) -> None:
    """Open the sibling schematic or layout view in MainWindow if not already open."""
    appMainW = getattr(editorWindow, "appMainW", None)
    if appMainW is None:
        return
    key = ddef.viewNameTuple(
        editorWindow.libName, editorWindow.cellName, targetViewName
    )
    if key in getattr(appMainW, "openViews", {}):
        return
    libraryView = getattr(editorWindow, "libraryView", None)
    if libraryView is None or not hasattr(libraryView, "openCellView"):
        return
    libDir = (getattr(editorWindow, "libraryDict", {}) or {}).get(
        editorWindow.libName
    )
    if libDir is None:
        return
    targetPath = libDir / editorWindow.cellName / f"{targetViewName}.json"
    if not targetPath.is_file():
        return
    vt = ddef.viewItemTuple(
        libb.libraryItem(libDir),
        libb.cellItem(libDir / editorWindow.cellName),
        libb.viewItem(targetPath),
    )
    try:
        libraryView.openCellView(vt)
    except Exception:
        pass


def updateFromSchematicClick(layoutEditorWindow) -> dict | None:
    """Incrementally synchronize layout instances and parameters from schematic."""
    scene = layoutEditorWindow.centralW.scene
    schTuple = _pickSchematicTuple(
        layoutEditorWindow,
        forceDialog=(getattr(scene, "_flylineSource", None) is None
                     and _findSiblingSchematicTuple(layoutEditorWindow) is None),
    )
    if schTuple is None:
        return None
    stats = scene.updateFromSchematic(schTuple)
    msg = (
        f"SDL Sync ({schTuple.libraryItem.libraryName}/"
        f"{schTuple.cellItem.cellName}/{schTuple.viewItem.viewName}): "
        f"+{stats.get('added', 0)} added, "
        f"-{stats.get('removed', 0)} removed, "
        f"~{stats.get('updated', 0)} updated, "
        f"{stats.get('adopted', 0)} adopted"
    )
    if hasattr(scene, "messageLine") and scene.messageLine is not None:
        scene.messageLine.setText(msg)
    return stats


def showFlylinesClick(layoutEditorWindow) -> int:
    """Compute and draw incomplete-net rat's-nest flylines on the layout scene."""
    scene = layoutEditorWindow.centralW.scene
    schTuple = _pickSchematicTuple(layoutEditorWindow, forceDialog=False)
    if schTuple is None:
        return 0
    scene._flylineSource = schTuple
    count = scene.rebuildFlylines(schTuple)
    if hasattr(scene, "messageLine") and scene.messageLine is not None:
        scene.messageLine.setText(f"Displayed {count} flyline segment(s)")
    return count


def clearFlylinesClick(layoutEditorWindow) -> None:
    """Clear all SDL rat's-nest flyline overlays from the layout scene."""
    scene = layoutEditorWindow.centralW.scene
    scene.clearFlylines()
    if hasattr(scene, "messageLine") and scene.messageLine is not None:
        scene.messageLine.setText("Cleared SDL flylines")


def probeSchematicClick(layoutEditorWindow) -> None:
    """Cross-probe selected layout instances/nets into the sibling schematic."""
    _ensureSiblingEditorOpen(layoutEditorWindow, "schematic")
    layoutEditorWindow.centralW.scene.probeSchematic()


def probeLayoutClick(schematicEditorWindow) -> None:
    """Cross-probe selected schematic instances/nets into the sibling layout."""
    _ensureSiblingEditorOpen(schematicEditorWindow, "layout")
    schematicEditorWindow.centralW.scene.probeLayout()
