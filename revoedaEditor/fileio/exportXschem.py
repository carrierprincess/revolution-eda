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
"""Write native schematics and symbols as xschem files.

A schematic view becomes a ``.sch`` file and every symbol it places a
``.sym`` file beside it, in a folder named after the symbol's library. A
placed cell that has a schematic of its own is written too, so a hierarchy
goes out whole.

Nothing here needs a window: the views are read as records.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

SCALE = 2  # our 20-unit grid lands on xschem's 10
HEADER = "v {xschem version=3.4.4 file_version=1.2}\n"
PIN_SYMBOLS = {"Input": "devices/ipin.sym", "Output": "devices/opin.sym",
               "Inout": "devices/iopin.sym"}
DIRECTIONS = {"Input": "in", "Output": "out", "Inout": "inout"}


@dataclass
class Report:
    files: list = field(default_factory=list)
    notes: Counter = field(default_factory=Counter)

    def lines(self) -> list:
        return [f"{len(self.files)} file(s) written"] + \
            [f"{note}: {count}" for note, count in sorted(self.notes.items())]


def _n(value) -> str:
    """A length in xschem's units, without a trailing ``.0``."""
    value = value / SCALE
    return str(int(value)) if value == int(value) else f"{value:g}"


def busName(name: str) -> str:
    """A net or instance name in xschem's spelling: ``D<7:0>`` becomes ``D[7:0]``."""
    return re.sub(r"<(\d+(?::\d+)?)>", r"[\1]", name)


def _quoted(value: str) -> str:
    """A property value: quoted when it has a space or a quote in it."""
    value = str(value)
    if value == "" or re.search(r'[\s"{}\\]', value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return value


def _braced(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def orientation(angle: float, flip) -> tuple[int, int]:
    """xschem's quarter turns and left-right flip for one of our instances.
    We flip after turning; a top-bottom flip is a left-right one turned half
    round."""
    turns = round(float(angle or 0) / 90) % 4
    flipX, flipY = (flip or [1, 1])[:2]
    if flipY < 0:
        turns, flipX = (turns + 2) % 4, -flipX
    if flipX < 0:
        return (-turns) % 4, 1
    return turns, 0


def _records(path: Path) -> list:
    try:
        found = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []


def _default(definition: str, value: str = "") -> str:
    """The value a label starts with: the last part of ``[@w:w=%:w=1.0]``."""
    match = re.fullmatch(r"\[@\w+:(.*?):(.*)\]", definition or "")
    if not match:
        return value or ""
    shape, default = match.group(1), match.group(2)
    lead = shape.split("%")[0]
    return default[len(lead):] if lead and default.startswith(lead) else default


def symbolText(items: list, cell: str, hasSchematic: bool, notes: Counter) -> str:
    """A symbol view as the text of a ``.sym`` file."""
    attrs = {item.get("nam"): item.get("def", "") for item in items if item.get("type") == "attr"}
    pins = [item for item in items if item.get("type") == "pin"]
    labels = [item for item in items if item.get("type") == "label"]
    order = [name for name in attrs.get("pinOrder", "").split(",") if name]
    pins.sort(key=lambda pin: order.index(pin["nam"]) if pin.get("nam") in order else len(order))
    template = {}
    for label in labels:
        name = label.get("nam", "")
        if name == "@instName":
            first = label.get("val") or label.get("txt") or ""
            template["name"] = first if re.fullmatch(r"[A-Za-z]\w*", first) else "X1"
        elif name.startswith("@") and name != "@cellName" and label.get("lt") == "NLPLabel":
            default = _default(label.get("def", ""), label.get("val", ""))
            if default != "":
                template[name[1:]] = default
    template = {"name": template.pop("name", "X1"), **template}
    # a supply taken by name is not a drawn pin over there: it is a value
    # of the instance that names the net
    byName = {}
    for pin in pins:
        match = re.fullmatch(r"\[@(\w+):(.*)\]", pin.get("nx") or "")
        if match:
            byName[pin["nam"]] = match.group(1)
            template.setdefault(match.group(1), match.group(2))
    drawn = [pin for pin in pins if pin.get("nam") not in byName]
    pinList = "@pinlist"
    if byName:
        pinList = " ".join(f"@{byName[pin['nam']]}" if pin["nam"] in byName
                           else f"@@{busName(pin['nam'])}" for pin in pins)

    line = attrs.get("SpiceNetlistLine", "")
    ignored = "NetlistIgnore" in attrs and not line
    if ignored:
        # it stays on the sheet and writes nothing to the netlist
        kind, form = "primitive" if pins else "logo", ""
    elif hasSchematic or not line:
        kind, form = "subcircuit", f"@name {pinList} @symname"
    else:
        kind = "primitive"

        def swap(match):
            word = match.group(0)
            if word == "@instName":
                return "@name"
            if word == "@cellName":
                return "@symname"
            if word == "%pinOrder":
                return pinList
            if word.startswith("%"):
                value = attrs.get(word[1:])
                if value is None:
                    value = next((_default(label.get("def", ""), label.get("val", ""))
                                  for label in labels if label.get("nam") == "@" + word[1:]), "")
                return value
            return word
        form = re.sub(r"[@%]\w+", swap, line)
        # inside a formula a value's name has to end at a space over there
        form = re.sub(r"'[^']*'", lambda quoted: re.sub(r"(@\w+)(?=[^\s@\w])", r"\1 ",
                                                        quoted.group(0)), form)
    lines = [HEADER.rstrip("\n"), "G {}"]
    about = [f"type={kind}"]
    if ignored and pins:
        about.append("spice_ignore=true")
    if form:
        about.append("format=" + _quoted(form))
    shown = " ".join(f"{name}={_quoted(value)}" for name, value in template.items())
    about.append("template=" + _quoted(shown))
    if byName:
        about.append("extra=" + _quoted(" ".join(dict.fromkeys(byName.values()))))
    lines.append("K {" + _braced("\n".join(about)) + "\n}")
    lines += ["V {}", "S {}", "E {}"]
    for item in items:
        kind = item.get("type")
        if kind == "line":
            (x1, y1), (x2, y2) = item["st"], item["end"]
            lines.append(f"L 4 {_n(x1)} {_n(y1)} {_n(x2)} {_n(y2)} {{}}")
        elif kind == "rect":
            if "rect" in item:  # left, top, right, bottom
                x1, y1, x2, y2 = item["rect"]
            else:
                (x1, y1), (x2, y2) = item["st"], item["end"]
            lines.append(f"B 4 {_n(min(x1, x2))} {_n(min(y1, y2))} {_n(max(x1, x2))} "
                         f"{_n(max(y1, y2))} {{}}")
        elif kind == "circle":
            (cx, cy), (ex, ey) = item["cen"], item["end"]
            radius = ((ex - cx) ** 2 + (ey - cy) ** 2) ** 0.5
            lines.append(f"A 4 {_n(cx)} {_n(cy)} {_n(radius)} 0 360 {{}}")
        elif kind == "arc":
            notes["arc in a symbol: left out"] += 1
        elif kind == "polygon":
            points = item.get("ps") or item.get("points") or []
            if points:
                flat = " ".join(f"{_n(x)} {_n(y)}" for x, y in points)
                lines.append(f"P 4 {len(points)} {flat} {{}}")
    for pin in drawn:
        x, y = pin["st"]
        half = 2.5 * SCALE
        about = f"name={busName(pin.get('nam', ''))} dir={DIRECTIONS.get(pin.get('pd'), 'inout')}"
        lines.append(f"B 5 {_n(x - half)} {_n(y - half)} {_n(x + half)} {_n(y + half)} {{{about}}}")
    for label in labels:
        if not label.get("vis", True):
            continue
        name = label.get("nam", "")
        if name == "@instName":
            text = "@name"
        elif name == "@cellName":
            text = "@symname"
        elif name.startswith("@") and label.get("lt") == "NLPLabel":
            shape = re.fullmatch(r"\[@\w+:(.*?):.*\]", label.get("def", ""))
            text = (shape.group(1) if shape else "%").replace("%", name)
        else:
            text = label.get("txt") or label.get("def") or ""
        if not text:
            continue
        x, y = label["st"]
        size = max(0.1, float(label.get("ht", 10)) / (30 * SCALE))
        turned = 3 if label.get("or") == "R270" else 0
        flipped = 1 if label.get("al") == "Right" else 0
        lines.append(f"T {{{_braced(text)}}} {_n(x)} {_n(y)} {turned} {flipped} "
                     f"{size:g} {size:g} {{}}")
    return "\n".join(lines) + "\n"


class Exporter:
    def __init__(self, libraries: dict, destination: Path):
        self.libraries = {name: Path(path) for name, path in libraries.items()}
        self.destination = Path(destination)
        self.report = Report()
        self.done: set = set()
        self.byName: dict = {}

    def _view(self, library: str, cell: str, view: str) -> Path | None:
        folder = self.libraries.get(library)
        path = folder / cell / f"{view}.json" if folder else None
        return path if path is not None and path.exists() else None

    def _save(self, relative: str, text: str) -> None:
        path = self.destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.report.files.append(path)

    def symbol(self, library: str, cell: str) -> str | None:
        """Write a cell's symbol, and its schematic if it has one. Returns
        the name instances place it by."""
        reference = f"{library}/{cell}.sym"
        if (library, cell) in self.done:
            return reference
        path = self._view(library, cell, "symbol")
        if path is None:
            self.report.notes[f"symbol not found: {library}/{cell}"] += 1
            return None
        self.done.add((library, cell))
        hasSchematic = self._view(library, cell, "schematic") is not None
        items = _records(path)
        # pins that follow a net by name, and the value of the instance that names it
        self.byName[(library, cell)] = {
            pin["nam"]: match.group(1) for pin in items if pin.get("type") == "pin"
            for match in [re.fullmatch(r"\[@(\w+):(.*)\]", pin.get("nx") or "")] if match}
        self._save(reference, symbolText(items, cell, hasSchematic, self.report.notes))
        if hasSchematic:
            self.schematic(library, cell, f"{library}/{cell}.sch")
        return reference

    def schematic(self, library: str, cell: str, relative: str | None = None) -> Path | None:
        """Write a cell's schematic and everything it places."""
        path = self._view(library, cell, "schematic")
        if path is None:
            self.report.notes[f"schematic not found: {library}/{cell}"] += 1
            return None
        items = _records(path)
        lines = [HEADER.rstrip("\n"), "G {}", "K {}", "V {}", "S {}", "E {}"]
        count = 0
        # wires that share a name and an end are one stretch: one label does for it
        group: dict = {}

        def root(point):
            while group.setdefault(point, point) != point:
                point = group[point]
            return point

        named = [item for item in items if item.get("type") == "scn"
                 and item.get("nam") and item.get("ns")]
        for item in named:
            a, b = (item["nam"], *item["st"]), (item["nam"], *item["end"])
            group[root(a)] = root(b)
        labelled = set()
        for item in items:
            kind = item.get("type")
            if kind == "scn":
                (x1, y1), (x2, y2) = item["st"], item["end"]
                name = busName(item.get("nam") or "")
                given = bool(name and item.get("ns"))
                lines.append(f"N {_n(x1)} {_n(y1)} {_n(x2)} {_n(y2)} {{}}")
                stretch = root((item["nam"], x1, y1)) if given else None
                if given and stretch not in labelled:
                    # a name holds only through a label on the wire; a name
                    # that ends in "!" is known in every cell
                    labelled.add(stretch)
                    count += 1
                    symbol, shown = "lab_wire.sym", name
                    if name.lower() == "gnd!":
                        symbol, shown = "gnd.sym", "GND"
                    elif name.endswith("!"):
                        symbol, shown = "vdd.sym", name[:-1]
                    about = _braced(f"name=l{count} lab={_quoted(shown)}")
                    lines.append(f"C {{devices/{symbol}}} {_n(x1)} {_n(y1)} 0 0 {{{about}}}")
            elif kind == "scp":
                x, y = item["st"]
                turns, flipped = orientation(item.get("ang", 0), item.get("fl"))
                count += 1
                about = _braced(f"name=p{count} lab={_quoted(busName(item.get('pn', '')))}")
                symbol = PIN_SYMBOLS.get(item.get("pd"), PIN_SYMBOLS["Inout"])
                lines.append(f"C {{{symbol}}} {_n(x)} {_n(y)} {turns} {flipped} {{{about}}}")
            elif kind == "sys":
                reference = self.symbol(item.get("lib", ""), item.get("cell", ""))
                if reference is None:
                    continue
                x, y = item["loc"]
                turns, flipped = orientation(item.get("ang", 0), item.get("fl"))
                about = [f"name={_quoted(busName(item.get('nam', '')))}"]
                for name, value in (item.get("ld") or {}).items():
                    if name in ("@instName", "@cellName") or not name.startswith("@"):
                        continue
                    value = value[0] if isinstance(value, (list, tuple)) else value
                    about.append(f"{name[1:]}={_quoted(value)}")
                params = self.byName.get((item.get("lib", ""), item.get("cell", "")), {})
                for pin, net in (item.get("nst") or {}).items():
                    about.append(f"{params.get(pin, pin)}={_quoted(busName(net))}")
                lines.append(f"C {{{reference}}} {_n(x)} {_n(y)} {turns} {flipped} "
                             f"{{{_braced(' '.join(about))}}}")
            elif kind == "txt" and item.get("nl"):
                # text that goes into the netlist when this sheet is the top
                # one: simulation commands
                x, y = item["st"]
                count += 1
                about = _braced(f"name=s{count} only_toplevel=true "
                                f"value={_quoted(item.get('tc', ''))}")
                lines.append(f"C {{devices/code_shown.sym}} {_n(x)} {_n(y)} 0 0 {{{about}}}")
            elif kind == "txt":
                x, y = item["st"]
                size = max(0.1, float(item.get("th", 10)) / (30 * SCALE))
                lines.append(f"T {{{_braced(item.get('tc', ''))}}} {_n(x)} {_n(y)} 0 0 "
                             f"{size:g} {size:g} {{}}")
        relative = relative or f"{cell}.sch"
        self._save(relative, "\n".join(lines) + "\n")
        return self.destination / relative


def exportSchematic(libraries: dict, library: str, cell: str, destination) -> Report:
    """Write one schematic, the symbols it places and the schematics under
    them into a folder. ``libraries`` maps a library's name to its folder."""
    exporter = Exporter(libraries, Path(destination))
    exporter.schematic(library, cell)
    return exporter.report
