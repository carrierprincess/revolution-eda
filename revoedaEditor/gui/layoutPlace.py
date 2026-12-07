# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Place a schematic's cells in one row.

The cells are created from the schematic when the layout lacks them, put in an
order that keeps connected cells together, and abutted left to right by their
placement outlines. Where the kit names a well-tap cell, one is put at each
end of the row and often enough along it. A layout pin is made for each of
the schematic's own pins that the layout does not have yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QPointF, QRectF

import revoedaEditor.common.layoutShapes as lshp

TAP_NAME = re.compile(r"TAP\d+$")
PIN_SIDE = 80  # database units: a small square on the metal it names


@dataclass
class Summary:
    placed: int = 0
    created: int = 0
    taps: int = 0
    pins: list = field(default_factory=list)
    width: float = 0.0
    message: str = ""


def _natural(name: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def rowOrder(names: list, nets: dict) -> list:
    """An order for a row that keeps connected cells next to each other.

    ``nets`` maps a net to the names of the cells on it. A net on most of the
    cells (a supply, a clock tree) says nothing about order and is ignored.
    The row starts with the cell that has the fewest neighbors, an end of a
    chain when there is one, and each next cell is the one sharing the most
    nets with those already in the row, the latest cells counting most.
    """
    names = sorted(set(names), key=_natural)
    if len(names) < 3:
        return names
    limit = max(3, (len(names) * 3) // 5)
    weight = {name: {} for name in names}
    for members in nets.values():
        members = sorted({m for m in members if m in weight})
        if len(members) < 2 or len(members) > limit:
            continue
        for a in members:
            for b in members:
                if a != b:
                    weight[a][b] = weight[a].get(b, 0) + 1
    row = [min(names, key=lambda name: (len(weight[name]) or len(names), _natural(name)))]
    left = [name for name in names if name != row[0]]
    while left:
        def pull(name):
            return sum(weight[name].get(other, 0) / (len(row) - index)
                       for index, other in enumerate(row))
        strongest = max(pull(name) for name in left)
        best = min((name for name in left if pull(name) == strongest), key=_natural)
        row.append(best)
        left.remove(best)
    return row


def tapPositions(widths: list, reach: float) -> list:
    """Indexes of ``widths`` before which a tap goes, plus ``len(widths)`` for
    one at the end, so that no stretch of cells is longer than ``reach``."""
    places = [0]
    run = 0.0
    for index, width in enumerate(widths):
        if run and run + width > reach:
            places.append(index)
            run = 0.0
        run += width
    places.append(len(widths))
    return places


def outline(item) -> QRectF | None:
    """The placement outline of a cell in scene coordinates: its boundary
    shape when it has one, otherwise its standard-cell marker."""
    found = {}
    stack = list(getattr(item, "shapes", []) or [])
    while stack:
        child = stack.pop()
        layer = getattr(child, "layer", None)
        key = (getattr(layer, "name", ""), getattr(layer, "purpose", ""))
        rank = 0 if key[0] == "prBoundary" else 1 if key == ("areaid", "standardc") else None
        if rank is not None and not isinstance(child, lshp.layoutLabel):
            box = _drawn(child)
            found[rank] = box if rank not in found else found[rank].united(box)
    return found[min(found)] if found else None


def _drawn(shape) -> QRectF:
    """A shape's own extent in the scene, without the width of its outline pen."""
    if isinstance(shape, lshp.layoutRect):
        return shape.mapRectToScene(QRectF(shape.rect))
    if isinstance(shape, lshp.layoutPolygon):
        return shape.mapToScene(shape.polygon).boundingRect()
    return shape.sceneBoundingRect()


def _kitCells() -> dict:
    """The open kit's standard-cell settings, or an empty dict."""
    try:
        import revoedaEditor.backend.kits as kits
        from pathlib import Path
        from revoedaEditor.backend.pdkLoader import _get_pdk_path
        kit = kits.readKit(Path(_get_pdk_path()))
        return dict(kit.standardCells or {}) if kit is not None else {}
    except Exception:  # noqa: BLE001 - no kit, or one without standard cells
        return {}


def _instanceOf(item):
    while item.parentItem() is not None:
        item = item.parentItem()
    return item


def _pinLayer(name: str):
    try:
        from revoedaEditor.backend.pdkLoader import lazyPDKModule
        layers = lazyPDKModule("layoutLayers").pdkAllLayers
    except Exception:  # noqa: BLE001
        return None
    return next((layer for layer in layers if layer.name == name
                 and str(layer.purpose).lower() == "pin"), None)


def placeRow(scene, settings: dict | None = None) -> Summary:
    """Create, order and abut the schematic's cells, add taps and pins.

    ``settings`` are the kit's standard-cell settings (``library``, ``prefix``,
    ``tap``, ``tapEvery``); the open kit's are used when none are given.
    """
    out = Summary()
    endpoints, records = scene.schematicEndpoints()
    source = getattr(scene, "_flylineSource", None)
    if source is None or not records:
        out.message = "Place Row: no schematic found for this layout"
        return out
    stats = scene.updateFromSchematic(source)
    out.created = int(stats.get("added", 0)) + int(stats.get("adopted", 0))

    wanted = {record.get("nam") for record in records if record.get("type") == "sys"}
    cells, taps = {}, []
    for item in scene.items():
        if item.parentItem() is not None or not isinstance(item, lshp.layoutInstance):
            continue
        if TAP_NAME.match(item.instanceName or ""):
            taps.append(item)
        elif item.instanceName in wanted and outline(item) is not None:
            cells.setdefault(item.instanceName, item)
    if not cells:
        out.message = "Place Row: the schematic has no cells with a placement outline"
        return out
    if taps:
        scene.deleteListUndoStack(taps)

    nets = {net: [inst for inst, _pin in ends if inst] for net, ends in endpoints.items()}
    order = [name for name in rowOrder(list(cells), nets)]
    settings = _kitCells() if settings is None else settings
    tapView = None
    if settings.get("tap"):
        tapView = scene._validSourceView(
            (settings.get("library", ""), settings.get("prefix", "") + settings["tap"], "layout"))
    dbu = float(getattr(scene, "dbu", 0) or 0) or _dbu()
    reach = float(settings.get("tapEvery", 20.0)) * dbu
    widths = [outline(cells[name]).width() for name in order]
    tapAt = set(tapPositions(widths, reach)) if tapView is not None else set()

    def moveTo(item, x: float) -> float:
        box = outline(item)
        item.setPos(item.pos() + QPointF(x - box.left(), -box.top()))
        return outline(item).width()

    def tap(x: float) -> float:
        item = scene.instLayout(tapView)
        item.instanceName = f"TAP{out.taps + 1}"
        scene.addUndoStack(item)
        out.taps += 1
        return moveTo(item, x)

    x = 0.0
    scene.undoStack.beginMacro("Place Row")
    try:
        for index, name in enumerate(order):
            if index in tapAt:
                x += tap(x)
            x += moveTo(cells[name], x)
            out.placed += 1
        if len(order) in tapAt:
            x += tap(x)
    finally:
        scene.undoStack.endMacro()
    out.width = x

    # a layout pin for each of the schematic's own pins, on the first cell pin of its net
    have = {item.pinName for item in scene.items()
            if item.parentItem() is None and isinstance(item, lshp.layoutPin)}
    pinRecords = {record.get("pn"): record for record in records if record.get("type") == "scp"}
    newPins = []
    for net, ends in endpoints.items():
        for owner, pinName in ends:
            if owner or pinName in have or pinName not in pinRecords:
                continue
            spot = None
            for inst, cellPin in ends:
                item = cells.get(inst)
                found = scene._layoutPinInInstance(item, cellPin) if item is not None else None
                layer = _pinLayer(getattr(getattr(found, "layer", None), "name", ""))
                if found is not None and layer is not None:
                    anchor = (found.mapToScene(found.start) if isinstance(found, lshp.layoutLabel)
                              else found.sceneBoundingRect().center())
                    spot = (anchor, layer)
                    break
            if spot is None:
                continue
            anchor, layer = spot
            record = pinRecords[pinName]
            half = PIN_SIDE // 2
            corner = QPoint(round(anchor.x()) - half, round(anchor.y()) - half)
            newPins.append(lshp.layoutPin(
                corner, corner + QPoint(PIN_SIDE, PIN_SIDE), pinName,
                record.get("pd", "Inout"), record.get("pt", "Signal"), layer))
            have.add(pinName)
            out.pins.append(pinName)
    if newPins:
        scene.addListUndoStack(newPins)

    parts = [f"Place Row: {out.placed} cell(s) in a row {out.width / dbu:g} wide"]
    if out.taps:
        parts.append(f"{out.taps} tap cell(s)")
    elif settings.get("tap"):
        parts.append(f"no taps: add {settings['tap']} with File > Add Standard Cells")
    if out.pins:
        parts.append("pins " + ", ".join(sorted(out.pins)))
    out.message = "; ".join(parts)
    return out


def _dbu() -> float:
    from revoedaEditor.backend.pdkLoader import lazyPDKModule
    return float(lazyPDKModule("process").dbu)
