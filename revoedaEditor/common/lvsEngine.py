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

Only MOS transistors are extracted. Anything else in the schematic is
reported as not comparable rather than ignored.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import gdstk
import numpy as np

import revoedaEditor.common.drcEngine as drc

_PRECISION = 1e-3


@dataclass
class Device:
    name: str
    model: str
    drain: int
    gate: int
    source: int
    bulk: int
    width: float  # micrometers, total
    length: float  # micrometers
    box: tuple | None = None  # layout position in nanometers
    count: int = 1  # devices merged into this one


@dataclass
class Netlist:
    devices: list = field(default_factory=list)
    netNames: dict = field(default_factory=dict)  # net id -> name
    problems: list = field(default_factory=list)
    netBoxes: dict = field(default_factory=dict)  # net id -> representative box (nm)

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
    transistor: ``model``, the ``gate`` region, the ``poly`` conductor under
    it, the ``diffusion`` conductor on either side, and ``bulk`` (a conductor
    name, or ``"substrate"``). ``pins`` maps a pin layer to its conductor.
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


def _overlapPairs(a: drc.Region, b: drc.Region, touch: bool = False) -> list:
    """Index pairs of polygons of ``a`` and ``b`` that share area (or touch)."""
    if not a or not b:
        return []
    out = []
    bb = b.boxes()
    for i, (poly, box) in enumerate(zip(a.polys, a.boxes())):
        hits = np.nonzero((bb[:, 0] <= box[2] + 1) & (bb[:, 2] >= box[0] - 1)
                          & (bb[:, 1] <= box[3] + 1) & (bb[:, 3] >= box[1] - 1))[0]
        if not len(hits):
            continue
        probe = [poly]
        if touch:
            probe = gdstk.offset([poly], 1, join="miter", tolerance=4, precision=_PRECISION)
        for j in hits:
            if gdstk.boolean(probe, [b.polys[j]], "and", precision=_PRECISION):
                out.append((i, int(j)))
    return out


def _sharedLength(gate, diffusion) -> float:
    """Length of boundary a gate polygon shares with a diffusion polygon (nm)."""
    grown = gdstk.offset([gate], 1, join="miter", tolerance=4, precision=_PRECISION)
    strip = gdstk.boolean(grown, [diffusion], "and", precision=_PRECISION)
    return sum(abs(p.area()) for p in strip)


def extract(table: dict, shapes: dict, labels: list | None = None) -> Netlist:
    """Extract transistors and nets.

    ``shapes``: ``{"Layer.purpose": [polygons]}`` in nanometers. ``labels``:
    ``(name, "Layer.purpose", x, y)`` net names placed on pin layers.
    """
    regions = drc.buildRegions(table, shapes)
    netlist = Netlist()
    union = _Union()
    conductors = table.get("conductors", [])
    for name in conductors:
        for i in range(len(regions[name])):
            union.find((name, i))
    for rule in table.get("connect", []):
        if len(rule) == 3:
            cut, a, b = rule
            onA = dict()
            for i, j in _overlapPairs(regions[cut], regions[a]):
                onA.setdefault(i, []).append(j)
            for i, j in _overlapPairs(regions[cut], regions[b]):
                for k in onA.get(i, []):
                    union.join((a, k), (b, j))
        else:
            a, b = rule
            for i, j in _overlapPairs(regions[a], regions[b]):
                union.join((a, i), (b, j))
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

    count = 0
    for spec in table.get("devices", []):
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
        for i, gate in enumerate(gates.polys):
            count += 1
            box = tuple(gates.boxes()[i])
            where = f"at ({(box[0] + box[2]) / 2000:.3f}, {(box[1] + box[3]) / 2000:.3f})"
            touching = sides.get(i, [])
            if i not in polyOf or len(touching) not in (1, 2):
                netlist.problems.append(
                    f"{spec['model']} gate {where} has {len(touching)} source/drain "
                    f"regions; it was not extracted.")
                continue
            if spec["bulk"] == "substrate":
                bulk = net(substrate)
            elif i in bulkOf:
                bulk = net((spec["bulk"], bulkOf[i]))
            else:
                netlist.problems.append(f"{spec['model']} gate {where} has no bulk region.")
                continue
            widths = [_sharedLength(gate, diff.polys[j]) for j in touching]
            width = sum(widths) / len(widths) if len(touching) == 2 else widths[0] / 2.0
            if width <= 0:
                continue
            length = abs(gate.area()) / width
            source = net((spec["diffusion"], touching[0]))
            drain = net((spec["diffusion"], touching[-1]))
            netlist.devices.append(Device(
                f"M{count}", spec["model"], drain, net((spec["poly"], polyOf[i])), source,
                bulk, width / 1000.0, length / 1000.0, box))
    used = {n for d in netlist.devices for n in (d.drain, d.gate, d.source, d.bulk)}
    for n, name in netlist.netNames.items():
        if n not in used:
            netlist.problems.append(f"Pin {name} is not connected to any transistor.")
    subNet = ids.get(union.find(substrate))
    if subNet is not None and subNet not in netlist.netNames:
        netlist.netNames[subNet] = "substrate"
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


def parseNetlist(text: str, models: set) -> Netlist:
    """Read a flat SPICE netlist of transistor instances.

    ``models`` names the transistor models that can be compared. Lines for
    anything else are listed in ``problems``.
    """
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
    for line in joined:
        if line[0] in "*." or line.lower().startswith(("simulator", "//")):
            if line.lower().startswith(".subckt"):
                netlist.problems.append(
                    "The schematic contains sub-circuits; only flat transistor "
                    "schematics can be compared.")
            continue
        tokens = line.split()
        plain = [t for t in tokens[1:] if "=" not in t]
        params = dict(t.split("=", 1) for t in tokens[1:] if "=" in t)
        params = {k.lower(): v for k, v in params.items()}
        if len(plain) != 5 or plain[4] not in models:
            netlist.problems.append(f"Not compared: {tokens[0]} ({plain[-1] if plain else '?'}).")
            continue
        try:
            width = spiceNumber(params.get("w", "0")) * spiceNumber(params.get("m", "1"))
            length = spiceNumber(params.get("l", "0"))
        except ValueError:
            netlist.problems.append(f"{tokens[0]}: width or length is not a number.")
            continue
        netlist.devices.append(Device(
            tokens[0], plain[4], net(plain[0]), net(plain[1]), net(plain[2]), net(plain[3]),
            width * 1e6, length * 1e6))
    return netlist


# --------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------

def mergeParallel(netlist: Netlist) -> list:
    """Transistors sharing gate, bulk and both source/drain nets become one."""
    merged: dict = {}
    for dev in netlist.devices:
        key = (dev.model, dev.gate, dev.bulk, frozenset((dev.source, dev.drain)),
               dev.source == dev.drain, round(dev.length, 4))
        if key in merged:
            merged[key].width += dev.width
            merged[key].count += dev.count
        else:
            merged[key] = Device(dev.name, dev.model, dev.drain, dev.gate, dev.source,
                                 dev.bulk, dev.width, dev.length, dev.box, dev.count)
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
        nets = {n for d in devices for n in (d.drain, d.gate, d.source, d.bulk)}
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
                use[d.gate].append((c, "g"))
                use[d.bulk].append((c, "b"))
                use[d.source].append((c, "sd"))
                use[d.drain].append((c, "sd"))
            newN = {n: hash((ncol[n], tuple(sorted(use[n])))) for n in ncol}
            newD = [hash((c, newN[d.gate], newN[d.bulk],
                          tuple(sorted((newN[d.source], newN[d.drain])))))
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
    copy = Device(dev.name, f"{dev.model}\x00{tag}", dev.drain, dev.gate, dev.source,
                  dev.bulk, dev.width, dev.length, dev.box, dev.count)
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
        return result(False, "Same circuit, but pins are on the wrong nets.",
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
    ln = len({n for d in ld for n in (d.drain, d.gate, d.source, d.bulk)})
    sn = len({n for d in sd for n in (d.drain, d.gate, d.source, d.bulk)})
    if ln != sn:
        problems.append(f"{ln} nets in the layout, {sn} in the schematic "
                        f"({'an open' if ln > sn else 'a short'} is likely).")
    if not blocking and lt == st and ln == sn:
        problems.append("Device and net counts agree, but they are connected differently.")
    return result(False, "Layout does not match schematic.",
                  [(d, None) for d in ld] + [(None, d) for d in sd])
