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

import re
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPen, QPolygonF
from PySide6.QtWidgets import (QDockWidget, QGraphicsPolygonItem, QHBoxLayout, QLabel,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.common.layoutShapes as lshp
import revoedaEditor.common.lvsEngine as lvs
import revoedaEditor.gui.layoutDrc as ldrc
from revoedaEditor.backend.pdkLoader import _get_pdk_path

TABLE_FILE = Path("rules") / "lvs_extract.json"
_HIGHLIGHT = QColor("#f0c000")


_INCLUDE = re.compile(r'\s*\.inc(?:lude)?\s+"?([^"\s]+)"?\s*$', re.I)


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
                    area = getattr(getattr(mainW, "centralW", None), "mdiArea", None)
                    front = area.activeSubWindow() if area is not None else None
                    placed = [(sub, sub.isMaximized(), sub.geometry())
                              for sub in (area.subWindowList() if area is not None else [])]
                    libView.openView(cell.child(k))
                    # the schematic is opened to be read, not to work in: the
                    # windows that were open keep their places, and the layout
                    # keeps the front and with it the menus
                    for sub, maximized, geometry in placed:
                        if maximized:
                            sub.showMaximized()
                        elif sub.geometry() != geometry:
                            sub.setGeometry(geometry)
                    if front is not None and area.activeSubWindow() is not front:
                        area.setActiveSubWindow(front)
                    return mainW.openViews.get(key)
    return None


def cellNetlistText(editor) -> str | None:
    """The netlist file of the cell's spice view, when it has one."""
    import json

    import revoedaEditor.backend.libraryMethods as libm

    libItem = libm.getLibItem(editor.appMainW.libraryBrowser.designView.libraryModel,
                              editor.libName)
    cellItem = libm.getCellItem(libItem, editor.cellName) if libItem is not None else None
    if cellItem is None:
        return None
    folder = Path(cellItem.cellPath)
    for view in sorted(folder.glob("*.json")):
        try:
            items = json.loads(view.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not (isinstance(items, list) and items and isinstance(items[0], dict)
                and "spice" in (items[0].get("cellView"), items[0].get("viewType"))):
            continue
        name = next((item["filePath"] for item in items[1:]
                     if isinstance(item, dict) and item.get("filePath")), None)
        if name and (folder / name).is_file():
            return (folder / name).read_text(encoding="utf-8", errors="replace")
    return None


def withIncludes(text: str, depth: int = 0) -> str:
    """A netlist with the files its include lines name written out in place,
    so cells that come as netlist files are compared down to their devices."""
    out = []
    for line in text.splitlines():
        match = _INCLUDE.match(line)
        path = Path(match.group(1)) if match else None
        if path is None or depth >= 8 or not path.is_file():
            out.append(line)
            continue
        out.append(withIncludes(path.read_text(encoding="utf-8", errors="replace"), depth + 1))
    return "\n".join(out)


def schematicNetlistText(schematicEditor) -> str:
    from revoedaEditor.netlisting.xyceNetlist import xyceNetlist
    path = Path(tempfile.mkdtemp(prefix="revoeda_lvs_")) / f"{schematicEditor.cellName}.cir"
    xyceNetlist(schematicEditor, path, False, False).writeNetlist()
    return withIncludes(path.read_text(encoding="utf-8", errors="replace"))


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
    if schematic is not None:
        text = schematicNetlistText(schematic)
    else:
        text = cellNetlistText(editor)  # a cell that came with its netlist and no schematic
    if text is None:
        raise FileNotFoundError(
            f"Cell {editor.cellName} has no schematic or netlist view to compare with.")
    netlist = lvs.parseNetlist(text,
                               lvs.tableModels(table),
                               float(table.get("netlist_scale", 1.0)),
                               top=None if schematic is not None else editor.cellName)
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
        self.highlights: list = []
        self.visibilityChanged.connect(
            lambda visible: None if visible else self.clearHighlight())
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

    def clearHighlight(self) -> None:
        for item in self.highlights:
            if item.scene() is not None:
                item.scene().removeItem(item)
        self.highlights = []

    def run(self) -> None:
        self.clearHighlight()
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
            ids = {result.layout.name(n): n for n in result.layout.netShapes}
            for layoutNet, schematicNet in result.netPairs:
                row = QTreeWidgetItem(["net", layoutNet or "missing",
                                       schematicNet or "missing"])
                if layoutNet in ids:
                    row.setData(1, Qt.ItemDataRole.UserRole, ids[layoutNet])
                top.addChild(row)
            top.setExpanded(len(result.netPairs) <= 12)
        for column in range(3):
            self.tree.resizeColumnToContents(column)
        self.editor.logger.info(
            f"Layout versus schematic on {self.editor.cellName}: {result.summary}")

    def _rowChosen(self, current, _previous) -> None:
        self.clearHighlight()
        if current is None:
            return
        scale = ldrc._unitsPerNm()
        scene = self.editor.centralW.scene
        box = current.data(0, Qt.ItemDataRole.UserRole)
        net = current.data(1, Qt.ItemDataRole.UserRole)
        polygons = []
        if net is not None and self.lastResult is not None:
            polygons = self.lastResult.layout.netShapes.get(net, [])
        elif box:
            polygons = [[(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]]
        if not polygons:
            return
        pen = QPen(_HIGHLIGHT, 2)
        pen.setCosmetic(True)
        fill = QColor(_HIGHLIGHT)
        fill.setAlpha(90)
        rect = QRectF()
        for points in polygons:
            item = QGraphicsPolygonItem(
                QPolygonF([QPointF(x * scale, y * scale) for x, y in points]))
            item.setPen(pen)
            item.setBrush(QBrush(fill))
            item.setZValue(1e6)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            scene.addItem(item)
            self.highlights.append(item)
            rect = rect.united(item.sceneBoundingRect())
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
