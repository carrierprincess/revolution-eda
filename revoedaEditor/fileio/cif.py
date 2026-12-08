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
"""Reads and writes CIF layouts.

CIF is plain text: numbered cells, each a list of boxes, polygons and wires
on named layers, with calls that place other cells. The layer names are the
kit's own, so the kit's technology file is what ties them to mask layers
(``magicTech``).

No Qt here: text and a layout library.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import gdstk

import revoedaEditor.fileio.magicTech as mtech


@dataclass
class Report:
    cells: list = field(default_factory=list)
    notes: Counter = field(default_factory=Counter)

    def lines(self) -> list:
        return [f"{len(self.cells)} cell(s)"] + \
            [f"{note}: {count}" for note, count in sorted(self.notes.items())]


def layerNumbers(tech: mtech.Tech) -> dict:
    """CIF layer name -> stream layer and datatype, from the technology's
    reading rules first and its writing rules after."""
    found = {}
    for style in (tech.inputStyle(), tech.outputStyle()):
        for word, rest in style.lines:
            if word in ("calma", "gds") and len(rest) >= 3 \
                    and rest[1].isdigit() and rest[2].isdigit():
                found.setdefault(rest[0], (int(rest[1]), int(rest[2])))
        for block in style.blocks:
            if block.numbers is not None and not block.temporary:
                found.setdefault(block.name, block.numbers)
    return found


def layerNames(tech: mtech.Tech) -> dict:
    """Stream layer and datatype -> CIF layer name, by the technology's
    writing rules."""
    found = {}
    for block in tech.outputStyle().blocks:
        if block.numbers is not None and not block.temporary:
            found.setdefault(block.numbers, block.name)
    return found


def _commands(text: str) -> list:
    """The commands of a file, comments dropped. Comments are in round
    brackets and may hold others."""
    plain, depth = [], 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        elif not depth:
            plain.append(char)
    return [command.strip() for command in "".join(plain).split(";") if command.strip()]


def _numbers(text: str) -> list:
    return [int(word) for word in re.findall(r"-?\d+", text)]


def read(text: str, techFile, name: str = "top"):
    """A CIF file as a layout library in microns, and a report. ``name`` is
    given to shapes that are in no cell of their own."""
    tech = mtech.readTech(techFile)
    numbers = layerNumbers(tech)
    report = Report()
    library = gdstk.Library(unit=1e-6, precision=1e-9)
    cells: dict = {}  # number -> Cell
    calls = []  # (cell, number called, matrix, instance name)
    loose = gdstk.Cell(name)
    current, scale, layer, instance = loose, 0.01, None, ""
    for command in _commands(text):
        if command.startswith("DS"):
            values = _numbers(command)
            number = values[0]
            a, b = (values[1], values[2]) if len(values) >= 3 else (1, 1)
            scale = 0.01 * a / b  # microns in one of the cell's units
            current = cells.setdefault(number, gdstk.Cell(f"cell_{number}"))
            layer = None
        elif command.startswith("DF"):
            current, scale, layer = loose, 0.01, None
        elif command.startswith("91"):
            instance = command[2:].strip()
        elif command.startswith("94") or command.startswith("95"):
            words = command[2:].split()
            area = command.startswith("95")
            needed = 5 if area else 3
            if len(words) < needed:
                continue
            x, y = (int(words[needed - 2]), int(words[needed - 1]))
            key = numbers.get(words[needed]) if len(words) > needed else None
            if key is None:
                report.notes["text on no layer, or on one the technology does not have: left out"] += 1
                continue
            current.add(gdstk.Label(words[0], (x * scale, y * scale), layer=key[0],
                                    texttype=key[1], magnification=0.125))
        elif command[0] == "9":
            words = command[1:].split()
            if words and current is not loose:
                current.name = words[0]
        elif command[0] == "L":
            word = command[1:].strip()
            layer = numbers.get(word)
            if layer is None:
                report.notes[f"layer the technology does not have: {word}"] += 1
        elif command[0] == "B":
            values = _numbers(command)
            if layer is None or len(values) < 4:
                continue
            length, width, x, y = values[:4]
            if len(values) >= 6 and values[4] == 0 and values[5] != 0:  # turned upright
                length, width = width, length
            elif len(values) >= 6 and values[4] != 0 and values[5] != 0:
                report.notes["slanted box: left out"] += 1
                continue
            current.add(gdstk.rectangle(((x - length / 2) * scale, (y - width / 2) * scale),
                                        ((x + length / 2) * scale, (y + width / 2) * scale),
                                        layer=layer[0], datatype=layer[1]))
        elif command[0] == "P":
            values = _numbers(command)
            if layer is None or len(values) < 6:
                continue
            current.add(gdstk.Polygon([(x * scale, y * scale)
                                       for x, y in zip(values[0::2], values[1::2])],
                                      layer=layer[0], datatype=layer[1]))
        elif command[0] == "W":
            values = _numbers(command)
            if layer is None or len(values) < 5:
                continue
            points = [(x * scale, y * scale) for x, y in zip(values[1::2], values[2::2])]
            path = gdstk.FlexPath(points, values[0] * scale, ends="extended",
                                  layer=layer[0], datatype=layer[1])
            current.add(*path.to_polygons())
        elif command[0] == "R":
            values = _numbers(command)
            if layer is None or len(values) < 3:
                continue
            current.add(gdstk.ellipse((values[1] * scale, values[2] * scale),
                                      values[0] * scale / 2, layer=layer[0], datatype=layer[1]))
        elif command[0] == "C":
            words = command[1:].replace(",", " ").split()
            if not words:
                continue
            matrix = (1, 0, 0, 0, 1, 0)  # x' = a x + b y + c, y' = d x + e y + f
            at = 1
            while at < len(words):
                word = words[at]
                if word == "MX":
                    step, at = (-1, 0, 0, 0, 1, 0), at + 1
                elif word == "MY":
                    step, at = (1, 0, 0, 0, -1, 0), at + 1
                elif word == "T" and at + 2 < len(words):
                    step = (1, 0, int(words[at + 1]) * scale, 0, 1, int(words[at + 2]) * scale)
                    at += 3
                elif word == "R" and at + 2 < len(words):
                    x, y = int(words[at + 1]), int(words[at + 2])
                    size = math.hypot(x, y) or 1
                    step = (x / size, -y / size, 0, y / size, x / size, 0)
                    at += 3
                else:
                    at += 1
                    continue
                a, b, c, d, e, f = matrix
                sa, sb, sc, sd, se, sf = step
                matrix = (sa * a + sb * d, sa * b + sb * e, sa * c + sb * f + sc,
                          sd * a + se * d, sd * b + se * e, sd * c + se * f + sf)
            if current is not loose or len(words) > 1:
                calls.append((current, int(words[0]), matrix, instance))
            instance = ""
        elif command[0] == "E":
            break
    for parent, number, (a, b, c, d, e, f), instance in calls:
        child = cells.get(number)
        if child is None:
            report.notes["call to a cell the file does not define: left out"] += 1
            continue
        mirrored = a * e - b * d < 0
        # a mirrored placement is flipped top to bottom first, then turned
        angle = math.atan2(d, a)
        reference = gdstk.Reference(child, (c, f), rotation=angle, x_reflection=mirrored)
        if instance:
            reference.set_gds_property(61, instance)
        parent.add(reference)
    used = set()
    for number in sorted(cells):
        cell = cells[number]
        while cell.name in used:  # two cells may not share a name
            cell.name += "_"
        used.add(cell.name)
        library.add(cell)
        report.cells.append(cell.name)
    if loose.polygons or loose.labels or loose.references:
        library.add(loose)
        report.cells.append(loose.name)
    report.notes.update(tech.notes)
    return library, report


def _isBox(points) -> bool:
    if len(points) != 4:
        return False
    xs = {round(x, 6) for x, _y in points}
    ys = {round(y, 6) for _x, y in points}
    return len(xs) == 2 and len(ys) == 2


def write(library: gdstk.Library, techFile, names: dict | None = None):
    """A layout library as CIF text, and a report. Coordinates are written in
    half nanometers, so the middle of any box is a whole number."""
    tech = mtech.readTech(techFile)
    layerName = layerNames(tech)
    report = Report()
    names = names or {}
    per = library.unit / 0.5e-9  # file units in a library unit

    def whole(value: float) -> int:
        return int(round(value * per))

    number = {cell.name: index + 1 for index, cell in enumerate(library.cells)}
    lines = ["( layout written as CIF; lengths in half nanometers );"]
    for cell in library.cells:
        lines.append(f"DS {number[cell.name]} 1 20;")
        lines.append(f"9 {names.get(cell.name, cell.name)};")
        shapes: dict = {}
        for polygon in list(cell.polygons) + [p for path in cell.paths for p in path.to_polygons()]:
            shapes.setdefault((polygon.layer, polygon.datatype), []).append(polygon)
        for key in sorted(shapes):
            if key not in layerName:
                report.notes[f"layer the technology has no CIF name for: {key[0]}/{key[1]}"] += 1
                continue
            lines.append(f"L {layerName[key]};")
            for polygon in shapes[key]:
                points = polygon.points
                if _isBox(points):
                    (x0, y0), (x1, y1) = polygon.bounding_box()
                    left, bottom, right, top = whole(x0), whole(y0), whole(x1), whole(y1)
                    if (left + right) % 2 or (bottom + top) % 2:  # no whole middle: as a polygon
                        lines.append(f"    P {left} {bottom} {right} {bottom} {right} {top} {left} {top};")
                    else:
                        lines.append(f"    B {right - left} {top - bottom} "
                                     f"{(left + right) // 2} {(bottom + top) // 2};")
                else:
                    lines.append("    P " + " ".join(f"{whole(x)} {whole(y)}" for x, y in points) + ";")
        for reference in cell.references:
            child = reference.cell.name if isinstance(reference.cell, gdstk.Cell) else str(reference.cell)
            if child not in number:
                report.notes["placed cell that is not in the library: left out"] += 1
                continue
            angle = reference.rotation or 0.0
            x, y = round(math.cos(angle), 9), round(math.sin(angle), 9)
            turn = ""
            if abs(x - round(x)) < 1e-9 and abs(y - round(y)) < 1e-9:
                if (round(x), round(y)) != (1, 0):
                    turn = f" R {round(x)} {round(y)}"
            else:
                turn = f" R {round(x * 1000000)} {round(y * 1000000)}"
            origins = [reference.origin]
            if reference.repetition is not None and reference.repetition.size > 1:
                origins = [(reference.origin[0] + dx, reference.origin[1] + dy)
                           for dx, dy in reference.repetition.offsets]
            given = (reference.get_gds_property(61) or "").rstrip("\x00 ") if len(origins) == 1 else ""
            for ox, oy in origins:
                if given:
                    lines.append(f"91 {given};")
                lines.append(f"C {number[child]}" + (" MY" if reference.x_reflection else "")
                             + turn + f" T {whole(ox)} {whole(oy)};")
        for label in cell.labels:
            key = (label.layer, label.texttype)
            if key not in layerName:
                report.notes[f"layer the technology has no CIF name for: {key[0]}/{key[1]}"] += 1
                continue
            text = re.sub(r"[\s;()]", "_", label.text)
            lines.append(f"94 {text} {whole(label.origin[0])} {whole(label.origin[1])} "
                         f"{layerName[key]};")
        lines.append("DF;")
        report.cells.append(names.get(cell.name, cell.name))
    for cell in library.top_level():
        lines.append(f"C {number[cell.name]};")
    lines.append("End")
    report.notes.update(tech.notes)
    return "\n".join(lines) + "\n", report
