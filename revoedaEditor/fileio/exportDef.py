#    “Commons Clause” License Condition v1.0
#   #
#    The Software is provided to you by the Licensor under the License, as defined
#    below, subject to the following condition.
#
#    Without limiting other conditions in the License, the grant of rights under the
#    License will not include, and the License does not grant to you, the right to
#    Sell the Software.
#
#    For purposes of the foregoing, “Sell” means practicing any or all of the rights
#    granted to you under the License to provide to third parties, for a fee or other
#    consideration (including without limitation fees for hosting) a product or service whose value
#    derives, entirely or substantially, from the functionality of the Software. Any
#    license notice or attribution required by the License must also include this
#    Commons Clause License Condition notice.
#
#   Add-ons and extensions developed for this software may be distributed
#   under their own separate licenses.
#
#    Software: Revolution EDA
#    License: Mozilla Public License 2.0
#    Licensor: Revolution Semiconductor (Registered in the Netherlands)
#
"""Writes a layout as a DEF design: the cells it places, its pins, and its
wiring gathered into nets.

The nets are found from the shapes themselves. Metal that touches is one
piece, a cut joins the pieces above and below it, and a piece that reaches
a pin of a placed cell picks that pin up. Text names the net it sits on.
The kit's technology file says which mask layers are which place-and-route
layers, so no LEF is needed to write a design.

No Qt here: a layout library in, a design record out.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

import gdstk

import revoedaEditor.fileio.lefDef as lefdef
import revoedaEditor.fileio.magicTech as mtech


@dataclass
class Report:
    notes: Counter = field(default_factory=Counter)
    counts: dict = field(default_factory=dict)

    def lines(self) -> list:
        return [f"{count} {what}" for what, count in self.counts.items()] +             [f"{note}: {count}" for note, count in sorted(self.notes.items())]


class _Pieces:
    """Connected pieces of one layer, found quickly by where they are."""

    def __init__(self, polygons: list, size: float):
        self.polygons = polygons
        self.size = size
        self.boxes = []
        self.grid: dict = {}
        for index, polygon in enumerate(polygons):
            (left, bottom), (right, top) = polygon.bounding_box()
            self.boxes.append((left, bottom, right, top))
            for key in self._keys(left, bottom, right, top):
                self.grid.setdefault(key, []).append(index)

    def _keys(self, left, bottom, right, top):
        size = self.size
        for column in range(int(left // size), int(right // size) + 1):
            for row in range(int(bottom // size), int(top // size) + 1):
                yield column, row

    def near(self, left, bottom, right, top) -> list:
        found = set()
        for key in self._keys(left, bottom, right, top):
            for index in self.grid.get(key, ()):
                a, b, c, d = self.boxes[index]
                if a <= right and c >= left and b <= top and d >= bottom:
                    found.add(index)
        return sorted(found)

    def at(self, x: float, y: float) -> int | None:
        """The piece a point is on."""
        for index in self.near(x, y, x, y):
            if gdstk.inside([(x, y)], self.polygons[index])[0]:
                return index
        return None

    def touching(self, shape: gdstk.Polygon) -> list:
        """The pieces a shape overlaps."""
        (left, bottom), (right, top) = shape.bounding_box()
        return [index for index in self.near(left, bottom, right, top)
                if gdstk.boolean(shape, self.polygons[index], "and")]


def _around(polygons: list) -> tuple:
    """The box around some polygons, as two corners."""
    boxes = [polygon.bounding_box() for polygon in polygons]
    return ((min(box[0][0] for box in boxes), min(box[0][1] for box in boxes)),
            (max(box[1][0] for box in boxes), max(box[1][1] for box in boxes)))


def _orientation(reference) -> str:
    turns = round(math.degrees(reference.rotation or 0.0) / 90) % 4
    for name, (quarter, mirrored) in lefdef.ORIENTATIONS.items():
        if quarter == turns and mirrored == bool(reference.x_reflection):
            return name
    return "N"


def _placed(point, origin, orientation: str) -> tuple:
    x, y = lefdef.turned(point, orientation)
    return x + origin[0], y + origin[1]


def design(library: gdstk.Library, topName: str, techFile, styleName: str = ""):
    """A layout cell as a DEF design record, and a report."""
    tech = mtech.readTech(techFile)
    style = tech.outputStyle(styleName)
    report = Report()
    numbers = mtech.maskLayers(tech, style)
    scale = library.unit / 1e-9  # nanometers in a library unit
    cells = {cell.name: cell for cell in library.cells}
    top = cells[topName]

    # place-and-route layers: name -> drawn layer, for the metals and the cuts between them
    lefName = {}
    for name, kind in tech.lefLayers.items():
        lefName.setdefault(kind, name)
    metals = {kind: name for kind, name in lefName.items()
              if kind not in tech.contacts and "draw" in numbers.get(kind, {})}
    cuts = {kind: name for kind, name in lefName.items()
            if kind in tech.contacts and "draw" in numbers.get(kind, {})
            and len([m for m in tech.contacts[kind] if m in metals]) == 2}
    drawOf = {numbers[kind]["draw"]: kind for kind in list(metals) + list(cuts)}
    pinOf = {numbers[kind]["pin"]: kind for kind in metals if "pin" in numbers[kind]}
    textOf = {numbers[kind]["text"]: kind for kind in metals if "text" in numbers[kind]}
    outline = numbers.get("", {}).get("draw")

    def shapesOf(cell) -> dict:
        found: dict = {}
        for polygon in list(cell.polygons) + [p for path in cell.paths for p in path.to_polygons()]:
            found.setdefault((polygon.layer, polygon.datatype), []).append(
                gdstk.Polygon([(round(x * scale), round(y * scale)) for x, y in polygon.points]))
        return found

    own = shapesOf(top)
    left = [key for key in own if key not in drawOf and key not in pinOf and key != outline]
    if left:
        report.notes["mask layers place-and-route files have no name for: left out"] = len(left)

    # pieces of metal, and what joins them
    pieces = {}  # drawn layer -> _Pieces
    for key, kind in drawOf.items():
        if kind in metals and key in own:
            pieces[kind] = _Pieces(gdstk.boolean(own[key], [], "or"), 20000)
    index = {}  # (layer, piece) -> a number
    for kind, group in pieces.items():
        for piece in range(len(group.polygons)):
            index[(kind, piece)] = len(index)
    parent = list(range(len(index)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    result = lefdef.Def(design=topName, units=1000)
    planes = list(dict.fromkeys(tech.planes.values()))  # bottom to top, as the technology lists them
    viaShapes = {}  # (cut layer, width, height) -> name
    placedVias = []
    loose = 0
    for key, kind in drawOf.items():
        if kind not in cuts or key not in own:
            continue
        below, above = sorted((m for m in tech.contacts[kind] if m in metals),
                              key=lambda m: planes.index(tech.planeOf.get(m)))[:2]
        for polygon in own[key]:
            (a, b), (c, d) = polygon.bounding_box()
            x, y = (a + c) / 2, (b + d) / 2
            ends = [pieces[m].at(x, y) if m in pieces else None for m in (below, above)]
            if None in ends:
                loose += 1
                continue
            roots = [find(index[(m, piece)]) for m, piece in zip((below, above), ends)]
            parent[roots[1]] = roots[0]
            wide, high = round(c - a), round(d - b)
            name = viaShapes.setdefault(
                (kind, wide, high), f"{cuts[kind]}_{wide}x{high}")
            at = (round(a) + wide // 2, round(b) + high // 2)
            box = (-(wide // 2), -(high // 2), wide - wide // 2, high - high // 2)
            result.vias.setdefault(name, [(metals[below], box), (cuts[kind], box),
                                          (metals[above], box)])
            placedVias.append((roots[0], lefdef.DefVia(name, at, metals[below])))
    if loose:
        report.notes["cuts with no metal on both sides: left out"] = loose
    viasOn: dict = {}  # root piece -> [DefVia], once every join is known
    for root, via in placedVias:
        viasOn.setdefault(find(root), []).append(via)

    # names from text, pins from pin shapes with text on them
    names: dict = {}  # root piece -> name
    pinsAt: dict = {}
    for label in top.labels:
        key = (label.layer, label.texttype)
        kind = textOf.get(key) or pinOf.get(key)
        if kind is None or kind not in pieces:
            continue
        x, y = round(label.origin[0] * scale), round(label.origin[1] * scale)
        piece = pieces[kind].at(x, y)
        if piece is None:
            continue
        root = find(index[(kind, piece)])
        names.setdefault(root, label.text)
        pinKey = numbers[kind].get("pin")
        for polygon in own.get(pinKey, []) if pinKey else []:
            (a, b), (c, d) = polygon.bounding_box()
            if gdstk.inside([(x, y)], polygon)[0] and (label.text, kind) not in pinsAt:
                pinsAt[(label.text, kind)] = (round(a), round(b), round(c), round(d))
    for (name, kind), (a, b, c, d) in sorted(pinsAt.items()):
        at = ((a + c) // 2, (b + d) // 2)
        existing = next((pin for pin in result.pins if pin.name == name), None)
        if existing is None:
            existing = lefdef.DefPin(name, name, "INOUT", "SIGNAL", [], at, "N", "PLACED")
            result.pins.append(existing)
        existing.shapes.append((metals[kind], (a - existing.at[0], b - existing.at[1],
                                               c - existing.at[0], d - existing.at[1])))

    # placed cells, and the pins of theirs that the wiring reaches
    terminals: dict = {}  # root piece -> [(component, pin)]
    pinShapes: dict = {}  # cell -> [(pin, drawn layer, corner points)]
    outlines: dict = {}

    def cellPins(cell) -> list:
        if cell.name in pinShapes:
            return pinShapes[cell.name]
        shapes = shapesOf(cell)
        found = []
        for label in cell.labels:
            key = (label.layer, label.texttype)
            kind = textOf.get(key) or pinOf.get(key)
            if kind is None:
                continue
            x, y = round(label.origin[0] * scale), round(label.origin[1] * scale)
            pinKey = numbers[kind].get("pin")
            for polygon in shapes.get(pinKey, []) if pinKey else []:
                if gdstk.inside([(x, y)], polygon)[0]:
                    found.append((label.text, kind, polygon.points))
        box = None
        if outline in shapes:
            (a, b), (c, d) = _around(shapes[outline])
            box = (a, b, c, d)
        elif cell.bounding_box() is not None:
            (a, b), (c, d) = cell.bounding_box()
            box = (a * scale, b * scale, c * scale, d * scale)
        outlines[cell.name] = tuple(round(v) for v in box) if box else (0, 0, 0, 0)
        pinShapes[cell.name] = found
        return found

    counts = Counter()
    for reference in top.references:
        child = reference.cell if isinstance(reference.cell, gdstk.Cell) else cells.get(str(reference.cell))
        childName = child.name if child is not None else str(reference.cell)
        orientation = _orientation(reference)
        origins = [reference.origin]
        if reference.repetition is not None and reference.repetition.size > 1:
            origins = [(reference.origin[0] + dx, reference.origin[1] + dy)
                       for dx, dy in reference.repetition.offsets]
        for origin in origins:
            counts[childName] += 1
            given = reference.get_gds_property(61) if len(origins) == 1 else None
            given = (given or "").rstrip("\x00 ")  # text in these files is padded to even length
            name = given or f"{childName}_{counts[childName]}"
            origin = (round(origin[0] * scale), round(origin[1] * scale))
            found = cellPins(child) if child is not None else []
            box = outlines.get(childName, (0, 0, 0, 0))
            corners = [_placed(corner, origin, orientation)
                       for corner in ((box[0], box[1]), (box[2], box[3]))]
            at = (min(x for x, _y in corners), min(y for _x, y in corners))
            result.components.append(lefdef.Component(name, childName, at, orientation, "PLACED"))
            for pin, kind, points in found:
                if kind not in pieces:
                    continue
                shape = gdstk.Polygon([_placed(point, origin, orientation) for point in points])
                for piece in pieces[kind].touching(shape):
                    root = find(index[(kind, piece)])
                    if (name, pin) not in terminals.setdefault(root, []):
                        terminals[root].append((name, pin))

    # one net for each group of joined pieces
    groups: dict = {}
    for (kind, piece), number in index.items():
        groups.setdefault(find(number), []).append((kind, piece))
    unnamed = 0
    used = set()
    for root in sorted(groups):
        name = names.get(root)
        if name is None or name in used:
            unnamed += 1
            name = f"net_{unnamed}"
        used.add(name)
        net = lefdef.Net(name)
        if any(pin.name == name for pin in result.pins):
            net.terminals.append(("PIN", name))
        net.terminals += sorted(set(terminals.get(root, [])))
        for kind, piece in sorted(groups[root]):
            layer = metals[kind]
            for a, b, c, d in mtech.strips([pieces[kind].polygons[piece]]):
                net.rects.append((layer, (round(a), round(b), round(c), round(d))))
        net.vias += viasOn.get(root, [])
        result.nets.append(net)

    if outline in own:
        (a, b), (c, d) = _around(own[outline])
        result.dieArea = [(round(a), round(b)), (round(c), round(d))]
    elif top.bounding_box() is not None:
        (a, b), (c, d) = top.bounding_box()
        result.dieArea = [(math.floor(a * scale), math.floor(b * scale)),
                          (math.ceil(c * scale), math.ceil(d * scale))]
    report.counts = {"component(s)": len(result.components), "pin(s)": len(result.pins),
                     "net(s)": len(result.nets),
                     "net(s) reaching a pin of a placed cell": sum(
                         1 for net in result.nets if any(t[0] != "PIN" for t in net.terminals))}
    report.notes.update(tech.notes)
    return result, report


def write(library: gdstk.Library, topName: str, path, techFile, styleName: str = "") -> Report:
    """Write a layout cell as a DEF file."""
    made, report = design(library, topName, techFile, styleName)
    with open(path, "w", encoding="utf-8") as file:
        file.write(lefdef.writeDef(made))
    return report
