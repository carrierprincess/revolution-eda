# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Place what a schematic holds.

The cells and devices are created from the schematic when the layout lacks
them and put in an order that keeps connected ones together. Standard cells
are abutted by their placement outlines in rows, with the kit's well-tap cell
at the ends of each row and often enough along it. Transistors go in a row
per polarity with a strip of taps. A layout pin is made for each of the
schematic's own pins that the layout does not have yet.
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
    height: float = 0.0
    rows: int = 0
    devices: int = 0
    strips: int = 0
    gates: int = 0
    shared: int = 0  # contacts shared by two abutted transistors
    gateStraps: int = 0  # n- and p-channel gates of one net joined by poly
    matched: list = field(default_factory=list)  # (first, second, "pair" | "mirror")
    axis: float | None = None  # x the matched pairs are mirrored about
    straps: list = field(default_factory=list)
    others: int = 0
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
    if isinstance(shape, (lshp.layoutRect, lshp.layoutPin)):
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


def foldRows(widths: list, height: float, aspect: float = 1.0) -> list:
    """Split a row of cells of these widths into rows of one height so the
    block comes out near ``aspect`` (width over height). Returns one list of
    indexes per row; every second row runs backward, so a chain of cells
    turns at the row's end and does not jump back to its start."""
    total = float(sum(widths))
    if not widths or height <= 0:
        return [list(range(len(widths)))]
    count = max(1, min(len(widths), round((total / (height * max(aspect, 0.05))) ** 0.5)))
    target = total / count
    rows, row, run = [], [], 0.0
    for index, width in enumerate(widths):
        if row and len(rows) < count - 1 and run + width / 2 > target:
            rows.append(row)
            row, run = [], 0.0
        row.append(index)
        run += width
    rows.append(row)
    return [list(reversed(r)) if number % 2 else r for number, r in enumerate(rows)]


def _layerNamed(name: str, purpose: str = "drawing"):
    try:
        from revoedaEditor.backend.pdkLoader import lazyPDKModule
        layers = lazyPDKModule("layoutLayers").pdkAllLayers
    except Exception:  # noqa: BLE001
        return None
    return next((layer for layer in layers if layer.name == name
                 and str(layer.purpose).lower() == purpose), None)


def _spaces(dbu: float) -> dict:
    """Smallest same-layer spacing per layer name, in database units."""
    try:
        import revoedaEditor.common.drcEngine as drc
        import revoedaEditor.gui.layoutDrc as ldrc
        table = drc.loadRuleTable(ldrc.ruleTablePath())
    except Exception:  # noqa: BLE001 - no table: the fallback gap is used
        return {}
    found = {}
    for check in table.get("checks", []):
        layer, value = check.get("layer"), check.get("value")
        if check.get("kind") == "space" and isinstance(layer, str) \
                and isinstance(value, (int, float)):
            found[layer] = min(found.get(layer, value * dbu), value * dbu)
    for alias in ("diff", "tap"):
        if "difftap" in found:
            found.setdefault(alias, found["difftap"])
    return found


def _extent(item, names=None) -> QRectF:
    """What a device draws, in the scene; only the named layers when given."""
    box = QRectF()
    for child in getattr(item, "shapes", []) or []:
        layer = getattr(getattr(child, "layer", None), "name", "")
        if names is None or layer in names:
            box = box.united(_drawn(child)) if not box.isNull() else _drawn(child)
    return box


def _gap(items, spaces: dict, least: float) -> float:
    names = {getattr(getattr(child, "layer", None), "name", "")
             for item in items for child in getattr(item, "shapes", []) or []}
    return max([least] + [spaces[name] for name in names if name in spaces])


def _tapStrip(rules: dict, kind: str, x0: float, x1: float, edge: float, upward: bool,
              grid: int) -> tuple[list, QRectF, QRectF]:
    """A strip of well or substrate taps from ``x0`` to ``x1``, starting
    ``offset`` beyond ``edge``. ``kind`` is ``"n"`` for taps to an nwell."""
    def snap(value):
        return int(round(value / grid)) * grid
    height, cut = rules["height"], rules["cut"]
    x0, x1 = snap(x0), snap(max(x1, x0 + rules["minWidth"]))
    near = snap(edge + rules["offset"] if upward else edge - rules["offset"] - height)
    box = QRectF(x0, near, x1 - x0, height)
    implant = rules["implant"]
    shapes = [lshp.layoutRect(QPoint(x0, near), QPoint(x1, near + height), _layerNamed("tap")),
              lshp.layoutRect(QPoint(x0 - implant, near - implant),
                              QPoint(x1 + implant, near + height + implant),
                              # taps to a well of n-channel devices' substrate are p+
                              _layerNamed("psdm" if kind == "n" else "nsdm"))]
    cy = near + (height - cut) // 2
    count = max(1, int((x1 - x0 - 2 * rules["cutInset"] + rules["cutPitch"] - cut)
                       // rules["cutPitch"]))
    first = x0 + rules["cutInset"]
    for index in range(count):
        cx = first + index * rules["cutPitch"]
        shapes.append(lshp.layoutRect(QPoint(cx, cy), QPoint(cx + cut, cy + cut),
                                      _layerNamed("licon1")))
    last = first + (count - 1) * rules["cutPitch"] + cut
    wire = (first - rules["wireEnd"], cy, max(last + rules["wireEnd"], first + rules["minWire"]),
            cy + cut)
    shapes.append(lshp.layoutRect(QPoint(wire[0], wire[1]), QPoint(wire[2], wire[3]),
                                  _layerNamed("li1")))
    return shapes, QRectF(wire[0], wire[1], wire[2] - wire[0], wire[3] - wire[1]), box


def _gateContact(rules: dict, pin: QRectF, far: float | None = None,
                 narrow: bool = False) -> list:
    """A contact from first metal down to a gate: a poly pad beyond the gate's
    pin on its low side, the cut, its cover layer and a metal pad.

    ``far`` is the other end of the gate (its high y): the contact goes
    beyond that end instead. ``narrow`` keeps the poly pad to the cut and its
    side enclosure, for gates that stand a contact pitch apart.
    """
    cut, reach = rules["cut"], rules["fromGate"]
    half = rules["pad"] // 2
    polyHalf = cut // 2 + int(rules.get("polySide", 50)) if narrow else half
    cx = int(round(pin.center().x() / rules["grid"])) * rules["grid"]
    if far is None:
        top = int(pin.top())
        low, high = top - reach - cut, top - reach  # the cut, in y
        polyBox = (low - rules["polyEnd"], top)
    else:
        top = int(far)
        low, high = top + reach, top + reach + cut
        polyBox = (top, high + rules["polyEnd"])
    cover = rules["cover"]
    shapes = [
        lshp.layoutRect(QPoint(cx - polyHalf, polyBox[0]), QPoint(cx + polyHalf, polyBox[1]),
                        _layerNamed("poly")),
        lshp.layoutRect(QPoint(cx - cut // 2, low), QPoint(cx + cut // 2, high),
                        _layerNamed("licon1")),
        lshp.layoutRect(QPoint(cx - half, low), QPoint(cx + half, high), _layerNamed("li1")),
    ]
    coverLayer = _layerNamed(rules.get("coverLayer", ""))
    if coverLayer is not None:
        shapes.append(lshp.layoutRect(QPoint(cx - cut // 2 - cover, low - cover),
                                      QPoint(cx + cut // 2 + cover, high + cover), coverLayer))
    return shapes


def matchedPairs(names: list, ends: dict, gates: dict, kinds: dict, supplies: set) -> list:
    """Pairs of transistors the schematic wires as a matched pair.

    A differential pair is two like devices with one source net that is not
    a supply, and different gates and drains. A current mirror is two like
    devices with one source net and one gate net, one of them with its gate
    on its own drain. Returns ``(first, second, "pair" | "mirror")``; a
    device is in one pair at most.
    """
    found, used = [], set()
    for index, a in enumerate(names):
        for b in names[index + 1:]:
            if a in used or b in used or a not in ends or b not in ends \
                    or kinds.get(a) != kinds.get(b) or ends[a][0] != ends[b][0]:
                continue
            (source, drainA), (_s, drainB) = ends[a], ends[b]
            gateA, gateB = gates.get(a), gates.get(b)
            if not gateA or not gateB or drainA == drainB:
                continue
            if gateA == gateB and gateA in (drainA, drainB):
                kind = "mirror"
            elif gateA != gateB and source not in supplies \
                    and gateA not in (drainA, drainB) and gateB not in (drainA, drainB):
                kind = "pair"
            else:
                continue
            found.append((a, b, kind))
            used |= {a, b}
    return found


def schematicOrder(names: list, records: list) -> list:
    """The names left to right as their instances stand in the schematic.

    Instances at the same x keep the order they came in, and so does the
    whole list when the schematic does not place every one of them.
    """
    at = {record.get("nam"): record.get("loc") for record in records
          if record.get("type") == "sys" and record.get("loc")}
    if any(name not in at for name in names):
        return list(names)
    return sorted(names, key=lambda name: at[name][0])


def chainRow(names: list, ends: dict, kinds: dict) -> list:
    """Split a row of transistors into runs that can share diffusion.

    ``ends[name]`` is ``(source net, drain net)`` and ``kinds[name]`` whatever
    must be equal for two devices to abut (cell and width). Each run is a
    list of ``(name, mirrored)``: unmirrored a device has its source on the
    left. Along a run every device's left net is its neighbor's right net.
    Runs start in row order; a device nothing joins is a run of one.
    """
    left = [name for name in names]
    runs = []

    def grow(first, mirrored):
        run, used = [(first, mirrored)], {first}
        net = ends[first][0 if mirrored else 1]
        while True:
            for name in left:
                if name in used or name not in ends or kinds.get(name) != kinds.get(first):
                    continue
                source, drain = ends[name]
                if source == net or drain == net:
                    flip = source != net
                    run.append((name, flip))
                    used.add(name)
                    net = source if flip else drain
                    break
            else:
                return run

    while left:
        first = left[0]
        if first not in ends:
            run = [(first, False)]
        else:
            run = max(grow(first, False), grow(first, True), key=len)
        runs.append(run)
        taken = {name for name, _mirrored in run}
        left = [name for name in left if name not in taken]
    return runs


def _inward(low: float, high: float, grid: int = 5) -> tuple:
    """A span's two edges moved inward onto the grid: a traced edge can carry
    the width of the pen it was drawn with."""
    return (int(-(-low // grid) * grid), int(high // grid * grid))


def _supplyStraps(scene, endpoints: dict, supplies: list, cells: dict, left: float,
                  edges: list) -> list:
    """Join each supply net's rails with a strap on the layer above them.

    The rails are found under the cells' supply pins; a rail on a row edge
    (``edges``, their y) that no pin names takes the net of the rail two rows
    away, since rows alternate. Each net gets one
    vertical strap left of the block, a stub from every one of its rails out
    to it, and two cuts where they cross. Returns ``(net, rails joined)``.
    """
    import revoedaEditor.connectivity as conn
    import revoedaEditor.gui.layoutRoute as lroute
    layers, vias, paths, viaDefs = lroute.stack()
    order = {layer.name: index for index, layer in enumerate(layers)}
    tops = [item for item in scene.items() if item.parentItem() is None]
    groups = conn.analyzeLayoutItems(tops, touchTolerance=1.0)[0]
    dbu = _dbu()
    made, shapes, count = [], [], 0
    perNet = {}
    for net in supplies:
        found_ = {}  # layer name -> the rails seen on it
        for inst, pinName in endpoints.get(net, ()):
            found = scene._layoutPinInInstance(cells.get(inst), pinName) \
                if inst in cells else None
            if found is None:
                continue
            name = getattr(found.layer, "name", "")
            point = found.mapToScene(found.start) if isinstance(found, lshp.layoutLabel) \
                else found.sceneBoundingRect().center()
            if name not in order or order[name] + 1 >= len(layers):
                continue
            for group in groups:
                for shape in group.shapes:
                    if shape.layer_name == name \
                            and shape.footprint.contains_point(point.x(), point.y(), 1.0):
                        found_.setdefault(name, set()).add(
                            _inward(shape.footprint.y1, shape.footprint.y2))
        # the rails are the pins' metal on the highest layer they reach
        railLayer = max(found_, key=lambda name: order[name], default="")
        if railLayer:
            perNet[net] = (railLayer, found_[railLayer])
    # rails on the row edges that no pin reached
    for net, (railLayer, rails) in perNet.items():
        mine = {index for index, y in enumerate(edges)
                if any(y1 - 1 <= y <= y2 + 1 for y1, y2 in rails)}
        for index, y in enumerate(edges):
            if index in mine or not ({index - 2, index + 2} & mine) or any(
                    y1 - 1 <= y <= y2 + 1 for _l, others in perNet.values() for y1, y2 in others):
                continue
            for group in groups:
                for shape in group.shapes:
                    if shape.layer_name == railLayer \
                            and shape.footprint.contains_point(left + 100, y, 1.0):
                        rails.add(_inward(shape.footprint.y1, shape.footprint.y2))
    for net in supplies:
        railLayer, rails = perNet.get(net, ("", set()))
        # a rail traced as several overlapping pieces is one rail
        merged = []
        for y1, y2 in sorted(rails):
            if merged and y1 <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], y2))
            else:
                merged.append((y1, y2))
        rails = set(merged)
        if len(rails) < 2:
            continue
        index = order[railLayer]
        upper, via = layers[index + 1], vias[index]
        viaDef = viaDefs[via.name]
        cut = round(float(viaDef.minWidth) * dbu)
        gap = round(float(viaDef.minSpacing) * dbu)
        grid = 10
        width = -(-round(2 * cut + gap + max(via.upperPad, via.lowerPad) - cut) // grid) * grid
        clear = 2 * max(upper.space, layers[index].space)
        xc = round((left - clear - width / 2 - count * (width + clear)) / grid) * grid
        low, high = min(y1 for y1, _y2 in rails), max(y2 for _y1, y2 in rails)
        shapes.append(lshp.layoutRect(QPoint(int(xc - width // 2), int(low)),
                                      QPoint(int(xc + width // 2), int(high)),
                                      paths[upper.name].layer))
        for y1, y2 in sorted(rails):
            shapes.append(lshp.layoutRect(QPoint(int(xc - width // 2), int(y1)),
                                          QPoint(int(left) + grid, int(y2)),
                                          paths[railLayer].layer))
            array = lshp.layoutViaArray(
                QPoint(0, 0), lshp.layoutVia(QPoint(0, 0), viaDef, cut, cut), gap, gap, 2, 1)
            array.setPos(QPoint(int(xc - (2 * cut + gap) // 2), int((y1 + y2) // 2 - cut // 2)))
            shapes.append(array)
        made.append((net, len(rails)))
        count += 1
    if shapes:
        scene.addListUndoStack(shapes)
    return made


def _processRules(name: str) -> dict:
    try:
        from revoedaEditor.backend.pdkLoader import lazyPDKModule
        return dict(getattr(lazyPDKModule("process"), name, {}) or {})
    except Exception:  # noqa: BLE001
        return {}


def _tapRules() -> dict:
    try:
        from revoedaEditor.backend.pdkLoader import lazyPDKModule
        return dict(getattr(lazyPDKModule("process"), "processTapStrip", {}) or {})
    except Exception:  # noqa: BLE001
        return {}


def placeRow(scene, settings: dict | None = None, aspect: float = 1.0) -> Summary:
    """Create and place what the schematic holds, add taps and pins.

    Standard cells are abutted in rows, every second row upside down so that
    neighbors share a supply rail. Transistors go in a row of n-channel
    devices with a row of p-channel devices above it, each with a strip of
    taps where the kit describes one. Whatever else there is follows in a
    row of its own. ``settings`` are the kit's standard-cell settings
    (``library``, ``prefix``, ``tap``, ``tapEvery``); the open kit's are used
    when none are given. ``aspect`` is the width over height aimed at.
    """
    out = Summary()
    endpoints, records = scene.schematicEndpoints()
    source = getattr(scene, "_flylineSource", None)
    if source is None or not records:
        out.message = "Place: no schematic found for this layout"
        return out
    stats = scene.updateFromSchematic(source)
    out.created = int(stats.get("added", 0)) + int(stats.get("adopted", 0))

    wanted = {record.get("nam") for record in records if record.get("type") == "sys"}
    cells, devices, others, taps = {}, {}, {}, []
    for item in scene.items():
        if item.parentItem() is not None or not isinstance(item, lshp.layoutInstance):
            continue
        name = item.instanceName or ""
        if TAP_NAME.match(name):
            taps.append(item)
        elif name not in wanted:
            continue
        elif outline(item) is not None:
            cells.setdefault(name, item)
        elif getattr(item, "polarity", None) in ("n", "p"):
            devices.setdefault(name, item)
        elif not _extent(item).isNull():
            others.setdefault(name, item)
    if not (cells or devices or others):
        out.message = "Place: the schematic has nothing with a layout to place"
        return out
    if taps:
        scene.deleteListUndoStack(taps)

    nets = {net: [inst for inst, _pin in ends if inst] for net, ends in endpoints.items()}
    settings = _kitCells() if settings is None else settings
    dbu = float(getattr(scene, "dbu", 0) or 0) or _dbu()
    spaces = _spaces(dbu)
    margin = 2.0 * dbu
    tapView = None
    if settings.get("tap"):
        tapView = scene._validSourceView(
            (settings.get("library", ""), settings.get("prefix", "") + settings["tap"], "layout"))
    reach = float(settings.get("tapEvery", 20.0)) * dbu

    grid = int(_tapRules().get("grid", 0) or 0) or 1

    def snap(value: float) -> float:
        return float(-(-round(value) // grid) * grid)  # up to the grid

    def moveTo(item, x: float, y: float = 0.0, box=None) -> float:
        box = outline(item) if box is None else box(item)
        item.setPos(item.pos() + QPointF(x - box.left(), y - box.top()))
        return box.width()

    def tap(x: float, y: float, flipped: bool) -> float:
        item = scene.instLayout(tapView)
        item.instanceName = f"TAP{out.taps + 1}"
        scene.addUndoStack(item)
        if flipped:
            item.flipTuple = (1, -1)
        out.taps += 1
        return moveTo(item, x, y)

    right = 0.0  # where the next block may start
    scene.undoStack.beginMacro("Place From Schematic")
    try:
        # standard cells: abutted rows
        if cells:
            order = rowOrder(list(cells), nets)
            widths = [outline(cells[name]).width() for name in order]
            height = max(outline(cells[name]).height() for name in order)
            rows = foldRows(widths, height, aspect)
            for number, row in enumerate(rows):
                flipped = bool(number % 2)
                tapAt = set(tapPositions([widths[i] for i in row], reach)) \
                    if tapView is not None else set()
                x, y = 0.0, number * height
                for place, index in enumerate(row):
                    if place in tapAt:
                        x += tap(x, y, flipped)
                    item = cells[order[index]]
                    item.flipTuple = (1, -1) if flipped else (1, 1)
                    x += moveTo(item, x, y)
                    out.placed += 1
                if len(row) in tapAt:
                    x += tap(x, y, flipped)
                right = max(right, x)
            out.rows = len(rows)
            out.width, out.height = right, len(rows) * height

        # transistors: a row of n-channel devices, a row of p-channel above it
        strips = {}
        if devices:
            core = ("diff", "poly", "li1", "licon1")
            rules = _tapRules()
            haveTaps = any(item.parentItem() is None and isinstance(item, lshp.layoutRect)
                           and getattr(item.layer, "name", "") == "tap"
                           for item in scene.items())
            x0 = snap(right + margin) if right else 0.0
            byKind = {kind: schematicOrder(
                [n for n in rowOrder(list(devices), nets) if devices[n].polarity == kind],
                records) for kind in "np"}
            # each p-channel device above the n-channel one it shares most nets with
            where = {name: index for index, name in enumerate(byKind["n"])}

            def partner(name):
                shared = {other: sum(1 for members in nets.values()
                                     if name in members and other in members
                                     and len(members) <= 4) for other in where}
                best = max(shared, key=lambda other: (shared[other], -where[other]), default=None)
                return where.get(best, len(where)) if best and shared[best] else len(where)
            byKind["p"].sort(key=lambda name: (partner(name), _natural(name)))
            y = 0.0
            gateInfo = {}
            axis = None
            scp = {record.get("pn"): record for record in records if record.get("type") == "scp"}
            supplyNames = {net for net, members in endpoints.items() if net.endswith("!") or any(
                not owner and scp.get(pin, {}).get("pt") in ("Power", "Ground")
                for owner, pin in members)}
            leftPad = max(_extent(item, core).left() - _extent(item).left()
                          for item in devices.values())
            for kind in "np":
                row = [devices[name] for name in byKind[kind]]
                if not row:
                    continue
                gap = _gap(row, spaces, 0.5 * dbu)
                tall = max(_extent(item, core).height() for item in row)
                x = x0
                # devices that share a source or drain net abut on that contact
                ends, kinds = {}, {}
                for name in byKind[kind]:
                    item = devices[name]
                    pins = {pin: scene._layoutPinInInstance(item, pin) for pin in "SD"}
                    nets_ = {pin: net for net, members in endpoints.items()
                             for inst, pin in members if inst == name and pin in "SD"}
                    if all(pins.values()) and len(nets_) == 2 and not haveTaps \
                            and str(getattr(item, "nf", "1")) == "1" \
                            and _drawn(pins["S"]).size() == _drawn(pins["D"]).size():
                        ends[name] = (nets_["S"], nets_["D"])
                        kinds[name] = (item.cellName, _drawn(pins["S"]).height())
                # a matched pair stands alone, mirrored about its shared source,
                # with the row's other runs set to either side of it
                gateNets = {inst: net for net, members in endpoints.items()
                            for inst, pin in members if pin == "G"}
                pairs = matchedPairs(byKind[kind], ends, gateNets, kinds, supplyNames)
                inPair = {name for a, b, _kind in pairs for name in (a, b)}
                runs = chainRow([name for name in byKind[kind] if name not in inPair],
                                ends, kinds)
                if pairs:
                    middle = [[(a, True), (b, False)] for a, b, _kind in pairs]
                    runs = runs[1::2][::-1] + middle + runs[0::2]
                    out.matched += [(a, b, kind_) for a, b, kind_ in pairs]
                farGate = set()  # gates whose contact goes on the other end
                narrowGate = set()
                for run in runs:
                    before = None  # the right-hand contact of the device before
                    for place, (name, mirrored) in enumerate(run):
                        item = devices[name]
                        if name in ends:
                            item.flipTuple = (-1, 1) if mirrored else (1, 1)
                        # n-channel devices line up on the edge that faces the other row
                        lift = (tall - _extent(item, core).height()) if kind == "n" else 0.0
                        full, inner = _extent(item), _extent(item, core)
                        # every device's diffusion starts the same distance in, so
                        # the gates of the two rows can stand one above the other
                        inset = leftPad - (inner.left() - full.left())
                        item.setPos(item.pos() + QPointF(x + inset - full.left(),
                                                         y + lift - inner.top()))
                        if len(run) > 1:
                            sides = sorted((_drawn(scene._layoutPinInInstance(item, pin))
                                            for pin in "SD"), key=lambda box: box.left())
                            if before is not None:
                                item.setPos(item.pos() + QPointF(before - sides[0].left(), 0))
                                out.shared += 1
                                sides = sorted((_drawn(scene._layoutPinInInstance(item, pin))
                                                for pin in "SD"), key=lambda box: box.left())
                            before = sides[1].left()
                            narrowGate.add(name)
                            if place % 2:
                                farGate.add(name)
                        out.devices += 1
                    x = snap(_extent(devices[run[-1][0]]).right() + gap)
                if pairs:
                    # the first pair's shared contact is the row's axis; the
                    # second row moves so its axis stands on the first row's
                    shared = _drawn(scene._layoutPinInInstance(devices[pairs[0][1]], "S"))
                    here = shared.center().x()
                    if axis is None:
                        axis = here
                    elif abs(axis - here) > 0.5:
                        move = snap(axis - here)
                        for item in row:
                            item.setPos(item.pos() + QPointF(move, 0))
                    out.axis = axis
                span = QRectF()
                for item in row:
                    span = span.united(_extent(item, core)) if not span.isNull() \
                        else _extent(item, core)
                gateInfo[kind] = (list(byKind[kind]), farGate, narrowGate)
                if rules and not haveTaps:
                    upward = kind == "p"
                    shapes, wire, box = _tapStrip(
                        rules, kind, span.left(), span.right(),
                        span.bottom() if upward else span.top(), upward,
                        int(rules.get("grid", 5)))
                    if kind == "p":
                        well = rules["well"]
                        low = min(_extent(item).top() for item in row)
                        shapes.append(lshp.layoutRect(
                            QPoint(int(min(span.left(), box.left()) - well), int(low)),
                            QPoint(int(max(span.right(), box.right()) + well),
                                   int(box.bottom() + well)), _layerNamed("nwell")))
                    scene.addListUndoStack(shapes)
                    strips[kind] = (wire, byKind[kind])
                    out.strips += 1
                y = snap(span.bottom() + float(rules.get("between", 1.4 * dbu)))
                right = max(right, x - gap)

            gateRules = _processRules("processGateContact")
            if gateRules and not haveTaps:
                made = []

                def gateOf(name):
                    """A device's gate pin, the poly it is part of, and its net."""
                    item = devices[name]
                    pin = scene._layoutPinInInstance(item, "G")
                    if pin is None or getattr(pin.layer, "name", "") != "poly":
                        return None
                    box = _drawn(pin)
                    poly = [_drawn(child) for child in item.shapes
                            if getattr(getattr(child, "layer", None), "name", "") == "poly"
                            and isinstance(child, lshp.layoutRect)
                            and not isinstance(child, lshp.layoutPin)
                            and _drawn(child).intersects(box)]
                    net = next((net for net, members in endpoints.items()
                                if (name, "G") in members), "")
                    return box, (poly[0] if poly else box), net

                gate = {name: found for kind in gateInfo for name in gateInfo[kind][0]
                        if (found := gateOf(name)) is not None}
                # a p-channel gate straight above an n-channel gate of the same
                # net: one strap of poly joins them, with one contact between
                strapped = {}
                for low in gateInfo.get("n", ([],))[0]:
                    for high in gateInfo.get("p", ([],))[0]:
                        if low in gate and high in gate and high not in strapped.values() \
                                and gate[low][2] and gate[low][2] == gate[high][2] \
                                and abs(gate[low][1].left() - gate[high][1].left()) < 1 \
                                and gate[low][1].width() == gate[high][1].width() \
                                and gate[high][1].top() > gate[low][1].bottom():
                            strapped[low] = high
                            break
                for column, low in enumerate(sorted(strapped,
                                                    key=lambda name: gate[name][1].left())):
                    high = strapped[low]
                    under, over = gate[low][1], gate[high][1]
                    made.append(lshp.layoutRect(
                        QPoint(int(under.left()), int(under.bottom())),
                        QPoint(int(under.right()), int(over.top())), _layerNamed("poly")))
                    # neighbors a contact pitch apart take turns at the two ends
                    if column % 2:
                        made += _gateContact(gateRules, over, None, True)
                    else:
                        made += _gateContact(gateRules, under, under.bottom(), True)
                    out.gateStraps += 1
                paired = set(strapped) | set(strapped.values())
                for kind, (names, farGate, narrowGate) in gateInfo.items():
                    for name in names:
                        if name in gate and name not in paired:
                            box, poly, _net = gate[name]
                            made += _gateContact(gateRules, box,
                                                 poly.bottom() if name in farGate else None,
                                                 name in narrowGate)
                    out.gates += len(names)
                if made:
                    scene.addListUndoStack(made)

        # everything else: one row beside the rest
        if others:
            row = [others[name] for name in rowOrder(list(others), nets)]
            gap = _gap(row, spaces, 1.0 * dbu)
            x = snap(right + margin) if right else 0.0
            for item in row:
                x = snap(x + moveTo(item, x, 0.0, _extent) + gap)
                out.others += 1
            right = x - gap
    finally:
        scene.undoStack.endMacro()

    pinRecords = {record.get("pn"): record for record in records if record.get("type") == "scp"}
    # rows of cells leave each supply as several rails: strap them together
    if out.rows > 1 and not any(
            item.parentItem() is None and isinstance(item, lshp.layoutViaArray)
            for item in scene.items()):
        supplies = sorted(net for net in endpoints if any(
            not owner and pinRecords.get(pin, {}).get("pt") in ("Power", "Ground")
            for owner, pin in endpoints[net]))
        out.straps = _supplyStraps(scene, endpoints, supplies, cells, 0.0,
                                   [index * out.height / out.rows for index in range(out.rows + 1)])

    # a layout pin for each of the schematic's own pins, on the first cell pin of its net
    have = {item.pinName for item in scene.items()
            if item.parentItem() is None and isinstance(item, lshp.layoutPin)}
    placedItems = {**cells, **devices, **others}
    try:
        import revoedaEditor.gui.layoutRoute as lroute
        wireRank = {layer.name: index for index, layer in enumerate(lroute.stack()[0])}
    except Exception:  # noqa: BLE001 - no wire layers known: any pin layer will do
        wireRank = {}
    newPins = []

    def addPin(pinName, anchor, layer):
        record = pinRecords[pinName]
        half = PIN_SIDE // 2
        corner = QPoint(round(anchor.x()) - half, round(anchor.y()) - half)
        newPins.append(lshp.layoutPin(
            corner, corner + QPoint(PIN_SIDE, PIN_SIDE), pinName,
            record.get("pd", "Inout"), record.get("pt", "Signal"), layer))
        have.add(pinName)
        out.pins.append(pinName)

    # the net a row's bodies sit on names its tap strip
    for kind, (wire, names) in strips.items():
        counts = {}
        for net, ends in endpoints.items():
            hits = sum(1 for inst, pin in ends if inst in names and pin == "B")
            if hits:
                counts[net] = hits
        bulk = max(counts, key=counts.get, default=None)
        layer = _pinLayer("li1")
        if bulk in pinRecords and bulk not in have and layer is not None:
            addPin(bulk, wire.center(), layer)
    for net, ends in endpoints.items():
        for owner, pinName in ends:
            if owner or pinName in have or pinName not in pinRecords:
                continue
            # on a wire layer when the net has a pin on one, the highest first
            choices = []
            for inst, cellPin in ends:
                item = placedItems.get(inst)
                found = scene._layoutPinInInstance(item, cellPin) if item is not None else None
                name = getattr(getattr(found, "layer", None), "name", "")
                if found is not None and _pinLayer(name) is not None:
                    choices.append((-wireRank.get(name, -1), len(choices), found, name))
            if choices:
                _rank, _n, found, name = min(choices, key=lambda choice: choice[:2])
                anchor = (found.mapToScene(found.start) if isinstance(found, lshp.layoutLabel)
                          else found.sceneBoundingRect().center())
                addPin(pinName, anchor, _pinLayer(name))
    if newPins:
        scene.addListUndoStack(newPins)

    parts = []
    if out.placed:
        parts.append(f"{out.placed} cell(s) in {out.rows} row(s), "
                     f"{out.width / dbu:g} by {out.height / dbu:g}")
    if out.taps:
        parts.append(f"{out.taps} tap cell(s)")
    elif out.placed and settings.get("tap"):
        parts.append(f"no taps: add {settings['tap']} with File > Add Standard Cells")
    if out.straps:
        parts.append("supply straps for " + ", ".join(net for net, _rails in out.straps))
    if out.shared:
        parts.append(f"{out.shared} shared diffusion contact(s)")
    if out.gateStraps:
        parts.append(f"{out.gateStraps} gate pair(s) joined by poly")
    if out.matched:
        parts.append(f"{len(out.matched)} matched pair(s) mirrored about one axis: "
                     + ", ".join(f"{a}/{b}" for a, b, _kind in out.matched))
    if out.devices:
        parts.append(f"{out.devices} transistor(s) in rows"
                     + (f" with {out.strips} tap strip(s)" if out.strips else "")
                     + (" and a contact on each gate" if out.gates else ""))
    if out.others:
        parts.append(f"{out.others} other device(s)")
    if out.pins:
        parts.append("pins " + ", ".join(sorted(out.pins)))
    out.message = "Place: " + "; ".join(parts)
    return out


def _dbu() -> float:
    from revoedaEditor.backend.pdkLoader import lazyPDKModule
    return float(lazyPDKModule("process").dbu)
