# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Build the parasitic extractor's input from a layout extraction.

``buildDatabase`` turns the nets and devices that ``lvsEngine.extract`` reads
out of a layout into an ``RcxDatabase``: each net's wiring cut into
rectangles on the technology file's layers, the cuts between layers, and the
devices with the sizes measured in the layout. The extraction table's
``parasitics`` section says which conductor is which technology layer:

    "parasitics": {
      "tech": "pex/<file>.json",
      "layers": {"<conductor>": {"layer": "<tech layer>", "exclude": "<region>"}},
      "vias": {"<cut region>": "<tech via>"}
    }

``exclude`` names a region to cut out of the conductor first, so that a
transistor gate is not counted again as wiring.
"""

from __future__ import annotations

import json
from pathlib import Path

import gdstk

import revoedaEditor.common.drcEngine as drc
import revoedaEditor.common.lvsEngine as lvs
from revoedaEditor.rcextraction.rcx_schema import (RcxDatabase, RcxDevice, RcxNet, RcxShape,
                                                   RcxTerminal, RcxVia)

_PRECISION = 1e-3
TERMINALS = {"mos": ("D", "G", "S", "B"), "res": ("PLUS", "MINUS", "B"), "cap": ("PLUS", "MINUS")}


def rectangles(polygons: list) -> list:
    """Cut Manhattan polygons into rectangles ``(x0, y0, x1, y1)``.

    A polygon with a slanted edge is covered by its bounding box per slab,
    which overstates its area; such wiring is rare outside top metals.
    """
    out = []
    for polygon in polygons:
        points = polygon.points if hasattr(polygon, "points") else polygon
        ys = sorted({round(float(y), 3) for _x, y in points})
        if len(ys) < 2:
            continue
        shape = gdstk.Polygon(points)
        pieces = [shape]
        if len(ys) > 2:
            slabs = gdstk.slice(shape, ys[1:-1], "y", precision=_PRECISION)
            pieces = [piece for slab in slabs for piece in slab]
        for piece in pieces:
            (x0, y0), (x1, y1) = piece.bounding_box()
            if x1 - x0 > 0 and y1 - y0 > 0:
                out.append((float(x0), float(y0), float(x1), float(y1)))
    return out


def _size(micrometers: float, scale: float) -> str:
    """A width or length the way the kit's netlists write it."""
    if scale == 1.0:
        return f"{micrometers:g}u"
    return f"{micrometers * 1e-6 / scale:g}"


def _area(squareMicrometers: float, scale: float) -> str:
    """An area the way the kit's netlists write it."""
    if scale == 1.0:
        return f"{squareMicrometers:g}p"
    return f"{squareMicrometers * 1e-12 / (scale * scale):g}"


def buildDatabase(table: dict, shapes: dict, layout: lvs.Netlist, cellName: str,
                  ports: list, techPath: Path, matched: bool = False,
                  rename: dict | None = None) -> RcxDatabase:
    """``RcxDatabase`` for the parasitic extractor.

    ``shapes`` is the geometry the layout was extracted from, ``ports`` the
    cell's pin names in the order its sub-circuit lists them, and ``rename``
    maps layout net names to schematic ones (from a matching comparison).
    """
    section = table.get("parasitics")
    if not section:
        raise ValueError("The extraction table has no parasitics section.")
    tech = json.loads(Path(techPath).read_text(encoding="utf-8"))
    numbers = {layer["name"]: int(layer.get("layer_number", -1)) for layer in tech["layers"]}
    regions = drc.buildRegions(table, shapes)
    rename = rename or {}
    scale = float(table.get("netlist_scale", 1.0))

    def netName(net: int) -> str:
        name = layout.name(net)
        return rename.get(name, name)

    database = RcxDatabase(cell_name=cellName, lvs_equivalent=matched, dbu=1000.0,
                           ports=list(ports))
    portSet = {p.lower() for p in ports}
    for net, geometry in layout.netGeometry.items():
        name = netName(net)
        entry = RcxNet(name=name, net_id=str(net), is_port=name.lower() in portSet)
        byConductor: dict = {}
        for conductor, points in geometry:
            if conductor in section["layers"]:
                byConductor.setdefault(conductor, []).append(gdstk.Polygon(points))
        for conductor, polygons in byConductor.items():
            spec = section["layers"][conductor]
            exclude = spec.get("exclude")
            if exclude and regions[exclude]:
                polygons = gdstk.boolean(polygons, regions[exclude].polys, "not",
                                         precision=_PRECISION)
            layerName = spec["layer"]
            for x0, y0, x1, y1 in rectangles(polygons):
                entry.shapes.append(RcxShape(layer=layerName,
                                             layer_number=numbers.get(layerName, -1),
                                             shape_type="rect", coordinates=[x0, y0, x1, y1]))
        for cut, box in layout.netCuts.get(net, []):
            via = section.get("vias", {}).get(cut)
            if via is not None:
                entry.vias.append(RcxVia(via_type=via, x=float(box[0]), y=float(box[1]),
                                         width=float(box[2] - box[0]),
                                         height=float(box[3] - box[1])))
        if entry.shapes or entry.vias or entry.is_port:
            database.nets.append(entry)
    kinds = lvs.tableModels(table)
    for device in layout.devices:
        names = TERMINALS[kinds.get(device.model, "mos")]
        cx = cy = None
        if device.box is not None:
            cx, cy = (device.box[0] + device.box[2]) / 2.0, (device.box[1] + device.box[3]) / 2.0
        terminals = [RcxTerminal(name=terminal, net=netName(net), x=cx, y=cy)
                     for terminal, net in zip(names, device.nets)]
        params = {"w": _size(device.width, scale), "l": _size(device.length, scale)}
        if device.diffusion:
            # junction capacitance is the model's to compute, from these
            (drainArea, drainEdge), (sourceArea, sourceEdge) = device.diffusion
            params.update(ad=_area(drainArea, scale), pd=_size(drainEdge, scale),
                          **{"as": _area(sourceArea, scale)}, ps=_size(sourceEdge, scale))
        database.devices.append(RcxDevice(name=device.name, model=device.model,
                                          terminals=terminals, params=params))
    return database


# --------------------------------------------------------------------------
# resistance and capacitance network
# --------------------------------------------------------------------------

SUBSTRATE = ("substrate", 0)


class _Nodes:
    """Electrical nodes; joining two makes them one."""

    def __init__(self):
        self.parent: dict = {}

    def find(self, key):
        self.parent.setdefault(key, key)
        while self.parent[key] != key:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def join(self, a, b) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _clusters(boxes: list) -> list:
    """Group cut boxes that sit in one array (closer than twice their size)."""
    groups: list = []
    for box in sorted(boxes):
        reach = 2.0 * max(box[2] - box[0], box[3] - box[1])
        home = None
        for group in groups:
            if any(b[0] - reach <= box[2] and box[0] <= b[2] + reach
                   and b[1] - reach <= box[3] and box[1] <= b[3] + reach for b in group):
                if home is None:
                    group.append(box)
                    home = group
                else:  # the box bridges two groups
                    home.extend(group)
                    group.clear()
        if home is None:
            groups.append([box])
    return [g for g in groups if g]


def _bounds(boxes: list) -> tuple:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def buildNetwork(table: dict, shapes: dict, layout: lvs.Netlist, cellName: str, ports: list,
                 techPath: Path, rename: dict | None = None, coupling: bool = True,
                 corner: str = "nom"):
    """Devices, wiring resistance and wiring capacitance of an extracted layout.

    Every piece of wiring on a layer the technology file gives a sheet
    resistance becomes a resistor network between the cuts, pins and device
    terminals on it; each cut array becomes one resistor. Diffusion and wells
    are treated as ideal. Each piece's capacitance to the substrate is shared
    among its nodes; capacitance between nets is placed between the nets'
    main nodes. Returns ``(ExtractionResult, notes)``.
    """
    from revoedaEditor.rcextraction.extractor import (DeviceInstance, ExtractionResult,
                                                      ParasiticCapacitor, ParasiticResistor,
                                                      extract)
    from revoedaEditor.rcextraction.resistance import sheetNetwork
    from revoedaEditor.rcextraction.tech import load_tech_file

    section = table.get("parasitics")
    if not section:
        raise ValueError("The extraction table has no parasitics section.")
    tech = load_tech_file(techPath, corner=corner)
    regions = drc.buildRegions(table, shapes)
    rename = rename or {}
    scale = float(table.get("netlist_scale", 1.0))
    notes = {"joined": 0, "pieces": 0}

    def netName(net: int) -> str:
        name = layout.name(net)
        return rename.get(name, name)

    def layerOf(piece):
        spec = section["layers"].get(piece[0])
        info = tech.layer_by_name(spec["layer"]) if spec else None
        return spec, info

    def resistive(piece) -> bool:
        _spec, info = layerOf(piece)
        return info is not None and info.sheet_resistance > 0 and piece in layout.pieces

    nodes = _Nodes()
    terminals: dict = {}  # resistive piece -> [box]

    def tap(piece, box):
        """The node where something lands on ``piece`` at ``box``."""
        if not resistive(piece):
            return ("piece", piece)
        boxes = terminals.setdefault(piece, [])
        boxes.append(tuple(float(v) for v in box))
        return ("tap", piece, len(boxes) - 1)

    for name in table.get("substrate", []):
        for i in range(len(regions[name])):
            nodes.join(("piece", (name, i)), ("piece", SUBSTRATE))

    wires: list = []  # (node, node, ohms, layer, net id)
    arrays: dict = {}
    for cut, box, low, high in layout.cutLinks:
        arrays.setdefault((cut, low, high), []).append(box)
    for (cut, low, high), boxes in arrays.items():
        via = tech.via_by_name(section.get("vias", {}).get(cut, ""))
        net = layout.pieces.get(low, layout.pieces.get(high, (None,)))[0]
        for group in _clusters(boxes):
            a, b = tap(low, _bounds(group)), tap(high, _bounds(group))
            if via is None or via.resistance <= 0:
                nodes.join(a, b)
            else:
                wires.append((a, b, via.resistance / len(group), via.name, net))
    for low, high in layout.directLinks:
        if low not in layout.pieces or high not in layout.pieces:
            nodes.join(("piece", low), ("piece", high))
            continue
        shared = gdstk.boolean(gdstk.Polygon(layout.pieces[low][1]),
                               gdstk.Polygon(layout.pieces[high][1]), "and",
                               precision=_PRECISION)
        if shared:
            (x0, y0), (x1, y1) = shared[0].bounding_box()
            nodes.join(tap(low, (x0, y0, x1, y1)), tap(high, (x0, y0, x1, y1)))

    main: dict = {}  # net id -> its main node
    for net, (piece, x, y) in layout.pinPieces.items():
        main[net] = tap(piece, (x, y, x, y))

    kinds = lvs.tableModels(table)
    placed = []
    for device in layout.devices:
        kind = kinds.get(device.model, "mos")
        box = device.box or (0, 0, 0, 0)
        cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
        half = min(box[2] - box[0], box[3] - box[1]) / 2.0 if kind == "mos" else 0.0
        where = (cx - half, cy - half, cx + half, cy + half)
        placed.append((device, kind, [tap(piece, where) for piece in device.pieces]))

    for piece, boxes in terminals.items():
        _spec, info = layerOf(piece)
        net, points = layout.pieces[piece]
        notes["pieces"] += 1
        found, same = sheetNetwork(points, boxes, info.sheet_resistance)
        for a, b in same:
            nodes.join(("tap", piece, a), ("tap", piece, b))
        for a, b, ohms in found:
            wires.append((("tap", piece, a), ("tap", piece, b), ohms, info.name, net))

    # every node belongs to a net; nets must come out in one piece
    netOf: dict = {}
    for piece, (net, _points) in layout.pieces.items():
        if not resistive(piece):
            netOf[nodes.find(("piece", piece))] = net
        for index in range(len(terminals.get(piece, []))):
            netOf[nodes.find(("tap", piece, index))] = net
    for device, _kind, taps in placed:
        for net, node in zip(device.nets, taps):
            netOf.setdefault(nodes.find(node), net)
    byNet: dict = {}
    for node, net in netOf.items():
        byNet.setdefault(net, set()).add(nodes.find(node))
    for net, members in byNet.items():
        members = {nodes.find(m) for m in members}
        link = _Nodes()
        for a, b, _ohms, _layer, wireNet in wires:
            if wireNet == net:
                link.join(nodes.find(a), nodes.find(b))
        root = nodes.find(main[net]) if net in main else sorted(members, key=repr)[0]
        main[net] = root
        for member in sorted(members, key=repr):
            if link.find(member) != link.find(root):
                # connected in the layout by something that has no resistance here
                nodes.join(member, root)
                link.join(member, root)
                notes["joined"] += 1

    names: dict = {}
    counters: dict = {}
    owner: dict = {}  # node name -> net name

    def nodeName(node) -> str:
        key = nodes.find(node)
        if key not in names:
            net = netOf.get(key)
            if net is None:
                net = next((n for n, m in main.items() if nodes.find(m) == key), None)
            base = netName(net) if net is not None else "floating"
            if net is not None and nodes.find(main[net]) == key:
                names[key] = base
            else:
                counters[base] = counters.get(base, 0) + 1
                names[key] = f"{base}__{counters[base]}"
            owner[names[key]] = base
        return names[key]

    for net in sorted(main):  # give the main nodes their names first
        nodeName(main[net])

    result = ExtractionResult(cell_name=cellName, ports=list(ports))
    for device, kind, taps in placed:
        result.devices.append(DeviceInstance(
            name=device.name, model=device.model,
            terminals={terminal: nodeName(node) for terminal, node in zip(TERMINALS[kind], taps)},
            params={"w": _size(device.width, scale), "l": _size(device.length, scale)}))
    for a, b, ohms, layer, net in wires:
        na, nb = nodeName(a), nodeName(b)
        if na != nb:
            result.resistors.append(ParasiticResistor(
                net=netName(net) if net is not None else "", node1=na, node2=nb,
                value=float(ohms), layer=layer))

    ground: dict = {}
    for piece, (net, points) in layout.pieces.items():
        spec, info = layerOf(piece)
        if info is None:
            continue
        polygons = [gdstk.Polygon(points)]
        exclude = spec.get("exclude")
        if exclude and regions[exclude]:
            polygons = gdstk.boolean(polygons, regions[exclude].polys, "not",
                                     precision=_PRECISION)
        value = 0.0
        for x0, y0, x1, y1 in rectangles(polygons):
            w, h = (x1 - x0) / 1000.0, (y1 - y0) / 1000.0
            share = info.area_cap * w * h + info.fringe_cap * 2.0 * (w + h)
            if share > 1e-6:  # the same floor the capacitance-only extraction applies
                value += share
        if value <= 0:
            continue
        onPiece = sorted({nodeName(("tap", piece, i))
                          for i in range(len(terminals.get(piece, [])))}) or [nodeName(main[net])]
        for name in onPiece:
            ground[name] = ground.get(name, 0.0) + value / len(onPiece)
    # The capacitance-only extraction decides how much of each net reaches the
    # substrate (seams are not edges, fringe taken by a neighbor is gone); the
    # network only spreads that total over the net's nodes.
    between = []
    database = buildDatabase(table, shapes, layout, cellName, ports, techPath, False, rename)
    flat = extract(database, tech, coupling=coupling, resistance=False)
    target: dict = {}
    for capacitor in flat.capacitors:
        if capacitor.node2 == "0":
            target[capacitor.node1] = target.get(capacitor.node1, 0.0) + capacitor.value
        elif coupling:
            capacitor.net1, capacitor.net2 = capacitor.node1, capacitor.node2
            between.append(capacitor)
    perNet: dict = {}
    for name, value in ground.items():
        perNet[owner.get(name, name)] = perNet.get(owner.get(name, name), 0.0) + value
    for name in ground:
        net = owner.get(name, name)
        if perNet.get(net, 0.0) > 0 and net in target:
            ground[name] *= target[net] / perNet[net]
    for name in sorted(ground):
        result.capacitors.append(ParasiticCapacitor(node1=name, node2="0", value=ground[name],
                                                    cap_type="substrate",
                                                    net1=owner.get(name, name)))
    result.capacitors.extend(between)
    return result, notes
