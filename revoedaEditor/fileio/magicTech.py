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
"""Technology files of the Magic layout editor, and the mask layers they describe.

A kit that supports that editor ships a ``.tech`` file. A layout drawn there
is made of the editor's own layers ("ndiff", "polycont", "viali"), which are
not mask layers: one contact layer stands for the cut and both conductors,
and implants and wells are implied. The technology file holds the rules that
turn those layers into masks. This module reads the file and carries the
rules out, so a ``.mag`` layout can be brought in as ordinary mask geometry.

No Qt here: files in, polygons out. Distances are nanometers throughout.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import gdstk


# ---------------------------------------------------------------------------
# the file

@dataclass
class Block:
    """One ``layer`` or ``templayer`` of a style: what it starts from and
    the steps applied to it."""
    name: str
    temporary: bool
    start: str = ""
    steps: list = field(default_factory=list)  # (word, [arguments])
    numbers: tuple | None = None  # stream layer and datatype


@dataclass
class Style:
    name: str
    scale: float = 10.0  # nanometers in one of the editor's own units
    gridLimit: int = 0
    blocks: list = field(default_factory=list)
    lines: list = field(default_factory=list)  # every (word, [arguments]), as read

    @property
    def unit(self) -> int:
        """Nanometers in the unit the rules are worked in: the largest that
        every distance in the style is a whole number of. The grid limit
        counts in this unit."""
        found = 10
        for word, rest in self.lines:
            numbers = []
            if word in ("grow", "shrink", "grow-min", "bridge", "close"):
                numbers = rest[:2]
            elif word == "bloat-or":
                numbers = rest[2::2]
            elif word in ("squares", "squares-grid"):
                numbers = rest[:1] + [str(int(float(v)) >> 1) for v in rest[1:3]] + rest[3:5]
            elif word == "slots":
                numbers = rest[:7]
            for number in numbers:
                try:
                    found = math.gcd(found, abs(int(float(number))))
                except ValueError:
                    pass
        return found or 1


@dataclass
class Tech:
    name: str = ""
    path: Path | None = None
    planes: dict = field(default_factory=dict)  # any plane name -> its first name
    types: dict = field(default_factory=dict)  # any type name -> its first name
    planeOf: dict = field(default_factory=dict)  # type -> plane
    contacts: dict = field(default_factory=dict)  # contact type -> the types it joins
    aliases: dict = field(default_factory=dict)
    painting: dict = field(default_factory=dict)  # (layer there, layer painted) -> what results
    lefLayers: dict = field(default_factory=dict)  # LEF/DEF layer name -> drawn layer
    lefObstructions: dict = field(default_factory=dict)  # the same, for blockages
    output: dict = field(default_factory=dict)  # style name -> Style
    input: dict = field(default_factory=dict)
    notes: Counter = field(default_factory=Counter)

    def expand(self, listed: str) -> set:
        """The types a comma-separated list names. ``*name`` is the type and
        every contact that joins it; an alias stands for its own list."""
        found = set()
        for word in listed.split(","):
            word = word.strip()
            if not word:
                continue
            word = word.split("/")[0]
            wide = word.startswith("*")
            word = word.lstrip("*")
            if not word:
                found |= set(self.planeOf)
                continue
            if word in self.aliases and word not in self.types:
                found |= self.expand(self.aliases[word])
                continue
            kind = self.types.get(word)
            if kind is None:
                self.notes[f"layer name not known: {word}"] += 1
                continue
            found.add(kind)
            if wide:
                found |= {contact for contact, joined in self.contacts.items()
                          if kind in joined}
        return found

    def planesOf(self, kind: str) -> set:
        """The planes a layer lives on: its own, and for a contact those of
        the layers it joins."""
        return {self.planeOf.get(kind)} | {self.planeOf.get(other)
                                           for other in self.contacts.get(kind, ())}

    def painted(self, there: str, new: str) -> str:
        """What is left where one layer is painted over another on a plane
        they share."""
        result = self.painting.get((there, new))
        if result:
            return result
        if new in self.contacts.get(there, ()):  # a contact keeps its own conductors
            return there
        if there in self.contacts and new in self.contacts \
                and not self.planesOf(there) <= self.planesOf(new) \
                and not self.planesOf(new) <= self.planesOf(there):
            return ""  # contacts between different pairs of planes stack
        return new

    def outputStyle(self, name: str = "") -> Style:
        if name:
            return self.output[name]
        return next(iter(self.output.values()))

    def inputStyle(self, name: str = "") -> Style:
        if name:
            return self.input[name]
        return next(iter(self.input.values()))


def _lines(path: Path, seen: set):
    """The file's lines with comments dropped, continuations joined and
    ``include`` followed."""
    seen.add(path.resolve())
    held = ""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = held + raw
        if line.rstrip().endswith("\\"):
            held = line.rstrip()[:-1] + " "
            continue
        held = ""
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        words = line.split()
        if words[0] == "include" and len(words) == 2:
            other = path.parent / words[1].strip('"')
            for candidate in (other, other.with_name(other.name + ".tech")):
                if candidate.is_file() and candidate.resolve() not in seen:
                    yield from _lines(candidate, seen)
                    break
            continue
        yield words


def _variant(words: list, wanted: str) -> bool:
    """Whether a ``variants`` list takes in the wanted variant."""
    listed = "".join(words)
    if listed == "*":
        return True
    return wanted in [part.strip("()") for part in listed.split(",")]


def _styles(lines: list, into: dict, variant: str = "") -> None:
    style, active = None, True
    for words in lines:
        word, rest = words[0], words[1:]
        if word == "style":
            style = Style(rest[0])
            into[style.name] = style
            active = True
            continue
        if style is None:
            continue
        if word == "variants":
            active = _variant(rest, variant)
            continue
        if not active:
            continue
        style.lines.append((word, rest))
        if word == "scalefactor":
            style.scale = float(rest[0])
            if "nanometers" not in rest and "angstroms" not in rest:
                style.scale *= 10.0  # centimicrons
            elif "angstroms" in rest:
                style.scale /= 10.0
        elif word == "gridlimit":
            style.gridLimit = int(float(rest[0]))
        elif word in ("layer", "templayer"):
            style.blocks.append(Block(rest[0] if rest else "", word == "templayer",
                                      rest[1] if len(rest) > 1 else ""))
        elif style.blocks:
            if word == "calma" and len(rest) >= 2 and rest[0].lstrip("-").isdigit():
                style.blocks[-1].numbers = (int(rest[0]), int(rest[1]))
            else:
                style.blocks[-1].steps.append((word, rest))


def readTech(path) -> Tech:
    path = Path(path)
    tech = Tech(path=path)
    sections: dict = {}
    section = None
    for words in _lines(path, set()):
        if section is None:
            if len(words) == 1:
                section = words[0]
                sections.setdefault(section, [])
            continue
        if words == ["end"]:
            section = None
            continue
        sections[section].append(words)
    for words in sections.get("tech", []):
        if words[0] != "format":
            tech.name = words[0]
    for words in sections.get("planes", []):
        names = words[0].split(",")
        for name in names:
            tech.planes[name] = names[0]
    for words in sections.get("types", []):
        if len(words) < 2:
            continue
        names = words[1].split(",")
        for name in names:
            tech.types[name] = names[0]
        tech.planeOf[names[0]] = tech.planes.get(words[0].lstrip("-"), words[0].lstrip("-"))
    for words in sections.get("aliases", []):
        if len(words) >= 2:
            tech.aliases[words[0]] = "".join(words[1:])
    for words in sections.get("contact", []):
        if len(words) >= 3 and words[0] in tech.types:
            tech.contacts[tech.types[words[0]]] = {
                tech.types[name] for name in words[1:] if name in tech.types}
    for words in sections.get("compose", []):
        if words[0] == "paint" and len(words) >= 4:
            # painting one layer over another can leave several, one to a plane
            there, new = tech.types.get(words[1]), tech.types.get(words[2])
            left = tuple(tech.types.get(name) for name in words[3].split(","))
            if there and new and None not in left:
                tech.painting[(there, new)] = left if len(left) > 1 else left[0]
            continue
        names = [tech.types.get(name) for name in words[1:4]]
        if len(names) < 3 or None in names:
            continue
        if words[0] == "compose":  # either painted over the other gives the first
            tech.painting[(names[1], names[2])] = names[0]
            tech.painting[(names[2], names[1])] = names[0]
    for words in sections.get("lef", []):
        kind = tech.types.get(words[1]) if len(words) > 1 else None
        if kind is None:
            continue
        # the names the place-and-route files use come first; the drawn
        # layer's own name is understood too
        if words[0] in ("obs", "obstruction"):
            for name in words[2:]:
                tech.lefObstructions.setdefault(name, kind)
        else:
            for name in words[2:] + words[1:2]:
                tech.lefLayers.setdefault(name, kind)
    _styles(sections.get("cifoutput", []), tech.output)
    _styles(sections.get("cifinput", []), tech.input)
    return tech


def kitFolders() -> list:
    """Folders where kits are usually installed, the ones that exist."""
    found = []
    for name in ("PDK_ROOT", "PDKPATH"):
        if os.environ.get(name):
            found.append(Path(os.environ[name]))
    home = Path.home()
    found += [home / ".ciel", home / ".volare", home / "pdk", home / "pdks",
              Path("/usr/local/share/pdk"), Path("/usr/share/pdk"), Path("/foss/pdks")]
    return [folder for folder in found if folder.is_dir()]


def techFiles() -> list:
    """Every technology file in the kits installed in the usual places."""
    found = []
    for folder in kitFolders():
        for kit in sorted(folder.iterdir()) if folder.is_dir() else []:
            candidate = kit / "libs.tech" / "magic" / f"{kit.name}.tech"
            if candidate.is_file() and candidate.resolve() not in [f.resolve() for f in found]:
                found.append(candidate)
    return found


def findTech(name: str, folders=()) -> Path | None:
    """The technology file of a kit, looked for by the name a layout gives."""
    for folder in list(folders) + kitFolders():
        folder = Path(folder)
        for candidate in (folder / f"{name}.tech",
                          folder / "libs.tech" / "magic" / f"{name}.tech",
                          folder / name / "libs.tech" / "magic" / f"{name}.tech"):
            if candidate.is_file():
                return candidate
    return None


# ---------------------------------------------------------------------------
# geometry: a region is a list of polygons that do not overlap

def _merged(region: list) -> list:
    return gdstk.boolean(region, [], "or") if region else []


def _both(first: list, second: list) -> list:
    if not first:
        return _merged(second)
    if not second:
        return first
    return gdstk.boolean(first, second, "or")


def _common(first: list, second: list) -> list:
    if not first or not second:
        return []
    return gdstk.boolean(first, second, "and")


def _less(first: list, second: list) -> list:
    if not first or not second:
        return first
    return gdstk.boolean(first, second, "not")


def _grown(region: list, distance: float) -> list:
    """Every edge moved out by a distance (in, when negative), corners square."""
    if not region or not distance:
        return region
    return _merged(gdstk.offset(region, distance, join="miter", tolerance=4, use_union=True))


def _box(left, bottom, right, top):
    return gdstk.rectangle((left, bottom), (right, top))


def _bounds(region: list):
    if not region:
        return None
    boxes = [polygon.bounding_box() for polygon in region]
    return (min(b[0][0] for b in boxes), min(b[0][1] for b in boxes),
            max(b[1][0] for b in boxes), max(b[1][1] for b in boxes))


def strips(region: list) -> list:
    """A region of square-cornered shapes as rectangles: each as wide as it
    can be, then as tall as it can be. ``(left, bottom, right, top)``."""
    edges = []  # upright edges: x, low, high
    levels = set()
    for polygon in region:
        points = [(round(x), round(y)) for x, y in polygon.points]
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            levels.add(y0)
            if x0 == x1 and y0 != y1:
                edges.append((x0, min(y0, y1), max(y0, y1)))
    levels = sorted(levels)
    made, running = [], {}
    for low, high in zip(levels, levels[1:]):
        crossing = sorted(x for x, e0, e1 in edges if e0 <= low and e1 >= high)
        spans = set()
        for left, right in zip(crossing[0::2], crossing[1::2]):
            if right > left:
                spans.add((left, right))
        joined = []  # spans that share an end become one
        for left, right in sorted(spans):
            if joined and joined[-1][1] == left:
                joined[-1] = (joined[-1][0], right)
            else:
                joined.append((left, right))
        joined = set(joined)
        for span in list(running):
            if span not in joined:
                made.append((span[0], running.pop(span), span[1], low))
        for span in joined:
            running.setdefault(span, low)
    for span, start in running.items():
        made.append((span[0], start, span[1], levels[-1]))
    return made


def _holes(region: list) -> list:
    """The enclosed empty areas of a region, each as its own region."""
    bounds = _bounds(region)
    if bounds is None:
        return []
    frame = (bounds[0] - 10, bounds[1] - 10, bounds[2] + 10, bounds[3] + 10)
    found = []
    for piece in gdstk.boolean([_box(*frame)], region, "not"):
        (left, bottom), (right, top) = piece.bounding_box()
        if left > frame[0] and bottom > frame[1] and right < frame[2] and top < frame[3]:
            found.append(piece)
    return found


def _corners(region: list, inside: bool = False) -> list:
    """Corners of a square-cornered region: ``(x, y, east, north)`` where
    east and north are +1 or -1 for the side the corner points to. Outside
    corners point away from the shape; with ``inside``, the corners of the
    empty space are given instead, pointing away from the space."""
    points = sorted({(round(x), round(y)) for polygon in region for x, y in polygon.points})
    if not points:
        return []
    quarters = ((-1, -1), (1, -1), (-1, 1), (1, 1))
    probes = [(x + dx * 0.5, y + dy * 0.5) for x, y in points for dx, dy in quarters]
    filled = gdstk.inside(probes, region)
    found = []
    for at, (x, y) in enumerate(points):
        around = [bool(value) != inside for value in filled[4 * at:4 * at + 4]]
        if sum(around) == 1:
            dx, dy = quarters[around.index(True)]
            found.append((x, y, -dx, -dy))
        elif sum(around) == 2 and around[0] == around[3]:  # two shapes meeting at a point
            found += [(x, y, -dx, -dy) for (dx, dy), full in zip(quarters, around) if full]
    return found


def _whole(value: float, by: int) -> int:
    """Division that drops the remainder toward zero."""
    value = int(value)
    quotient = abs(value) // abs(by)
    return quotient if (value >= 0) == (by > 0) else -quotient


def _snapped(value: int, grid: int) -> int:
    if grid > 1:
        value -= value - _whole(value, grid) * grid
    return value


def _fit(low: int, high: int, border: int, size: int, gap: int, grid: int):
    """Cuts of one size along one axis of an area: how many, and where the
    first one starts, centered and on the grid."""
    pitch = size + gap
    count = _whole(high - low + gap - 2 * border, pitch)
    if count <= 0:
        return 0, 0
    start = _whole(high + low + gap - count * pitch, 2)
    return count, _snapped(start, grid)


def _cuts(region: list, across: tuple, up: tuple, grid: int) -> list:
    """Cuts filling each connected area; ``across`` and ``up`` are
    ``(border, size, gap)`` for the two axes."""
    made = []
    for area in region:
        (left, bottom), (right, top) = area.bounding_box()
        left, bottom, right, top = round(left), round(bottom), round(right), round(top)
        columns, x0 = _fit(left, right, *across, grid)
        rows, y0 = _fit(bottom, top, *up, grid)
        if not columns or not rows:
            continue
        plain = len(area.points) == 4
        for row in range(rows):
            for column in range(columns):
                x = x0 + column * (across[1] + across[2])
                y = y0 + row * (up[1] + up[2])
                x1, y1 = x + across[1], y + up[1]
                if not plain:
                    a, b = x - across[0] + 0.25, y - up[0] + 0.25
                    c, d = x1 + across[0] - 0.25, y1 + up[0] - 0.25
                    probes = [(a, b), (c, b), (a, d), (c, d), ((a + c) / 2, (b + d) / 2),
                              ((a + c) / 2, b), ((a + c) / 2, d), (a, (b + d) / 2),
                              (c, (b + d) / 2)]
                    if not all(gdstk.inside(probes, [area])):
                        continue
                made.append(_box(x, y, x1, y1))
    return made


class _Tiles:
    """A square-cornered region as rectangles (each as wide as it can be,
    then as tall), with whole-number corners, and a way to ask what is at
    a point or in a box. The rectangles are kept in a grid of buckets, so a
    question costs what is near it, not the whole region."""

    def __init__(self, boxes: list):
        self.boxes = boxes
        self.size = 1
        self.cells: dict = {}
        if not boxes:
            return
        wide = max(box[2] for box in boxes) - min(box[0] for box in boxes)
        high = max(box[3] for box in boxes) - min(box[1] for box in boxes)
        # about one rectangle to a bucket, were they spread evenly
        self.size = max(1, int(math.sqrt(max(1, wide) * max(1, high) / len(boxes))))
        size, cells = self.size, self.cells
        for at, (left, bottom, right, top) in enumerate(boxes):
            for column in range(left // size, (right - 1) // size + 1):
                for row in range(bottom // size, (top - 1) // size + 1):
                    cells.setdefault((column, row), []).append(at)

    def filled(self, x: float, y: float) -> bool:
        for at in self.cells.get((int(x // self.size), int(y // self.size)), ()):
            left, bottom, right, top = self.boxes[at]
            if left < x < right and bottom <= y < top:
                return True
        return False

    def over(self, left, bottom, right, top) -> list:
        """The places in the list of the rectangles that overlap a box, in order."""
        size, cells, boxes = self.size, self.cells, self.boxes
        found = set()
        for column in range(int(left // size), int((right - 1) // size) + 1):
            for row in range(int(bottom // size), int((top - 1) // size) + 1):
                for at in cells.get((column, row), ()):
                    box = boxes[at]
                    if box[0] < right and box[2] > left and box[1] < top and box[3] > bottom:
                        found.add(at)
        return sorted(found)

    def within(self, left, bottom, right, top) -> list:
        """The rectangles that overlap a box, from the top row down and left to right."""
        found = [self.boxes[at] for at in self.over(left, bottom, right, top)]
        return sorted(found, key=lambda box: (-box[3], box[0]))


def _widened(rule: int, space: bool, left: int, bottom: int, right: int, top: int,
             limit: int) -> tuple:
    """The patch that joins two corners: the box between them, grown so
    that the patch and both shapes it touches are nowhere thinner than
    ``rule``, measured straight or on the diagonal, and set on the grid."""
    overlap, flat = False, False
    if left > right:
        overlap, flat = True, not space
    if bottom > top:
        overlap, flat = True, space
    left, right = min(left, right), max(left, right)
    bottom, top = min(bottom, top), max(bottom, top)
    wide, high = right - left, top - bottom
    if not overlap:
        flat = wide > high

    def root(value: float) -> float:
        return math.sqrt(value) if value > 0 else 0.0

    def along(short: int, long: int) -> tuple:
        # ``short`` is the size across the gap, ``long`` the size along it
        near = math.ceil((rule - short) / 2)
        if overlap or space:
            rest = rule * rule - (short + near) ** 2
        else:
            rest = rule * rule - near * near
        far = math.ceil(root(rest) - long) if space and not overlap else math.ceil(root(rest))
        other = math.ceil((root(rule * rule - short * short) - long) / 2)
        return near, max(far, other)

    if flat:
        dx, dy = along(wide, high)
    else:
        dy, dx = along(high, wide)
    left, right, bottom, top = left - dx, right + dx, bottom - dy, top + dy
    if limit > 1:
        left -= left % limit
        bottom -= bottom % limit
        right += -right % limit
        top += -top % limit
    return left, bottom, right, top


def _bridged(region: list, reach: int, width: int, unit: int, limit: int) -> list:
    """Corners that come close diagonally are joined by a patch: two shapes
    with a thin diagonal gap between them, and two notches with a thin
    diagonal neck of the shape between them. ``reach`` is the spacing that
    must be kept and ``width`` the least width, both in nanometers."""
    if not region:
        return region
    reach, width = reach // unit, width // unit
    solid = _Tiles([tuple(round(v / unit) for v in box) for box in strips(region)])
    bounds = _bounds(region)
    pad = (reach + width + 2) * unit
    frame = _box(bounds[0] - pad, bounds[1] - pad, bounds[2] + pad, bounds[3] + pad)
    empty = _Tiles([tuple(round(v / unit) for v in box)
                    for box in strips(gdstk.boolean([frame], region, "not"))])
    patches = []
    for tiles, others, space in ((solid, solid, False), (empty, empty, True)):
        near, far = (width, reach) if not space else (reach, width)
        for tile in tiles.boxes:
            left, bottom, right, top = tile
            # upper right corner, facing another's lower left
            if solid.filled(right + .5, top - .5) == space \
                    and solid.filled(right - .5, top + .5) == space:
                box = (right - near, top - near, right + far, top + far)
                for other in others.within(*box):
                    if other == tile or other[0] <= box[0] or other[1] <= box[1]:
                        continue
                    if solid.filled(other[0] + .5, other[1] - .5) != space:
                        continue
                    patches.append(_widened(width, space, right, top, other[0], other[1], limit))
                    break
            # lower right corner, facing another's upper left
            below = (right - .5, bottom - .5) if space else (left + .5, bottom - .5)
            if solid.filled(right + .5, bottom + .5) == space \
                    and solid.filled(*below) == space:
                box = (right - near, bottom - far, right + far, bottom + near)
                for other in others.within(*box):
                    if other == tile or other[0] <= box[0] or other[3] >= box[3]:
                        continue
                    if solid.filled(other[0] + .5, other[3] + .5) != space \
                            or solid.filled(other[0] - .5, other[3] - .5) != space:
                        continue
                    patches.append(_widened(width, space, right, other[3], other[0], bottom,
                                            limit))
                    break
    if not patches:
        return region
    return _both(region, [_box(*(v * unit for v in patch)) for patch in patches])


def _gridCuts(left, bottom, right, top, border, size, gap, gridX, gridY) -> tuple:
    """Rows, columns and the first cut's corner for cuts set on a grid."""
    pitch = size + gap
    left, bottom, right, top = left + border, bottom + border, right - border, top - border
    x = _whole(left, gridX) * gridX
    if x < left:
        x += gridX
    y = _whole(bottom, gridY) * gridY
    if y < bottom:
        y += gridY
    columns = _whole(right - x + gap, pitch)
    rows = _whole(top - y + gap, pitch) if columns > 0 else 0
    if columns <= 0 or rows <= 0:
        return 0, 0, 0, 0
    endX = x + columns * size + (columns - 1) * gap
    endY = y + rows * size + (rows - 1) * gap
    x += _whole((right - endX) - (x - left), gridX * 2) * gridX
    y += _whole((top - endY) - (y - bottom), gridY * 2) * gridY
    return rows, columns, x, y


def _plainCuts(left, bottom, right, top, border, size, gap, limit) -> tuple:
    """Rows, columns and the first cut's corner for cuts centered in a box."""
    pitch = size + gap
    found = []
    for low, high in ((left, right), (bottom, top)):
        while True:
            count = _whole(high - low + gap - 2 * border, pitch)
            if count <= 0:
                return 0, 0, 0, 0
            start = _whole(low + high + gap - count * pitch, 2)
            off = abs(start) % limit if limit > 1 else 0
            if not off:
                break
            high -= 2 * off
        found.append((count, start))
    return found[1][0], found[0][0], found[0][1], found[1][1]


def _squares(region: list, border: int, size: int, gap: int, unit: int, limit: int,
             grid: tuple | None) -> list:
    """Contact cuts for an area: arms one cut wide are filled along their
    length first, then what is left is filled on one grid per connected
    piece. ``grid`` is the grid the cuts keep to, or None to center them."""
    if not region:
        return []
    border, size, gap = border // unit, size // unit, gap // unit
    pitch, need, spare = size + gap, size + 2 * border, gap - 2 * border

    def place(box):
        if grid:
            return _gridCuts(*box, border, size, gap, *grid)
        return _plainCuts(*box, border, size, gap, limit)

    def free(low, high, covered):
        """The parts of a span that a list of spans leaves open."""
        opened, at = [], low
        for start, end in sorted(covered):
            if start > at:
                opened.append((at, min(start, high)))
            at = max(at, end)
        if at < high:
            opened.append((at, high))
        return [(a, b) for a, b in opened if b > a]

    boxes = [tuple(round(v / unit) for v in box) for box in strips(region)]
    tiles = _Tiles(boxes)
    cuts, arms = [], []
    for left, bottom, right, top in boxes:
        wide, high = right - left, top - bottom
        upright = high > wide
        narrow = wide if upright else high
        if narrow < need or narrow >= need + pitch:
            continue
        if upright:
            arms.append(((left, bottom, right, top), True,
                         tiles.filled(right - .5, top + .5), tiles.filled(left + .5, bottom - .5)))
            continue
        above = free(left, right, [(b[0], b[2]) for b in map(
            boxes.__getitem__, tiles.over(left, top, right, top + 1)) if b[1] == top])
        below = free(left, right, [(b[0], b[2]) for b in map(
            boxes.__getitem__, tiles.over(left, bottom - 1, right, bottom)) if b[3] == bottom])
        for a0, a1 in above:
            for b0, b1 in below:
                start, end = max(a0, b0), min(a1, b1)
                if end > start:
                    arms.append(((start, bottom, end, top), False, end != right, start != left))
    for box, upright, trimEnd, trimStart in arms:
        left, bottom, right, top = box
        if spare > 0:
            if upright:
                top -= spare if trimEnd else 0
                bottom += spare if trimStart else 0
            else:
                right -= spare if trimEnd else 0
                left += spare if trimStart else 0
        rows, columns, x, y = place((left, bottom, right, top))
        for row in range(rows):
            for column in range(columns):
                cuts.append((x + column * pitch, y + row * pitch,
                             x + column * pitch + size, y + row * pitch + size))
        if not rows and not trimEnd and not trimStart \
                and box[2] - box[0] == size and box[3] - box[1] == size:
            cuts.append(box)
    rest = region
    if arms:
        rest = _less(region, [_box(*(v * unit for v in arm[0])) for arm in arms])
    left = [tuple(round(v / unit) for v in box) for box in strips(rest)]
    groups, seen = [], set()
    nearby = _Tiles(left)
    for start in range(len(left)):
        if start in seen:
            continue
        group, waiting = [], [start]
        seen.add(start)
        while waiting:
            at = waiting.pop()
            group.append(left[at])
            a = left[at]
            for other in nearby.over(a[0] - 1, a[1] - 1, a[2] + 1, a[3] + 1):
                b = left[other]
                if other in seen:
                    continue
                beside = (a[2] == b[0] or a[0] == b[2]) and a[1] < b[3] and b[1] < a[3]
                stacked = (a[3] == b[1] or a[1] == b[3]) and a[0] < b[2] and b[0] < a[2]
                if beside or stacked:
                    seen.add(other)
                    waiting.append(other)
        groups.append(group)
    for group in groups:
        box = [min(b[0] for b in group), min(b[1] for b in group),
               max(b[2] for b in group), max(b[3] for b in group)]

        def covered(x0, y0, x1, y1):
            area = 0
            for b in group:
                w = min(x1, b[2]) - max(x0, b[0])
                h = min(y1, b[3]) - max(y0, b[1])
                if w > 0 and h > 0:
                    area += w * h
            return area == (x1 - x0) * (y1 - y0)

        for _attempt in range(3):
            rows, columns, x, y = place(tuple(box))
            made = []
            for row in range(rows):
                for column in range(columns):
                    cut = (x + column * pitch, y + row * pitch,
                           x + column * pitch + size, y + row * pitch + size)
                    if len(group) == 1 or covered(cut[0] - border, cut[1] - border,
                                                  cut[2] + border, cut[3] + border):
                        made.append(cut)
            if made:
                cuts += made
                break
            if rows == 2:
                trim = 1 + (box[3] - box[1]) - (2 * (size + border) + gap)
                trim = (trim + (trim & 1)) >> 1
                box[3] -= trim
                box[1] += trim
            elif columns == 2:
                trim = 1 + (box[2] - box[0]) - (2 * (size + border) + gap)
                trim = (trim + (trim & 1)) >> 1
                box[2] -= trim
                box[0] += trim
            else:
                break
    return [_box(*(v * unit for v in cut)) for cut in cuts]


def _atLeast(region: list, size: int, grid: int) -> list:
    """Each shape narrower or shorter than a size is widened to it."""
    made = []
    for area in region:
        (left, bottom), (right, top) = area.bounding_box()
        if len(area.points) == 4 and (right - left < size or top - bottom < size):
            if right - left < size:
                left = _snapped(round(left - (size - (right - left)) / 2), grid)
                right = left + size
            if top - bottom < size:
                bottom = _snapped(round(bottom - (size - (top - bottom)) / 2), grid)
                top = bottom + size
            made.append(_box(left, bottom, right, top))
        else:
            made.append(area)
    return _merged(made)


def _overlapping(pieces: list, seeds: list) -> list:
    """The connected pieces of one region that overlap another."""
    if not pieces or not seeds:
        return []
    return [piece for piece in pieces if gdstk.boolean([piece], seeds, "and")]


def _edgeGrown(region: list, besides: list) -> list:
    """Strips reaching out from the edges of a region, by a distance that
    depends on what the edge has on its other side.

    ``besides`` lists ``(beside, distance)``; ``beside`` is a region, or a
    region to keep clear of wrapped in a one-item tuple. Where two edges
    that both reach out meet at an outside corner, the corner is filled.
    """
    made = []
    reach = {}  # (corner x, corner y, east, north) -> how far each of its two edges reaches
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        rim = _less([polygon.copy().translate(dx, dy) for polygon in region], region)
        for beside, distance in besides:
            part = _less(rim, beside[0]) if isinstance(beside, tuple) else _common(rim, beside)
            for left, bottom, right, top in strips(part):
                if dx:
                    edge = left if dx == 1 else right
                    left, right = (edge, edge + distance) if dx == 1 else (edge - distance, edge)
                    for y, north in ((top, 1), (bottom, -1)):
                        reach.setdefault((edge, y, dx, north), {})["x"] = distance
                else:
                    edge = bottom if dy == 1 else top
                    bottom, top = (edge, edge + distance) if dy == 1 else (edge - distance, edge)
                    for x, east in ((right, 1), (left, -1)):
                        reach.setdefault((x, edge, east, dy), {})["y"] = distance
                made.append(_box(left, bottom, right, top))
    for x, y, east, north in _corners(region):
        far = reach.get((x, y, east, north), {})
        if "x" in far and "y" in far:
            made.append(_box(min(x, x + east * far["x"]), min(y, y + north * far["y"]),
                             max(x, x + east * far["x"]), max(y, y + north * far["y"])))
    return made


# ---------------------------------------------------------------------------
# masks from drawn layers

@dataclass
class Masks:
    shapes: dict = field(default_factory=dict)  # (layer, datatype) -> polygons
    texts: list = field(default_factory=list)  # (layer, datatype, text, x, y, height)
    notes: Counter = field(default_factory=Counter)
    named: dict = field(default_factory=dict)  # every layer of the style by name, in nanometers


def masks(tech: Tech, style: Style, paint: dict, labels: list = (), properties: dict = None,
          unit: float = 1.0, top: bool = True, extent=None) -> Masks:
    """Mask layers for one cell.

    ``paint`` maps a drawn layer to its polygons in nanometers. ``labels``
    are ``(layer, (left, bottom, right, top), text, isPort, height)`` in
    nanometers. ``properties`` are the cell's own, with their numbers in
    file units of ``unit`` nanometers. ``extent`` is the box around the
    cell and everything placed in it.
    """
    properties = properties or {}
    result = Masks()
    drawn = {}
    for name, polygons in paint.items():
        kind = tech.types.get(name)
        if kind is None:
            result.notes[f"layer not in the technology: {name}"] += 1
            continue
        drawn[kind] = drawn.get(kind, []) + list(polygons)
    drawn = {kind: _merged(polygons) for kind, polygons in drawn.items()}
    made: dict = {}  # name -> region, for layers already worked out

    def named(listed: str) -> list:
        region = []
        kinds = set()
        for word in listed.split(","):
            if word in made:
                region = _both(region, made[word])
            elif word:
                kinds |= tech.expand(word)
        pieces = [polygon for kind in kinds for polygon in drawn.get(kind, [])]
        return _both(region, _merged(pieces)) if pieces else region

    def planesOf(kind: str) -> set:
        return {tech.planeOf.get(kind)} | {tech.planeOf.get(other)
                                           for other in tech.contacts.get(kind, ())}

    def boxes(words: str) -> list:
        numbers = [float(word) * unit for word in words.split()]
        return [_box(*numbers[at:at + 4]) for at in range(0, len(numbers) - 3, 4)]

    textLayer, pinLayer = {}, {}
    unit_ = style.unit
    for block in style.blocks:
        now = named(block.start) if block.start else []
        for word, rest in block.steps:
            if word == "or":
                now = _both(now, named(rest[0]))
            elif word == "and":
                now = _common(now, named(rest[0]))
            elif word == "and-not":
                now = _less(now, named(rest[0]))
            elif word == "grow":
                now = _grown(now, float(rest[0]))
            elif word == "shrink":
                now = _grown(now, -float(rest[0]))
            elif word == "grow-min":
                before = now
                now = _atLeast(now, int(float(rest[0])), style.gridLimit)
                if now is not before and gdstk.boolean(now, before, "not"):
                    result.notes["small shapes widened to the least size: "
                                 "may differ a little from the source tool"] += 1
            elif word == "bridge":
                now = _bridged(now, int(float(rest[0])), int(float(rest[1])), unit_,
                               style.gridLimit)
            elif word == "close":
                limit = float(rest[0]) * unit_ if rest else float("inf")
                filled = [piece for hole in _holes(now) for piece in [hole]
                          if hole.area() < limit]
                if filled:
                    now = _both(now, filled)
            elif word == "mask-hints":
                hinted = properties.get("MASKHINTS_" + rest[0])
                if hinted:
                    now = _both(now, boxes(hinted))
            elif word == "boundary":
                if properties.get("FIXED_BBOX"):
                    now = _both(now, boxes(properties["FIXED_BBOX"]))
            elif word == "bbox":
                if extent and (top or "top" not in rest):
                    now = _both(now, [_box(*extent)])
            elif word == "bloat-all":
                # everything of the second list that is connected to the first.
                # Seeds drawn on the same plane as the second list join it by
                # touching and are kept; any others pick out what they overlap.
                reach = named(rest[1])
                planes = set()
                if not any(name in made for name in rest[1].split(",")):
                    for kind in tech.expand(rest[1]):
                        planes |= planesOf(kind)
                beside, over = [], []
                for name in rest[0].split(","):
                    if name in made:
                        over += made[name]
                        continue
                    for kind in tech.expand(name):
                        (beside if planesOf(kind) & planes else over).extend(drawn.get(kind, []))
                if len(rest) > 2:
                    result.notes["connected-material step with a distance limit: "
                                 "the limit is not applied"] += 1
                if beside:
                    beside = _merged(beside)
                    now = _both(now, _overlapping(_both(reach, beside), beside))
                if over:
                    now = _both(now, _overlapping(reach, _merged(over)))
            elif word == "bloat-or":
                seeds = named(rest[0])
                now = _both(now, seeds)
                far = {}
                for kinds, distance in zip(rest[1::2], rest[2::2]):
                    far[kinds] = int(float(distance))
                special = [kinds for kinds in far if kinds != "*"]
                besides = []
                for kinds, distance in far.items():
                    if not distance or not seeds:
                        continue
                    if kinds == "*":
                        clear = []
                        for other in special:
                            clear = _both(clear, named(other))
                        besides.append(((clear,), distance))
                    else:
                        besides.append((named(kinds), distance))
                if besides:
                    now = _both(now, _edgeGrown(seeds, besides))
            elif word in ("squares-grid", "squares"):
                if len(rest) == 1:
                    border, size, gap = int(float(rest[0])) // 2, int(float(rest[0])), \
                        int(float(rest[0]))
                else:
                    border, size, gap = (int(float(value)) for value in rest[:3])
                grid = None
                if word == "squares-grid":
                    given = [int(float(value)) for value in rest[3:5]]
                    given = (given + given)[:2] if given else [1, 1]
                    grid = tuple(max(1, max(value, style.gridLimit) // unit_) for value in given)
                now = _squares(now, border, size, gap, unit_, style.gridLimit, grid)
            elif word == "slots":
                values = [int(float(value)) for value in rest]
                across = tuple(values[0:3])
                up = tuple(values[3:6]) if len(values) >= 6 else (0, 10 ** 9, 0)
                if len(values) < 6:
                    result.notes["cuts that run the whole length: left out"] += 1
                    now = []
                else:
                    now = _cuts(now, across, up, style.gridLimit)
            elif word == "labels":
                table = pinLayer if "port" in rest[1:] else textLayer
                for kind in tech.expand(rest[0]):
                    table[kind] = block
            elif word in ("render", "calma", "min-width", "gridlimit"):
                pass
            else:
                result.notes[f"rule step not carried out: {word}"] += 1
        made[block.name] = _both(made.get(block.name, []), now)
        if block.numbers and now:
            result.shapes.setdefault(block.numbers, []).extend(now)
    result.named = made
    for layer, box, text, isPort, height in labels:
        kind = tech.types.get(layer)
        if isPort and kind in pinLayer and pinLayer[kind].numbers \
                and box[2] > box[0] and box[3] > box[1]:
            result.shapes.setdefault(pinLayer[kind].numbers, []).append(_box(*box))
        block = textLayer.get(kind) or (pinLayer.get(kind) if isPort else None)
        if block is None or block.numbers is None:
            result.notes["label on a layer with no mask layer for text: left out"] += 1
            continue
        result.texts.append((block.numbers[0], block.numbers[1], text,
                             int((box[0] + box[2]) / 2), int((box[1] + box[3]) / 2), height))
    for numbers, polygons in result.shapes.items():
        result.shapes[numbers] = _merged(polygons)
    return result


# ---------------------------------------------------------------------------
# drawn layers from masks

class Paint:
    """Drawn layers built up the way painting builds them: each new shape
    replaces what it lands on in the planes it shares, unless the technology
    says the two combine or the one beneath stays."""

    def __init__(self, tech: Tech):
        self.tech = tech
        self._regions: dict = {}

    def add(self, kind: str, region: list) -> None:
        tech, regions = self.tech, self._regions
        now = _merged(region)
        if not now:
            return
        for there in list(regions):
            if there == kind or not (tech.planesOf(there) & tech.planesOf(kind)):
                continue
            shared = _common(regions[there], now)
            if not shared:
                continue
            left = tech.painted(there, kind)
            if not left:
                continue
            if left == there:
                now = _less(now, shared)
                continue
            left = left if isinstance(left, tuple) else (left,)
            regions[there] = _less(regions[there], shared)
            if kind not in left:
                now = _less(now, shared)
            for other in left:
                if other != kind:
                    regions[other] = _both(regions.get(other, []), shared)
        regions[kind] = _both(regions.get(kind, []), now)

    @property
    def layers(self) -> dict:
        return {kind: region for kind, region in self._regions.items() if region}


def maskLayers(tech: Tech, style: Style) -> dict:
    """For each drawn layer, the stream numbers its shapes, its pin shapes
    and its text are written on: {layer: {"draw": .., "pin": .., "text": ..}}.
    The cell outline's numbers are under the key ""."""
    plain = {"calma", "squares", "squares-grid", "slots", "render", "min-width", "gridlimit"}
    found: dict = {}
    outlines = set()  # working layers that are the cell's outline
    for block in style.blocks:
        words = {word for word, _rest in block.steps}
        if "boundary" in words and words <= plain | {"boundary"}:
            outlines.add(block.name)
        if block.temporary or block.numbers is None:
            continue
        if words <= plain | {"boundary"} and (block.name in outlines or block.start in outlines):
            found.setdefault("", {}).setdefault("draw", block.numbers)
            continue
        start = ",".join([block.start] + [rest[0] for word, rest in block.steps
                                          if word == "or" and rest])
        if not all(word.lstrip("*") in tech.types or word in tech.aliases
                   for word in start.split(",") if word):
            continue  # made from other working layers, not straight from drawn ones
        for word, rest in block.steps:
            if word == "labels" and rest:
                which = "pin" if "port" in rest[1:] else "text"
                for kind in tech.expand(rest[0]):
                    found.setdefault(kind, {}).setdefault(which, block.numbers)
        if words <= plain | {"or"} and block.start:
            cuts = bool(words & {"squares", "squares-grid", "slots"})
            for kind in tech.expand(start):
                # a contact is on its metals' layers too; its own layer is the one that cuts
                if kind in tech.contacts and not cuts:
                    continue
                found.setdefault(kind, {}).setdefault("draw", block.numbers)
    return found


def contactBox(tech: Tech, style: Style, kind: str, cut: tuple) -> tuple:
    """The box to draw on a contact layer so that the rules cut exactly the
    opening given: the opening and the border the cut rule keeps around it."""
    seeds = set()
    for word, rest in style.lines:
        if word in ("layer", "templayer"):
            seeds = tech.expand(rest[1]) if len(rest) > 1 else set()
        elif word in ("squares", "squares-grid") and kind in seeds and rest:
            border = int(float(rest[0])) if len(rest) > 1 else 0
            return cut[0] - border, cut[1] - border, cut[2] + border, cut[3] + border
    return cut


@dataclass
class Drawn:
    paint: dict = field(default_factory=dict)  # drawn layer -> region, in nanometers
    labels: list = field(default_factory=list)  # (layer, box, text, isPort, height)
    boundary: tuple | None = None
    notes: Counter = field(default_factory=Counter)


def _numbers(listed: str):
    return None if listed == "*" else {int(word) for word in listed.split(",") if word}


def drawn(tech: Tech, style: Style, shapes: dict, texts: list = ()) -> Drawn:
    """The editor's own layers for one cell's mask shapes: the opposite of
    :func:`masks`, by the technology file's rules for reading masks.

    ``shapes`` maps ``(layer, datatype)`` to polygons in nanometers and
    ``texts`` are ``(layer, datatype, text, x, y, height)``.
    """
    result = Drawn()
    table = []  # (layers, datatypes, name)
    for word, rest in style.lines:
        if word in ("calma", "gds") and len(rest) >= 3:
            table.append((_numbers(rest[1]), _numbers(rest[2]), rest[0]))

    def names(layer: int, datatype: int) -> list:
        return [name for layers, datatypes, name in table
                if (layers is None or layer in layers)
                and (datatypes is None or datatype in datatypes)]

    given: dict = {}
    for (layer, datatype), polygons in shapes.items():
        found = names(layer, datatype)
        if not found:
            result.notes[f"mask layer the technology does not read: {layer}/{datatype}"] += 1
        for name in found:
            given[name] = given.get(name, []) + list(polygons)
    loose = given
    given = {name: _merged(polygons) for name, polygons in given.items()}
    made: dict = {}

    def named(listed: str) -> list:
        region = []
        for word in listed.split(","):
            if word in made:
                region = _both(region, made[word])
            if word in given:
                region = _both(region, given[word])
        return region

    textTo: dict = {}  # mask layer name -> [(drawn layer, "", "text" or "port")]
    current, temporary, now = None, True, []

    painter = Paint(tech)

    def finish():
        if current is None:
            return
        if temporary:
            made[current] = _both(made.get(current, []), now)
            return
        kind = tech.types.get(current)
        if kind is None:
            result.notes[f"layer not in the technology: {current}"] += 1
            return
        painter.add(kind, now)

    for word, rest in style.lines:
        if word in ("layer", "templayer"):
            finish()
            current, temporary = rest[0], word == "templayer"
            now = named(rest[1]) if len(rest) > 1 else []
        elif current is None:
            continue
        elif word == "or":
            now = _both(now, named(rest[0]))
        elif word == "and":
            now = _common(now, named(rest[0]))
        elif word == "and-not":
            now = _less(now, named(rest[0]))
        elif word == "grow":
            now = _grown(now, float(rest[0]))
        elif word == "shrink":
            now = _grown(now, -float(rest[0]))
        elif word == "boundary":
            bounds = _bounds(now)
            if bounds:
                result.boundary = tuple(round(value) for value in bounds)
        elif word == "labels" and not temporary:
            for name in rest[0].split(","):
                textTo.setdefault(name, []).append((tech.types.get(current), (rest[1:] or [""])[0]))
        elif word in ("copyup", "calma", "gds", "ignore", "options", "labels"):
            pass
        else:
            result.notes[f"rule step not carried out: {word}"] += 1
    finish()
    result.paint = painter.layers

    taken = set()
    pins = {}  # drawn layer -> boxes of its pin shapes
    for name, targets in textTo.items():
        for kind, how in targets:
            if how == "port" and name in loose:
                for polygon in loose[name]:
                    (left, bottom), (right, top) = polygon.bounding_box()
                    pins.setdefault(kind, []).append(
                        (round(left), round(bottom), round(right), round(top)))
    for layer, datatype, text, x, y, height in texts:
        targets = [target for name in names(layer, datatype) for target in textTo.get(name, [])]
        targets = [target for target in targets if target[0]]
        if not targets:
            result.notes["text on a mask layer the technology reads no labels from: left out"] += 1
            continue
        # the layer that is really under the text, if any of them is
        def at(kind: str) -> bool:
            over = [kind] + [contact for contact, joined in tech.contacts.items()
                             if kind in joined]
            return any(gdstk.inside([(x, y)], result.paint[one])[0]
                       for one in over if one in result.paint)

        under = [kind for kind, _how in targets if at(kind)]
        there = [kind for kind, _how in targets if kind in result.paint]
        kind = (under or there or [targets[0][0]])[0]
        # a pin shape belongs to the text at its middle; failing that, the
        # smallest one around the text
        around = [b for b in pins.get(kind, []) if b[0] <= x <= b[2] and b[1] <= y <= b[3]]
        around.sort(key=lambda b: (abs((b[0] + b[2]) / 2 - x) + abs((b[1] + b[3]) / 2 - y) > 1,
                                   (b[2] - b[0]) * (b[3] - b[1])))
        box = next((b for b in around if (kind, b) not in taken), None)
        if box is not None:
            taken.add((kind, box))  # one text to a pin shape; a second stays a plain label
        isPort = box is not None or (not around and any(
            how == "port" for k, how in targets if k == kind))
        result.labels.append((kind, box or (x, y, x, y), text, isPort, height))
    return result
