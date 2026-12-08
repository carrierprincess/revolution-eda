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
"""Writes layouts as Magic layout files (``.mag``).

Mask shapes are turned back into that editor's own layers by the kit's
technology file (``magicTech.drawn``), then written one file per cell:
rectangles by layer, labels with their ports, and the cells placed.

No Qt here: a layout library in, files out.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import gdstk

import revoedaEditor.fileio.magicTech as mtech


@dataclass
class Report:
    files: list = field(default_factory=list)
    notes: Counter = field(default_factory=Counter)

    def lines(self) -> list:
        return [f"{len(self.files)} file(s) written"] + \
            [f"{note}: {count}" for note, count in sorted(self.notes.items())]


def _square(polygon) -> bool:
    points = polygon.points
    return all(abs(x0 - x1) < 1e-6 or abs(y0 - y1) < 1e-6
               for (x0, y0), (x1, y1) in zip(points, list(points[1:]) + [points[0]]))


def cellText(name: str, techName: str, result: mtech.Drawn, uses: list, unit: float,
             notes: Counter, properties: dict | None = None) -> str:
    """One cell's file. ``unit`` is nanometers in a file unit; ``uses`` are
    ``(cell, instance name, (a, b, c, d, e, f), box)`` in file units;
    ``properties`` are written as they are."""
    def whole(value: float) -> int:
        return int(round(value / unit))

    lines = ["magic", f"tech {techName}", "magscale 1 2", "timestamp 0"]
    for kind, region in result.paint.items():
        straight = [polygon for polygon in region if _square(polygon)]
        if len(straight) != len(region):
            notes["slanted shapes: left out"] += len(region) - len(straight)
        rows = sorted(mtech.strips(straight), key=lambda box: (box[0], -box[1]))
        if not rows:
            continue
        lines.append(f"<< {kind} >>")
        lines += [f"rect {whole(a)} {whole(b)} {whole(c)} {whole(d)}" for a, b, c, d in rows]
    for cell, instance, transform, box in uses:
        lines.append(f"use {cell}  {instance}")
        lines.append("timestamp 0")
        lines.append("transform " + " ".join(str(value) for value in transform))
        lines.append("box " + " ".join(str(value) for value in box))
    if result.labels:
        lines.append("<< labels >>")
        ports = {}
        for kind, _box, text, isPort, _height in sorted(result.labels, key=lambda l: l[2]):
            if isPort:
                ports.setdefault(text, len(ports) + 1)
        for kind, box, text, isPort, height in result.labels:
            where = " ".join(str(whole(value)) for value in box)
            if height:
                size = max(1, int(round(height * 8 / unit)))
                lines.append(f"flabel {kind} s {where} 0 FreeSans {size} 0 0 0 {text}")
            else:
                lines.append(f"rlabel {kind} s {where} 0 {text}")
            if isPort:
                lines.append(f"port {ports[text]} nsew")
    properties = dict(properties or {})
    if result.boundary:
        properties["FIXED_BBOX"] = " ".join(str(whole(v)) for v in result.boundary)
    if properties:
        lines.append("<< properties >>")
        lines += [f"string {key} {value}" for key, value in sorted(properties.items())]
    lines.append("<< end >>")
    return "\n".join(lines) + "\n"


def hints(tech: mtech.Tech, result: mtech.Drawn, shapes: dict, unit: float) -> dict:
    """Mask shapes the drawn layers do not account for, as cell properties.

    Implants and marker layers are worked out from the drawn layers when a
    file is read, and come out as the least the rules ask for. Where the
    layout has more than that, the extra is recorded as a hint that the
    technology's rules add back.
    """
    style = tech.outputStyle()
    wanted = {}  # hint name -> mask layer numbers
    for block in style.blocks:
        for word, rest in block.steps:
            if word == "mask-hints" and block.numbers and rest:
                wanted[rest[0]] = block.numbers
    if not wanted:
        return {}
    properties = {}
    if result.boundary:
        properties["FIXED_BBOX"] = " ".join(str(int(round(v / unit))) for v in result.boundary)
    made = mtech.masks(tech, style, result.paint, [], properties, unit)
    found = {}
    for name, numbers in wanted.items():
        if numbers not in shapes:
            continue
        extra = gdstk.boolean(shapes[numbers], made.shapes.get(numbers, []), "not")
        rows = mtech.strips([polygon for polygon in extra if _square(polygon)])
        if rows:
            found["MASKHINTS_" + name] = " ".join(
                str(int(round(value / unit))) for row in sorted(rows) for value in row)
    return found


def write(library: gdstk.Library, folder, techFile, styleName: str = "",
          names: dict | None = None) -> Report:
    """Write every cell of a layout library as ``<cell>.mag`` in a folder.

    ``names`` renames cells on the way out (library cell name to file name).
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tech = mtech.readTech(techFile)
    style = tech.inputStyle(styleName)
    report = Report()
    names = names or {}
    scale = library.unit / 1e-9  # nanometers in a library unit
    unit = style.scale / 2  # nanometers in a file unit
    extents = {}
    for cell in library.cells:
        box = cell.bounding_box()
        extents[cell.name] = [0, 0, 0, 0] if box is None else [
            math.floor(box[0][0] * scale / unit), math.floor(box[0][1] * scale / unit),
            math.ceil(box[1][0] * scale / unit), math.ceil(box[1][1] * scale / unit)]
    for cell in library.cells:
        shapes: dict = {}
        for polygon in cell.polygons:
            shapes.setdefault((polygon.layer, polygon.datatype), []).append(
                gdstk.Polygon([(x * scale, y * scale) for x, y in polygon.points]))
        for path in cell.paths:
            for polygon in path.to_polygons():
                shapes.setdefault((polygon.layer, polygon.datatype), []).append(
                    gdstk.Polygon([(x * scale, y * scale) for x, y in polygon.points]))
        texts = [(label.layer, label.texttype, label.text, label.origin[0] * scale,
                  label.origin[1] * scale, label.magnification * 1000)
                 for label in cell.labels]
        result = mtech.drawn(tech, style, shapes, texts)
        report.notes.update(result.notes)
        uses, counts = [], Counter()
        for reference in cell.references:
            child = reference.cell.name if hasattr(reference.cell, "name") else str(reference.cell)
            turn = round(math.degrees(reference.rotation) / 90)
            if abs(math.degrees(reference.rotation) - turn * 90) > 1e-6 \
                    or abs(reference.magnification - 1) > 1e-9:
                report.notes["placement turned off the square or scaled: left out"] += 1
                continue
            cos, sin = [(1, 0), (0, 1), (-1, 0), (0, -1)][turn % 4]
            a, b, d, e = (cos, sin, sin, -cos) if reference.x_reflection else (cos, -sin, sin, cos)
            origins = [reference.origin]
            if reference.repetition is not None and reference.repetition.size:
                origins = [(reference.origin[0] + dx, reference.origin[1] + dy)
                           for dx, dy in reference.repetition.offsets]
            for x, y in origins:
                counts[child] += 1
                uses.append((names.get(child, child), f"{names.get(child, child)}_{counts[child] - 1}",
                             (a, b, int(round(x * scale / unit)), d, e, int(round(y * scale / unit))),
                             extents.get(child, [0, 0, 0, 0])))
        name = names.get(cell.name, cell.name)
        path = folder / f"{name}.mag"
        path.write_text(cellText(name, tech.name, result, uses, unit, report.notes,
                                 hints(tech, result, shapes, unit)))
        report.files.append(path)
    report.notes.update(tech.notes)
    if any(cell.references for cell in library.cells):
        report.notes["cells that place others: layers are worked out cell by cell"] += \
            sum(1 for cell in library.cells if cell.references)
    return report
