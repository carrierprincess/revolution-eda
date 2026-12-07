# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout versus schematic for the layout editor.

Extracts the transistors of the open layout with the PDK's extraction table
(``<pdk>/rules/lvs_extract.json``), netlists the schematic of the same cell,
and shows in a docked panel whether the two are the same circuit: the verdict,
anything that differs, and the paired devices and nets. Choosing a device row
zooms to it in the layout.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDockWidget, QHBoxLayout, QLabel, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.common.layoutShapes as lshp
import revoedaEditor.common.lvsEngine as lvs
import revoedaEditor.gui.layoutDrc as ldrc
from revoedaEditor.backend.pdkLoader import _get_pdk_path

TABLE_FILE = Path("rules") / "lvs_extract.json"


def extractTablePath() -> Path | None:
    """The active PDK's extraction table, or None when it has none."""
    try:
        path = _get_pdk_path() / TABLE_FILE
    except Exception:  # noqa: BLE001 - no PDK configured
        return None
    return path if path.is_file() else None


def scenePins(scene) -> list:
    """Top-level pins of a layout as ``(name, "Layer.purpose", x, y)`` in nanometers."""
    scale = ldrc._unitsPerNm()
    pins = []
    for item in scene.items():
        if item.parentItem() is None and isinstance(item, lshp.layoutPin):
            center = item.mapToScene(item.rect.center())
            pins.append((item.pinName, f"{item.layer.name}.{item.layer.purpose}",
                         center.x() / scale, center.y() / scale))
    return pins


def extractScene(scene) -> lvs.Netlist:
    path = extractTablePath()
    if path is None:
        raise FileNotFoundError("The active PDK has no device extraction table.")
    return lvs.extract(lvs.loadExtractTable(path), ldrc.sceneShapes(scene), scenePins(scene))


def schematicEditorFor(editor):
    """The schematic editor of the layout's cell, opened if it is not already."""
    mainW = editor.appMainW
    key = ddef.viewNameTuple(editor.libName, editor.cellName, "schematic")
    existing = mainW.openViews.get(key)
    if existing is not None:
        return existing
    libView = mainW.libraryBrowser.designView
    root = libView.libraryModel.invisibleRootItem()
    for i in range(root.rowCount()):
        lib = root.child(i)
        if lib.text() != editor.libName:
            continue
        for j in range(lib.rowCount()):
            cell = lib.child(j)
            if cell.text() != editor.cellName:
                continue
            for k in range(cell.rowCount()):
                if cell.child(k).text() == "schematic":
                    libView.openView(cell.child(k))
                    return mainW.openViews.get(key)
    return None


def schematicNetlistText(schematicEditor) -> str:
    from revoedaEditor.netlisting.xyceNetlist import xyceNetlist
    path = Path(tempfile.mkdtemp(prefix="revoeda_lvs_")) / f"{schematicEditor.cellName}.cir"
    xyceNetlist(schematicEditor, path, False, False).writeNetlist()
    return path.read_text(encoding="utf-8", errors="replace")


def compareEditor(editor) -> tuple[lvs.Comparison, float]:
    """Compare the editor's layout with the schematic of the same cell."""
    started = time.perf_counter()
    path = extractTablePath()
    if path is None:
        raise FileNotFoundError("The active PDK has no device extraction table.")
    table = lvs.loadExtractTable(path)
    layout = lvs.extract(table, ldrc.sceneShapes(editor.centralW.scene),
                         scenePins(editor.centralW.scene))
    schematic = schematicEditorFor(editor)
    if schematic is None:
        raise FileNotFoundError(
            f"Cell {editor.cellName} has no schematic view to compare with.")
    netlist = lvs.parseNetlist(schematicNetlistText(schematic),
                               {spec["model"] for spec in table["devices"]})
    return lvs.compare(layout, netlist), time.perf_counter() - started


def _deviceText(dev) -> str:
    if dev is None:
        return "missing"
    merged = f" ({dev.count} in parallel)" if dev.count > 1 else ""
    return f"{dev.name}  W={dev.width:.3f} L={dev.length:.3f}{merged}"


class lvsPanel(QDockWidget):
    """Layout versus schematic result docked in a layout editor."""

    def __init__(self, editor):
        super().__init__("Layout vs Schematic", editor)
        self.editor = editor
        self.setObjectName("layoutVersusSchematicPanel")
        self.lastResult: lvs.Comparison | None = None
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        self.summary = QLabel("Not run yet.")
        self.summary.setWordWrap(True)
        bar.addWidget(self.summary, 1)
        self.runButton = QPushButton("Run again")
        self.runButton.clicked.connect(self.run)
        bar.addWidget(self.runButton)
        layout.addLayout(bar)
        self.tree = QTreeWidget(body)
        self.tree.setHeaderLabels(["Item", "Layout", "Schematic"])
        self.tree.currentItemChanged.connect(self._rowChosen)
        layout.addWidget(self.tree, 1)
        self.setWidget(body)

    def run(self) -> None:
        self.tree.clear()
        try:
            result, seconds = compareEditor(self.editor)
        except Exception as error:  # noqa: BLE001 - report instead of crashing the editor
            self.lastResult = None
            self.summary.setText(f"Could not compare: {error}")
            self.summary.setStyleSheet("")
            self.editor.logger.error(f"Layout versus schematic failed: {error}")
            return
        self.lastResult = result
        self.summary.setText(f"{result.summary} ({seconds:.2f} s)")
        self.summary.setStyleSheet(
            "font-weight: bold; color: %s;" % ("#3fb950" if result.matched else "#f85149"))
        if result.problems:
            top = QTreeWidgetItem([f"Problems ({len(result.problems)})"])
            self.tree.addTopLevelItem(top)
            for text in result.problems:
                row = QTreeWidgetItem([text])
                row.setForeground(0, QColor("#f85149"))
                top.addChild(row)
                row.setFirstColumnSpanned(True)
            top.setExpanded(True)
        if result.devicePairs:
            top = QTreeWidgetItem([f"Devices ({len(result.devicePairs)})"])
            self.tree.addTopLevelItem(top)
            for layoutDev, schematicDev in result.devicePairs:
                dev = layoutDev or schematicDev
                row = QTreeWidgetItem([dev.model, _deviceText(layoutDev),
                                       _deviceText(schematicDev)])
                if layoutDev is not None and layoutDev.box is not None:
                    row.setData(0, Qt.ItemDataRole.UserRole, layoutDev.box)
                top.addChild(row)
            top.setExpanded(True)
        if result.netPairs:
            top = QTreeWidgetItem([f"Nets ({len(result.netPairs)})"])
            self.tree.addTopLevelItem(top)
            for layoutNet, schematicNet in result.netPairs:
                top.addChild(QTreeWidgetItem(["net", layoutNet or "missing",
                                              schematicNet or "missing"]))
            top.setExpanded(len(result.netPairs) <= 12)
        for column in range(3):
            self.tree.resizeColumnToContents(column)
        self.editor.logger.info(
            f"Layout versus schematic on {self.editor.cellName}: {result.summary}")

    def _rowChosen(self, current, _previous) -> None:
        box = current.data(0, Qt.ItemDataRole.UserRole) if current is not None else None
        if not box:
            return
        scale = ldrc._unitsPerNm()
        rect = QRectF(box[0] * scale, box[1] * scale,
                      (box[2] - box[0]) * scale, (box[3] - box[1]) * scale)
        margin = max(rect.width(), rect.height(), 400.0 * scale) * 2.0
        self.editor.centralW.view.fitInView(
            rect.adjusted(-margin, -margin, margin, margin), Qt.AspectRatioMode.KeepAspectRatio)


def runLayoutVersusSchematic(editor) -> lvsPanel:
    """Check ▸ Layout vs Schematic: compare and show the panel."""
    panel = getattr(editor, "_lvsPanel", None)
    if panel is None:
        panel = lvsPanel(editor)
        editor._lvsPanel = panel
        editor.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, panel)
        drcPanel = getattr(editor, "_drcPanel", None)
        if drcPanel is not None:
            editor.tabifyDockWidget(drcPanel, panel)
    panel.show()
    panel.raise_()
    panel.run()
    return panel
