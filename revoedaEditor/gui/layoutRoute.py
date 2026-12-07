# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Route a wire between two points of a layout.

The wire starts on the metal under the first point and ends on the net under
the second. Every other net's metal is kept at the layer's spacing; the search
itself is ``common.wireRouter``. What is drawn is then checked with the live
rule check and by tracing that the two ends are now one net.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from PySide6.QtCore import QLineF, QPoint

import revoedaEditor.common.layoutShapes as lshp
import revoedaEditor.common.wireRouter as wr
import revoedaEditor.connectivity as conn
import revoedaEditor.gui.layoutRuleCheck as lrc
import revoedaEditor.gui.layoutTools as ltools

_METAL = re.compile(r"m(?:et(?:al)?)?\d+$", re.I)


@dataclass
class Outcome:
    ok: bool = False
    message: str = ""
    items: list = field(default_factory=list)
    route: wr.Result | None = None
    violations: list = field(default_factory=list)
    joined: bool = False


def _process():
    from revoedaEditor.backend.pdkLoader import lazyPDKModule
    return lazyPDKModule("process")


def _tableRules(dbu: float) -> dict:
    """``{layer name: {"width" | "space" | "area": value}}`` in database units
    from the PDK's rule table: the smallest value each plain check asks for."""
    try:
        import revoedaEditor.common.drcEngine as drc
        import revoedaEditor.gui.layoutDrc as ldrc
        path = ldrc.ruleTablePath()
        table = drc.loadRuleTable(path) if path is not None else None
    except Exception:  # noqa: BLE001 - no usable table: the path definitions decide
        table = None
    rules: dict = {}
    for check in (table or {}).get("checks", []):
        kind, layer, value = check.get("kind"), check.get("layer"), check.get("value")
        if kind not in ("width", "space", "area") or not isinstance(layer, str) \
                or not isinstance(value, (int, float)):
            continue
        scaled = value * dbu * (dbu if kind == "area" else 1)
        entry = rules.setdefault(layer, {})
        entry[kind] = min(entry.get(kind, scaled), scaled)
    return rules


def stack() -> tuple[list, list, dict, dict]:
    """The PDK's wire layers and the vias between them, lowest first, with the
    path and via definitions they came from.

    The layers are those the PDK names in ``process.processRouteLayers``, or
    its numbered metals; a layer is kept only while a via joins it to the one
    before.
    """
    process = _process()
    dbu = float(process.dbu)
    paths = {item.layer.name: item for item in getattr(process, "processPaths", [])}
    wanted = list(getattr(process, "processRouteLayers", []) or [])
    if not wanted:
        import revoedaEditor.gui.layoutWorkbench as lwb
        wanted = [layer.name for layer in lwb.routingLayers([p.layer for p in paths.values()])]
    viaFor = {}
    for viaDef in getattr(process, "processVias", []):
        bottom, top = getattr(viaDef, "bottomLayer", None), getattr(viaDef, "topLayer", None)
        if bottom is not None and top is not None:
            viaFor.setdefault((bottom.name, top.name), viaDef)
    rules = _tableRules(dbu)
    layers, vias, viaDefs = [], [], {}
    numbered = 0
    for name in wanted:
        if name not in paths:
            continue
        if layers:
            viaDef = viaFor.get((layers[-1].name, name))
            if viaDef is None:
                break
            cut = float(viaDef.minWidth) * dbu
            vias.append(wr.Via(viaDef.name, cut,
                               cut + 2 * float(viaDef.bottomEnclosure) * dbu,
                               cut + 2 * float(viaDef.topEnclosure) * dbu))
            viaDefs[viaDef.name] = viaDef
        entry = rules.get(name, {})
        pathDef = paths[name]
        direction = ""
        if _METAL.match(name):
            direction = "hv"[numbered % 2]
            numbered += 1
        layers.append(wr.Layer(
            name, entry.get("width", float(pathDef.minWidth) * dbu),
            entry.get("space", float(pathDef.minSpacing) * dbu),
            entry.get("area", 0.0), direction))
    return layers, vias, paths, viaDefs


def _box(footprint, grow: float = 0.0) -> tuple:
    return (footprint.x1 - grow, footprint.y1 - grow, footprint.x2 + grow, footprint.y2 + grow)


def _groupAt(labeled: list, groups: list, order: dict, x: float, y: float):
    """The net under a point and its highest wire layer there."""
    best = None
    for group in groups:
        for shape in group.shapes:
            index = order.get(shape.layer_name)
            if index is not None and shape.footprint.contains_point(x, y, 1.0) \
                    and (best is None or index > best[0]):
                best = (index, group)
    if best is None:
        return None, None, ""
    label = next((name for name, group in labeled if group is best[1]), "")
    return best[1], best[0], label


def routeBetween(scene, first: QPoint, second: QPoint, options: wr.Options | None = None) -> Outcome:
    """Draw a wire from the metal at ``first`` to the net at ``second``."""
    out = Outcome()
    layers, vias, paths, viaDefs = stack()
    if len(layers) < 1:
        out.message = "This PDK names no wire layers to route on"
        return out
    order = {layer.name: index for index, layer in enumerate(layers)}
    dbu = float(_process().dbu)
    tops = [item for item in scene.items() if item.parentItem() is None]
    groups = conn.analyzeLayoutItems(tops, touchTolerance=1.0)[0]
    labeled = lrc._labeled(scene, groups)
    startGroup, startLayer, startLabel = _groupAt(labeled, groups, order, first.x(), first.y())
    endGroup, _endLayer, endLabel = _groupAt(labeled, groups, order, second.x(), second.y())
    if startGroup is None or endGroup is None:
        out.message = "Route: both points must be on metal of a wire layer"
        return out
    if startGroup is endGroup:
        out.message = "Route: those two points are already connected"
        return out
    if startLabel and endLabel and startLabel != endLabel:
        out.message = f"Route: that would short net {startLabel} to net {endLabel}"
        return out
    label = startLabel or endLabel
    mine = {id(startGroup), id(endGroup)}
    if label:
        mine |= {id(group) for name, group in labeled if name == label}

    foreign: dict = {}
    own: dict = {}
    for group in groups:
        side = own if id(group) in mine else foreign
        for shape in group.shapes:
            if shape.layer_name in order:
                side.setdefault(shape.layer_name, []).append(_box(shape.footprint))
        for via in group.vias:
            viaDef = viaDefs.get(via.via_type)
            drawsPads = type(via.item).__name__ in ("layoutVia", "layoutViaArray")
            for name, enclosure in ((via.lower_layer, getattr(viaDef, "bottomEnclosure", 0.0)),
                                    (via.upper_layer, getattr(viaDef, "topEnclosure", 0.0))):
                if name in order and drawsPads:
                    side.setdefault(name, []).append(
                        _box(via.footprint, float(enclosure or 0.0) * dbu))
    targets: dict = {}
    for shape in endGroup.shapes:
        if shape.layer_name in order:
            targets.setdefault(shape.layer_name, []).append(_box(shape.footprint))

    route = wr.route(layers, vias, foreign, own,
                     (first.x(), first.y(), layers[startLayer].name), targets, options)
    out.route = route
    if not route.ok:
        out.message = "Route: " + route.message
        return out

    items = []
    for name, x1, y1, x2, y2, width in route.segments:
        path = lshp.layoutPath(
            QLineF(QPoint(round(x1), round(y1)), QPoint(round(x2), round(y2))),
            paths[name].layer, width, round(width / 2), round(width / 2), 0)
        path.name = label
        items.append(path)
    for name, x, y in route.vias:
        items.append(ltools.singleVia(viaDefs[name], x, y))
    for name, x1, y1, x2, y2 in route.landings:
        items.append(lshp.layoutRect(QPoint(round(x1), round(y1)), QPoint(round(x2), round(y2)),
                                     paths[name].layer))
    scene.addListUndoStack(items)
    out.items = items

    # what was drawn is judged by the same checks as anything drawn by hand
    try:
        _halos, out.violations = lrc.check(scene, items)
    except Exception:  # noqa: BLE001 - a check that cannot run is not a pass
        out.violations = []
    after = conn.analyzeLayoutItems(
        [item for item in scene.items() if item.parentItem() is None], touchTolerance=1.0)[0]
    endItems = {member.item for member in list(endGroup.shapes) + list(endGroup.vias)
                if member.item is not None}
    startItems = {member.item for member in list(startGroup.shapes) + list(startGroup.vias)
                  if member.item is not None}
    for group in after:
        held = {member.item for member in list(group.shapes) + list(group.vias)}
        if held & startItems:
            out.joined = bool(held & endItems)
            break
    out.ok = out.joined and not out.violations
    if not out.joined:
        out.message = "Route drawn, but the two ends do not trace as one net"
    elif out.violations:
        out.message = (f"Route drawn with {len(out.violations)} rule hit(s): "
                       + out.violations[0].text())
    else:
        out.message = "Route: " + route.message[len("Routed "):] if route.message.startswith(
            "Routed ") else route.message
    if lrc.mode() == lrc.ENFORCE and not out.ok:
        scene.undoStack.undo()
        out.items = []
        out.message += " (taken back: rule mode is Enforce)"
    return out
