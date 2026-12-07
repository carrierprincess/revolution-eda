# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Live width and spacing feedback for the layout canvas.

While a shape is being drawn or dragged, the shapes around it on the same
layer are measured against the minimum width and spacing the PDK declares for
its path layers (``process.processPaths``). The result is drawn on the canvas
by the workbench controls; nothing here changes the design. This is an aid
for drawing, not a sign-off check: it sees rectangles and paths by their
bounding boxes and knows only the two rules named above.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor

import revoedaEditor.backend.editFunctions as edf
import revoedaEditor.common.layoutShapes as lshp

MODES = ("Off", "Notify", "Enforce")
OFF, NOTIFY, ENFORCE = 0, 1, 2
SETTING = "interface/layoutRuleMode"
_EPS = 1e-6

_mode: int | None = None


def mode() -> int:
    global _mode
    if _mode is None:
        try:
            _mode = int(edf.appSettings().value(SETTING, NOTIFY))
        except (TypeError, ValueError):
            _mode = NOTIFY
        if _mode not in (OFF, NOTIFY, ENFORCE):
            _mode = NOTIFY
    return _mode


def setMode(value: int) -> None:
    global _mode
    _mode = value % len(MODES)
    edf.appSettings().setValue(SETTING, _mode)


def cycleMode() -> int:
    setMode(mode() + 1)
    return mode()


@dataclass
class Violation:
    rule: str  # "width" or "spacing"
    layer: str
    region: QRectF  # scene coordinates
    value: float  # layout units
    limit: float  # layout units

    def text(self) -> str:
        return f"{self.layer} {self.rule} {self.value:.3f} < {self.limit:.3f}"


@dataclass
class Halo:
    rect: QRectF  # scene coordinates: the keep-out zone around a shape
    color: QColor


def layerRules() -> dict[str, tuple[float, float]]:
    """Layer name -> (minimum width, minimum spacing) in scene units."""
    try:
        from revoedaEditor.backend.pdkLoader import lazyPDKModule
        process = lazyPDKModule("process")
        dbu = float(process.dbu)
        return {
            str(path.layer.name): (float(path.minWidth) * dbu,
                                   float(path.minSpacing) * dbu)
            for path in process.processPaths
        }
    except Exception:
        return {}


def _dbu() -> float:
    try:
        from revoedaEditor.backend.pdkLoader import lazyPDKModule
        return float(lazyPDKModule("process").dbu)
    except Exception:
        return 1000.0


def _isDrawing(layer) -> bool:
    return str(getattr(layer, "purpose", "")).lower() in ("drw", "drawing")


def footprint(item) -> QRectF | None:
    """Scene bounding box of the drawn part of a rectangle or path."""
    if not isinstance(item, (lshp.layoutRect, lshp.layoutPath)):
        return None
    rect = getattr(item, "rect", None)
    if rect is None:
        rect = getattr(item, "_rect", None)
    if rect is None:
        return None
    box = item.mapToScene(QRectF(rect)).boundingRect()
    return box if box.width() > 0 or box.height() > 0 else None


def _topItem(item):
    while item.parentItem() is not None:
        item = item.parentItem()
    return item


def _gapRegion(a: QRectF, b: QRectF) -> QRectF:
    """The empty strip between two boxes that do not touch."""
    left, right = sorted((a, b), key=lambda r: r.left())
    if right.left() > left.right():
        x1, x2 = left.right(), right.left()
    else:
        x1, x2 = max(a.left(), b.left()), min(a.right(), b.right())
    upper, lower = sorted((a, b), key=lambda r: r.top())
    if lower.top() > upper.bottom():
        y1, y2 = upper.bottom(), lower.top()
    else:
        y1, y2 = max(a.top(), b.top()), min(a.bottom(), b.bottom())
    return QRectF(x1, y1, x2 - x1, y2 - y1).normalized()


def check(scene, activeItems) -> tuple[list[Halo], list[Violation]]:
    """Measure the shapes in hand against their same-layer neighbors."""
    rules = layerRules()
    if not rules:
        return [], []
    dbu = _dbu()
    active = {item for item in activeItems if item is not None}
    activeTops = {_topItem(item) for item in active}
    halos: list[Halo] = []
    violations: list[Violation] = []
    for item in active:
        layer = getattr(item, "layer", None)
        if layer is None or not _isDrawing(layer) or layer.name not in rules:
            continue
        box = footprint(item)
        if box is None:
            continue
        minWidth, minSpacing = rules[layer.name]
        color = QColor(getattr(layer, "pcolor", QColor(255, 255, 255)))
        halos.append(Halo(box.adjusted(-minSpacing, -minSpacing,
                                       minSpacing, minSpacing), color))
        if isinstance(item, lshp.layoutPath):
            width = float(getattr(item, "width", getattr(item, "_width", minWidth)))
        else:
            width = min(box.width(), box.height())
        if width < minWidth - _EPS:
            violations.append(Violation("width", layer.name, QRectF(box),
                                        width / dbu, minWidth / dbu))
        reach = box.adjusted(-minSpacing, -minSpacing, minSpacing, minSpacing)
        for other in scene.items(reach):
            if other in active or _topItem(other) in activeTops:
                continue
            otherLayer = getattr(other, "layer", None)
            if (otherLayer is None or otherLayer.name != layer.name
                    or not _isDrawing(otherLayer)):
                continue
            otherBox = footprint(other)
            if otherBox is None:
                continue
            dx = max(otherBox.left() - box.right(), box.left() - otherBox.right(), 0.0)
            dy = max(otherBox.top() - box.bottom(), box.top() - otherBox.bottom(), 0.0)
            if dx <= _EPS and dy <= _EPS:
                continue  # touching or overlapping: the same piece of metal
            gap = math.hypot(dx, dy)
            if gap < minSpacing - _EPS:
                violations.append(Violation(
                    "spacing", layer.name, _gapRegion(box, otherBox),
                    gap / dbu, minSpacing / dbu))
    return halos, violations
