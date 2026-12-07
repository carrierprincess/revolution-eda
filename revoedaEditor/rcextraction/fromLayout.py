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
        database.devices.append(RcxDevice(name=device.name, model=device.model,
                                          terminals=terminals, params=params))
    return database
