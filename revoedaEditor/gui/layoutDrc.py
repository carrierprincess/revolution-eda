# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Design rule check for the layout editor.

Runs the PDK's rule table (``<pdk>/rules/drc_checks.json``) on the open cell
with RevoEDA's own engine, lists the violations in a panel docked under the
canvas and marks them on the layout. Choosing a row zooms to that violation.
The markers are view aids only: they are never saved or exported.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPen, QPolygonF
from PySide6.QtWidgets import (QDockWidget, QGraphicsPolygonItem, QHBoxLayout, QLabel,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

import revoedaEditor.common.drcEngine as drc
import revoedaEditor.fileio.exportGDS as gdse
from revoedaEditor.backend.pdkLoader import _get_pdk_path, importPDKModule

TABLE_FILE = Path("rules") / "drc_checks.json"
_MARK = QColor(255, 64, 64)
_MARK_ACTIVE = QColor(255, 220, 0)
_MIN_MARK_NM = 40.0


def ruleTablePath() -> Path | None:
    """The active PDK's rule table, or None when it has none."""
    try:
        path = _get_pdk_path() / TABLE_FILE
    except Exception:  # noqa: BLE001 - no PDK configured
        return None
    return path if path.is_file() else None


def _unitsPerNm() -> float:
    """Scene units per nanometer for the active PDK."""
    process = importPDKModule("process")
    return float(getattr(process, "dbu", 1000)) / 1000.0


def _layerNames() -> dict:
    layers = importPDKModule("layoutLayers")
    names = {}
    for layer in getattr(layers, "pdkAllLayers", []):
        names.setdefault((layer.gdsLayer, layer.datatype), f"{layer.name}.{layer.purpose}")
    return names


def sceneShapes(scene) -> dict:
    """Flattened polygons of the scene in nanometers, keyed by ``"Layer.purpose"``."""
    if getattr(scene, "selectedItemGroup", None) is not None:
        scene.destroyItemGroup(scene.selectedItemGroup)
        scene.selectedItemGroup = None
    items = [item for item in scene.items()
             if item.parentItem() is None and isinstance(item, tuple(scene.LAYOUT_SHAPES))]
    exporter = gdse.gdsExporter(scene.cellName, items,
                                Path(tempfile.gettempdir()) / f"{scene.cellName}.gds")
    scale = _unitsPerNm()
    exporter.unit = 1e-9 / scale
    exporter.precision = 1e-9 / scale
    lib = exporter._buildLibrary()
    return drc.shapesFromLibrary(lib, _layerNames(), exporter._topCell.name)


def checkScene(scene) -> tuple[list, list, float]:
    """Run the active PDK's rule table on a scene.

    Returns ``(violations, checkedRuleNames, seconds)``.
    """
    path = ruleTablePath()
    if path is None:
        raise FileNotFoundError("The active PDK has no design rule table.")
    started = time.perf_counter()
    table = drc.loadRuleTable(path)
    violations, checked = drc.runTable(table, sceneShapes(scene))
    return violations, checked, time.perf_counter() - started


class drcMarker(QGraphicsPolygonItem):
    """Outline of one violation on the canvas."""

    def __init__(self, violation: drc.Violation, scale: float):
        x0, y0, x1, y1 = violation.box
        pad = _MIN_MARK_NM / 2.0
        if x1 - x0 < _MIN_MARK_NM:
            x0, x1 = x0 - pad, x1 + pad
        if y1 - y0 < _MIN_MARK_NM:
            y0, y1 = y0 - pad, y1 + pad
        points = violation.points
        if len(points) < 3 or (violation.box[2] - violation.box[0] < _MIN_MARK_NM
                               or violation.box[3] - violation.box[1] < _MIN_MARK_NM):
            points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        super().__init__(QPolygonF([QPointF(x * scale, y * scale) for x, y in points]))
        self.violation = violation
        self.setZValue(1e6)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setToolTip(describe(violation))
        self.setActive(False)

    def setActive(self, active: bool) -> None:
        color = _MARK_ACTIVE if active else _MARK
        pen = QPen(color, 3 if active else 2)
        pen.setCosmetic(True)
        self.setPen(pen)
        fill = QColor(color)
        fill.setAlpha(110 if active else 70)
        self.setBrush(QBrush(fill, Qt.BrushStyle.BDiagPattern if not active
                             else Qt.BrushStyle.SolidPattern))


def describe(violation: drc.Violation) -> str:
    text = f"{violation.rule}: {violation.text}"
    if violation.limit is not None and violation.value is not None:
        text += f" (found {violation.value:.3f}, needs {violation.limit:g})"
    return text


class drcPanel(QDockWidget):
    """Violation list docked in a layout editor."""

    def __init__(self, editor):
        super().__init__("Design Rule Check", editor)
        self.editor = editor
        self.setObjectName("designRuleCheckPanel")
        self.markers: list = []
        self._active = None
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
        self.clearButton = QPushButton("Clear markers")
        self.clearButton.clicked.connect(self.clearMarkers)
        bar.addWidget(self.clearButton)
        layout.addLayout(bar)
        self.tree = QTreeWidget(body)
        self.tree.setHeaderLabels(["Rule", "Found", "Needs", "Where (um)"])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.currentItemChanged.connect(self._rowChosen)
        layout.addWidget(self.tree, 1)
        self.setWidget(body)

    # ------------------------------------------------------------------
    @property
    def scene(self):
        return self.editor.centralW.scene

    def clearMarkers(self) -> None:
        for marker in self.markers:
            if marker.scene() is not None:
                marker.scene().removeItem(marker)
        self.markers = []
        self._active = None

    def run(self) -> None:
        self.clearMarkers()
        self.tree.clear()
        try:
            violations, checked, seconds = checkScene(self.scene)
        except Exception as error:  # noqa: BLE001 - report instead of crashing the editor
            self.summary.setText(f"Design rule check failed: {error}")
            self.editor.logger.error(f"Design rule check failed: {error}")
            return
        scale = _unitsPerNm()
        byRule: dict = {}
        for violation in violations:
            byRule.setdefault(violation.rule, []).append(violation)
        for rule, group in byRule.items():
            top = QTreeWidgetItem([f"{rule}  ({len(group)})", "", "", group[0].text])
            self.tree.addTopLevelItem(top)
            for violation in group:
                marker = drcMarker(violation, scale)
                self.scene.addItem(marker)
                self.markers.append(marker)
                x0, y0, x1, y1 = violation.box
                row = QTreeWidgetItem([
                    rule,
                    "" if violation.value is None else f"{violation.value:.3f}",
                    "" if violation.limit is None else f"{violation.limit:g}",
                    f"{(x0 + x1) / 2000.0:.3f}, {(y0 + y1) / 2000.0:.3f}",
                ])
                row.setData(0, Qt.ItemDataRole.UserRole, marker)
                top.addChild(row)
            top.setExpanded(len(byRule) <= 6)
        for column in range(3):
            self.tree.resizeColumnToContents(column)
        if violations:
            text = (f"{len(violations)} violation(s) in {len(byRule)} of {len(checked)} "
                    f"rules checked ({seconds:.2f} s).")
        else:
            text = f"Clean: {len(checked)} rules checked, no violations ({seconds:.2f} s)."
        self.summary.setText(text)
        self.editor.logger.info(f"Design rule check on {self.scene.cellName}: {text}")
        self.lastResult = (violations, checked)

    def _rowChosen(self, current, _previous) -> None:
        if self._active is not None:
            self._active.setActive(False)
            self._active = None
        if current is None:
            return
        marker = current.data(0, Qt.ItemDataRole.UserRole)
        if marker is None and current.childCount():
            marker = current.child(0).data(0, Qt.ItemDataRole.UserRole)
        if marker is None or marker.scene() is None:
            return
        marker.setActive(True)
        self._active = marker
        box = marker.sceneBoundingRect()
        margin = max(box.width(), box.height(), 400.0 * _unitsPerNm()) * 2.0
        view = self.editor.centralW.view
        view.fitInView(box.adjusted(-margin, -margin, margin, margin),
                       Qt.AspectRatioMode.KeepAspectRatio)


def runDesignRuleCheck(editor) -> drcPanel:
    """Check ▸ Design Rule Check: run on the editor's cell and show the panel."""
    panel = getattr(editor, "_drcPanel", None)
    if panel is None:
        panel = drcPanel(editor)
        editor._drcPanel = panel
        editor.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, panel)
    panel.show()
    panel.raise_()
    panel.run()
    return panel


def clearDesignRuleMarkers(editor) -> None:
    panel = getattr(editor, "_drcPanel", None)
    if panel is not None:
        panel.clearMarkers()
