# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout tools used by the workbench controls.

Layer hop with a via while routing, a guard ring around the selection, a box
chop, and a cross-section view. Each one is a plain function on the layout
scene so it can be called from a key, a menu or a test.
"""

from __future__ import annotations

import re

import gdstk
from PySide6.QtCore import QLineF, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget

import revoedaEditor.backend.undoStack as us
import revoedaEditor.common.layoutBoolean as lbool
import revoedaEditor.common.layoutShapes as lshp
from revoedaEditor.common.layoutMerge import _GDSTK_PRECISION


_AUTO_NET = re.compile(r"net\d+$")


def _process():
    from revoedaEditor.backend.pdkLoader import lazyPDKModule
    return lazyPDKModule("process")


def _layers():
    from revoedaEditor.backend.pdkLoader import lazyPDKModule
    return lazyPDKModule("layoutLayers")


def _isDrawing(layer) -> bool:
    return str(getattr(layer, "purpose", "")).lower() in ("drw", "drawing")


# ---- start a path on the metal under the cursor -----------------------------
def startOnMetal(scene, point) -> str | None:
    """Before a new path starts at ``point``: take the layer and the net name
    of the highest wire layer there, at no less than its smallest legal width.

    Returns that layer's name, or None when the point is on no wire layer and
    the path settings stay as they were.
    """
    spec = scene.newPathTuple
    if spec is None:
        return None
    process = _process()
    paths = list(getattr(process, "processPaths", []))
    order = {item.layer.name: index for index, item in enumerate(paths)}
    x, y = point.x(), point.y()
    best = None
    for group in scene.connectivity:
        for shape in group.shapes:
            index = order.get(shape.layer_name)
            if index is None or not shape.footprint.contains_point(x, y, 1.0):
                continue
            if best is None or index > best[0]:
                best = (index, group.name)
    if best is None:
        return None
    pathDef = paths[best[0]]
    # a name the connectivity made up for an unnamed net is not worth keeping
    netName = "" if _AUTO_NET.match(best[1] or "") else best[1]
    smallest = float(pathDef.minWidth) * process.dbu
    sameLayer = pathDef.layer.name == getattr(spec.layer, "name", None)
    width = max(spec.width, smallest) if sameLayer else smallest
    scene.newPathTuple = spec._replace(
        name=netName or spec.name, layer=pathDef.layer, width=width,
        startExtend=spec.startExtend if width == spec.width else width / 2,
        endExtend=spec.endExtend if width == spec.width else width / 2)
    scene.selectEdLayer = pathDef.layer
    return pathDef.layer.name


# ---- layer hop with a via ---------------------------------------------------
def viaBetween(layerA, layerB):
    """The via definition that joins two layers, or None."""
    wanted = {layerA.name, layerB.name}
    for viaDef in getattr(_process(), "processVias", []):
        bottom, top = viaDef.bottomLayer, viaDef.topLayer
        if bottom is not None and top is not None and {bottom.name, top.name} == wanted:
            return viaDef
    return None


def singleVia(viaDef, x: float, y: float, columns: int = 1):
    """A via of a via definition centered on a point: one cut, or
    ``columns`` cuts side by side.

    It is an array even of one: a via on its own is neither saved with the
    cell nor written to GDS.
    """
    dbu = _process().dbu
    width = round(float(viaDef.minWidth) * dbu)
    height = round(float(viaDef.minHeight) * dbu)
    gap = round(float(viaDef.minSpacing) * dbu)
    array = lshp.layoutViaArray(
        QPoint(0, 0), lshp.layoutVia(QPoint(0, 0), viaDef, width, height), gap, gap,
        columns, 1)
    span = columns * width + (columns - 1) * gap
    array.setPos(QPoint(round(x - span / 2), round(y - height / 2)))
    return array


def hopWithVia(scene, target) -> str | None:
    """While a path is being drawn: end it here, drop a via, carry on in
    ``target``. Returns the via's name, or None when nothing was placed."""
    path = scene.newPath
    spec = scene.newPathTuple
    if path is None or spec is None or path.scene() is None:
        return None
    viaDef = viaBetween(spec.layer, target)
    if viaDef is None:
        return None
    process = _process()
    dbu = process.dbu
    end = getattr(scene, "mouseMoveLoc", None)
    if end is not None:
        path.draftLine = QLineF(path.draftLine.p1(), end)
    if path.draftLine.isNull():
        joint = path.sceneEndPoints[0]
        scene.removeItem(path)
        scene.undoStack.removeLastCommand()
    else:
        joint = path.sceneEndPoints[1]
    scene.newPath = None

    scene.addUndoStack(singleVia(viaDef, joint.x(), joint.y()))

    pathDef = next((item for item in process.processPaths
                    if item.layer.name == target.name), None)
    newWidth = float(pathDef.minWidth) * dbu if pathDef is not None else spec.width
    scene.newPathTuple = spec._replace(
        layer=pathDef.layer if pathDef is not None else target,
        width=newWidth, startExtend=newWidth / 2, endExtend=newWidth / 2)
    scene.selectEdLayer = target
    scene._createLayoutPath(joint, continuation=True)
    return viaDef.name


# ---- guard ring -------------------------------------------------------------
def guardRing(scene) -> int:
    """Draw a contacted diffusion and metal ring around the selection.

    Returns the number of shapes added; 0 when there is nothing selected or
    the PDK has no contact definition to build the ring from.
    """
    selected = [item for item in scene.selectedItems() if item.parentItem() is None]
    if not selected:
        return 0
    process = _process()
    contact = next(
        (viaDef for viaDef in getattr(process, "processVias", [])
         if viaDef.bottomLayer is not None and viaDef.topLayer is not None
         and not re.match(r"^(m|metal|met)\d+$", viaDef.bottomLayer.name, re.I)),
        None)
    if contact is None:
        return 0
    dbu = process.dbu
    grid = max(1, round(process.snapGrid * dbu))

    def snap(value: float) -> int:
        return round(value / grid) * grid

    bounds = QRectF()
    for item in selected:
        bounds = bounds.united(item.sceneBoundingRect())
    cut = float(contact.minWidth) * dbu
    cutGap = float(contact.minSpacing) * dbu
    enclosure = max(float(contact.topEnclosure or 0.0),
                    float(contact.bottomEnclosure or 0.0), 0.06) * dbu
    ringWidth = snap(max(cut + 2 * enclosure, 0.3 * dbu))
    clearance = snap(0.3 * dbu)
    inner = QRectF(snap(bounds.left() - clearance), snap(bounds.top() - clearance), 0, 0)
    inner.setRight(snap(bounds.right() + clearance))
    inner.setBottom(snap(bounds.bottom() + clearance))
    outer = inner.adjusted(-ringWidth, -ringWidth, ringWidth, ringWidth)

    sides = [
        QRectF(outer.left(), outer.top(), outer.width(), ringWidth),
        QRectF(outer.left(), inner.bottom(), outer.width(), ringWidth),
        QRectF(outer.left(), inner.top(), ringWidth, inner.height()),
        QRectF(inner.right(), inner.top(), ringWidth, inner.height()),
    ]
    produced = []
    for layer in (contact.bottomLayer, contact.topLayer):
        for side in sides:
            produced.append(lshp.layoutRect(
                side.topLeft().toPoint(), side.bottomRight().toPoint(), layer))

    perimeter = 2 * (outer.width() + outer.height())
    pitch = max(cut + cutGap, perimeter / 600.0)
    pitch = max(grid, snap(pitch + grid / 2))

    def cutsAlong(x1: float, y1: float, x2: float, y2: float) -> None:
        length = max(abs(x2 - x1), abs(y2 - y1))
        count = max(1, int((length - cut) // pitch) + 1)
        span = (count - 1) * pitch
        for index in range(count):
            offset = (length - span) / 2 + index * pitch
            cx = x1 + (offset if x2 != x1 else 0.0)
            cy = y1 + (offset if y2 != y1 else 0.0)
            left, top = snap(cx - cut / 2), snap(cy - cut / 2)
            produced.append(lshp.layoutRect(
                QPoint(left, top), QPoint(round(left + cut), round(top + cut)),
                contact.layer))

    middle = ringWidth / 2
    cutsAlong(outer.left(), outer.top() + middle, outer.right(), outer.top() + middle)
    cutsAlong(outer.left(), inner.bottom() + middle, outer.right(), inner.bottom() + middle)
    cutsAlong(outer.left() + middle, inner.top(), outer.left() + middle, inner.bottom())
    cutsAlong(inner.right() + middle, inner.top(), inner.right() + middle, inner.bottom())

    scene.undoStack.push(us.addDeleteShapesUndo(scene, produced, []))
    return len(produced)


# ---- box chop ---------------------------------------------------------------
def chopBox(scene, box: QRectF) -> tuple[int, int]:
    """Cut ``box`` out of rectangles and polygons.

    Works on the selection when there is one, otherwise on every shape of the
    active layer the box touches. Returns ``(shapes cut, shapes produced)``.
    """
    box = box.normalized()
    if box.width() <= 0 or box.height() <= 0:
        return 0, 0
    kinds = (lshp.layoutRect, lshp.layoutPolygon)
    targets = [item for item in scene.selectedItems()
               if isinstance(item, kinds) and item.parentItem() is None]
    if not targets:
        active = getattr(scene, "selectEdLayer", None)
        targets = [
            item for item in scene.items(box)
            if isinstance(item, kinds) and item.parentItem() is None
            and active is not None and getattr(item, "layer", None) is not None
            and item.layer.name == active.name and _isDrawing(item.layer)
        ]
    knife = [(box.left(), box.top()), (box.right(), box.top()),
             (box.right(), box.bottom()), (box.left(), box.bottom())]
    produced, consumed = [], []
    for item in targets:
        operand = lbool._sceneOperand(item)
        if not gdstk.boolean([operand], [knife], "and", precision=_GDSTK_PRECISION):
            continue  # the box misses this shape
        remains = gdstk.boolean([operand], [knife], "not", precision=_GDSTK_PRECISION)
        produced.extend(lbool._polygonsToItems(remains, item.layer))
        consumed.append(item)
    if consumed:
        for item in consumed:
            item.setSelected(False)
        scene.undoStack.push(us.addDeleteShapesUndo(scene, produced, consumed))
    return len(consumed), len(produced)


# ---- cross-section ----------------------------------------------------------
_METAL = re.compile(r"^(?:m|metal|me|met)(\d+)$", re.IGNORECASE)
_VIA = re.compile(r"^(?:v|via)(\d+)$", re.IGNORECASE)


def stackLevel(layerName: str) -> tuple[float, float] | None:
    """(bottom, top) height of a layer in the drawn stack, in band units."""
    name = layerName.lower()
    if name in ("od", "active", "diff", "diffusion", "nwell", "pwell"):
        return 0.0, 1.0
    if name in ("po", "poly", "polysilicon"):
        return 1.2, 2.0
    if name in ("contact", "con", "co", "cont"):
        return 1.0, 3.0
    match = _METAL.match(name)
    if match:
        level = int(match.group(1))
        return 1.0 + 2.0 * level, 2.0 + 2.0 * level
    match = _VIA.match(name)
    if match:
        level = int(match.group(1))
        return 2.0 + 2.0 * level, 3.0 + 2.0 * level
    return None


def crossSectionSpans(scene, y: float) -> dict[str, dict]:
    """Layer name -> {"layer", "level", "spans": [(x1, x2), ...]} for a
    horizontal cut through the layout at scene height ``y``."""
    found: dict[str, dict] = {}
    for item in scene.items():
        layer = getattr(item, "layer", None)
        if layer is None or not _isDrawing(layer) or not item.isVisible():
            continue
        if not isinstance(item, (lshp.layoutRect, lshp.layoutPath,
                                 lshp.layoutPolygon, lshp.layoutVia)):
            continue
        level = stackLevel(layer.name)
        if level is None:
            continue
        box = item.sceneBoundingRect().adjusted(2, 2, -2, -2)
        if not (box.top() <= y <= box.bottom()) or box.width() <= 0:
            continue
        entry = found.setdefault(layer.name, {"layer": layer, "level": level, "spans": []})
        entry["spans"].append((box.left(), box.right()))
    return found


class _crossSectionCanvas(QWidget):
    def __init__(self, spans: dict, dbu: float, parent=None):
        super().__init__(parent)
        self.spans = spans
        self.dbu = dbu
        self.setMinimumSize(720, 320)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(14, 14, 18))
        font = QFont(self.font())
        font.setPointSizeF(max(8.0, font.pointSizeF() - 1))
        painter.setFont(font)
        if not self.spans:
            painter.setPen(QColor(200, 200, 205))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "No shapes cross this line")
            return
        left, right, top, bottom = 96, self.width() - 24, 24, self.height() - 44
        x1 = min(a for entry in self.spans.values() for a, _b in entry["spans"])
        x2 = max(b for entry in self.spans.values() for _a, b in entry["spans"])
        highest = max(entry["level"][1] for entry in self.spans.values())
        xScale = (right - left) / max(x2 - x1, 1.0)
        band = (bottom - top) / max(highest, 1.0)
        lineGap = painter.fontMetrics().height()
        painter.setPen(QPen(QColor(120, 120, 130), 1))
        painter.drawLine(left, bottom, right, bottom)
        painter.drawText(8, bottom + lineGap, "substrate")
        labels: list[list] = []
        for name, entry in sorted(self.spans.items(), key=lambda kv: kv[1]["level"]):
            low, high = entry["level"]
            yTop, yBottom = bottom - high * band, bottom - low * band
            color = QColor(entry["layer"].pcolor)
            fill = QColor(color)
            fill.setAlpha(150)
            painter.setPen(QPen(color, 1.2))
            painter.setBrush(fill)
            for a, b in entry["spans"]:
                painter.drawRect(QRectF(left + (a - x1) * xScale, yTop,
                                        max((b - a) * xScale, 1.5), yBottom - yTop))
            labels.append([(yTop + yBottom) / 2 + 4, name])
        # layers that share a height would print on top of each other
        labels.sort(key=lambda entry: -entry[0])
        lineHeight = painter.fontMetrics().height()
        for index in range(1, len(labels)):
            labels[index][0] = min(labels[index][0], labels[index - 1][0] - lineHeight)
        painter.setPen(QColor(225, 225, 230))
        for y, name in labels:
            painter.drawText(8, int(y), name)
        painter.setPen(QColor(170, 170, 178))
        painter.drawText(left, self.height() - 14,
                         f"{x1 / self.dbu:.3f} µm")
        text = f"{x2 / self.dbu:.3f} µm"
        painter.drawText(right - painter.fontMetrics().horizontalAdvance(text),
                         self.height() - 14, text)


def showCrossSection(scene, y: float, parent=None) -> QDialog:
    """Open a window with the layer stack along a horizontal cut at ``y``.

    Heights are schematic: the order of the layers is right, their
    thicknesses are not to scale.
    """
    dbu = float(_process().dbu)
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Cross Section at y = {y / dbu:.3f} µm")
    box = QVBoxLayout(dialog)
    box.setContentsMargins(0, 0, 0, 0)
    box.addWidget(_crossSectionCanvas(crossSectionSpans(scene, y), dbu, dialog))
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    dialog.show()
    return dialog
