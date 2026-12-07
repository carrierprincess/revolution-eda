# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Live rule feedback for the layout canvas.

While a shape is being drawn or dragged, it is checked together with the
geometry around it. When the PDK ships a design rule table, the check is the
same engine and the same rules as Check > Design Rule Check, limited to the
neighborhood of the shapes in hand; rules that need the whole cell (such as
the distance to a well tie) are left to the full check. Without a table, the
shapes are measured by their bounding boxes against the minimum width and
spacing the PDK declares for its path layers (``process.processPaths``).

The result is drawn on the canvas by the workbench controls; nothing here
changes the design.
"""

from __future__ import annotations

import math
import re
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
    rule: str  # "width", "spacing", or a rule name from the PDK's table
    layer: str
    region: QRectF  # scene coordinates
    value: float | None  # micrometers (or square micrometers)
    limit: float | None
    description: str = ""  # set for rules from the PDK's table

    def text(self) -> str:
        if self.description:
            if self.value is None or self.limit is None:
                return f"{self.rule} {self.description}"
            return f"{self.rule} {self.description}: {self.value:.3f} < {self.limit:g}"
        return f"{self.layer} {self.rule} {self.value:.3f} < {self.limit:.3f} µm"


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


# Reach of the neighborhood check around the shapes in hand, and how close a
# violation must be to them to be reported, in nanometers.
_REACH_NM = 2500.0
_NEAR_NM = 60.0
_MIN_MARK_NM = 40.0
_tableCache: dict = {}
_staticCache: dict = {}


def _liveTable():
    """The PDK's rule table without the checks that need the whole cell."""
    import revoedaEditor.common.drcEngine as drc
    import revoedaEditor.gui.layoutDrc as ldrc
    path = ldrc.ruleTablePath()
    if path is None:
        return None
    stamp = (str(path), path.stat().st_mtime)
    if _tableCache.get("stamp") != stamp:
        table = drc.loadRuleTable(path)
        table["checks"] = [c for c in table["checks"] if c.get("live", True)]
        _tableCache.update(stamp=stamp, table=table)
    return _tableCache["table"]


def _flatten(scene, items) -> dict:
    """Polygons of some top-level items in nanometers, keyed by ``"Layer.purpose"``."""
    import tempfile
    from pathlib import Path

    import revoedaEditor.common.drcEngine as drc
    import revoedaEditor.fileio.exportGDS as gdse
    import revoedaEditor.gui.layoutDrc as ldrc
    items = [item for item in items if isinstance(item, tuple(scene.LAYOUT_SHAPES))]
    if not items:
        return {}
    exporter = gdse.gdsExporter(scene.cellName, items,
                                Path(tempfile.gettempdir()) / f"{scene.cellName}.gds")
    scale = ldrc._unitsPerNm()
    exporter.unit = exporter.precision = 1e-9 / scale
    lib = exporter._buildLibrary()
    return drc.shapesFromLibrary(lib, ldrc._layerNames(), exporter._topCell.name)


def _boxes(shapes: dict) -> dict:
    return {key: [(poly, poly.bounding_box()) for poly in polys]
            for key, polys in shapes.items()}


def _checkWithTable(scene, activeTops, table) -> list[Violation]:
    """Run the table on the shapes in hand and what lies around them."""
    import revoedaEditor.common.drcEngine as drc
    import revoedaEditor.gui.layoutDrc as ldrc
    held = _flatten(scene, activeTops)
    if not held:
        return []
    key = (id(scene), scene.undoStack.index(), frozenset(id(top) for top in activeTops))
    if _staticCache.get("key") != key:
        rest = [item for item in scene.items()
                if item.parentItem() is None and item not in activeTops]
        _staticCache.clear()
        _staticCache.update(key=key, boxes=_boxes(_flatten(scene, rest)))
    corners = [poly.bounding_box() for polys in held.values() for poly in polys]
    x0 = min(c[0][0] for c in corners)
    y0 = min(c[0][1] for c in corners)
    x1 = max(c[1][0] for c in corners)
    y1 = max(c[1][1] for c in corners)
    shapes = {name: list(polys) for name, polys in held.items()}
    for name, entries in _staticCache["boxes"].items():
        near = [poly for poly, ((bx0, by0), (bx1, by1)) in entries
                if bx0 <= x1 + _REACH_NM and bx1 >= x0 - _REACH_NM
                and by0 <= y1 + _REACH_NM and by1 >= y0 - _REACH_NM]
        if near:
            shapes.setdefault(name, []).extend(near)
    found, _checked = drc.runTable(table, shapes)
    scale = ldrc._unitsPerNm()
    out = []
    heldBoxes = [(c[0][0] - _NEAR_NM, c[0][1] - _NEAR_NM, c[1][0] + _NEAR_NM, c[1][1] + _NEAR_NM)
                 for c in corners]
    for violation in found:
        vx0, vy0, vx1, vy1 = violation.box
        if not any(vx0 <= hx1 and vx1 >= hx0 and vy0 <= hy1 and vy1 >= hy0
                   for hx0, hy0, hx1, hy1 in heldBoxes):
            continue
        if vx1 - vx0 < _MIN_MARK_NM:
            vx0, vx1 = vx0 - _MIN_MARK_NM / 2, vx1 + _MIN_MARK_NM / 2
        if vy1 - vy0 < _MIN_MARK_NM:
            vy0, vy1 = vy0 - _MIN_MARK_NM / 2, vy1 + _MIN_MARK_NM / 2
        out.append(Violation(violation.rule, "", QRectF(vx0 * scale, vy0 * scale,
                                                        (vx1 - vx0) * scale, (vy1 - vy0) * scale),
                             violation.value, violation.limit, violation.text))
    return out


_AUTO_NET = re.compile(r"net\d+$")
_netCache: dict = {}


def _named(name: str) -> str:
    """A net's name, or "" for one the connectivity made up."""
    return "" if not name or _AUTO_NET.match(name) else name


def _labeled(scene, groups) -> list:
    """``(net name, group)`` for every group whose net is known.

    A group is known by the name its own pins and labels give it. One without
    such a name takes the net the schematic puts its device pins on; that net
    goes by the layout's name for it where another piece of it has one.
    """
    labels = {id(g): _named(g.name) for g in groups}
    pinsOf = getattr(scene, "schematicNetPins", None)
    try:
        nets = pinsOf() if pinsOf is not None else {}
    except Exception:  # noqa: BLE001 - no usable schematic: names only
        nets = {}
    if nets:
        groupOf = {}
        for group in groups:
            for member in list(group.shapes) + list(group.vias):
                if member.item is not None:
                    groupOf[member.item] = group
        locate = getattr(scene, "groupOfPin", None)
        found = {}  # pin -> its group; a label standing in for a pin is found by position
        for pins in nets.values():
            for pin in pins:
                if id(pin) not in found:
                    found[id(pin)] = (locate(pin, groups, groupOf) if locate is not None
                                      else groupOf.get(pin))
        wanted = {}  # group -> the schematic nets whose pins it holds
        for net, pins in nets.items():
            for pin in pins:
                group = found[id(pin)]
                if group is not None:
                    wanted.setdefault(id(group), set()).add(net)
        for net, pins in nets.items():
            pieces = {id(found[id(pin)]) for pin in pins if found[id(pin)] is not None}
            given = {labels[piece] for piece in pieces if labels[piece]}
            name = next(iter(given)) if len(given) == 1 else ("" if given else net)
            for piece in pieces:
                # a piece already holding two of the schematic's nets is left alone
                if not labels[piece] and len(wanted[piece]) == 1:
                    labels[piece] = name
    return [(labels[id(g)], g) for g in groups if labels[id(g)]]


def shorts(scene, activeItems) -> list[Violation]:
    """Shapes in hand that would join two different nets.

    The nets are those of the layout without the shapes in hand, each known by
    its own name or by the schematic net of the device pins on it. Metal that
    belongs to no known net can be joined to anything.
    """
    import revoedaEditor.connectivity as conn
    activeTops = {_topItem(item) for item in activeItems if item is not None}
    held = [(top, top.layer.name, footprint(top)) for top in activeTops
            if getattr(getattr(top, "layer", None), "name", None)]
    held = [(top, layer, box) for top, layer, box in held if box is not None]
    if not held:
        return []
    key = (id(scene), scene.undoStack.index(), frozenset(id(top) for top in activeTops))
    if _netCache.get("key") != key:
        rest = [item for item in scene.items()
                if item.parentItem() is None and item not in activeTops]
        groups = conn.analyzeLayoutItems(rest, touchTolerance=1.0)[0]
        _netCache.clear()
        _netCache.update(key=key, groups=_labeled(scene, groups))
    out = []
    for top, layer, box in held:
        met = {}
        own = _named(getattr(top, "name", "") or "")
        if own:
            met[own] = box
        for name, group in _netCache["groups"]:
            if name in met:
                continue
            for shape in group.shapes:
                f = shape.footprint
                if shape.layer_name != layer:
                    continue
                if (box.left() <= f.x2 and box.right() >= f.x1
                        and box.top() <= f.y2 and box.bottom() >= f.y1):
                    touch = box.intersected(QRectF(f.x1, f.y1, f.x2 - f.x1, f.y2 - f.y1))
                    met[name] = box if touch.isEmpty() else touch
                    break
        if len(met) > 1:
            names = sorted(met)
            region = met[names[-1] if names[-1] != own else names[0]]
            out.append(Violation("short", layer, region, None, None,
                                 f"joins net {names[0]} to net {names[1]}"))
    return out


def check(scene, activeItems) -> tuple[list[Halo], list[Violation]]:
    """Check the shapes in hand against the geometry around them."""
    halos, violations = _checkByBoxes(scene, activeItems)
    try:
        joined = shorts(scene, activeItems)
    except Exception:  # noqa: BLE001 - connectivity trouble must not stop drawing
        joined = []
    try:
        table = _liveTable()
    except Exception:  # noqa: BLE001 - a broken table must not stop drawing
        table = None
    if table is None:
        return halos, joined + violations
    activeTops = {_topItem(item) for item in activeItems if item is not None}
    try:
        return halos, joined + _checkWithTable(scene, activeTops, table)
    except Exception as error:  # noqa: BLE001
        logger = getattr(scene, "logger", None)
        if logger is not None:
            logger.warning(f"Live rule check failed: {error}")
        return halos, joined + violations


def _checkByBoxes(scene, activeItems) -> tuple[list[Halo], list[Violation]]:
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
