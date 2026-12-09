#    "Commons Clause" License Condition v1.0
#
#    The Software is provided to you by the Licensor under the License, as defined
#    below, subject to the following condition.
#
#    Without limiting other conditions in the License, the grant of rights under the
#    License will not include, and the License does not grant to you, the right to
#    Sell the Software.
#
#    Software: Revolution EDA
#    License: Mozilla Public License 2.0
#    Licensor: Revolution Semiconductor (Registered in the Netherlands)
#

"""A Tiny Tapeout analog tile: its frame, and the files a submission is made of.

Tiny Tapeout puts many small projects on one chip. An analog project is a block
drawn inside a tile of fixed size whose pins sit where a template says, handed in
as a layout, a LEF file that describes the pins, a Verilog module with no body and
a short description file. This module reads the template, draws the frame of the
tile, writes those files into a folder laid out the way Tiny Tapeout's project
repository is, and checks the result against the rules its submission workflow
applies to the layout. It does not run that workflow: the design rule check there
is Tiny Tapeout's own.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import gdstk

import revoedaEditor.fileio.layoutFile as layoutFile

POWER_NETS = {"VGND": "GROUND", "VDPWR": "POWER", "VAPWR": "POWER"}
_NAME = re.compile(r"[^A-Za-z0-9_$-]")
_BUSES = (("ui_in", "ui"), ("uo_out", "uo"), ("uio_in", "uio"), ("uio_out", "uio"),
          ("uio_oe", "uio"))


@dataclass(frozen=True)
class Pin:
    name: str
    direction: str
    layer: str
    box: tuple[int, int, int, int]  # left, bottom, right, top in nanometers


@dataclass(frozen=True)
class Template:
    width: int  # nanometers
    height: int
    pins: dict[str, Pin]

    def analogPins(self) -> list[Pin]:
        named = [p for p in self.pins.values() if p.name.startswith("ua[")]
        return sorted(named, key=lambda p: int(p.name[3:-1]))


@dataclass(frozen=True)
class Stripe:
    """A vertical power stripe: its net, left edge and width in microns."""
    net: str
    x: float
    width: float = 2.0


@dataclass
class Project:
    top: str
    title: str = ""
    author: str = ""
    description: str = ""
    tiles: str = "1x2"
    analogPins: int = 0
    usesVapwr: bool = False
    pinout: dict[str, str] = field(default_factory=dict)
    stripes: list[Stripe] = field(default_factory=lambda: [Stripe("VDPWR", 1.0),
                                                           Stripe("VGND", 4.0)])
    tieUnusedOutputs: bool = True

    def templateKey(self) -> str:
        return f"{self.tiles}_3v3" if self.usesVapwr else self.tiles


def tileRules(kitPath: Path) -> dict | None:
    """The kit's Tiny Tapeout data, or None when the kit has none."""
    path = Path(kitPath) / "tinytapeout" / "tile.json"
    if not path.is_file():
        return None
    rules = json.loads(path.read_text())
    rules["folder"] = str(path.parent)
    return rules


def templateFor(rules: dict, project: Project) -> Template:
    key = project.templateKey()
    if key not in rules["templates"]:
        raise ValueError(f"No tile template for {key}")
    return readTemplate(Path(rules["folder"]) / rules["templates"][key])


def readTemplate(path: Path) -> Template:
    """Read the tile size and the pins from a template in DEF format."""
    text = Path(path).read_text()
    units = re.search(r"UNITS DISTANCE MICRONS (\d+) ;", text)
    area = re.search(r"DIEAREA \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \) ;", text)
    section = re.search(r"^PINS \d+ ;(.*?)^END PINS", text, re.S | re.M)
    if not (units and area and section):
        raise ValueError(f"{path} is not a tile template")
    toNm = 1000 // int(units.group(1)) if int(units.group(1)) <= 1000 else None
    if not toNm:
        raise ValueError(f"{path} uses a unit finer than a nanometer")
    left, bottom, right, top = (int(v) * toNm for v in area.groups())
    if (left, bottom) != (0, 0):
        raise ValueError(f"{path} does not start at the origin")
    pins = {}
    entry = re.compile(
        r"- (\S+) \+ NET \S+ \+ DIRECTION (\S+) \+ USE \S+\s+\+ PORT\s+"
        r"\+ LAYER (\S+) \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)\s+"
        r"\+ PLACED \( (-?\d+) (-?\d+) \)")
    for name, direction, layer, lx, by, rx, ty, ox, oy in entry.findall(section.group(1)):
        lx, by, rx, ty, ox, oy = (int(v) * toNm for v in (lx, by, rx, ty, ox, oy))
        pins[name] = Pin(name, direction, layer, (ox + lx, oy + by, ox + rx, oy + ty))
    return Template(right, top, pins)


def _um(value: int) -> float:
    return value / 1000.0


def stripeBox(stripe: Stripe, template: Template, rules: dict) -> tuple[float, float, float, float]:
    """A stripe runs between the pin rows at the two ends of the tile."""
    clear = max((_um(p.box[3]) for p in template.pins.values() if p.box[1] == 0), default=0.0)
    roof = min((_um(p.box[1]) for p in template.pins.values()
                if p.box[3] == template.height), default=_um(template.height))
    gap = 4 * rules["pinSpacing"]
    return (stripe.x, clear + gap, stripe.x + stripe.width, roof - gap)


def unusedOutputs(project: Project, template: Template) -> list[Pin]:
    """Output pins the pinout leaves undescribed; they may not be left floating."""
    unused = []
    for pin in template.pins.values():
        if pin.direction != "OUTPUT":
            continue
        bus, index = pin.name[:-1].split("[")
        short = dict(_BUSES).get(bus, bus)
        if bus == "uio_oe" or not project.pinout.get(f"{short}[{index}]"):
            unused.append(pin)
    return sorted(unused, key=lambda p: p.box[0])


def frameCell(project: Project, template: Template, rules: dict) -> gdstk.Cell:
    """The tile's own shapes: boundary, pins, power stripes and tied-off outputs."""
    cell = gdstk.Cell(project.top)
    layer = rules["pinLayer"]
    width, height = _um(template.width), _um(template.height)
    cell.add(gdstk.rectangle((0, 0), (width, height), layer=rules["boundary"][0],
                             datatype=rules["boundary"][1]))

    def port(name, box):
        for purpose in ("drawing", "pin"):
            cell.add(gdstk.rectangle(box[:2], box[2:], layer=layer[purpose][0],
                                     datatype=layer[purpose][1]))
        center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        cell.add(gdstk.Label(name, center, layer=layer["label"][0],
                             texttype=layer["label"][1], magnification=0.25))

    for pin in template.pins.values():
        port(pin.name, tuple(_um(v) for v in pin.box))
    boxes = {}
    for stripe in project.stripes:
        boxes.setdefault(stripe.net, []).append(stripeBox(stripe, template, rules))
        port(stripe.net, boxes[stripe.net][-1])

    unused = unusedOutputs(project, template) if project.tieUnusedOutputs else []
    if unused and boxes.get("VGND"):
        tie = rules["tie"]
        ground = min(boxes["VGND"], key=lambda b: b[0])
        y = ground[3] - 2.0  # the bar's center, inside the stripe's reach
        half, pad, cut = tie["width"] / 2, tie["pad"] / 2, tie["cutSize"] / 2
        drawing = layer["drawing"]

        def stack(x):
            cell.add(gdstk.rectangle((x - pad, y - pad), (x + pad, y + pad),
                                     layer=drawing[0], datatype=drawing[1]))
            cell.add(gdstk.rectangle((x - cut, y - cut), (x + cut, y + cut),
                                     layer=tie["cut"][0], datatype=tie["cut"][1]))

        for pin in unused:
            left, bottom, right, _ = (_um(v) for v in pin.box)
            cell.add(gdstk.rectangle((left, y - pad), (right, bottom),
                                     layer=drawing[0], datatype=drawing[1]))
            stack((left + right) / 2)
        anchor = (ground[0] + ground[2]) / 2
        stack(anchor)
        xs = [anchor] + [(_um(p.box[0]) + _um(p.box[2])) / 2 for p in unused]
        cell.add(gdstk.rectangle((min(xs) - half, y - half), (max(xs) + half, y + half),
                                 layer=tie["drawing"][0], datatype=tie["drawing"][1]))
    return cell


def tileLibrary(project: Project, template: Template, rules: dict,
                design: gdstk.Cell | None = None,
                origin: tuple[float, float] = (0.0, 0.0)) -> gdstk.Library:
    """The frame with the design placed in it, as one library with one top cell."""
    library = gdstk.Library(unit=1e-6, precision=1e-9)
    top = frameCell(project, template, rules)
    library.add(top)
    if design is not None:
        top.add(gdstk.Reference(design, origin))
        library.add(design, *design.dependencies(True))
    return library


def _number(value: float) -> str:
    return f"{value:.3f}"


def lefText(project: Project, template: Template, rules: dict) -> str:
    """The abstract of the tile: its size, its pins and where routing may not go."""
    layer = rules["pinLayer"]["name"]
    width, height = _um(template.width), _um(template.height)
    lines = ["VERSION 5.7 ;", "  NOWIREEXTENSIONATPIN ON ;", '  DIVIDERCHAR "/" ;',
             '  BUSBITCHARS "[]" ;', f"MACRO {project.top}", "  CLASS BLOCK ;",
             f"  FOREIGN {project.top} ;", "  ORIGIN 0.000 0.000 ;",
             f"  SIZE {_number(width)} BY {_number(height)} ;"]

    def pin(name, direction, use, boxes):
        lines.extend([f"  PIN {name}", f"    DIRECTION {direction} ;", f"    USE {use} ;",
                      "    PORT", f"      LAYER {layer} ;"])
        lines.extend("        RECT " + " ".join(_number(v) for v in box) + " ;"
                     for box in boxes)
        lines.extend(["    END", f"  END {name}"])

    stripes = {}
    for stripe in project.stripes:
        stripes.setdefault(stripe.net, []).append(stripeBox(stripe, template, rules))
    for net, boxes in stripes.items():
        pin(net, "INOUT", POWER_NETS[net], boxes)
    for item in template.pins.values():
        pin(item.name, item.direction, "SIGNAL", [tuple(_um(v) for v in item.box)])

    lines.append("  OBS")
    gap = rules["pinSpacing"]
    for name in rules["obstructed"]:
        lines.append(f"      LAYER {name} ;")
        if name != layer:
            lines.append(f"        RECT 0.000 0.000 {_number(width)} {_number(height)} ;")
            continue
        # leave the pins and the stripes reachable on their own layer
        low = max((_um(p.box[3]) for p in template.pins.values() if p.box[1] == 0),
                  default=0.0) + gap
        high = min((_um(p.box[1]) for p in template.pins.values()
                    if p.box[3] == template.height), default=height) - gap
        edge = 0.0
        for box in sorted(b for boxes in stripes.values() for b in boxes):
            if box[0] - gap > edge:
                lines.append("        RECT " + " ".join(
                    _number(v) for v in (edge, low, box[0] - gap, high)) + " ;")
            edge = max(edge, box[2] + gap)
        if edge < width:
            lines.append("        RECT " + " ".join(
                _number(v) for v in (edge, low, width, high)) + " ;")
    lines.extend(["  END", f"END {project.top}", "END LIBRARY", ""])
    return "\n".join(lines)


def verilogText(project: Project) -> str:
    """The module with no body that stands for the block when the chip is assembled."""
    analog = "" if project.usesVapwr else "//"
    return f"""`default_nettype none

module {project.top} (
    input  wire       VGND,
    input  wire       VDPWR,    // 1.8v power supply
{analog}    input  wire       VAPWR,    // 3.3v power supply
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    inout  wire [7:0] ua,       // Analog pins, only ua[5:0] can be used
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

endmodule
"""


def _quoted(text: str) -> str:
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def infoText(project: Project) -> str:
    """The description file Tiny Tapeout reads the project's settings from."""
    lines = ["# Tiny Tapeout project information", "project:",
             f"  title:        {_quoted(project.title)}",
             f"  author:       {_quoted(project.author)}",
             '  discord:      ""',
             f"  description:  {_quoted(project.description)}",
             '  language:     "Analog"', "  clock_hz:     0", "",
             f"  tiles: {_quoted(project.tiles)}", "",
             f"  analog_pins: {project.analogPins}",
             f"  uses_vapwr: {'true' if project.usesVapwr else 'false'}", "",
             f"  top_module:  {_quoted(project.top)}", "",
             "  source_files:", '    - "project.v"', "", "pinout:"]
    for bus, count in (("ui", 8), ("uo", 8), ("uio", 8), ("ua", 6)):
        lines.extend(f"  {bus}[{i}]: {_quoted(project.pinout.get(f'{bus}[{i}]', ''))}"
                     for i in range(count))
        lines.append("")
    lines.extend(["# Do not change!", "yaml_version: 6", ""])
    return "\n".join(lines)


def workflowText(project: Project, rules: dict) -> str:
    """The workflow that hands the layout to Tiny Tapeout's checks on every push."""
    action = f"TinyTapeout/tt-gds-action/{{}}@{rules['shuttle']}"
    return f"""name: gds

on:
  push:
  workflow_dispatch:

jobs:
  gds:
    runs-on: ubuntu-26.04
    steps:
      - name: checkout repo
        uses: actions/checkout@v7
        with:
          submodules: recursive

      - name: Create and publish the GDS artifact
        uses: {action.format('custom_gds')}
        with:
          top_module: {project.top}
          gds_path: gds/{project.top}.gds
          lef_path: lef/{project.top}.lef
          verilog_path: src/project.v
          pdk: {rules['tech']}

  precheck:
    needs: gds
    runs-on: ubuntu-26.04
    steps:
      - name: Run Tiny Tapeout Precheck
        uses: {action.format('precheck')}

  viewer:
    needs: gds
    runs-on: ubuntu-26.04
    permissions:
      pages: write      # to deploy to Pages
      id-token: write   # to verify the deployment originates from an appropriate source
    steps:
      - uses: {action.format('viewer')}
"""


def writeSubmission(folder: Path, project: Project, template: Template, rules: dict,
                    library: gdstk.Library) -> list[Path]:
    """Write the project folder: layout, abstract, module, settings and workflow."""
    folder = Path(folder)
    files = {
        folder / "gds" / f"{project.top}.gds": None,
        folder / "lef" / f"{project.top}.lef": lefText(project, template, rules),
        folder / "src" / "project.v": verilogText(project),
        folder / "info.yaml": infoText(project),
        folder / ".github" / "workflows" / "gds.yaml": workflowText(project, rules),
    }
    notes = folder / "docs" / "info.md"
    if not notes.exists():
        files[notes] = (f"## How it works\n\n{project.description}\n\n"
                        "## How to test\n\n\n## External hardware\n\n")
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            library.write_gds(str(path))
        else:
            path.write_text(text)
    return list(files)


def _covers(polygons, box) -> bool:
    inset = 0.001
    corners = [(box[0] + inset, box[1] + inset), (box[2] - inset, box[1] + inset),
               (box[0] + inset, box[3] - inset), (box[2] - inset, box[3] - inset)]
    return any(all(polygon.contain(*corners)) for polygon in polygons)


def checkSubmission(folder: Path, project: Project, template: Template,
                    rules: dict) -> list[str]:
    """What Tiny Tapeout's layout checks would object to, as plain sentences.

    Covers the checks that look at names, layers, the boundary, the pins and the
    analog pins. The design rule check itself is run by Tiny Tapeout's workflow.
    """
    folder = Path(folder)
    problems = []
    if not project.top.startswith("tt_um_"):
        problems.append(f"The top cell is named {project.top}; the name must start with tt_um_.")
    usable = rules["analog"]["usable"]
    if not 0 <= project.analogPins <= usable:
        problems.append(f"{project.analogPins} analog pins asked for; a tile has 0 to {usable}.")
    if project.usesVapwr and project.analogPins < 1:
        problems.append("A project on the 3.3 V supply needs at least one analog pin.")

    gds = folder / "gds" / f"{project.top}.gds"
    if not gds.is_file():
        return problems + [f"{gds} is missing."]
    library = layoutFile.readLayout(gds)
    bad = sorted(c.name for c in library.cells if _NAME.search(c.name))
    if bad:
        problems.append("Cell names may hold only letters, digits, _, $ and -: "
                        + ", ".join(bad) + ".")
    tops = library.top_level()
    if len(tops) != 1 or tops[0].name != project.top:
        return problems + ["The file must have one top cell, named "
                           f"{project.top}; it has {', '.join(t.name for t in tops)}."]
    top = tops[0]
    used = library.layers_and_datatypes() | library.layers_and_texttypes()
    for name, pair in rules["forbidden"].items():
        if tuple(pair) in used:
            problems.append(f"{name} is used; Tiny Tapeout keeps that layer for its power grid.")

    width, height = _um(template.width), _um(template.height)
    (left, bottom), (right, roof) = top.bounding_box()
    box = tuple(round(v * 1000) for v in (left, bottom, right, roof))
    if box[0] < 0 or box[1] < 0 or box[2] > template.width or box[3] > template.height:
        problems.append(f"Shapes reach outside the {width} by {height} micron tile.")
    boundary = tuple(rules["boundary"])
    if not any((p.layer, p.datatype) == boundary and tuple(
            round(v * 1000) for point in p.bounding_box() for v in point)
            == (0, 0, template.width, template.height) for p in top.polygons):
        problems.append("The top cell has no boundary rectangle the size of the tile.")

    layer = rules["pinLayer"]
    onPin = gdstk.boolean([p for p in top.polygons
                           if (p.layer, p.datatype) == tuple(layer["pin"])], [], "or")
    for pin in template.pins.values():
        if not _covers(onPin, tuple(_um(v) for v in pin.box)):
            problems.append(f"Pin {pin.name} is not on {layer['name']} where the template puts it.")

    power = rules["power"]
    wanted = ["VGND", "VDPWR"] + (["VAPWR"] if project.usesVapwr else [])
    ports = [(p.name, tuple(_um(v) for v in p.box)) for p in template.pins.values()]
    for net in wanted:
        boxes = [stripeBox(s, template, rules) for s in project.stripes if s.net == net]
        if not boxes:
            problems.append(f"There is no {net} stripe.")
        for stripe in boxes:
            if not _covers(onPin, stripe):
                problems.append(f"The {net} stripe is not drawn as a pin on {layer['name']}.")
            if stripe[2] - stripe[0] < power["minWidth"] - 1e-9:
                problems.append(f"The {net} stripe is narrower than {power['minWidth']} microns.")
            if stripe[1] > power["edgeReach"] or height - stripe[3] > power["edgeReach"]:
                problems.append(f"The {net} stripe must come within {power['edgeReach']} "
                                "microns of the bottom and the top of the tile.")
            if stripe[0] < 0 or stripe[2] > width:
                problems.append(f"The {net} stripe is not inside the tile.")
            ports.append((net, stripe))
    if not project.usesVapwr and any(s.net == "VAPWR" for s in project.stripes):
        problems.append("There is a VAPWR stripe but the project does not use the 3.3 V supply.")
    for i, (first, a) in enumerate(ports):
        for second, b in ports[i + 1:]:
            if first != second and not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]):
                problems.append(f"Pins {first} and {second} overlap or touch.")

    flat = top.copy(project.top + "_flat").flatten()
    analog = rules["analog"]
    metal = [p for p in flat.polygons if (p.layer, p.datatype) == tuple(layer["drawing"])]
    cuts = [p for p in flat.polygons if (p.layer, p.datatype) == tuple(analog["cut"])]
    for index, pin in enumerate(template.analogPins()):
        rect = gdstk.rectangle(*[tuple(_um(v) for v in pin.box[:2]),
                                 tuple(_um(v) for v in pin.box[2:])])
        ring = gdstk.boolean(gdstk.offset(rect, analog["far"]),
                             gdstk.offset(rect, analog["near"]), "not")
        connected = bool(gdstk.boolean(metal, ring, "and")) or bool(
            gdstk.boolean(cuts, rect, "and"))
        described = bool(project.pinout.get(f"ua[{index}]"))
        if connected and index >= project.analogPins:
            problems.append(f"ua[{index}] is wired but only {project.analogPins} analog pins are asked for.")
        elif connected and not described:
            problems.append(f"ua[{index}] is wired but has no description in the pinout.")
        elif not connected and index < project.analogPins:
            problems.append(f"ua[{index}] is asked for but nothing is wired to it.")
        elif not connected and described:
            problems.append(f"ua[{index}] has a description but nothing is wired to it.")
    return problems
