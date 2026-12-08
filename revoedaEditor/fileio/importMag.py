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
"""Reads layouts saved by the Magic layout editor (``.mag`` files).

The file lists rectangles on that editor's own layers. ``magicTech`` turns
them into mask layers by the rules of the kit's technology file, and the
result is an ordinary layout library: one cell per file, with the cells it
places brought in from the files beside it.

No Qt here; the main window hands the finished library to the layout
importer.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import gdstk

import revoedaEditor.fileio.magicTech as mtech


@dataclass
class Label:
    layer: str
    box: tuple  # left, bottom, right, top, in file units
    text: str
    size: int = 0  # font height in file units; 0 for the editor's plain text
    port: int | None = None
    about: list = field(default_factory=list)  # the port's direction, use and class words


@dataclass
class Use:
    cell: str
    name: str
    transform: tuple = (1, 0, 0, 0, 1, 0)
    array: tuple | None = None  # xlo, xhi, xsep, ylo, yhi, ysep


@dataclass
class MagCell:
    name: str
    path: Path | None = None
    tech: str = ""
    scale: tuple = (1, 1)
    paint: dict = field(default_factory=dict)  # layer -> [(left, bottom, right, top)]
    slanted: dict = field(default_factory=dict)  # layer -> [(left, bottom, right, top, corner)]
    labels: list = field(default_factory=list)
    uses: list = field(default_factory=list)
    properties: dict = field(default_factory=dict)


def readMag(path) -> MagCell:
    path = Path(path)
    cell = MagCell(path.stem, path)
    layer, use = None, None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        words = line.split()
        if not words:
            continue
        word = words[0]
        if word == "<<":
            layer, use = words[1], None
        elif word == "tech":
            cell.tech = words[1]
        elif word == "magscale":
            cell.scale = (int(words[1]), int(words[2]))
        elif word == "rect" and layer not in (None, "labels", "properties"):
            cell.paint.setdefault(layer, []).append(tuple(int(v) for v in words[1:5]))
        elif word == "tri" and layer is not None:
            cell.slanted.setdefault(layer, []).append(
                tuple(int(v) for v in words[1:5]) + (words[5] if len(words) > 5 else "nw",))
        elif word == "use":
            use = Use(words[1], words[2] if len(words) > 2 else words[1])
            cell.uses.append(use)
            layer = None
        elif word == "transform" and use is not None:
            use.transform = tuple(int(v) for v in words[1:7])
        elif word == "array" and use is not None:
            use.array = tuple(int(v) for v in words[1:7])
        elif word == "rlabel":
            start = 2 if not words[2].lstrip("-").isdigit() else 1
            box = tuple(int(v) for v in words[start + 1:start + 5]) if start == 2 \
                else tuple(int(v) for v in words[2:6])
            text = line.split(None, start + 6)[-1] if start == 2 else line.split(None, 7)[-1]
            cell.labels.append(Label(words[1], box, text))
        elif word == "flabel":
            start = 2 if not words[2].lstrip("-").isdigit() else 1
            at = start + 1 if start == 2 else 2
            box = tuple(int(v) for v in words[at:at + 4])
            # position, font, size, rotation, offset x, offset y, then the text
            text = line.split(None, at + 10)[-1]
            cell.labels.append(Label(words[1], box, text, int(words[at + 6])))
        elif word == "port" and cell.labels:
            cell.labels[-1].port = int(words[1]) if words[1].lstrip("-").isdigit() else 0
            cell.labels[-1].about = words[2:]
        elif word == "string" and layer == "properties":
            parts = line.split(None, 2)
            cell.properties[parts[1]] = parts[2] if len(parts) > 2 else ""
    return cell


@dataclass
class Report:
    cells: list = field(default_factory=list)
    missing: Counter = field(default_factory=Counter)
    notes: Counter = field(default_factory=Counter)

    def lines(self) -> list:
        out = [f"{len(self.cells)} cell(s) read"]
        out += [f"placed cell not found: {name} ({count} placement(s) left out)"
                for name, count in sorted(self.missing.items())]
        out += [f"{note}: {count}" for note, count in sorted(self.notes.items())]
        return out


def _triangle(left, bottom, right, top, corner):
    """The half of a box a slanted record keeps: the one with its square
    corner at ``corner`` ("nw", "sw", "se" or "ne")."""
    corners = {"sw": (left, bottom), "se": (right, bottom), "ne": (right, top),
               "nw": (left, top)}
    dropped = {"nw": "se", "sw": "ne", "se": "nw", "ne": "sw"}.get(corner, "se")
    return [corners[name] for name in ("sw", "se", "ne", "nw") if name != dropped]


def library(paths, techFile=None, searchPaths=(), styleName: str = "") -> tuple:
    """A layout library for some ``.mag`` files and every cell they place.

    Returns ``(gdstk.Library, Report)``. Lengths in the library are microns.
    """
    report = Report()
    paths = [Path(path) for path in paths]
    folders = list(dict.fromkeys([path.parent for path in paths]
                                 + [Path(folder) for folder in searchPaths]))
    cells, waiting = {}, list(paths)
    while waiting:
        path = waiting.pop()
        if path.stem in cells:
            continue
        cell = readMag(path)
        cells[cell.name] = cell
        for use in cell.uses:
            if use.cell in cells:
                continue
            found = next((folder / f"{use.cell}.mag" for folder in [path.parent] + folders
                          if (folder / f"{use.cell}.mag").is_file()), None)
            if found is None:
                report.missing[use.cell] += 1
            else:
                waiting.append(found)
    if not cells:
        return gdstk.Library(unit=1e-6, precision=1e-9), report
    first = cells[paths[0].stem]
    if techFile is None:
        techFile = mtech.findTech(first.tech, folders)
        if techFile is None:
            raise FileNotFoundError(
                f"The technology file {first.tech}.tech was not found. It comes with the kit, "
                "in its libs.tech folder.")
    tech = mtech.readTech(techFile)
    style = tech.outputStyle(styleName)
    placed = {use.cell for cell in cells.values() for use in cell.uses}
    made = gdstk.Library(unit=1e-6, precision=1e-9)
    built: dict = {}
    extents: dict = {}

    def extent(cell: MagCell, unit: float):
        if cell.name in extents:
            return extents[cell.name]
        boxes = [box for rects in cell.paint.values() for box in rects]
        boxes += [box[:4] for rects in cell.slanted.values() for box in rects]
        found = [min(b[0] for b in boxes) * unit, min(b[1] for b in boxes) * unit,
                 max(b[2] for b in boxes) * unit, max(b[3] for b in boxes) * unit] \
            if boxes else None
        for use in cell.uses:
            child = cells.get(use.cell)
            if child is None:
                continue
            inner = extent(child, style.scale * child.scale[0] / child.scale[1])
            if inner is None:
                continue
            for origin in _origins(use):
                a, b, c, d, e, f = use.transform
                xs, ys = [], []
                for x, y in ((inner[0], inner[1]), (inner[2], inner[3]),
                             (inner[0], inner[3]), (inner[2], inner[1])):
                    x, y = x + origin[0] * unit, y + origin[1] * unit
                    xs.append(a * x + b * y + c * unit)
                    ys.append(d * x + e * y + f * unit)
                box = [min(xs), min(ys), max(xs), max(ys)]
                found = box if found is None else [min(found[0], box[0]), min(found[1], box[1]),
                                                   max(found[2], box[2]), max(found[3], box[3])]
        extents[cell.name] = found
        return found

    for name in sorted(cells):
        cell = cells[name]
        unit = style.scale * cell.scale[0] / cell.scale[1]  # nanometers in a file unit
        paint = {layer: [gdstk.rectangle((l * unit, b * unit), (r * unit, t * unit))
                         for l, b, r, t in rects]
                 for layer, rects in cell.paint.items()}
        for layer, rects in cell.slanted.items():
            paint.setdefault(layer, []).extend(
                gdstk.Polygon([(x * unit, y * unit) for x, y in _triangle(*rect)])
                for rect in rects)
        labels = [(label.layer, tuple(v * unit for v in label.box), label.text,
                   label.port is not None, label.size * unit / 8 if label.size else 0)
                  for label in cell.labels]
        result = mtech.masks(tech, style, paint, labels, cell.properties, unit,
                             top=name not in placed, extent=extent(cell, unit))
        report.notes.update(result.notes)
        if cell.slanted:
            report.notes["cells with slanted shapes: layers that are grown from them "
                         "may differ a little at the slanted edges"] += 1
        target = cellOf(name, result)
        built[name] = target
        made.add(target)
        report.cells.append(name)
    report.notes.update(tech.notes)
    for name, cell in cells.items():
        unit = style.scale * cell.scale[0] / cell.scale[1] / 1000
        for use in cell.uses:
            if use.cell not in built:
                continue
            a, b, c, d, e, f = use.transform
            mirrored = a * e - b * d < 0
            angle = math.atan2(d, a)
            for ox, oy in _origins(use):
                at = ((a * ox + b * oy + c) * unit, (d * ox + e * oy + f) * unit)
                built[name].add(gdstk.Reference(built[use.cell], at, rotation=angle,
                                                x_reflection=mirrored))
    if any(cell.uses for cell in cells.values()):
        report.notes["cells that place others: masks are worked out cell by cell, "
                     "so shapes that only meet across a cell's edge are not joined"] += \
            sum(1 for cell in cells.values() if cell.uses)
    return made, report


def cellOf(name: str, result: mtech.Masks) -> gdstk.Cell:
    """A layout cell, in microns, from the masks worked out for it."""
    target = gdstk.Cell(name)
    for (layer, datatype), polygons in sorted(result.shapes.items()):
        for polygon in polygons:
            target.add(gdstk.Polygon([(x / 1000, y / 1000) for x, y in polygon.points],
                                     layer=layer, datatype=datatype))
    for layer, datatype, text, x, y, height in result.texts:
        # the editor's plain labels carry no size: they get the kits' usual small one
        target.add(gdstk.Label(text, (x / 1000, y / 1000), layer=layer, texttype=datatype,
                               magnification=(height / 1000) or 0.125))
    return target


def _origins(use: Use) -> list:
    """Where each copy of a placed cell starts, before its transform."""
    if use.array is None:
        return [(0, 0)]
    xlo, xhi, xsep, ylo, yhi, ysep = use.array
    return [(column * xsep, row * ysep)
            for row in range(abs(yhi - ylo) + 1) for column in range(abs(xhi - xlo) + 1)]
