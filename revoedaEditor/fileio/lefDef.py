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
"""Reads LEF (cell abstracts and technology) and DEF (placed and routed
designs), and writes DEF.

LEF describes each cell from the outside: its outline, its pins and where
wiring may not go. DEF places those cells and records the wires between
them. Both are plain text with ``;`` ending each statement.

No Qt here: text in, plain records out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


def _tokens(text: str, progress=None) -> list:
    """The words of a file: comments dropped, quoted strings kept whole.
    ``progress(done, total)`` is called as the lines go by."""
    words = []
    lines = text.splitlines()
    for count, line in enumerate(lines):
        if progress is not None and count % 20000 == 0:
            progress(count, len(lines))
        for quoted, plain in re.findall(r'"((?:[^"\\]|\\.)*)"|([^\s"]+)', line):
            if plain.startswith("#"):
                break
            if plain and plain != ";" and plain.endswith(";"):  # "0.5;" is "0.5" then ";"
                words += [plain[:-1], ";"]
            else:
                words.append(plain if plain else quoted)
    return words


class _Reader:
    def __init__(self, text: str, progress=None):
        self.words = _tokens(text, progress)
        self.at = 0

    def more(self) -> bool:
        return self.at < len(self.words)

    def peek(self) -> str:
        return self.words[self.at] if self.more() else ""

    def word(self) -> str:
        self.at += 1
        return self.words[self.at - 1] if self.at <= len(self.words) else ""

    def statement(self) -> list:
        """The words up to the next ``;``."""
        start = self.at
        while self.more() and self.words[self.at] != ";":
            self.at += 1
        self.at += 1
        return self.words[start:self.at - 1]

    def skipTo(self, *ending) -> None:
        """Past the next ``END <ending>``."""
        ending = list(ending)
        while self.more():
            if self.words[self.at] == "END" and self.words[self.at + 1:self.at + 1 + len(ending)] == ending:
                self.at += 1 + len(ending)
                return
            self.at += 1


def _number(word: str) -> float:
    try:
        return float(word)
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------
# LEF

@dataclass
class Shape:
    layer: str
    points: list  # corners in microns; a rectangle has its two opposite ones
    isRect: bool = True

    @property
    def box(self) -> tuple:
        xs = [x for x, _y in self.points]
        ys = [y for _x, y in self.points]
        return min(xs), min(ys), max(xs), max(ys)


@dataclass
class LefPin:
    name: str
    direction: str = ""
    use: str = ""
    shape: str = ""
    ports: list = field(default_factory=list)  # each a list of Shape


@dataclass
class Macro:
    name: str
    kind: str = ""  # CLASS
    origin: tuple = (0.0, 0.0)
    size: tuple = (0.0, 0.0)
    symmetry: str = ""
    site: str = ""
    pins: list = field(default_factory=list)
    obstructions: list = field(default_factory=list)
    order: list = field(default_factory=list)  # ("pin", LefPin) and ("obs", [Shape]) as written

    @property
    def box(self) -> tuple:
        """The cell's outline in its own coordinates."""
        return (-self.origin[0], -self.origin[1],
                self.size[0] - self.origin[0], self.size[1] - self.origin[1])


@dataclass
class LefLayer:
    name: str
    kind: str = ""  # ROUTING, CUT, MASTERSLICE, ...
    width: float = 0.0
    pitch: tuple = (0.0, 0.0)
    offset: tuple = (0.0, 0.0)
    direction: str = ""


@dataclass
class Lef:
    units: int = 1000  # database units in a micron
    grid: float = 0.0
    layers: dict = field(default_factory=dict)
    vias: dict = field(default_factory=dict)  # name -> [Shape]
    sites: dict = field(default_factory=dict)  # name -> (width, height)
    macros: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def _geometry(reader: _Reader, lef: Lef, vias: dict) -> list:
    """The shapes of a PORT or OBS block, up to its END."""
    shapes, layer, width = [], "", 0.0
    while reader.more():
        if reader.peek() == "END":
            reader.word()
            return shapes
        words = reader.statement()
        if not words:
            continue
        key, rest = words[0], words[1:]
        if rest[:1] == ["MASK"]:
            rest = rest[2:]
        if key == "LAYER":
            layer = rest[0] if rest else ""
            width = lef.layers[layer].width if layer in lef.layers else 0.0
        elif key == "WIDTH" and rest:
            width = _number(rest[0])
        elif key == "RECT" and len(rest) >= 4:
            x0, y0, x1, y1 = (_number(word) for word in rest[:4])
            shapes.append(Shape(layer, [(x0, y0), (x1, y1)]))
        elif key == "POLYGON":
            numbers = [_number(word) for word in rest if word != "ITERATE"]
            shapes.append(Shape(layer, list(zip(numbers[0::2], numbers[1::2])), False))
        elif key == "PATH":
            numbers = [_number(word) for word in rest]
            points = list(zip(numbers[0::2], numbers[1::2]))
            for (x0, y0), (x1, y1) in zip(points, points[1:] or points):
                half = width / 2
                shapes.append(Shape(layer, [(min(x0, x1) - half, min(y0, y1) - half),
                                            (max(x0, x1) + half, max(y0, y1) + half)]))
        elif key == "VIA" and len(rest) >= 3:
            x, y = _number(rest[0]), _number(rest[1])
            for shape in vias.get(rest[2], []):
                shapes.append(Shape(shape.layer, [(px + x, py + y) for px, py in shape.points],
                                    shape.isRect))
    return shapes


def readLef(text: str, into: Lef | None = None) -> Lef:
    """Read one LEF file. Pass ``into`` to add to what an earlier file gave,
    which is how a technology file and a cell file are read together."""
    lef = into or Lef()
    reader = _Reader(text)
    while reader.more():
        key = reader.word()
        if key == "UNITS":
            while reader.more() and reader.peek() != "END":
                words = reader.statement()
                if words[:2] == ["DATABASE", "MICRONS"] and len(words) > 2:
                    lef.units = int(_number(words[2]))
            reader.skipTo("UNITS")
        elif key == "MANUFACTURINGGRID":
            lef.grid = _number((reader.statement() or ["0"])[0])
        elif key == "LAYER":
            layer = LefLayer(reader.word())
            while reader.more() and not (reader.peek() == "END"):
                words = reader.statement()
                if not words:
                    continue
                if words[0] == "TYPE":
                    layer.kind = words[1]
                elif words[0] == "WIDTH":
                    layer.width = _number(words[1])
                elif words[0] == "DIRECTION":
                    layer.direction = words[1]
                elif words[0] in ("PITCH", "OFFSET"):
                    pair = (_number(words[1]), _number(words[-1]))
                    setattr(layer, words[0].lower(), pair)
            reader.skipTo(layer.name)
            lef.layers[layer.name] = layer
        elif key == "VIA":
            name = reader.word()
            if reader.peek() in ("DEFAULT", "GENERATED"):
                reader.word()
            shapes, layer = [], ""
            while reader.more() and reader.peek() != "END":
                words = reader.statement()
                if words[:1] == ["LAYER"]:
                    layer = words[1]
                elif words[:1] == ["RECT"]:
                    rest = words[3:] if words[1:2] == ["MASK"] else words[1:]
                    x0, y0, x1, y1 = (_number(word) for word in rest[:4])
                    shapes.append(Shape(layer, [(x0, y0), (x1, y1)]))
                elif words[:1] == ["POLYGON"]:
                    rest = words[3:] if words[1:2] == ["MASK"] else words[1:]
                    numbers = [_number(word) for word in rest]
                    shapes.append(Shape(layer, list(zip(numbers[0::2], numbers[1::2])), False))
            reader.skipTo(name)
            lef.vias[name] = shapes
        elif key in ("VIARULE", "NONDEFAULTRULE"):
            reader.skipTo(reader.word())
        elif key == "SITE":
            name = reader.word()
            while reader.more() and reader.peek() != "END":
                words = reader.statement()
                if words[:1] == ["SIZE"] and len(words) >= 4:
                    lef.sites[name] = (_number(words[1]), _number(words[3]))
            reader.skipTo(name)
        elif key in ("PROPERTYDEFINITIONS", "SPACING"):
            reader.skipTo(key)
        elif key == "BEGINEXT":
            while reader.more() and reader.word() != "ENDEXT":
                pass
        elif key == "MACRO":
            macro = Macro(reader.word())
            while reader.more():
                inner = reader.word()
                if inner == "END":
                    reader.word()
                    break
                if inner == "PIN":
                    pin = LefPin(reader.word())
                    while reader.more():
                        word = reader.word()
                        if word == "END":
                            reader.word()
                            break
                        if word == "PORT":
                            pin.ports.append(_geometry(reader, lef, lef.vias))
                            continue
                        words = reader.statement()
                        if word in ("DIRECTION", "USE", "SHAPE") and words:
                            setattr(pin, word.lower(), words[0])
                    macro.pins.append(pin)
                    macro.order.append(("pin", pin))
                elif inner == "OBS":
                    shapes = _geometry(reader, lef, lef.vias)
                    macro.obstructions += shapes
                    macro.order.append(("obs", shapes))
                else:
                    words = reader.statement()
                    if inner == "CLASS":
                        macro.kind = " ".join(words)
                    elif inner == "ORIGIN" and len(words) >= 2:
                        macro.origin = (_number(words[0]), _number(words[1]))
                    elif inner == "SIZE" and len(words) >= 3:
                        macro.size = (_number(words[0]), _number(words[2]))
                    elif inner == "SYMMETRY":
                        macro.symmetry = " ".join(words)
                    elif inner == "SITE" and words:
                        macro.site = words[0]
            lef.macros[macro.name] = macro
        elif key == "END":
            if reader.peek() == "LIBRARY":
                break
        elif key != ";":
            reader.statement()
    return lef


# ---------------------------------------------------------------------------
# DEF

ORIENTATIONS = {  # name -> (quarter turns counterclockwise, mirrored about x first)
    "N": (0, False), "W": (1, False), "S": (2, False), "E": (3, False),
    "FS": (0, True), "FE": (1, True), "FN": (2, True), "FW": (3, True),
}


def turned(point, orientation: str) -> tuple:
    """A point of a cell after the cell is turned to an orientation."""
    turns, mirrored = ORIENTATIONS.get(orientation, (0, False))
    x, y = point
    if mirrored:
        y = -y
    for _ in range(turns):
        x, y = -y, x
    return x, y


def placedOrigin(box: tuple, at: tuple, orientation: str) -> tuple:
    """Where a cell's own origin lands when its outline, turned, has its
    lower left corner at a point."""
    corners = [turned(corner, orientation)
               for corner in ((box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3]))]
    return (at[0] - min(x for x, _y in corners), at[1] - min(y for _x, y in corners))


@dataclass
class Component:
    name: str
    macro: str
    at: tuple = (0, 0)  # database units
    orientation: str = "N"
    status: str = ""  # PLACED, FIXED, COVER, or "" when not placed
    extras: list = field(default_factory=list)  # other "+ ..." parts, kept as written


@dataclass
class DefPin:
    name: str
    net: str = ""
    direction: str = ""
    use: str = ""
    shapes: list = field(default_factory=list)  # (layer, (x0, y0, x1, y1)) about the pin's point
    at: tuple = (0, 0)
    orientation: str = "N"
    status: str = ""


@dataclass
class Wire:
    layer: str
    width: int  # database units; 0 means the layer's own width
    points: list  # (x, y, extension or None)
    shape: str = ""
    kind: str = "ROUTED"
    after: str = ""  # the via this wire continues from, when it has changed layer through one


@dataclass
class DefVia:
    name: str
    at: tuple
    layer: str = ""  # the layer of the wire it was placed from


@dataclass
class Net:
    name: str
    terminals: list = field(default_factory=list)  # (component or "PIN", pin)
    use: str = ""
    wires: list = field(default_factory=list)
    vias: list = field(default_factory=list)
    rects: list = field(default_factory=list)  # (layer, (x0, y0, x1, y1))
    special: bool = False


@dataclass
class Def:
    design: str = ""
    units: int = 1000
    dieArea: list = field(default_factory=list)  # corner points
    rows: list = field(default_factory=list)  # statements kept as written
    tracks: list = field(default_factory=list)
    vias: dict = field(default_factory=dict)  # name -> [(layer, (x0, y0, x1, y1))]
    components: list = field(default_factory=list)
    pins: list = field(default_factory=list)
    nets: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _parts(words: list) -> list:
    """A ``- name ... + key ... + key ...`` entry cut at its plus signs."""
    parts, current = [], []
    for at, word in enumerate(words):
        # "+ SHAPE" and its like sit inside a wire: they do not end the part
        if word == "+" and words[at + 1:at + 2] not in (["SHAPE"], ["STYLE"], ["MASK"]):
            parts.append(current)
            current = []
        elif word != "+":
            current.append(word)
    parts.append(current)
    return parts


def _points(words: list) -> list:
    """``( x y ) ( * y ) ...`` as points; ``*`` repeats the value before."""
    points, at = [], 0
    while at < len(words):
        if words[at] != "(":
            at += 1
            continue
        close = words.index(")", at)
        inside = words[at + 1:close]
        last = points[-1] if points else (0, 0, None)
        x = last[0] if inside[0] == "*" else int(_number(inside[0]))
        y = last[1] if inside[1] == "*" else int(_number(inside[1]))
        points.append((x, y, int(_number(inside[2])) if len(inside) > 2 else None))
        at = close + 1
    return points


def _routing(net: Net, words: list, kind: str, special: bool, viaNames) -> None:
    """One ``ROUTED``/``FIXED``/``COVER`` part of a net: its wires and vias."""
    at = 0
    while at < len(words):
        layer = words[at]
        at += 1
        width = 0
        if special and at < len(words):
            width = int(_number(words[at]))
            at += 1
        shape, points, after = "", [], ""
        while at < len(words) and words[at] != "NEW":
            word = words[at]
            if word == "(":
                close = words.index(")", at)
                inside = words[at + 1:close]
                last = points[-1] if points else (0, 0, None)
                x = last[0] if inside[0] == "*" else int(_number(inside[0]))
                y = last[1] if inside[1] == "*" else int(_number(inside[1]))
                points.append((x, y, int(_number(inside[2])) if len(inside) > 2 else None))
                at = close + 1
            elif word == "SHAPE":
                shape = words[at + 1]
                at += 2
            elif word in ("MASK", "STYLE"):
                at += 2
            elif word in ("TAPER", "VIRTUAL"):
                at += 1
            elif word == "TAPERRULE":
                at += 2
            elif word == "RECT":
                close = words.index(")", at)
                dx0, dy0, dx1, dy1 = (int(_number(value)) for value in words[at + 2:close])
                if points:
                    x, y = points[-1][:2]
                    net.rects.append((layer, (x + dx0, y + dy0, x + dx1, y + dy1)))
                at = close + 1
            else:  # a via, at the last point
                if points:
                    net.vias.append(DefVia(word, points[-1][:2], layer))
                at += 1
                if at < len(words) and words[at] == "DO":  # DO nx BY ny STEP sx sy
                    nx, ny, sx, sy = (int(_number(words[at + i])) for i in (1, 3, 5, 6))
                    x, y = points[-1][:2] if points else (0, 0)
                    net.vias.pop()
                    net.vias += [DefVia(word, (x + i * sx, y + j * sy), layer)
                                 for j in range(ny) for i in range(nx)]
                    at += 7
                if at < len(words) and words[at] == "(":  # the path goes on, on the via's other layer
                    if len(points) > 1:
                        net.wires.append(Wire(layer, width, points, shape, kind, after))
                    points, after = [points[-1]] if points else [], word
        if len(points) > 1:
            net.wires.append(Wire(layer, width, points, shape, kind, after))
        at += 1  # past NEW


def readDef(text: str, progress=None) -> Def:
    """A DEF file's text as a design. ``progress(done, total)`` is called as
    the reading goes on: splitting into words is the first two fifths."""
    design = Def()
    report = progress or (lambda done, total: None)
    reader = _Reader(text, lambda done, total: report(2 * done, 5 * max(1, total)))
    count = 0
    while reader.more():
        key = reader.word()
        if key == "DESIGN":
            design.design = (reader.statement() or [""])[0]
        elif key == "UNITS":
            words = reader.statement()
            design.units = int(_number(words[-1])) if words else 1000
        elif key == "DIEAREA":
            design.dieArea = [point[:2] for point in _points(reader.statement())]
        elif key == "ROW":
            design.rows.append(reader.statement())
        elif key == "TRACKS":
            design.tracks.append(reader.statement())
        elif key in ("VIAS", "COMPONENTS", "PINS", "NETS", "SPECIALNETS"):
            reader.statement()
            while reader.more() and reader.peek() != "END":
                words = reader.statement()
                count += 1
                if count % 5000 == 0:
                    report(2 * len(reader.words) + 3 * reader.at, 5 * len(reader.words))
                if words[:1] != ["-"]:
                    continue
                parts = _parts(words[1:])
                head, rest = parts[0], parts[1:]
                if key == "VIAS":
                    shapes = []
                    for part in rest:
                        if part[:1] == ["RECT"]:
                            body = part[1:]
                            if body[1:2] == ["+"] or body[1:2] == ["MASK"]:
                                body = body[:1] + body[3:]
                            corners = _points(body[1:])
                            if len(corners) == 2:
                                shapes.append((body[0], (corners[0][0], corners[0][1],
                                                         corners[1][0], corners[1][1])))
                    made = _generated(rest)
                    design.vias[head[0]] = shapes or made
                elif key == "COMPONENTS":
                    component = Component(head[0], head[1] if len(head) > 1 else "")
                    for part in rest:
                        if part[:1] and part[0] in ("PLACED", "FIXED", "COVER"):
                            point = _points(part[1:])
                            component.status = part[0]
                            component.at = point[0][:2] if point else (0, 0)
                            component.orientation = part[-1]
                        elif part[:1] != ["UNPLACED"]:
                            component.extras.append(part)
                    design.components.append(component)
                elif key == "PINS":
                    pin = DefPin(head[0])
                    for part in rest:
                        if part[:1] == ["NET"]:
                            pin.net = part[1]
                        elif part[:1] == ["DIRECTION"]:
                            pin.direction = part[1]
                        elif part[:1] == ["USE"]:
                            pin.use = part[1]
                        elif part[:1] == ["LAYER"]:
                            corners = _points(part[2:])
                            if len(corners) >= 2:
                                pin.shapes.append((part[1], (corners[-2][0], corners[-2][1],
                                                             corners[-1][0], corners[-1][1])))
                        elif part[:1] and part[0] in ("PLACED", "FIXED", "COVER"):
                            point = _points(part[1:])
                            pin.status = part[0]
                            pin.at = point[0][:2] if point else (0, 0)
                            pin.orientation = part[-1]
                    design.pins.append(pin)
                else:
                    net = Net(head[0], special=key == "SPECIALNETS")
                    terminals = head[1:]
                    while "(" in terminals:
                        start = terminals.index("(")
                        close = terminals.index(")", start)
                        inside = terminals[start + 1:close]
                        if len(inside) >= 2:
                            net.terminals.append((inside[0], inside[1]))
                        terminals = terminals[close + 1:]
                    for part in rest:
                        if part[:1] == ["USE"]:
                            net.use = part[1]
                        elif part[:1] and part[0] in ("ROUTED", "FIXED", "COVER", "NOSHIELD"):
                            _routing(net, part[1:], part[0], net.special, design.vias)
                    design.nets.append(net)
            reader.skipTo(key)
        elif key in ("PROPERTYDEFINITIONS", "REGIONS", "GROUPS", "BLOCKAGES", "FILLS",
                     "NONDEFAULTRULES", "SCANCHAINS", "SLOTS", "STYLES", "PINPROPERTIES"):
            reader.skipTo(key)
        elif key == "END":
            if reader.peek() == "DESIGN":
                break
        elif key != ";":
            reader.statement()
    return design


def _generated(parts: list) -> list:
    """The shapes of a via given by rule: cut size, layers, spacing,
    enclosure and rows by columns."""
    given = {part[0]: part[1:] for part in parts if part}
    if "CUTSIZE" not in given or "LAYERS" not in given:
        return []
    cutX, cutY = (int(_number(word)) for word in given["CUTSIZE"][:2])
    bottom, cut, top = given["LAYERS"][:3]
    gapX, gapY = (int(_number(word)) for word in given.get("CUTSPACING", ["0", "0"])[:2])
    enclosure = [int(_number(word)) for word in given.get("ENCLOSURE", ["0"] * 4)[:4]]
    rows, columns = (int(_number(word)) for word in given.get("ROWCOL", ["1", "1"])[:2])
    wide = columns * cutX + (columns - 1) * gapX
    high = rows * cutY + (rows - 1) * gapY
    shapes = []
    for row in range(rows):
        for column in range(columns):
            x = -wide // 2 + column * (cutX + gapX)
            y = -high // 2 + row * (cutY + gapY)
            shapes.append((cut, (x, y, x + cutX, y + cutY)))
    shapes.append((bottom, (-wide // 2 - enclosure[0], -high // 2 - enclosure[1],
                            -wide // 2 + wide + enclosure[0], -high // 2 + high + enclosure[1])))
    shapes.append((top, (-wide // 2 - enclosure[2], -high // 2 - enclosure[3],
                         -wide // 2 + wide + enclosure[2], -high // 2 + high + enclosure[3])))
    return shapes


def writeDef(design: Def) -> str:
    """A design as DEF text."""
    lines = ["VERSION 5.8 ;", 'DIVIDERCHAR "/" ;', 'BUSBITCHARS "[]" ;',
             f"DESIGN {design.design} ;", f"UNITS DISTANCE MICRONS {design.units} ;"]
    if design.dieArea:
        lines.append("DIEAREA " + " ".join(f"( {x} {y} )" for x, y in design.dieArea) + " ;")
    lines += ["ROW " + " ".join(row) + " ;" for row in design.rows]
    lines += ["TRACKS " + " ".join(track) + " ;" for track in design.tracks]
    if design.vias:
        lines.append(f"VIAS {len(design.vias)} ;")
        for name, shapes in design.vias.items():
            lines.append(f"- {name}")
            lines += [f"  + RECT {layer} ( {a} {b} ) ( {c} {d} )" for layer, (a, b, c, d) in shapes]
            lines.append("  ;")
        lines.append("END VIAS")
    lines.append(f"COMPONENTS {len(design.components)} ;")
    for component in design.components:
        line = f"- {component.name} {component.macro}"
        for extra in component.extras:
            line += " + " + " ".join(extra)
        if component.status:
            line += (f" + {component.status} ( {component.at[0]} {component.at[1]} ) "
                     f"{component.orientation}")
        lines.append(line + " ;")
    lines.append("END COMPONENTS")
    lines.append(f"PINS {len(design.pins)} ;")
    for pin in design.pins:
        line = f"- {pin.name} + NET {pin.net or pin.name}"
        if pin.direction:
            line += f" + DIRECTION {pin.direction}"
        if pin.use:
            line += f" + USE {pin.use}"
        lines.append(line)
        if pin.shapes:
            lines.append("  + PORT")
        for layer, (a, b, c, d) in pin.shapes:
            lines.append(f"    + LAYER {layer} ( {a} {b} ) ( {c} {d} )")
        lines.append(f"    + {pin.status or 'PLACED'} ( {pin.at[0]} {pin.at[1]} ) {pin.orientation} ;")
    lines.append("END PINS")
    for special in (True, False):
        nets = [net for net in design.nets if net.special == special]
        if not nets and special:
            continue
        section = "SPECIALNETS" if special else "NETS"
        lines.append(f"{section} {len(nets)} ;")
        for net in nets:
            lines.append(f"- {net.name}")
            for component, pin in net.terminals:
                lines.append(f"  ( {component} {pin} )")
            if net.use:
                lines.append(f"  + USE {net.use}")
            first = True
            viasAt = {}
            for via in net.vias:
                viasAt.setdefault(via.at, []).append(via)
            for wire in net.wires:
                start = f"  + {wire.kind} " if first else "    NEW "
                first = False
                text = start + wire.layer + (f" {wire.width}" if special else "")
                if wire.shape:
                    text += f" + SHAPE {wire.shape}"
                last = None
                for x, y, extension in wire.points:
                    shownX = "*" if last and last[0] == x else str(x)
                    shownY = "*" if last and last[1] == y else str(y)
                    text += f" ( {shownX} {shownY}" + (f" {extension}" if extension is not None else "") + " )"
                    last = (x, y)
                end = wire.points[-1][:2]
                here = [via for via in viasAt.get(end, []) if via.layer in ("", wire.layer)]
                if here:
                    viasAt[end].remove(here[0])
                    text += " " + here[0].name
                lines.append(text)
            for at, vias in viasAt.items():  # vias no wire ends on
                for via in vias:
                    start = f"  + ROUTED " if first else "    NEW "
                    first = False
                    layer = via.layer or (design.vias.get(via.name) or [("", None)])[-1][0]
                    lines.append(f"{start}{layer}" + (" 0" if special else "")
                                 + f" ( {at[0]} {at[1]} ) {via.name}")
            for layer, (a, b, c, d) in net.rects:
                start = f"  + ROUTED " if first else "    NEW "
                first = False
                lines.append(f"{start}{layer}" + (" 0" if special else "")
                             + f" ( {a} {b} ) RECT ( 0 0 {c - a} {d - b} )")
            lines.append("  ;")
        lines.append(f"END {section}")
    lines.append("END DESIGN")
    return "\n".join(lines) + "\n"
