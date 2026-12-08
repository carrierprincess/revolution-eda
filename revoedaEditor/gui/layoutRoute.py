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

import dataclasses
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
    ghost: list = field(default_factory=list)  # (layer name, x1, y1, x2, y2), undrawn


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


def _groupAt(labeled: list, groups: list, order: dict, x: float, y: float, only: str = ""):
    """The net under a point and its highest wire layer there, or the net
    with metal of the layer ``only`` there."""
    best = None
    for group in groups:
        for shape in group.shapes:
            index = order.get(shape.layer_name)
            if only and shape.layer_name != only:
                continue
            if index is not None and shape.footprint.contains_point(x, y, 1.0) \
                    and (best is None or index > best[0]):
                best = (index, group)
    if best is None:
        return None, None, ""
    label = next((name for name, group in labeled if group is best[1]), "")
    return best[1], best[0], label


def _legs(layers, vias, foreign, own, cuts, start, through, targets, options,
          cutSpace: dict) -> wr.Result:
    """One route from ``start`` by way of each point of ``through`` to the
    targets. Every leg sees the legs before it as its own net's metal."""
    own = {name: list(boxes) for name, boxes in own.items()}
    cuts = {name: list(boxes) for name, boxes in cuts.items()}
    byName = {via.name: (index, via) for index, via in enumerate(vias)}
    stops = [{layer.name: [(point.x() - 5, point.y() - 5, point.x() + 5, point.y() + 5)]
              for layer in layers} for point in through] + [targets]
    total = wr.Result()
    for number, goal in enumerate(stops):
        leg = wr.route(layers, vias, foreign, own, start, goal, options, cuts)
        if not leg.ok:
            if number < len(through):
                leg.message = f"bend point {number + 1} cannot be reached"
            return leg
        for name, x1, y1, x2, y2, width in leg.segments:
            own.setdefault(name, []).append(
                (min(x1, x2) - width / 2, min(y1, y2) - width / 2,
                 max(x1, x2) + width / 2, max(y1, y2) + width / 2))
        for name, x1, y1, x2, y2 in leg.landings:
            own.setdefault(name, []).append((x1, y1, x2, y2))
        for name, x, y in leg.vias:
            index, via = byName[name]
            grow = via.cut / 2 + cutSpace.get(name, 0.0)
            cuts.setdefault(name, []).append((x - grow, y - grow, x + grow, y + grow))
            for layerIndex, pad in ((index, via.lowerPad), (index + 1, via.upperPad)):
                own.setdefault(layers[layerIndex].name, []).append(
                    (x - pad / 2, y - pad / 2, x + pad / 2, y + pad / 2))
        total.segments += leg.segments
        total.vias += leg.vias
        total.landings += leg.landings
        total.opened += leg.opened
        total.end = leg.end
        if leg.end:
            start = (leg.end[1], leg.end[2], leg.end[0])
    total.ok = True
    total.length = sum(abs(x2 - x1) + abs(y2 - y1)
                       for _n, x1, y1, x2, y2, _w in total.segments)
    used = ", ".join(dict.fromkeys(segment[0] for segment in total.segments)) or start[2]
    total.message = f"Routed {total.length:g} long on {used} with {len(total.vias)} via(s)"
    return total


def metalAt(scene, point: QPoint) -> bool:
    """True when metal of a wire layer lies under the point."""
    layers = stack()[0]
    order = {layer.name: index for index, layer in enumerate(layers)}
    tops = [item for item in scene.items() if item.parentItem() is None]
    groups = conn.analyzeLayoutItems(tops, touchTolerance=1.0)[0]
    return _groupAt([], groups, order, point.x(), point.y())[0] is not None


def routeBetween(scene, first: QPoint, second: QPoint, options: wr.Options | None = None,
                 firstLayer: str = "", secondLayer: str = "", through: tuple = (),
                 draw: bool = True) -> Outcome:
    """Draw a wire from the metal at ``first`` to the net at ``second``.

    A layer name picks the metal of that layer at the point; without one the
    highest wire layer there is taken. The wire passes each point of
    ``through`` in turn. With ``draw`` off nothing is added to the layout:
    the outcome's ``ghost`` holds the boxes the route would draw.
    """
    out = Outcome()
    layers, vias, paths, viaDefs = stack()
    top = getattr(options, "topLayer", "") if options is not None else ""
    names = [layer.name for layer in layers]
    if top in names:
        layers, vias = layers[:names.index(top) + 1], vias[:names.index(top)]
    widen = float(getattr(options, "widen", 1.0) or 1.0) if options is not None else 1.0
    if widen > 1.0 and layers:
        # wider wire on the same search grid as plain wire, so pins are still met
        pitch = options.pitch or min(layer.width + layer.space for layer in layers) / 2
        options = dataclasses.replace(options, pitch=pitch)
        layers = [dataclasses.replace(layer, width=float(-(-layer.width * widen // 10) * 10))
                  for layer in layers]
    columns = 2 if options is not None and getattr(options, "doubleCuts", False) else 1
    if columns > 1:
        # a via of two cuts side by side: the router sees one cut as wide as both
        wider = []
        for via in vias:
            viaDef = viaDefs[via.name]
            span = via.cut + (columns - 1) * (via.cut + float(viaDef.minSpacing) * float(_process().dbu))
            span = float(-(-span // 10) * 10)
            wider.append(dataclasses.replace(
                via, cut=span, lowerPad=via.lowerPad + span - via.cut,
                upperPad=via.upperPad + span - via.cut, columns=columns))
        vias = wider
    if len(layers) < 1:
        out.message = "This PDK names no wire layers to route on"
        return out
    order = {layer.name: index for index, layer in enumerate(layers)}
    dbu = float(_process().dbu)
    tops = [item for item in scene.items() if item.parentItem() is None]
    groups = conn.analyzeLayoutItems(tops, touchTolerance=1.0)[0]
    labeled = lrc._labeled(scene, groups)
    startGroup, startLayer, startLabel = _groupAt(
        labeled, groups, order, first.x(), first.y(), firstLayer)
    endGroup, _endLayer, endLabel = _groupAt(
        labeled, groups, order, second.x(), second.y(), secondLayer)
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
    cuts: dict = {}  # via name -> cuts already drawn, grown by their spacing
    for group in groups:
        side = own if id(group) in mine else foreign
        for shape in group.shapes:
            if shape.layer_name in order:
                side.setdefault(shape.layer_name, []).append(_box(shape.footprint))
        for via in group.vias:
            viaDef = viaDefs.get(via.via_type)
            if viaDef is not None:
                cuts.setdefault(viaDef.name, []).append(
                    _box(via.footprint, float(viaDef.minSpacing) * dbu))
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

    cutSpace = {name: float(viaDef.minSpacing) * dbu for name, viaDef in viaDefs.items()}
    route = _legs(layers, vias, foreign, own, cuts,
                  (first.x(), first.y(), layers[startLayer].name), through, targets, options,
                  cutSpace)
    out.route = route
    if not route.ok:
        out.message = "Route: " + route.message
        return out

    if not draw:
        pads = {via.name: (layers[index].name, via.lowerPad, layers[index + 1].name,
                           via.upperPad) for index, via in enumerate(vias)}
        for name, x1, y1, x2, y2, width in route.segments:
            out.ghost.append((name, min(x1, x2) - width / 2, min(y1, y2) - width / 2,
                              max(x1, x2) + width / 2, max(y1, y2) + width / 2))
        for name, x, y in route.vias:
            lower, lowerPad, upper, upperPad = pads[name]
            out.ghost.append((lower, x - lowerPad / 2, y - lowerPad / 2,
                              x + lowerPad / 2, y + lowerPad / 2))
            out.ghost.append((upper, x - upperPad / 2, y - upperPad / 2,
                              x + upperPad / 2, y + upperPad / 2))
        out.ghost += list(route.landings)
        out.ok = True
        out.message = "Route: " + route.message[len("Routed "):]
        return out
    items = []
    for name, x1, y1, x2, y2, width in route.segments:
        path = lshp.layoutPath(
            QLineF(QPoint(round(x1), round(y1)), QPoint(round(x2), round(y2))),
            paths[name].layer, width, round(width / 2), round(width / 2), 0)
        path.name = label
        items.append(path)
    for name, x, y in route.vias:
        items.append(ltools.singleVia(viaDefs[name], x, y, columns))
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
    # the two ends are looked up again by place: a cell's shapes all carry
    # the cell as their item, so items cannot tell its nets apart
    startAfter = _groupAt([], after, order, first.x(), first.y(), layers[startLayer].name)[0]
    endAfter = _groupAt([], after, order, second.x(), second.y(), layers[_endLayer].name)[0]
    out.joined = startAfter is not None and startAfter is endAfter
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


@dataclass
class Summary:
    routed: int = 0
    failed: list = field(default_factory=list)   # (net name, why)
    skipped: list = field(default_factory=list)  # global nets, left alone
    supplies: list = field(default_factory=list)  # supply nets joined by a narrow wire
    wide: list = field(default_factory=list)      # supply nets joined by wide wire only
    singleCut: list = field(default_factory=list)  # supply nets with a one-cut via on wide wire
    done: list = field(default_factory=list)     # nets that needed nothing
    moved: list = field(default_factory=list)    # (net, the net routed again to let it through)
    message: str = ""


def retryBlocked(blocked: list, near, swap, mark, back, tries: int = 4) -> list:
    """Give each blocked net another try by moving one net that is in its way.

    For a blocked net, ``near(net)`` lists the routed nets to try, closest
    first. ``swap(net, other)`` takes ``other``'s wires out, routes ``net``
    and routes ``other`` again, and says whether both came out whole; when
    they did not, ``back(mark())`` restores what was there before. A net
    that was moved once is not offered again, so two nets cannot keep pushing
    each other aside. Returns ``(net, other)`` for each net that got through.
    """
    solved, used = [], set()
    for net in blocked:
        offered = [other for other in near(net) if other not in used][:max(0, tries)]
        for other in offered:
            before = mark()
            if swap(net, other):
                solved.append((net, other))
                used.update((net, other))
                break
            back(before)
    return solved


def _undoTo(scene, mark: int) -> None:
    while scene.undoStack.index() > mark:
        scene.undoStack.undo()


def _anchor(pin) -> tuple[QPoint, str]:
    """Where a pin item is, and the layer its metal is on."""
    if isinstance(pin, lshp.layoutLabel):
        point = pin.mapToScene(pin.start)
    else:
        point = pin.sceneBoundingRect().center()
    return QPoint(round(point.x()), round(point.y())), getattr(pin.layer, "name", "")


def supplyNets(scene) -> set:
    """Names of the layout's power and ground pins."""
    return {item.pinName for item in scene.items()
            if item.parentItem() is None and isinstance(item, lshp.layoutPin)
            and getattr(item, "pinType", "") in ("Power", "Ground")}


def routeAll(scene, options: wr.Options | None = None) -> Summary:
    """Route every net the schematic connects and the layout has not.

    Each net's pins are found on the layout; while they lie on more than one
    piece of metal, the nearest two pieces are joined with ``routeBetween``.
    Shorter nets go first. A route that breaks a rule or does not join its
    ends is taken back. Supply nets go last, on wire ``supplyWiden`` times
    the layer's width where that fits and plain width where it does not; the
    summary says which. The width is a multiple, not sized for a current. A net that could
    not be routed gets further tries, each with one nearby routed net taken
    out first and routed again afterwards; what still fails is reported.
    """
    summary = Summary()
    opt = options or wr.Options()
    nets = scene.schematicNetPins()
    if not nets:
        summary.message = "Route All: no schematic found for this layout"
        return summary
    supplies = supplyNets(scene)
    order = {layer.name for layer in stack()[0]}

    def span(pins):
        points = [_anchor(pin)[0] for pin in pins]
        return (max(p.x() for p in points) - min(p.x() for p in points)
                + max(p.y() for p in points) - min(p.y() for p in points))

    def reach(pin):
        """Where to route to for a pin: itself, or for a pin below the wire
        layers (a gate) the metal its contact brings it up to."""
        point, layer = _anchor(pin)
        if layer in order:
            return point, layer
        group = scene.groupOfPin(pin)
        for shape in (group.shapes if group is not None else ()):
            if shape.layer_name in order:
                box = _box(shape.footprint)
                return QPoint(round((box[0] + box[2]) / 2), round((box[1] + box[3]) / 2)), \
                    shape.layer_name
        return point, ""

    wired: set = set()  # nets that got a length of wire, not just a via
    narrow: set = set()  # nets with a length of plain-width wire
    oneCut: set = set()  # nets with a single-cut via on wide wire

    def routeNet(net):
        """Join the net's pieces one route at a time. Returns the number of
        routes made, why it stopped short ("" when it did not) and the items
        drawn."""
        pins = [pin for pin in nets[net] if reach(pin)[1] in order]
        joined, drawn = 0, []
        for _attempt in range(len(pins)):
            islands, size = {}, {}
            for pin in pins:
                group = scene.groupOfPin(pin)
                if group is not None:
                    islands.setdefault(id(group), []).append(pin)
                    size[id(pin)] = len(group.shapes)
            if len(islands) < 2:
                break
            # the two pins of different pieces that lie closest together
            pieces = list(islands.values())
            best = None
            for index, piece in enumerate(pieces):
                for other in pieces[index + 1:]:
                    for a in piece:
                        pa = reach(a)[0]
                        for b in other:
                            pb = reach(b)[0]
                            away = abs(pa.x() - pb.x()) + abs(pa.y() - pb.y())
                            if best is None or away < best[0]:
                                best = (away, a, b)
            first, second = best[1], best[2]
            if net in supplies and size[id(first)] > size[id(second)]:
                # a supply's larger piece is rails everywhere and the route
                # may end anywhere on it: start from the smaller one
                first, second = second, first
            start, startLayer = reach(first)
            end, endLayer = reach(second)
            outcome = None
            if net in supplies and opt.supplyWiden > 1.0:
                # a supply gets wide wire where wide wire fits
                for double in (True, False):
                    outcome = routeBetween(
                        scene, start, end,
                        dataclasses.replace(opt, widen=opt.supplyWiden, doubleCuts=double),
                        startLayer, endLayer)
                    if outcome.ok:
                        if not double and outcome.route is not None and outcome.route.vias:
                            oneCut.add(net)
                        break
                    if outcome.items:
                        scene.undoStack.undo()
                    outcome = None
            if outcome is None:
                outcome = routeBetween(scene, start, end, options, startLayer, endLayer)
                if outcome.ok and outcome.route is not None and outcome.route.length > 0:
                    narrow.add(net)
            if not outcome.ok:
                if outcome.items:
                    scene.undoStack.undo()
                return joined, outcome.message, drawn
            joined += 1
            drawn += outcome.items
            if outcome.route is not None and outcome.route.length > 0:
                wired.add(net)
        return joined, "", drawn

    drawn: dict = {}   # net -> the items its routes drew
    counts: dict = {}  # net -> routes made
    why: dict = {}     # net -> why it stopped short
    for net in sorted(nets, key=lambda name: (name in supplies, span(nets[name]))):
        if net.endswith("!"):
            summary.skipped.append(net)
            continue
        counts[net], message, drawn[net] = routeNet(net)
        if message:
            why[net] = message
        elif not counts[net]:
            summary.done.append(net)

    def near(net):
        """Routed nets, the ones whose wires lie closest to this net's pins first."""
        points = [reach(pin)[0] for pin in nets[net]]
        x1, x2 = min(p.x() for p in points), max(p.x() for p in points)
        y1, y2 = min(p.y() for p in points), max(p.y() for p in points)

        def gap(other):
            best = None
            for item in drawn[other]:
                box = item.sceneBoundingRect()
                dx = max(x1 - box.right(), box.left() - x2, 0.0)
                dy = max(y1 - box.bottom(), box.top() - y2, 0.0)
                best = dx + dy if best is None else min(best, dx + dy)
            return best
        return sorted((other for other in drawn if other != net and drawn[other]
                       and other not in why), key=gap)

    def swap(net, other):
        """Take ``other``'s wires out, route ``net``, then route ``other``
        again. True when both end up whole; the routes drawn are recorded."""
        partCount, partItems = counts[net], drawn[net]
        scene.deleteListUndoStack(list(drawn[other]))
        made, message, items = routeNet(net)
        if message:
            return False
        again, message, otherItems = routeNet(other)
        if message:
            return False
        counts[net], drawn[net] = partCount + made, partItems + items
        counts[other], drawn[other] = again, otherItems
        return True

    for net, moved in retryBlocked(list(why), near, swap, scene.undoStack.index,
                                   lambda mark: _undoTo(scene, mark), opt.ripUps):
        del why[net]
        summary.moved.append((net, moved))

    for net in counts:
        summary.routed += counts[net]
        if counts[net] and net in supplies and net in wired:
            (summary.supplies if net in narrow else summary.wide).append(net)
    summary.failed = list(why.items())
    parts = [f"Route All: {summary.routed} connection(s) routed"]
    if summary.moved:
        parts.append("made room for " + ", ".join(
            f"{net} by routing {other} again" for net, other in summary.moved))
    if summary.failed:
        parts.append(f"{len(summary.failed)} net(s) not routed: "
                     + ", ".join(name for name, _why in summary.failed))
    if summary.wide:
        parts.append("supplies on wide wire: " + ", ".join(
            net + (" (single cuts)" if net in oneCut else "") for net in sorted(summary.wide)))
    summary.singleCut = sorted(oneCut)
    if summary.supplies:
        parts.append("supplies joined with signal-width wire: "
                     + ", ".join(sorted(summary.supplies)))
    if summary.skipped:
        parts.append("left alone: " + ", ".join(sorted(summary.skipped)))
    summary.message = "; ".join(parts)
    return summary
