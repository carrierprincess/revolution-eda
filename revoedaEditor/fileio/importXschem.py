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
"""Read xschem schematics and symbols into native cells.

A schematic file becomes a ``schematic`` view; every symbol it places is
read too and becomes a ``symbol`` view in a library named after the folder
the symbol file lives in. A symbol that has a schematic beside it brings
that schematic along, so a hierarchy comes in whole.

Nothing here needs a window: the views are written as records.
"""

from __future__ import annotations

import ast
import json
import math
import operator
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

SCALE = 2  # xschem's 10-unit grid lands on our 20
PIN_LAYER = "5"
GROUND_NAMES = {"0", "gnd", "gnd!"}
# symbol types that name a net or a port instead of placing a device
LABEL_TYPES = {"label", "ipin", "opin", "iopin"}
PORT_DIRECTIONS = {"ipin": "Input", "opin": "Output", "iopin": "Inout"}
# symbol types that put nothing in the circuit
SILENT_TYPES = {"logo", "launcher", "probe", "show_label", "scope", "package", "use",
                "bus_tap", "architecture", "attributes", "timescale", "verilog_preprocessor",
                "arch_declarations", "port_attributes", "raw_data_show", "lcc_label"}
DIRECTIONS = {"in": "Input", "out": "Output", "inout": "Inout"}


# Stock symbols that only name a net, mark a port or carry nothing, by file
# name: (type, global, default net name, side its drawing lies on). A sheet
# that uses them reads even when the source tool's library is not installed.
STOCK = {
    "lab_pin": ("label", False, "xxx", (-1, 0)), "lab_wire": ("label", False, "xxx", (0, -1)),
    "ipin": ("ipin", False, "xxx", (-1, 0)), "opin": ("opin", False, "xxx", (1, 0)),
    "iopin": ("iopin", False, "xxx", (1, 0)),
    "gnd": ("label", True, "GND", (0, 1)), "vdd": ("label", True, "VDD", (0, -1)),
    "noconn": ("noconn", False, "", (0, -1)),
    "title": ("logo", False, "", (0, 0)), "launcher": ("launcher", False, "", (0, 0)),
    "code": ("netlist_commands", False, "", (0, 0)),
    "code_shown": ("netlist_commands", False, "", (0, 0)),
    "simulator_commands": ("netlist_commands", False, "", (0, 0)),
    "simulator_commands_shown": ("netlist_commands", False, "", (0, 0)),
}


class XschemError(Exception):
    """The file is not something this reader can turn into a view."""


# ---------------------------------------------------------------------------
# The file format
# ---------------------------------------------------------------------------

@dataclass
class Record:
    kind: str
    fields: list  # plain tokens, in order
    blocks: list  # the texts between braces, in order


def records(text: str) -> list[Record]:
    """Split a file into its records.

    A record is a letter, then numbers and brace-delimited texts up to the
    end of the line; a text between braces may run over many lines and
    escapes its own braces with a backslash.
    """
    found: list[Record] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "[":  # a symbol embedded in a schematic, up to the closing line
            close = text.find("\n]", i)
            i = n if close < 0 else close + 2
            found.append(Record("[", [], []))
            continue
        record = Record(c, [], [])
        i += 1
        while i < n and text[i] != "\n":
            c = text[i]
            if c in " \t\r":
                i += 1
            elif c == "{":
                i += 1
                piece = []
                while i < n and text[i] != "}":
                    if text[i] == "\\" and i + 1 < n:
                        i += 1
                    piece.append(text[i])
                    i += 1
                i += 1
                record.blocks.append("".join(piece))
            else:
                start = i
                while i < n and text[i] not in " \t\r\n{":
                    i += 1
                record.fields.append(text[start:i])
        found.append(record)
    return found


def properties(text: str) -> dict:
    """``key=value`` pairs of a property text; a value may be quoted."""
    found: dict = {}
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        start = i
        while i < n and not text[i].isspace() and text[i] != "=":
            i += 1
        key = text[start:i]
        if i >= n or text[i] != "=":
            if key:
                found.setdefault(key, "")
            continue
        i += 1
        piece = []
        if i < n and text[i] == '"':
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    i += 1
                piece.append(text[i])
                i += 1
            i += 1
        else:
            while i < n and not text[i].isspace():
                if text[i] == "\\" and i + 1 < n:
                    i += 1
                piece.append(text[i])
                i += 1
        if key:
            found.setdefault(key, "".join(piece))  # the first of a repeated key wins
    return found


def netName(name: str) -> str:
    """A net or instance name in our spelling: a bus index goes in angle
    brackets, ``D[7:0]`` becomes ``D<7:0>``."""
    return re.sub(r"\[(\d+(?::\d+)?)\]", r"<\1>", name)


def _number(token: str) -> float:
    try:
        return float(token)
    except ValueError as error:
        raise XschemError(f"not a number: {token!r}") from error


def _grid(value: float) -> int:
    return int(round(value * SCALE))


def orientation(rot: int, flip: int) -> tuple[int, list]:
    """Our angle and flip for an instance turned ``rot`` quarter turns after
    an optional left-right flip. We flip after turning, so a flipped
    instance turns the other way."""
    return ((-90 * rot) % 360, [-1, 1]) if flip else (90 * (rot % 4), [1, 1])


def turned(x: float, y: float, rot: int, flip: int) -> tuple[float, float]:
    """A point of a symbol after the instance's flip, then its rotation."""
    if flip:
        x = -x
    for _ in range(rot % 4):
        x, y = -y, x
    return x, y


# ---------------------------------------------------------------------------
# Arithmetic in parameter values
# ---------------------------------------------------------------------------

_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
           ast.FloorDiv: operator.floordiv}
_CALLS = {"int": int, "round": round, "abs": abs, "min": min, "max": max,
          "floor": math.floor, "ceil": math.ceil, "sqrt": math.sqrt, "double": float}


def _evaluate(node):
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Div) and isinstance(left, int) and isinstance(right, int):
            return left // right  # two integers divide as integers here
        return _BINARY[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _evaluate(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in _CALLS and not node.keywords):
        return _CALLS[node.func.id](*[_evaluate(a) for a in node.args])
    raise ValueError("not plain arithmetic")


_EXPR = re.compile(r"^\s*expr\(\s*'?(.*?)'?\s*\)\s*$", re.S)


def settle(values: dict) -> tuple[dict, list[str]]:
    """Work out every ``expr(...)`` value from the other values.

    A formula over plain numbers becomes its result. One that names a
    parameter of the cell it sits in is left to the simulator, in quotes.
    Returns the settled values and the names that could not be worked out
    at all (those keep their text).
    """
    settled = dict(values)
    stuck: list[str] = []
    for _ in range(4):
        stuck = []
        for name, value in list(settled.items()):
            match = _EXPR.match(value) if isinstance(value, str) else None
            if not match:
                continue
            text = re.sub(r"@(\w+)", lambda m: str(settled.get(m.group(1), m.group(0))),
                          match.group(1))
            try:
                result = _evaluate(ast.parse(text.strip(), mode="eval"))
            except (ValueError, SyntaxError, ZeroDivisionError, TypeError, OverflowError):
                if "@" in text or "expr(" in text:
                    stuck.append(name)  # waits on another value
                else:
                    # it names a parameter of the cell: left for the simulator
                    settled[name] = "'" + re.sub(r"\s+", " ", text.strip()) + "'"
                continue
            settled[name] = f"{result:.6g}" if isinstance(result, float) else str(result)
        if not stuck:
            break
    return settled, stuck


# ---------------------------------------------------------------------------
# Symbols
# ---------------------------------------------------------------------------

@dataclass
class Symbol:
    path: Path
    library: str
    cell: str
    kind: str = ""
    pins: list = field(default_factory=list)  # (name, direction, x, y) in file units
    template: dict = field(default_factory=dict)
    line: str = ""  # netlist line, already in our form; empty when it writes none
    isGlobal: bool = False
    aside: tuple = (-1, 0)  # which way its drawing lies from its first pin
    shown: dict = field(default_factory=dict)  # parameter -> shown on the symbol
    byName: list = field(default_factory=list)  # values that name a net, not a parameter
    formulas: dict = field(default_factory=dict)  # value worked out from the others
    notes: list = field(default_factory=list)
    items: list = field(default_factory=list)
    placed: bool = True  # False for a title, a launcher: nothing to place


def _netlistLine(form: str, template: dict, cell: str, notes: list,
                 pins: list, byName: list, formulas: dict = None) -> tuple[str, list]:
    """An xschem ``format`` as one of our netlist lines, and the pin order it
    implies. ``byName`` are the values that name a net (a supply taken by
    name instead of by a drawn pin)."""
    form = form.strip()
    if form.startswith("tcleval("):
        # a line chosen by a switch: keep the plain branch
        match = re.search(r':\s*"((?:[^"\\]|\\.)*)"', form)
        if not match:
            notes.append("its netlist line is a script")
            return "", []
        form = match.group(1)
        notes.append("its netlist line has a switch; the plain branch is kept")
    form = re.sub(r"\s*\n\s*\+\s*", " ", form)
    lines = [ln.strip() for ln in form.splitlines() if ln.strip()]
    if not lines:
        return "", []
    if len(lines) > 1:
        notes.append("its netlist line writes extra lines; the first is kept")
    words = lines[0].split()
    order: list = []
    out: list = []
    runs = 0
    inRun = False
    for word in words:
        single = re.fullmatch(r"@@(\S+)", word)
        named = re.fullmatch(r"@(\w+)", word)
        if word == "@pinlist":
            found = [p for p in pins if p not in order]
        elif single and netName(single.group(1)) in pins:
            found = [netName(single.group(1))]
        elif named and named.group(1) in byName:
            found = [named.group(1)]
        else:
            found = None
        if found is None:
            inRun = False
            out.append(word)
            continue
        order += found
        if not inRun:
            runs += 1
            out.append("%pinOrder")
        inRun = True
    if runs > 1 or "@@" in " ".join(out) or "@#" in " ".join(out):
        notes.append("its netlist line puts other words between its pins")
        return "", []
    missing = []
    formulas = formulas or {}

    def swap(match, depth=0):
        name = match.group(1)
        if name == "name":
            return "@instName"
        if name == "symname":
            return cell
        if name in ("spiceprefix", "prefix"):
            return template.get(name, "")
        if name in formulas and depth < 4:
            # a value worked out from the others stays a formula in the
            # line, so it follows them when they are changed
            inner = re.sub(r"@(\w+)", lambda m: swap(m, depth + 1), formulas[name])
            inner = re.sub(r"\s+", "", inner)
            return f"({inner})" if depth else f"'{inner}'"
        if name in template:
            return "@" + name
        missing.append(name)
        return ""

    form = re.sub(r"@(\w+)\\?", swap, " ".join(out))
    if missing:
        notes.append("its netlist line uses values it does not define: "
                     + ", ".join(sorted(set(missing))))
    return re.sub(r"\s+", " ", form).strip(), order


def _line(x1, y1, x2, y2) -> dict:
    return {"type": "line", "st": [_grid(x1), _grid(y1)], "end": [_grid(x2), _grid(y2)],
            "loc": [0, 0], "ang": 0, "fl": [1, 1]}


def _label(name, definition, text, value, x, y, height, visible=True, kind="NLPLabel",
           use="Instance", align="Left", orient="R0") -> dict:
    return {"type": "label", "st": [x, y], "nam": name, "def": definition, "txt": text,
            "val": value, "vis": visible, "lt": kind, "ht": height, "al": align,
            "or": orient, "use": use, "loc": [0, 0], "fl": [1, 1]}


def _textPlace(fields: list) -> tuple[int, int, int, str, str]:
    """Where a text goes: x, y, height, alignment, orientation."""
    x, y = _number(fields[0]), _number(fields[1])
    rot, flip = int(_number(fields[2])) % 4, int(_number(fields[3]))
    height = max(6, int(round(30 * _number(fields[5]) * SCALE)))
    # a text reads left to right whichever way it is turned; turning it half
    # round or flipping it moves the end it hangs from
    fromRight = (rot in (0, 1)) == bool(flip)
    fromRight = not fromRight if rot in (2, 3) else fromRight
    fromBelow = rot in (2, 3)
    gx, gy = _grid(x), _grid(y)
    if rot in (0, 2):
        if fromBelow:
            gy -= height
        return gx, gy, height, "Right" if fromRight else "Left", "R0"
    return gx, gy, height, "Right" if fromRight else "Left", "R270"


def readSymbol(path: Path, library: str) -> Symbol:
    """Read one symbol file."""
    path = Path(path)
    symbol = Symbol(path=path, library=library, cell=path.stem)
    found = records(path.read_text(encoding="utf-8", errors="replace"))
    header = {}
    for record in found:
        if record.kind in ("K", "G") and record.blocks and record.blocks[0].strip():
            if record.kind == "K" or not header:
                header = properties(record.blocks[0])
    symbol.kind = header.get("type", "")
    symbol.isGlobal = header.get("global", "") == "true"
    symbol.template = properties(header.get("template", ""))
    form = header.get("format", "")
    for name, value in symbol.template.items():
        match = _EXPR.match(value)
        if match and "@" in match.group(1):
            symbol.formulas[name] = match.group(1).strip()
    symbol.byName = [name for name in header.get("extra", "").split()
                     if name in symbol.template and re.search(rf"(?<!\S)@{re.escape(name)}(?!\S)",
                                                              form)]
    items = [{"viewType": "symbol", "schemaVersion": "1.0"}, {"snapGrid": [10, 10]}]
    drawn: list[tuple[float, float]] = []
    skipped = Counter()
    texts = []
    for record in found:
        f = record.fields
        try:
            if record.kind == "L" and len(f) >= 5:
                x1, y1, x2, y2 = (_number(v) for v in f[1:5])
                items.append(_line(x1, y1, x2, y2))
                drawn += [(x1, y1), (x2, y2)]
            elif record.kind == "B" and len(f) >= 5:
                x1, y1, x2, y2 = (_number(v) for v in f[1:5])
                about = properties(record.blocks[0]) if record.blocks else {}
                if f[0] == PIN_LAYER and "name" in about:
                    symbol.pins.append((netName(about["name"]),
                                        DIRECTIONS.get(about.get("dir", ""), "Inout"),
                                        (x1 + x2) / 2, (y1 + y2) / 2))
                elif "flags" in about or "image" in about:
                    skipped["picture or graph"] += 1
                else:
                    items.append({"type": "rect",
                                  "rect": [_grid(min(x1, x2)), _grid(min(y1, y2)),
                                           _grid(max(x1, x2)), _grid(max(y1, y2))],
                                  "loc": [0, 0], "ang": 0, "fl": [1, 1]})
                    drawn += [(x1, y1), (x2, y2)]
            elif record.kind == "P" and len(f) >= 2:
                count = int(_number(f[1]))
                points = [(_number(f[2 + 2 * k]), _number(f[3 + 2 * k])) for k in range(count)]
                drawn += points
                if len(points) > 3 and points[0] == points[-1]:
                    items.append({"type": "polygon",
                                  "ps": [[_grid(x), _grid(y)] for x, y in points[:-1]],
                                  "fl": [1, 1]})
                else:
                    for (x1, y1), (x2, y2) in zip(points, points[1:]):
                        items.append(_line(x1, y1, x2, y2))
            elif record.kind == "A" and len(f) >= 6:
                cx, cy, radius, begin, sweep = (_number(v) for v in f[1:6])
                drawn += [(cx - radius, cy - radius), (cx + radius, cy + radius)]
                if sweep >= 360:
                    items.append({"type": "circle", "cen": [_grid(cx), _grid(cy)],
                                  "end": [_grid(cx + radius), _grid(cy)],
                                  "loc": [0, 0], "ang": 0, "fl": [1, 1]})
                else:
                    steps = max(2, int(math.ceil(abs(sweep) / 15.0)))
                    points = []
                    for k in range(steps + 1):
                        angle = math.radians(begin + sweep * k / steps)
                        points.append((cx + radius * math.cos(angle),
                                       cy - radius * math.sin(angle)))
                    for (x1, y1), (x2, y2) in zip(points, points[1:]):
                        items.append(_line(x1, y1, x2, y2))
            elif record.kind == "T" and record.blocks and len(f) >= 6:
                texts.append((record.blocks[0], f,
                              properties(record.blocks[1]) if len(record.blocks) > 1 else {}))
                drawn.append((_number(f[0]), _number(f[1])))
        except (XschemError, IndexError):
            skipped["unreadable record"] += 1

    # which way the drawing lies from the first pin: a net label's stub goes there
    if symbol.pins and drawn:
        px, py = symbol.pins[0][2], symbol.pins[0][3]
        dx = sum(x for x, _ in drawn) / len(drawn) - px
        dy = sum(y for _, y in drawn) / len(drawn) - py
        if abs(dx) >= abs(dy):
            symbol.aside = (1 if dx > 0 else -1, 0)
        else:
            symbol.aside = (0, 1 if dy > 0 else -1)

    names = [name for name, *_ in symbol.pins]
    for name, direction, x, y in symbol.pins:
        items.append({"type": "pin", "st": [_grid(x), _grid(y)], "nam": name, "pd": direction,
                      "pt": "Signal", "loc": [0, 0], "ang": 0, "fl": [1, 1]})
    # a supply taken by name is a pin that follows a net of that name; it sits
    # in the middle of the drawing, away from the pins that wires come to
    xs = [x for x, _ in drawn] or [0.0]
    ys = [y for _, y in drawn] or [0.0]
    midX, midY = _grid((min(xs) + max(xs)) / 2), _grid((min(ys) + max(ys)) / 2)
    for index, name in enumerate(symbol.byName):
        items.append({"type": "pin", "st": [midX + 2 * (index - len(symbol.byName) // 2), midY],
                      "nam": name, "pd": "Inout", "pt": "Signal",
                      "nx": f"[@{name}:{symbol.template[name]}]",
                      "loc": [0, 0], "ang": 0, "fl": [1, 1]})

    # texts: a lone @value becomes a live label, plain words a note
    placed = set()
    for content, f, about in texts:
        content = content.strip()
        try:
            x, y, height, align, orient = _textPlace(f)
        except (XschemError, IndexError):
            skipped["unreadable record"] += 1
            continue
        lone = re.fullmatch(r"@(\w+)", content)
        if lone:
            name = lone.group(1)
            if name == "name" and "@instName" not in placed:
                placed.add("@instName")
                first = symbol.template.get("name", "X1")
                items.append(_label("@instName", "[@instName]", first, first, x, y, height,
                                    align=align, orient=orient))
            elif name == "symname" and "@cellName" not in placed:
                placed.add("@cellName")
                items.append(_label("@cellName", "[@cellName]", symbol.cell, symbol.cell,
                                    x, y, height, align=align, orient=orient))
            elif name in symbol.template and name != "name" and "@" + name not in placed \
                    and name not in symbol.byName and name not in symbol.formulas:
                placed.add("@" + name)
                default = symbol.template[name]
                symbol.shown[name] = True
                items.append(_label("@" + name, f"[@{name}:%:{default}]", default, default,
                                    x, y, height, align=align, orient=orient))
            else:
                skipped["text that follows a net or pin"] += 1
        elif "tcleval" in content:
            skipped["text worked out by a script"] += 1
        elif "@" in content:
            # several values in one text: one "name=value" label each, stacked
            fresh = [name for name in dict.fromkeys(re.findall(r"@(\w+)", content))
                     if name in symbol.template and name != "name"
                     and name not in symbol.byName and name not in symbol.formulas
                     and "@" + name not in placed]
            if not fresh:
                skipped["text that follows a net or pin"] += 1
            for row, name in enumerate(fresh):
                placed.add("@" + name)
                default = symbol.template[name]
                symbol.shown[name] = True
                items.append(_label("@" + name, f"[@{name}:{name}=%:{name}={default}]",
                                    f"{name}={default}", default, x, y + row * (height + 2),
                                    height, align=align, orient=orient))
        elif content and content not in names:
            items.append(_label(content, content, content, content, x, y, height,
                                kind="Normal", use="Normal", align=align, orient=orient))
    if "@instName" not in placed and symbol.kind not in LABEL_TYPES:
        first = symbol.template.get("name", "X1")
        items.append(_label("@instName", "[@instName]", first, first, 0, 0, 8, visible=False))
    row = 0
    for name, default in symbol.template.items():
        if name == "name" or "@" + name in placed or name in symbol.byName \
                or name in symbol.formulas:
            continue
        symbol.shown[name] = False
        items.append(_label("@" + name, f"[@{name}:%:{default}]", default, default,
                            0, 10 * row, 8, visible=False))
        row += 1

    ignored = header.get("spice_ignore", "") == "true"
    if symbol.kind in LABEL_TYPES or symbol.kind in SILENT_TYPES \
            or symbol.kind in ("noconn", "netlist_commands") or ignored \
            or not (symbol.pins or symbol.byName):
        symbol.placed = False
        items.append({"type": "attr", "nam": "NetlistIgnore", "def": "1"})
        items.append({"type": "attr", "nam": "lvsIgnore", "def": "1"})
    else:
        symbol.line, order = _netlistLine(form, symbol.template, symbol.cell, symbol.notes,
                                          names, symbol.byName, symbol.formulas)
        items.append({"type": "attr", "nam": "pinOrder",
                      "def": ",".join(order or names + symbol.byName)})
        if symbol.line:
            items.append({"type": "attr", "nam": "SpiceNetlistLine", "def": symbol.line})
            compare, compareOrder = _netlistLine(header.get("lvs_format", ""), symbol.template,
                                                 symbol.cell, [], names, symbol.byName,
                                                 symbol.formulas)
            if not compare or compareOrder != order:
                compare = symbol.line
            items.append({"type": "attr", "nam": "lvsNetlistLine", "def": compare})
        else:
            symbol.notes.append("it writes nothing to the netlist")
            items.append({"type": "attr", "nam": "NetlistIgnore", "def": "1"})
            items.append({"type": "attr", "nam": "lvsIgnore", "def": "1"})
    for what, count in sorted(skipped.items()):
        symbol.notes.append(f"{count} {what} left out")
    symbol.items = items
    return symbol


# ---------------------------------------------------------------------------
# Schematics
# ---------------------------------------------------------------------------

@dataclass
class Report:
    """What one import did."""

    schematics: list = field(default_factory=list)  # (library, cell)
    symbols: list = field(default_factory=list)  # (library, cell)
    missing: Counter = field(default_factory=Counter)  # symbol name -> placements lost
    notes: Counter = field(default_factory=Counter)  # things left out, counted

    def lines(self) -> list[str]:
        out = [f"{len(self.schematics)} schematic(s), {len(self.symbols)} symbol(s) read"]
        for name, count in sorted(self.missing.items()):
            out.append(f"symbol not found: {name} ({count} placement(s) left out)")
        for what, count in sorted(self.notes.items()):
            out.append(f"{what}: {count}")
        return out


def _within(point, a, b) -> bool:
    """Is the point strictly inside the segment a-b (not at an end)?"""
    (px, py), (ax, ay), (bx, by) = point, a, b
    if (px, py) in ((ax, ay), (bx, by)):
        return False
    if (bx - ax) * (py - ay) != (by - ay) * (px - ax):
        return False
    return min(ax, bx) <= px <= max(ax, bx) and min(ay, by) <= py <= max(ay, by)


def _onSegment(point, a, b) -> bool:
    """Is the point on the segment a-b, ends included?"""
    return point in (tuple(a), tuple(b)) or _within(point, a, b)


def _squared(wire: list, wires: list, points: set):
    """Ways to redraw a slanted wire as square segments between the same ends.

    The new segments may not touch anything the slanted wire did not: no
    pin or wire end on their way, no corner resting on another wire, no
    run along another wire. Yields each clean route, simplest first.
    """
    x1, y1, x2, y2 = wire[:4]
    step = 10 * SCALE
    routes = [[(x1, y1), (x2, y1), (x2, y2)], [(x1, y1), (x1, y2), (x2, y2)]]
    low, high = sorted((x1, x2))
    for mid in sorted(range(low + step, high, step), key=lambda v: abs(2 * v - low - high)):
        routes.append([(x1, y1), (mid, y1), (mid, y2), (x2, y2)])
    low, high = sorted((y1, y2))
    for mid in sorted(range(low + step, high, step), key=lambda v: abs(2 * v - low - high)):
        routes.append([(x1, y1), (x1, mid), (x2, mid), (x2, y2)])
    ends = {(x1, y1), (x2, y2)}
    others = [w for w in wires if w is not wire]
    for route in routes:
        legs = list(zip(route, route[1:]))
        corners = set(route[1:-1])
        clean = True
        for a, b in legs:
            if any(_within(point, a, b) for point in points - ends):
                clean = False
            for w in others:
                c, d = (w[0], w[1]), (w[2], w[3])
                # a run along another wire, or one of its ends on this leg
                if (_onSegment(c, a, b) and c not in ends) \
                        or (_onSegment(d, a, b) and d not in ends):
                    clean = False
                if any(_onSegment(corner, c, d) for corner in corners):
                    clean = False
        if clean:
            yield [[a[0], a[1], b[0], b[1], ""] for a, b in legs]


def _squareAll(slanted: list, wires: list, points: set, budget: list) -> list | None:
    """Square every slanted wire so that the routes also keep clear of each
    other: the wires and points with all of them redrawn, or None."""
    if not slanted:
        return [wires, points]
    wire, rest = slanted[0], slanted[1:]
    for legs in _squared(wire, wires, points):
        budget[0] -= 1
        if budget[0] < 0:
            return None
        at = next(i for i, w in enumerate(wires) if w is wire)
        found = _squareAll(rest, wires[:at] + legs + wires[at + 1:],
                           points | {(leg[2], leg[3]) for leg in legs}, budget)
        if found is not None:
            return found
    return None


class Importer:
    """Reads schematic and symbol files into libraries under one folder."""

    def __init__(self, destination: Path, searchPaths=(), taken=()):
        self.destination = Path(destination)
        self.searchPaths = [Path(p) for p in searchPaths]
        self.taken = set(taken)  # library names already in use by something else
        self.report = Report()
        self._symbols: dict[Path, Symbol | None] = {}
        self._doneSheets: set[Path] = set()
        self._libraries: dict[str, str] = {}

    # --- finding things
    def libraryFor(self, folder: Path) -> str:
        name = re.sub(r"\W", "_", Path(folder).name) or "xschem"
        if name not in self._libraries:
            self._libraries[name] = name + "_xschem" if name in self.taken else name
        return self._libraries[name]

    def find(self, reference: str, beside: Path) -> Path | None:
        """The file a placement's symbol name stands for."""
        names = [reference] if reference.endswith((".sym", ".sch")) else [reference + ".sym"]
        for name in names:
            direct = Path(name)
            if direct.is_absolute():
                return direct if direct.is_file() else None
            places = [beside] + self.searchPaths
            for place in places:
                candidate = place / name
                if candidate.is_file():
                    return candidate.resolve()
            first, _, rest = name.partition("/")
            for place in places:
                # a name that starts with the folder it is searched in
                if rest and place.name == first and (place / rest).is_file():
                    return (place / rest).resolve()
                if rest and (place.parent / name).is_file():
                    return (place.parent / name).resolve()
        return None

    # --- writing
    def _write(self, library: str, cell: str, view: str, items: list) -> None:
        folder = self.destination / library
        (folder / cell).mkdir(parents=True, exist_ok=True)
        marker = folder / "revoeda.lib"
        if not marker.exists():
            marker.write_text("", encoding="utf-8")
        (folder / cell / f"{view}.json").write_text(json.dumps(items, indent=1),
                                                    encoding="utf-8")

    # --- symbols
    def symbol(self, path: Path) -> Symbol | None:
        path = Path(path).resolve()
        if path in self._symbols:
            return self._symbols[path]
        self._symbols[path] = None
        try:
            symbol = readSymbol(path, self.libraryFor(path.parent))
        except (OSError, XschemError):
            self.report.notes["symbol file that could not be read"] += 1
            return None
        self._symbols[path] = symbol
        for note in symbol.notes:
            self.report.notes[f"symbol: {note}"] += 1
        if symbol.kind not in LABEL_TYPES and symbol.kind not in SILENT_TYPES \
                and symbol.kind not in ("noconn", "netlist_commands"):
            self._write(symbol.library, symbol.cell, "symbol", symbol.items)
            self.report.symbols.append((symbol.library, symbol.cell))
            sheet = path.with_suffix(".sch")
            if symbol.kind == "subcircuit" and sheet.is_file():
                self.schematic(sheet)
        return symbol

    def stock(self, reference: str) -> Symbol | None:
        """A stock symbol known by name, for when its file is not at hand."""
        name = Path(reference).name.removesuffix(".sym")
        if name not in STOCK:
            return None
        kind, isGlobal, default, aside = STOCK[name]
        symbol = Symbol(path=Path(reference), library="", cell=name, kind=kind,
                        isGlobal=isGlobal, aside=aside, placed=False)
        if kind in LABEL_TYPES or kind == "noconn":
            symbol.pins = [("p", "Inout", 0.0, 0.0)]
        if default:
            symbol.template = {"lab": default}
        return symbol

    # --- schematics
    def schematic(self, path: Path) -> tuple[str, str] | None:
        path = Path(path).resolve()
        library, cell = self.libraryFor(path.parent), path.stem
        if path in self._doneSheets:
            return library, cell
        self._doneSheets.add(path)
        try:
            found = records(path.read_text(encoding="utf-8", errors="replace"))
        except OSError as error:
            raise XschemError(f"cannot read {path.name}: {error}") from error
        notes = self.report.notes
        wires: list[list] = []  # [x1, y1, x2, y2, name]
        ties: list[tuple] = []  # (x, y, net name, stub direction)
        ports: list[dict] = []
        unused: set[tuple] = set()
        instances: list[dict] = []
        pinPoints: set[tuple] = set()
        texts: list[dict] = []
        taps: list[tuple] = []  # (bus point, tap point, index text)
        usedNames: Counter = Counter()

        for record in found:
            f = record.fields
            try:
                if record.kind == "N" and len(f) >= 4:
                    x1, y1, x2, y2 = (_grid(_number(v)) for v in f[:4])
                    if (x1, y1) != (x2, y2):
                        wires.append([x1, y1, x2, y2, ""])
                elif record.kind == "T" and record.blocks and len(f) >= 6:
                    x, y, height, _align, _orient = _textPlace(f)
                    texts.append(_note(record.blocks[0], x, y, height))
                elif record.kind == "[":
                    notes["symbol embedded in the sheet (the file on disk is used)"] += 1
                elif record.kind in "LBPA" and f:
                    notes["drawing on the sheet left out"] += 1
                elif record.kind == "C" and record.blocks and len(f) >= 4:
                    reference = record.blocks[0]
                    about = properties(record.blocks[1]) if len(record.blocks) > 1 else {}
                    x, y = _number(f[0]), _number(f[1])
                    rot, flip = int(_number(f[2])) % 4, int(_number(f[3]))
                    where = self.find(reference, path.parent)
                    symbol = self.symbol(where) if where else self.stock(reference)
                    if symbol is None:
                        self.report.missing[reference] += 1
                        continue

                    def at(px, py):
                        tx, ty = turned(px, py, rot, flip)
                        return _grid(x + tx), _grid(y + ty)

                    if symbol.kind in LABEL_TYPES:
                        name = netName(about.get("lab", symbol.template.get("lab", "")))
                        if not name or not symbol.pins:
                            continue
                        if symbol.isGlobal:
                            name = "gnd!" if name.lower() in GROUND_NAMES else name + "!"
                        point = at(symbol.pins[0][2], symbol.pins[0][3])
                        aside = turned(*symbol.aside, rot, flip)
                        if symbol.kind in PORT_DIRECTIONS:
                            angle, flipped = orientation(rot, flip)
                            ports.append({"type": "scp", "st": list(point), "pn": name,
                                          "pd": PORT_DIRECTIONS[symbol.kind], "pt": "Signal",
                                          "ang": angle, "fl": flipped})
                            # a port standing alone still joins its net by name
                            ties.append((point[0], point[1], name, (-aside[0], -aside[1])))
                        else:
                            ties.append((point[0], point[1], name, aside))
                    elif symbol.kind == "bus_tap" and len(symbol.pins) == 2:
                        spots = {pin[0]: at(pin[2], pin[3]) for pin in symbol.pins}
                        if {"bus", "tap"} <= set(spots):
                            taps.append((spots["bus"], spots["tap"],
                                         about.get("lab", symbol.template.get("lab", ""))))
                    elif symbol.kind == "noconn":
                        if symbol.pins:
                            unused.add(at(symbol.pins[0][2], symbol.pins[0][3]))
                    elif symbol.kind == "netlist_commands":
                        value = about.get("value", symbol.template.get("value", ""))
                        if value.strip():
                            # written into the netlist when this sheet is the top one
                            block = _note(value.strip(), _grid(x), _grid(y), 10)
                            block["nl"] = True
                            texts.append(block)
                            notes["simulation command text kept, written into the netlist"] += 1
                            if "$" in value or "tcleval" in value or "[" in value and "]" in value \
                                    and "xschem" in value:
                                notes["command text that uses the source tool's variables"] += 1
                    elif not symbol.placed:
                        notes["title, launcher or probe left out"] += 1
                    else:
                        values = dict(symbol.template)
                        values.update(about)
                        for key in symbol.formulas:
                            if key in about and about[key] != symbol.template[key]:
                                notes["value given in place of the symbol's formula "
                                      "(the formula is kept)"] += 1
                            values.pop(key, None)
                        values, stuck = settle(values)
                        if stuck:
                            notes["value with a formula that could not be worked out"] += len(stuck)
                        name = netName(values.get("name", "")) or f"X{len(instances) + 1}"
                        usedNames[name] += 1
                        if usedNames[name] > 1:
                            name = f"{name}_{usedNames[name]}"
                        if "<" in name:
                            notes["repeated instance (name with a range)"] += 1
                        labels = {"@instName": [name, True]}
                        for key in symbol.template:
                            if key != "name" and key not in symbol.byName \
                                    and key not in symbol.formulas:
                                labels["@" + key] = [values.get(key, ""),
                                                     bool(symbol.shown.get(key))]
                        follows = {key: values[key] for key in symbol.byName
                                   if values.get(key) and values[key] != symbol.template[key]}
                        angle, flipped = orientation(rot, flip)
                        instances.append({
                            "type": "sys", "lib": symbol.library, "cell": symbol.cell,
                            "view": "symbol", "nam": name, "ic": len(instances) + 1,
                            "ld": labels, "loc": [_grid(x), _grid(y)], "ang": angle,
                            "ign": 0, "fl": flipped,
                            **({"nst": follows} if follows else {}),
                            "_pins": {pin[0]: at(pin[2], pin[3]) for pin in symbol.pins}})
                        pinPoints.update(instances[-1]["_pins"].values())
            except (XschemError, IndexError):
                notes["unreadable record"] += 1

        # one bit taken off a bus is named after the bus it hangs on
        if taps:
            parent: dict = {}

            def root(point):
                parent.setdefault(point, point)
                while parent[point] != point:
                    parent[point] = parent[parent[point]]
                    point = parent[point]
                return point

            for w in wires:
                parent[root((w[0], w[1]))] = root((w[2], w[3]))
            for w in wires:  # an end resting on the middle of another wire
                for end in ((w[0], w[1]), (w[2], w[3])):
                    for other in wires:
                        if _within(end, other[:2], other[2:4]):
                            parent[root(end)] = root((other[0], other[1]))
            spots = list(parent)
            named = {}
            for x, y, name, _aside in ties:
                for spot in spots + [(x, y)]:
                    if spot == (x, y) or any(_within((x, y), w[:2], w[2:4])
                                             and spot == (w[0], w[1]) for w in wires):
                        named.setdefault(root(spot), name)
            for busPoint, tapPoint, index in taps:
                bus = None
                for w in wires:
                    if busPoint in ((w[0], w[1]), (w[2], w[3])) \
                            or _within(busPoint, w[:2], w[2:4]):
                        bus = named.get(root((w[0], w[1])))
                        break
                index = netName(index)
                if index.startswith("<") and bus:
                    ties.append((tapPoint[0], tapPoint[1], bus.split("<")[0] + index, (0, 1)))
                elif index and not index.startswith("<"):
                    ties.append((tapPoint[0], tapPoint[1], index, (0, 1)))
                else:
                    notes["bus tap on a bus with no name"] += 1
        # a net the cell's own symbol takes by name is a port of this sheet
        beside = path.with_suffix(".sym")
        own = self.symbol(beside) if beside.is_file() else None
        have = {port["pn"] for port in ports}
        for x, y, name, _aside in ties:
            if own is not None and name in own.byName and name not in have:
                have.add(name)
                ports.append({"type": "scp", "st": [x, y], "pn": name, "pd": "Inout",
                              "pt": "Signal", "ang": 0, "fl": [1, 1]})
        # a net label on a pin with no wire gets a short wire to carry its name
        for x, y, name, aside in ties:
            if not any((x, y) in ((w[0], w[1]), (w[2], w[3])) or _within((x, y), w[:2], w[2:4])
                       for w in wires):
                wires.append([x, y, x + 2 * 10 * SCALE * aside[0] // 2,
                              y + 2 * 10 * SCALE * aside[1] // 2, ""])
        # a wire that passes over the end of another, a pin or a label joins it there
        points = set(pinPoints) | {(t[0], t[1]) for t in ties}
        points |= {tuple(p["st"]) for p in ports}
        for w in wires:
            points.add((w[0], w[1]))
            points.add((w[2], w[3]))
        # our wires run square: a slanted one is redrawn between the same ends
        slanted = [w for w in wires if w[0] != w[2] and w[1] != w[3]]
        if slanted:
            # all together first, so that two that cross leave room for each
            # other; one by one if that finds nothing
            found = _squareAll(slanted, wires, points, [4000])
            if found is not None:
                wires, points = found
                notes["slanted wire redrawn square"] += len(slanted)
            else:
                for w in slanted:
                    legs = next(_squared(w, wires, points), None)
                    if legs is None:
                        notes["slanted wire that could not be redrawn square"] += 1
                        continue
                    notes["slanted wire redrawn square"] += 1
                    at = next(i for i, other in enumerate(wires) if other is w)
                    wires[at:at + 1] = legs
                    points |= {(leg[2], leg[3]) for leg in legs}
        split: list[list] = []
        for w in wires:
            cuts = sorted((p for p in points if _within(p, w[:2], w[2:4])),
                          key=lambda p: (p[0] - w[0]) ** 2 + (p[1] - w[1]) ** 2)
            ends = [(w[0], w[1])] + cuts + [(w[2], w[3])]
            for a, b in zip(ends, ends[1:]):
                split.append([a[0], a[1], b[0], b[1], ""])
        for x, y, name, _aside in ties:
            for w in split:
                if (x, y) in ((w[0], w[1]), (w[2], w[3])):
                    if w[4] and w[4] != name:
                        notes["two labels on one wire (the first is kept)"] += 1
                    elif not w[4]:
                        w[4] = name
        items: list = [{"viewType": "schematic", "schemaVersion": "1.0"},
                       {"snapGrid": [10, 10], "snapConnectDistance": 20}]
        for inst in instances:
            pins = inst.pop("_pins")
            marked = sorted(name for name, point in pins.items() if point in unused)
            if marked:
                inst["nc"] = marked
            items.append(inst)
        for w in split:
            items.append({"type": "scn", "st": [w[0], w[1]], "end": [w[2], w[3]],
                          "nam": w[4], "ns": 3 if w[4] else 0})
        items += ports + texts
        self._write(library, cell, "schematic", items)
        self.report.schematics.append((library, cell))
        return library, cell


def _note(text: str, x: int, y: int, height: int) -> dict:
    return {"type": "txt", "st": [x, y], "tc": text, "ff": "Arial", "fs": "Regular",
            "th": height, "ta": "Left", "to": "R0", "ang": 0, "fl": [1, 1]}


def stockFolders() -> list[Path]:
    """Folders where the source tool's own symbols are usually found."""
    import os

    places = [Path(p) for p in os.environ.get("XSCHEM_LIBRARY_PATH", "").split(":") if p]
    shared = [Path(p) for p in (os.environ.get("XSCHEM_SHAREDIR", ""), "/usr/share/xschem",
                                "/usr/local/share/xschem",
                                str(Path.home() / "share" / "xschem")) if p]
    for folder in shared:
        places += [folder / "xschem_library", folder / "xschem_library" / "devices"]
    return [place for place in places if place.is_dir()]


def importFiles(paths, destination: Path, searchPaths=(), taken=()) -> Report:
    """Read schematic (``.sch``) and symbol (``.sym``) files into ``destination``."""
    importer = Importer(destination, searchPaths, taken)
    for path in paths:
        path = Path(path)
        if path.suffix == ".sch":
            beside = path.with_suffix(".sym")
            if beside.is_file():
                importer.symbol(beside)
            importer.schematic(path)
        else:
            importer.symbol(path)
    return importer.report
