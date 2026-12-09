# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout versus schematic: device extraction and netlist comparison.

``extract`` reads transistors and their connections out of flattened layout
geometry, following a PDK extraction table (see ``loadExtractTable``).
``parseNetlist`` reads the flat SPICE netlist of a schematic. ``compare``
decides whether the two describe the same circuit, pairing devices and nets
by how they are connected rather than by name, and reports what differs.

MOS transistors, resistors and plate capacitors are extracted, as the PDK's
table describes them. Sub-circuits in the schematic netlist are expanded, so
a hierarchical schematic is compared flat. Anything else in the schematic is
reported as not comparable rather than ignored.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import gdstk
import numpy as np

import revoedaEditor.common.drcEngine as drc

_PRECISION = 1e-3


ROLES = {
    "mos": ("sd", "g", "sd", "b"),  # drain, gate, source, bulk
    "res": ("t", "t", "b"),  # two ends and the bulk under the body
    "cap": ("t", "t"),  # two plates, not told apart
    "dio": ("a", "k"),  # anode, cathode
    "bjt": ("c", "b", "e"),  # collector, base, emitter
    "var": ("g", "w"),  # gate, well
}


def _flavorLayers(entry) -> list:
    layers = entry[0]
    return [layers] if isinstance(layers, str) else list(layers)


def _flavorPicker(spec, items, regions):
    """A function giving the model for item i: the first flavor whose layers all lie over it.

    ``spec["flavors"]`` is a list of ``[layer or [layers], model]``."""
    tests = []
    for entry in spec.get("flavors", []):
        layers = _flavorLayers(entry)
        if not all(regions[layer] for layer in layers):
            continue
        hits = [set(i for i, _j in _overlapPairs(items, regions[layer])) for layer in layers]
        tests.append((set.intersection(*hits), entry[1]))

    def pick(i, model):
        for hit, flavored in tests:
            if i in hit:
                return flavored
        return model
    return pick


def _byArea(spec, model, area):
    """``models_by_area``: {base model: [[low, high, model], ...]} in square micrometers."""
    for low, high, sized in spec.get("models_by_area", {}).get(model, []):
        if low < area < high:
            return sized
    return model


@dataclass
class Device:
    name: str
    model: str
    nets: tuple  # net ids, in the model's terminal order
    roles: tuple  # one role per terminal; terminals sharing a role may swap
    width: float  # micrometers, total
    length: float  # micrometers
    box: tuple | None = None  # layout position in nanometers
    count: int = 1  # devices merged into this one
    pieces: tuple = ()  # the conductor piece (name, index) behind each terminal
    # a transistor's drain then source diffusion: (area in square micrometers,
    # perimeter in micrometers), a region shared by several gates split evenly
    diffusion: tuple = ()

    @property
    def drain(self) -> int:
        return self.nets[0]

    @property
    def gate(self) -> int:
        return self.nets[1]

    @property
    def source(self) -> int:
        return self.nets[2]

    @property
    def bulk(self) -> int:
        return self.nets[3]


def tableModels(table: dict) -> dict:
    """``{model: kind}`` for the devices an extraction table describes."""
    models = {}
    for spec in table.get("devices", []):
        sized = [entry[2] for entries in spec.get("models_by_area", {}).values() for entry in entries]
        narrow = [spec["narrow"]["model"]] if "narrow" in spec else []
        for model in [spec["model"], *spec.get("models_by_width", {}).values(), *sized, *narrow,
                      *(entry[1] for entry in spec.get("flavors", []))]:
            models[model] = spec.get("type", "mos")
    return models


@dataclass
class Netlist:
    devices: list = field(default_factory=list)
    netNames: dict = field(default_factory=dict)  # net id -> name
    problems: list = field(default_factory=list)
    netBoxes: dict = field(default_factory=dict)  # net id -> representative box (nm)
    netShapes: dict = field(default_factory=dict)  # net id -> [polygon points] (nm)
    netGeometry: dict = field(default_factory=dict)  # net id -> [(conductor, points)]
    netCuts: dict = field(default_factory=dict)  # net id -> [(cut region, box)]
    # the connectivity the nets were built from, for resistance extraction
    pieces: dict = field(default_factory=dict)  # (conductor, index) -> (net id, points)
    cutLinks: list = field(default_factory=list)  # (cut region, box, piece, piece)
    directLinks: list = field(default_factory=list)  # (piece, piece) touching conductors
    pinPieces: dict = field(default_factory=dict)  # net id -> (piece, x, y)

    def name(self, net: int) -> str:
        return self.netNames.get(net, f"net{net}")


# --------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------

def loadExtractTable(path: Path) -> dict:
    """Read a PDK extraction table.

    ``layers`` and ``derived`` are as in a design rule table. ``conductors``
    lists the regions that carry a net. ``connect`` lists ``[cut, a, b]``
    (a cut joining two conductors where it overlaps both) and ``[a, b]``
    (two conductors joined wherever they overlap). ``substrate`` lists the
    conductors tied to the common substrate. ``devices`` describes each
    device by ``type``. ``mos`` (the default): ``model``, the ``gate``
    region, the ``poly`` conductor under it, the ``diffusion`` conductor on
    either side, and ``bulk`` (a conductor name, or ``"substrate"``).
    ``res``: the ``body`` region and the ``terminal`` conductor abutting its
    two ends. ``cap``: the ``body`` conductor (one plate) and the ``bottom``
    conductor under it. ``pins`` maps a pin layer to its conductor.
    ``netlist_scale`` (optional) is the unit of the sizes in the schematic
    netlist, in meters, for kits that write them as bare numbers.
    """
    return json.loads(Path(path).read_text(encoding="utf-8"))


class _Union:
    def __init__(self):
        self.parent: dict = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def join(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


_TILE = 4000      # nm: large polygons are cut into tiles this size for overlap tests
_BIG = 64         # vertices: polygons with more are tiled
_indexCache: dict = {}


def _isRect(points) -> bool:
    """Whether a polygon is an axis-aligned rectangle."""
    if len(points) != 4:
        return False
    return all((x1 == x2) != (y1 == y2) for (x1, y1), (x2, y2) in zip(points, list(points[1:]) + [points[0]]))


def _pieces(poly) -> list:
    """A polygon as small pieces: itself, or tiles of ``_TILE`` when it has many vertices."""
    if len(poly.points) <= _BIG:
        return [poly]
    (x0, y0), (x1, y1) = poly.bounding_box()
    xs = list(range((math.floor(x0 / _TILE) + 1) * _TILE, math.ceil(x1), _TILE))
    ys = list(range((math.floor(y0 / _TILE) + 1) * _TILE, math.ceil(y1), _TILE))
    cols = gdstk.slice([poly], xs, "x", precision=_PRECISION) if xs else [[poly]]
    out = []
    for col in cols:
        rows = gdstk.slice(col, ys, "y", precision=_PRECISION) if ys else [col]
        for row in rows:
            out.extend(row)
    return out or [poly]


class _PieceIndex:
    """The polygons of a region as small pieces in a uniform grid of buckets."""

    def __init__(self, region: drc.Region):
        self.owner, self.polys, self.boxes, self.rect = [], [], [], []
        self.grid: dict = {}
        for j, poly in enumerate(region.polys):
            for piece in _pieces(poly):
                (x0, y0), (x1, y1) = piece.bounding_box()
                k = len(self.polys)
                self.owner.append(j)
                self.polys.append(piece)
                self.boxes.append((x0, y0, x1, y1))
                self.rect.append(_isRect(piece.points))
                for gx in range(math.floor((x0 - 1) / _TILE), math.floor((x1 + 1) / _TILE) + 1):
                    for gy in range(math.floor((y0 - 1) / _TILE), math.floor((y1 + 1) / _TILE) + 1):
                        self.grid.setdefault((gx, gy), []).append(k)

    def near(self, box) -> set:
        found = set()
        for gx in range(math.floor((box[0] - 1) / _TILE), math.floor((box[2] + 1) / _TILE) + 1):
            for gy in range(math.floor((box[1] - 1) / _TILE), math.floor((box[3] + 1) / _TILE) + 1):
                found.update(self.grid.get((gx, gy), ()))
        return found


def _index(region: drc.Region) -> _PieceIndex:
    key = id(region)
    hit = _indexCache.get(key)
    if hit is None or hit[0] is not region:
        hit = (region, _PieceIndex(region))
        _indexCache[key] = hit
    return hit[1]


def _overlapPairs(a: drc.Region, b: drc.Region, touch: bool = False) -> list:
    """Index pairs of polygons of ``a`` and ``b`` that share area (or touch)."""
    if not a or not b:
        return []
    ia, ib = _index(a), _index(b)
    grow = 1 if touch else 0
    pairs = set()
    for k, piece in enumerate(ia.polys):
        i = ia.owner[k]
        ax0, ay0, ax1, ay1 = ia.boxes[k]
        probe = None
        for m in ib.near(ia.boxes[k]):
            j = ib.owner[m]
            if (i, j) in pairs:
                continue
            bx0, by0, bx1, by1 = ib.boxes[m]
            # area shared after growing the probe by ``grow``: a box test decides it
            # for two rectangles and rules it out for everything else
            if not (bx0 < ax1 + grow and bx1 > ax0 - grow and by0 < ay1 + grow and by1 > ay0 - grow):
                continue
            if not (ia.rect[k] and ib.rect[m]):
                if probe is None:
                    probe = [piece]
                    if touch:
                        probe = gdstk.offset([piece], 1, join="miter", tolerance=4, precision=_PRECISION)
                if not gdstk.boolean(probe, [ib.polys[m]], "and", precision=_PRECISION):
                    continue
            pairs.add((i, j))
    return sorted(pairs)


def _sharedLength(gate, diffusion) -> float:
    """Length of boundary a gate polygon shares with a diffusion polygon (nm)."""
    # grow the neighbor into the gate, so a neighbor wider than the gate adds no corners
    grown = gdstk.offset([diffusion], 1, join="miter", tolerance=4, precision=_PRECISION)
    strip = gdstk.boolean(grown, [gate], "and", precision=_PRECISION)
    return sum(abs(p.area()) for p in strip)


def _junctions(spec, kind, regions, netlist, net, substrate, count) -> int:
    """Diodes and bipolar transistors: a diffusion body inside a well or the substrate.

    ``body`` is the junction's own diffusion, a part of conductor ``terminal``.
    A diode's other side is ``other`` (a conductor holding the body, or the
    substrate); ``anode`` says which side is the anode. A bipolar transistor's
    body is its emitter, ``base`` the conductor holding it and ``collector``
    the substrate. ``flavors`` picks a model by a layer over the body and
    ``models_by_size`` by the body's side in micrometers."""
    bodies = regions[spec["body"]]
    if not bodies:
        return count
    owner = dict(_overlapPairs(bodies, regions[spec["terminal"]]))

    def around(name):
        if name == "substrate":
            return None
        return dict(_overlapPairs(bodies, regions[name]))

    outerName = spec.get("other" if kind == "dio" else "base", "substrate")
    outer = around(outerName)
    pick = _flavorPicker(spec, bodies, regions)
    collectorName = spec.get("collector", "substrate")
    collector = around(collectorName) if kind == "bjt" else None
    for i, body in enumerate(bodies.polys):
        count += 1
        box = tuple(bodies.boxes()[i])
        where = f"at ({(box[0] + box[2]) / 2000:.3f}, {(box[1] + box[3]) / 2000:.3f})"
        if i not in owner or (outer is not None and i not in outer) or (
                collector is not None and i not in collector):
            netlist.problems.append(f"{spec['model']} {where} has no "
                                    f"{'well' if outer is not None else 'diffusion'} around it; "
                                    f"it was not extracted.")
            continue
        model = _byArea(spec, pick(i, spec["model"]), abs(body.area()) / 1e6)
        inner = (spec["terminal"], owner[i])
        outside = substrate if outer is None else (outerName, outer[i])
        if kind == "dio":
            pieces = (inner, outside) if spec.get("anode") == "body" else (outside, inner)
            name = f"D{count}"
        else:
            pieces = (substrate if collector is None else (collectorName, collector[i]),
                      outside, inner)
            name = f"Q{count}"
        # size is not compared yet: the model already names a bipolar's size
        # and a diode's area is read from the layout box
        netlist.devices.append(Device(
            name, model, tuple(net(p) for p in pieces), ROLES[kind], 0.0, 0.0, box,
            pieces=pieces))
    return count


def extract(table: dict, shapes: dict, labels: list | None = None) -> Netlist:
    """Extract transistors and nets.

    ``shapes``: ``{"Layer.purpose": [polygons]}`` in nanometers. ``labels``:
    ``(name, "Layer.purpose", x, y)`` net names placed on pin layers.
    """
    regions = drc.buildRegions(table, shapes)
    _indexCache.clear()
    netlist = Netlist()
    union = _Union()
    conductors = table.get("conductors", [])
    for name in conductors:
        for i in range(len(regions[name])):
            union.find((name, i))
    cuts: list = []
    for rule in table.get("connect", []):
        if len(rule) == 3:
            cut, a, b = rule
            onA = dict()
            for i, j in _overlapPairs(regions[cut], regions[a]):
                onA.setdefault(i, []).append(j)
            boxes = regions[cut].boxes() if regions[cut] else []
            for i, j in _overlapPairs(regions[cut], regions[b]):
                for k in onA.get(i, []):
                    union.join((a, k), (b, j))
                    cuts.append((cut, tuple(boxes[i]), (a, k)))
                    netlist.cutLinks.append((cut, tuple(boxes[i]), (a, k), (b, j)))
        else:
            a, b = rule
            for i, j in _overlapPairs(regions[a], regions[b]):
                union.join((a, i), (b, j))
                netlist.directLinks.append(((a, i), (b, j)))
    substrate = ("substrate", 0)
    union.find(substrate)
    for name in table.get("substrate", []):
        for i in range(len(regions[name])):
            union.join(substrate, (name, i))

    ids: dict = {}

    def net(node) -> int:
        return ids.setdefault(union.find(node), len(ids) + 1)

    for name, layer, x, y in labels or []:
        conductor = table.get("pins", {}).get(layer)
        if conductor is None:
            continue
        region = regions[conductor]
        hit = None
        if region:
            inside = gdstk.inside([(x, y)], region.polys)
            if inside[0]:
                for i, poly in enumerate(region.polys):
                    if gdstk.inside([(x, y)], [poly])[0]:
                        hit = i
                        break
        if hit is None:
            netlist.problems.append(f"Pin {name} is not on any {conductor} shape.")
            continue
        n = net((conductor, hit))
        if n in netlist.netNames and netlist.netNames[n] != name:
            netlist.problems.append(
                f"Pins {netlist.netNames[n]} and {name} are on the same net in the layout.")
        else:
            netlist.netNames[n] = name
            netlist.netBoxes[n] = tuple(region.boxes()[hit])
            netlist.pinPieces[n] = ((conductor, hit), float(x), float(y))

    count = 0
    for spec in table.get("devices", []):
        kind = spec.get("type", "mos")
        if kind in ("dio", "bjt"):
            count = _junctions(spec, kind, regions, netlist, net, substrate, count)
            continue
        if kind == "var":
            bodies = regions[spec["body"]]
            if not bodies:
                continue
            gateOf = dict(_overlapPairs(bodies, regions[spec["poly"]]))
            wellOf = dict(_overlapPairs(bodies, regions[spec["well"]]))
            pick = _flavorPicker(spec, bodies, regions)
            for i, body in enumerate(bodies.polys):
                count += 1
                box = tuple(bodies.boxes()[i])
                if i not in gateOf or i not in wellOf:
                    netlist.problems.append(
                        f"{spec['model']} at ({(box[0] + box[2]) / 2000:.3f}, "
                        f"{(box[1] + box[3]) / 2000:.3f}) has no gate or well; it was not extracted.")
                    continue
                pieces = ((spec["poly"], gateOf[i]), (spec["well"], wellOf[i]))
                netlist.devices.append(Device(
                    f"C{count}", pick(i, spec["model"]), tuple(net(p) for p in pieces),
                    ROLES["var"], 0.0, 0.0, box, pieces=pieces))
            continue
        if kind == "res":
            bodies, ends = regions[spec["body"]], regions[spec["terminal"]]
            resPick = _flavorPicker(spec, bodies, regions)
            touching = {}
            for i, j in _overlapPairs(bodies, ends, touch=True):
                touching.setdefault(i, []).append(j)
            for i, body in enumerate(bodies.polys):
                count += 1
                box = tuple(bodies.boxes()[i])
                where = f"at ({(box[0] + box[2]) / 2000:.3f}, {(box[1] + box[3]) / 2000:.3f})"
                found = touching.get(i, [])
                if len(found) != 2:
                    netlist.problems.append(
                        f"{spec['model']} body {where} has {len(found)} end(s); "
                        f"it was not extracted.")
                    continue
                width = sum(_sharedLength(body, ends.polys[j]) for j in found) / 2.0
                if width <= 0:
                    continue
                model = spec["model"]
                if "models_by_width" in spec:  # made only in these widths (micrometers)
                    model = spec["models_by_width"].get(f"{width / 1000.0:.2f}",
                                                        spec["model"] if spec.get("anyWidth") else None)
                    if model is None:
                        netlist.problems.append(
                            f"{spec['model']} body {where} is {width / 1000.0:.3f} wide, "
                            f"which is not a width it is made in; it was not extracted.")
                        continue
                model = resPick(i, model)
                netlist.devices.append(Device(
                    f"R{count}", model,
                    (net((spec["terminal"], found[0])), net((spec["terminal"], found[1])),
                     net(substrate)), ROLES["res"],
                    width / 1000.0, abs(body.area()) / width / 1000.0, box,
                    pieces=((spec["terminal"], found[0]), (spec["terminal"], found[1]),
                            substrate)))
            continue
        if kind == "cap":
            bodies, plates = regions[spec["body"]], regions[spec["bottom"]]
            under = dict(_overlapPairs(bodies, plates))
            for i, body in enumerate(bodies.polys):
                count += 1
                box = tuple(bodies.boxes()[i])
                where = f"at ({(box[0] + box[2]) / 2000:.3f}, {(box[1] + box[3]) / 2000:.3f})"
                if i not in under:
                    netlist.problems.append(
                        f"{spec['model']} plate {where} has no bottom plate; "
                        f"it was not extracted.")
                    continue
                small, large = sorted((box[2] - box[0], box[3] - box[1]))
                netlist.devices.append(Device(
                    f"C{count}", spec["model"],
                    (net((spec["bottom"], under[i])), net((spec["body"], i))), ROLES["cap"],
                    small / 1000.0, large / 1000.0, box,
                    pieces=((spec["bottom"], under[i]), (spec["body"], i))))
            continue
        gates, poly, diff = regions[spec["gate"]], regions[spec["poly"]], regions[spec["diffusion"]]
        if not gates:
            continue
        polyOf = dict(_overlapPairs(gates, poly))
        sides: dict = {}
        for i, j in _overlapPairs(gates, diff, touch=True):
            sides.setdefault(i, []).append(j)
        bulkOf: dict = {}
        if spec["bulk"] != "substrate":
            bulkOf = dict(_overlapPairs(gates, regions[spec["bulk"]]))
        sharedBy = Counter(j for found in sides.values() for j in found)
        pick = _flavorPicker(spec, gates, regions)
        # gate shapes that are part of another device, such as the drift region
        # inside a high-voltage bipolar, are not transistors
        ignored = set()
        for layer in spec.get("ignoreWithin", []):
            if regions[layer]:
                ignored |= {i for i, _j in _overlapPairs(gates, regions[layer])}
        # an extended-drain transistor's poly also crosses its drift well; that
        # piece touches no source or drain and belongs to the transistor beside it
        drift = set()
        for layer in spec.get("driftWithin", []):
            if regions[layer]:
                drift |= {i for i, _j in _overlapPairs(gates, regions[layer])}
        narrow = spec.get("narrow")
        narrowIn = set()
        if narrow and regions[narrow["within"]]:
            narrowIn = {i for i, _j in _overlapPairs(gates, regions[narrow["within"]])}

        def junction(j: int) -> tuple:
            region = diff.polys[j]
            edge = 0.0
            points = list(region.points)
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                edge += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
            share = max(1, sharedBy[j])
            return (abs(region.area()) / share / 1e6, edge / share / 1e3)

        for i, gate in enumerate(gates.polys):
            if i in ignored:
                continue
            count += 1
            box = tuple(gates.boxes()[i])
            where = f"at ({(box[0] + box[2]) / 2000:.3f}, {(box[1] + box[3]) / 2000:.3f})"
            touching = sides.get(i, [])
            if not touching and i in drift:
                continue
            if i not in polyOf or len(touching) not in (1, 2):
                netlist.problems.append(
                    f"{spec['model']} gate {where} has {len(touching)} source/drain "
                    f"regions; it was not extracted.")
                continue
            if spec["bulk"] == "substrate":
                bulkPiece = substrate
            elif i in bulkOf:
                bulkPiece = (spec["bulk"], bulkOf[i])
            else:
                netlist.problems.append(f"{spec['model']} gate {where} has no bulk region.")
                continue
            bulk = net(bulkPiece)
            widths = [_sharedLength(gate, diff.polys[j]) for j in touching]
            width = sum(widths) / len(widths) if len(touching) == 2 else widths[0] / 2.0
            if width <= 0:
                continue
            length = abs(gate.area()) / width
            model = pick(i, spec["model"])
            if narrow and i in narrowIn and width / 1000.0 < narrow["below"]:
                model = narrow["model"]
            source = net((spec["diffusion"], touching[0]))
            drain = net((spec["diffusion"], touching[-1]))
            netlist.devices.append(Device(
                f"M{count}", model,
                (drain, net((spec["poly"], polyOf[i])), source, bulk), ROLES["mos"],
                width / 1000.0, length / 1000.0, box,
                pieces=((spec["diffusion"], touching[-1]), (spec["poly"], polyOf[i]),
                        (spec["diffusion"], touching[0]), bulkPiece),
                diffusion=(junction(touching[-1]), junction(touching[0]))))
    for marker in table.get("unsupported", []):
        found = regions.get(marker["layer"]) if hasattr(regions, "get") else regions[marker["layer"]]
        if found:
            box = found.boxes()[0]
            netlist.problems.append(
                f"NOT EXTRACTED: {len(found.polys)} {marker['device']} area"
                f"{'s' if len(found.polys) != 1 else ''} (first at "
                f"({(box[0] + box[2]) / 2000:.3f}, {(box[1] + box[3]) / 2000:.3f})); "
                f"this kit cannot extract that device yet.")
    used = {n for d in netlist.devices for n in d.nets}
    for n, name in netlist.netNames.items():
        if n not in used:
            netlist.problems.append(f"Pin {name} is not connected to any transistor.")
    subNet = ids.get(union.find(substrate))
    if subNet is not None and subNet not in netlist.netNames:
        netlist.netNames[subNet] = "substrate"
    for name in conductors:
        for i, poly in enumerate(regions[name].polys):
            n = ids.get(union.find((name, i)))
            if n is not None:
                netlist.netShapes.setdefault(n, []).append(poly.points)
                netlist.netGeometry.setdefault(n, []).append((name, poly.points))
                netlist.pieces[(name, i)] = (n, poly.points)
    seen = set()
    for cut, box, node in cuts:
        n = ids.get(union.find(node))
        if n is not None and (cut, box) not in seen:
            seen.add((cut, box))
            netlist.netCuts.setdefault(n, []).append((cut, box))
    return netlist


# --------------------------------------------------------------------------
# schematic netlist
# --------------------------------------------------------------------------

_SUFFIX = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6,
           "n": 1e-9, "p": 1e-12, "f": 1e-15, "a": 1e-18}


def spiceNumber(text: str) -> float:
    match = re.fullmatch(r"\s*([-+]?[0-9]*\.?[0-9]+(?:e[-+]?[0-9]+)?)\s*([a-z]*)\s*", text.lower())
    if not match:
        raise ValueError(text)
    value, suffix = float(match.group(1)), match.group(2)
    if suffix.startswith("meg"):
        return value * 1e6
    return value * _SUFFIX.get(suffix[:1], 1.0) if suffix else value


def parseNetlist(text: str, models, scale: float = 1.0,
                 top: str | None = None) -> Netlist:
    """Read a SPICE netlist of device instances, expanding sub-circuits.

    ``models`` maps the device models that can be compared to their kind
    (see ``tableModels``); a plain set of names means MOS transistors. Lines
    for anything else are listed in ``problems``. ``scale`` multiplies every
    width and length, for kits whose netlists give sizes as bare numbers in
    some unit other than meters (an extraction table's ``netlist_scale``).
    ``top`` names the sub-circuit to read when the text is only definitions,
    as a cell's own netlist file is.
    """
    topName = top
    if not isinstance(models, dict):
        models = {name: "mos" for name in models}
    netlist = Netlist()
    ids: dict = {}

    def net(name: str) -> int:
        key = name.lower()
        if key not in ids:
            ids[key] = len(ids) + 1
            netlist.netNames[ids[key]] = name
        return ids[key]

    joined: list = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("+") and joined:
            joined[-1] += " " + line[1:]
        elif line:
            joined.append(line)
    subckts: dict = {}
    top: list = []
    current = None
    for line in joined:
        low = line.lower()
        if low.startswith(".subckt"):
            tokens = [t for t in line.split()[1:] if "=" not in t]
            current = (tokens[0].lower(), [t.lower() for t in tokens[1:]], [])
        elif low.startswith(".ends"):
            if current is not None:
                subckts[current[0]] = current
            current = None
        elif line[0] in "*." or low.startswith(("simulator", "//")):
            continue
        elif current is not None:
            current[2].append(line)
        else:
            top.append(line)

    def expand(lines, mapping, prefix, depth):
        for line in lines:
            tokens = line.split()
            plain = [t for t in tokens[1:] if "=" not in t]
            params = {k.lower(): v for k, v in
                      (t.split("=", 1) for t in tokens[1:] if "=" in t)}
            name = prefix + tokens[0]
            if not plain:
                netlist.problems.append(f"Not compared: {name}.")
                continue
            ref = plain[-1]

            def resolve(node):
                key = node.lower()
                if key in mapping:
                    return mapping[key]
                if not prefix or key.endswith("!") or key == "0":
                    return node
                return prefix + node

            nodes = [resolve(n) for n in plain[:-1]]
            if ref.lower() in subckts and depth < 32:
                _name, ports, body = subckts[ref.lower()]
                if len(ports) != len(nodes):
                    netlist.problems.append(
                        f"{name}: {len(nodes)} connections for sub-circuit {ref}, "
                        f"which has {len(ports)} pins.")
                    continue
                expand(body, dict(zip(ports, nodes)), name + "/", depth + 1)
                continue
            kind = models.get(ref)
            if kind is None or len(nodes) != len(ROLES[kind]):
                netlist.problems.append(f"Not compared: {name} ({ref}).")
                continue
            try:
                width = spiceNumber(params.get("w", "0")) * scale
                length = spiceNumber(params.get("l", "0")) * scale
                multiple = spiceNumber(params.get("m", "1"))
            except ValueError:
                netlist.problems.append(f"{name}: width or length is not a number.")
                continue
            if kind == "cap":
                width, length = sorted((width, length))
            elif kind in ("dio", "bjt", "var"):
                width = length = 0.0
            netlist.devices.append(Device(
                name, ref, tuple(net(n) for n in nodes), ROLES[kind],
                width * multiple * 1e6, length * 1e6, None, int(round(multiple)) or 1))

    if not top and topName and topName.lower() in subckts:
        top = subckts[topName.lower()][2]
    expand(top, {}, "", 0)
    return netlist


# --------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------

def mergeParallel(netlist: Netlist) -> list:
    """Devices of one model on the same nets (and the same length) become one."""
    merged: dict = {}
    for dev in netlist.devices:
        key = (dev.model, tuple(sorted(zip(dev.roles, dev.nets))), round(dev.length, 4))
        if key in merged:
            merged[key].width += dev.width
            merged[key].count += dev.count
        else:
            merged[key] = Device(dev.name, dev.model, dev.nets, dev.roles, dev.width,
                                 dev.length, dev.box, dev.count)
    return list(merged.values())


@dataclass
class Comparison:
    matched: bool
    summary: str
    problems: list
    devicePairs: list  # (layout Device or None, schematic Device or None)
    netPairs: list  # (layout name or None, schematic name or None)
    layout: Netlist | None = None
    schematic: Netlist | None = None


def _size(dev: Device) -> tuple:
    return (round(dev.width, 3), round(dev.length, 3))


def _refine(graphs: list, withSizes: bool, anchors: set) -> list:
    """Color devices and nets of each graph by their surroundings until stable.

    ``graphs``: ``[(devices, netNames)]``. Returns per graph
    ``(deviceColors, netColors)``; equal colors mean indistinguishable so far.
    """
    state = []
    for devices, names in graphs:
        nets = {n for d in devices for n in d.nets}
        dcol = [hash((d.model,) + (_size(d) if withSizes else ())) for d in devices]
        ncol = {n: hash(("pin", names[n].lower())) if names.get(n, "").lower() in anchors
                else 0 for n in nets}
        state.append([devices, dcol, ncol])
    seen = -1
    for _round in range(64):
        for entry in state:
            devices, dcol, ncol = entry
            use: dict = {n: [] for n in ncol}
            for d, c in zip(devices, dcol):
                for role, n in zip(d.roles, d.nets):
                    use[n].append((c, role))
            newN = {n: hash((ncol[n], tuple(sorted(use[n])))) for n in ncol}
            newD = [hash((c, tuple(sorted((role, newN[n])
                                          for role, n in zip(d.roles, d.nets)))))
                    for d, c in zip(devices, dcol)]
            entry[1], entry[2] = newD, newN
        classes = sum(len(set(e[1])) + len(set(e[2].values())) for e in state)
        if classes == seen:
            break
        seen = classes
    return [(e[1], e[2]) for e in state]


def _pairUp(layoutDevices, schematicDevices, layoutNames, schematicNames,
            withSizes: bool, anchors: set):
    """Pair devices and nets, or return None when the graphs differ."""
    forcedL: dict = {}
    forcedS: dict = {}
    for _attempt in range(len(layoutDevices) + 2):
        (dl, nl), (ds, ns) = _refine(
            [(layoutDevices, layoutNames), (schematicDevices, schematicNames)],
            withSizes, anchors)
        dl = [hash((c, forcedL.get(i))) for i, c in enumerate(dl)]
        ds = [hash((c, forcedS.get(i))) for i, c in enumerate(ds)]
        if sorted(dl) != sorted(ds) or sorted(nl.values()) != sorted(ns.values()):
            return None
        counts: dict = {}
        for c in dl:
            counts[c] = counts.get(c, 0) + 1
        ambiguous = [c for c, k in counts.items() if k > 1]
        if not ambiguous:
            byColor = {c: i for i, c in enumerate(ds)}
            devicePairs = [(layoutDevices[i], schematicDevices[byColor[c]])
                           for i, c in enumerate(dl)]
            netByColor: dict = {}
            for n, c in ns.items():
                netByColor.setdefault(c, []).append(n)
            netPairs = []
            for n, c in nl.items():
                options = netByColor.get(c, [])
                netPairs.append((n, options.pop() if options else None))
            return devicePairs, netPairs
        # identical-looking devices (a symmetric circuit): fix one pairing and go on
        color = ambiguous[0]
        tag = len(forcedL) + 1
        forcedL[dl.index(color)] = tag
        forcedS[ds.index(color)] = tag
        # carry the tag into the next refinement through the device model
        layoutDevices = list(layoutDevices)
        schematicDevices = list(schematicDevices)
        i, j = dl.index(color), ds.index(color)
        layoutDevices[i] = _tagged(layoutDevices[i], tag)
        schematicDevices[j] = _tagged(schematicDevices[j], tag)
    return None


def _tagged(dev: Device, tag: int) -> Device:
    copy = Device(dev.name, f"{dev.model}\x00{tag}", dev.nets, dev.roles,
                  dev.width, dev.length, dev.box, dev.count)
    return copy


def _untag(dev: Device) -> Device:
    if "\x00" in dev.model:
        dev.model = dev.model.split("\x00")[0]
    return dev


def compare(layout: Netlist, schematic: Netlist) -> Comparison:
    """Decide whether layout and schematic are the same circuit."""
    problems = list(layout.problems) + list(schematic.problems)
    ld, sd = mergeParallel(layout), mergeParallel(schematic)
    schematicNetNames = {name.lower() for name in schematic.netNames.values()}
    layoutPinNames = {name.lower() for n, name in layout.netNames.items() if name != "substrate"}
    for name in sorted(layoutPinNames - schematicNetNames):
        problems.append(f"Layout pin {name} has no net of that name in the schematic.")
    anchors = layoutPinNames & schematicNetNames

    def result(matched, summary, devicePairs=(), netPairs=()):
        return Comparison(matched, summary, problems, list(devicePairs), list(netPairs),
                          layout, schematic)

    blocking = [p for p in problems if not p.startswith("Layout pin")]
    paired = _pairUp(ld, sd, layout.netNames, schematic.netNames, True, anchors)
    if paired is not None:
        devicePairs = [(_untag(a), _untag(b)) for a, b in paired[0]]
        netPairs = [(layout.name(a), schematic.name(b) if b is not None else None)
                    for a, b in paired[1]]
        if problems:
            return result(False, "The transistors and nets match, but there are problems "
                                 "to resolve.", devicePairs, netPairs)
        return result(True, f"Layout matches schematic: {len(ld)} device(s), "
                            f"{len(netPairs)} net(s).", devicePairs, netPairs)

    loose = _pairUp(ld, sd, layout.netNames, schematic.netNames, False, anchors)
    if loose is not None:
        devicePairs = [(_untag(a), _untag(b)) for a, b in loose[0]]
        for a, b in devicePairs:
            if _size(a) != _size(b):
                problems.append(
                    f"{b.name} ({b.model}): layout is W={a.width:.3f} L={a.length:.3f}, "
                    f"schematic is W={b.width:.3f} L={b.length:.3f}.")
        netPairs = [(layout.name(a), schematic.name(b) if b is not None else None)
                    for a, b in loose[1]]
        return result(False, "Connections match, but device sizes differ.",
                      devicePairs, netPairs)

    unnamed = _pairUp(ld, sd, layout.netNames, schematic.netNames, True, set())
    if unnamed is not None:
        for a, b in unnamed[1]:
            name = layout.netNames.get(a)
            other = schematic.name(b) if b is not None else None
            if name and name != "substrate" and other and name.lower() != other.lower():
                problems.append(f"Layout pin {name} is on the net the schematic calls {other}.")
            elif other and other.lower() in anchors and not name:
                problems.append(f"The net the schematic calls {other} carries no pin "
                                f"{other} in the layout.")
        swapped = any("is on the net the schematic calls" in p for p in problems)
        return result(False, "Same circuit, but pins are on the wrong nets." if swapped
                      else "Same circuit, but a pin does not reach it (an open is likely).",
                      [(_untag(a), _untag(b)) for a, b in unnamed[0]],
                      [(layout.name(a), schematic.name(b) if b is not None else None)
                       for a, b in unnamed[1]])

    def tally(devices):
        out: dict = {}
        for d in devices:
            out[d.model] = out.get(d.model, 0) + 1
        return out

    lt, st = tally(ld), tally(sd)
    for model in sorted(set(lt) | set(st)):
        if lt.get(model, 0) != st.get(model, 0):
            problems.append(f"{model}: {lt.get(model, 0)} in the layout, "
                            f"{st.get(model, 0)} in the schematic.")
    ln = len({n for d in ld for n in d.nets})
    sn = len({n for d in sd for n in d.nets})
    if ln != sn:
        problems.append(f"{ln} nets in the layout, {sn} in the schematic "
                        f"({'an open' if ln > sn else 'a short'} is likely).")
    if not blocking and lt == st and ln == sn:
        problems.append("Device and net counts agree, but they are connected differently.")
    layoutNets = {layout.name(n) for d in ld for n in d.nets}
    schematicNets = {schematic.name(n) for d in sd
                     for n in d.nets}
    lowered = {name.lower() for name in layoutNets}
    return result(False, "Layout does not match schematic.",
                  [(d, None) for d in ld] + [(None, d) for d in sd],
                  [(name, None) for name in sorted(layoutNets)]
                  + [(None, name) for name in sorted(schematicNets)
                     if name.lower() not in lowered])
