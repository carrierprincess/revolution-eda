# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Foundry standard cells, fetched one at a time into a project library.

A kit names its standard cell library in ``config.json``::

    "standardCells": {"library": "<library name>", "prefix": "<cell name prefix>",
                      "source": "https://.../{family}/{cell}.{ext}"}

Each cell is published as a layout (``gds``), a transistor netlist (``spice``)
and a pin description (``lef``). ``fetch`` downloads the three; ``symbolItems``
draws a box symbol from the pins; ``writeViews`` puts the netlist and the
symbol in the cell's folder. The layout is imported by the application.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 32 * 1024 * 1024
_CELL = r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*"


class CellError(Exception):
    """A cell that cannot be fetched or read; the message is for the user."""


@dataclass(frozen=True)
class Pin:
    name: str
    direction: str = "Inout"  # Input, Output or Inout
    use: str = "Signal"  # Signal, Power or Ground


def cellNames(text: str, prefix: str) -> list[str]:
    """Short cell names out of what was typed: commas or spaces between them,
    with or without the library's prefix."""
    names = []
    for word in re.split(r"[\s,;]+", text.strip()):
        if not word:
            continue
        short = word[len(prefix):] if word.startswith(prefix) else word
        if not re.fullmatch(_CELL, short) or "_" not in short:
            raise CellError(f"'{word}' is not a cell name. A name ends in its drive "
                            f"strength, such as dfxtp_1 or inv_2.")
        if short not in names:
            names.append(short)
    if not names:
        raise CellError("Name at least one cell, such as dfxtp_1.")
    return names


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "RevoEDA"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - https only
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise CellError("The file is larger than RevoEDA will download.")
    return data


def fetch(short: str, settings: dict, folder: Path, download=_download) -> dict:
    """Download one cell's files into ``folder``; returns ``{"gds", "spice", "lef"}`` paths."""
    cell = settings["prefix"] + short
    family = short.rsplit("_", 1)[0]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for ext in ("gds", "spice", "lef"):
        url = settings["source"].format(family=family, cell=cell, ext=ext)
        try:
            data = download(url)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise CellError(f"The library has no cell {short}.") from error
            raise CellError(f"The server answered {error.code} for {short}.") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise CellError(f"Could not reach the cell library: {error}") from error
        files[ext] = folder / f"{cell}.{ext}"
        files[ext].write_bytes(data)
    return files


def subcircuitPins(spice: str) -> tuple[str, list[str]]:
    """Name and ordered pins of the first subcircuit in a netlist."""
    lines = spice.splitlines()
    for number, line in enumerate(lines):
        if not line.lstrip().lower().startswith(".subckt"):
            continue
        words = line.split()[1:]
        for more in lines[number + 1:]:
            if not more.lstrip().startswith("+"):
                break
            words += more.lstrip()[1:].split()
        words = [w for w in words if "=" not in w]
        if len(words) >= 2:
            return words[0], words[1:]
    raise CellError("The cell's netlist has no subcircuit.")


def lefPins(lef: str) -> dict[str, Pin]:
    """Direction and use of each pin in a LEF macro."""
    pins = {}
    for name, body in re.findall(r"^\s*PIN\s+(\S+)(.*?)^\s*END\s+\1\s*$", lef, re.S | re.M):
        direction = re.search(r"DIRECTION\s+(\w+)", body)
        use = re.search(r"USE\s+(\w+)", body)
        pins[name] = Pin(name,
                         {"INPUT": "Input", "OUTPUT": "Output"}.get(
                             direction.group(1).upper() if direction else "", "Inout"),
                         {"POWER": "Power", "GROUND": "Ground"}.get(
                             use.group(1).upper() if use else "", "Signal"))
    return pins


def symbolItems(cellName: str, subcircuit: str, pins: list[Pin], spiceFile: str) -> list[dict]:
    """A box symbol: inputs on the left, outputs on the right, supplies above
    and below, pins in the netlist's order."""
    left = [p for p in pins if p.use == "Signal" and p.direction != "Output"]
    right = [p for p in pins if p.use == "Signal" and p.direction == "Output"]
    top = [p for p in pins if p.use == "Power"]
    bottom = [p for p in pins if p.use == "Ground"]
    half = 10 * max(2, len(left), len(right))
    wide = 10 * max(4, 4 * len(top), 4 * len(bottom))

    def line(x1, y1, x2, y2):
        return {"type": "line", "st": [x1, y1], "end": [x2, y2], "loc": [0, 0], "ang": 0,
                "fl": [1, 1]}

    def label(name, definition, text, x, y, height, visible=True, use="Instance",
              kind="NLPLabel"):
        return {"type": "label", "st": [x, y], "nam": name, "def": definition, "txt": text,
                "val": text, "vis": visible, "lt": kind, "ht": height, "al": "Left",
                "or": "R0", "use": use, "loc": [0, 0], "fl": [1, 1]}

    items = [{"viewType": "symbol", "schemaVersion": "1.0"}, {"snapGrid": [10, 10]},
             line(-wide, -half, wide, -half), line(wide, -half, wide, half),
             line(wide, half, -wide, half), line(-wide, half, -wide, -half)]
    placed = []

    def side(group, fixed, along, horizontal):
        pitch = 40 if horizontal else 20
        start = -(pitch // 2) * (len(group) - 1)
        for index, pin in enumerate(group):
            offset = start + pitch * index
            x, y = (offset, fixed) if horizontal else (fixed, offset)
            inner = (x, along) if horizontal else (along, y)
            items.append(line(x, y, *inner))
            placed.append((pin, x, y))
            tx = x + 3 if horizontal else (inner[0] + 4 if fixed < 0 else inner[0] - 6 * len(pin.name) - 2)
            ty = (inner[1] + 2 if fixed < 0 else inner[1] - 12) if horizontal else y - 6
            items.append(label(pin.name, pin.name, pin.name, tx, ty, 7, use="Note",
                               kind="Normal"))

    side(left, -wide - 20, -wide, False)
    side(right, wide + 20, wide, False)
    side(top, -half - 20, -half, True)
    side(bottom, half + 20, half, True)
    for pin, x, y in placed:
        items.append({"type": "pin", "st": [x, y], "nam": pin.name, "pd": pin.direction,
                      "pt": pin.use, "loc": [0, 0], "ang": 0, "fl": [1, 1]})
    order = ",".join(p.name for p in pins)
    items += [{"type": "attr", "nam": "pinOrder", "def": order},
              {"type": "attr", "nam": "SpiceIncludeLine", "def": spiceFile},
              {"type": "attr", "nam": "SpiceNetlistLine", "def": f"@instName %pinOrder {subcircuit}"},
              {"type": "attr", "nam": "lvsNetlistLine", "def": f"@instName %pinOrder {subcircuit}"},
              label("@instName", "[@instName]", "X1", wide + 4, -half - 14, 9),
              label("@cellName", "[@cellName]", cellName, wide + 4, half + 4, 8)]
    return items


def writeViews(cellFolder: Path, short: str, files: dict) -> list[Pin]:
    """The cell's netlist and symbol views in ``cellFolder``; returns its pins."""
    cellFolder = Path(cellFolder)
    cellFolder.mkdir(parents=True, exist_ok=True)
    spice = Path(files["spice"]).read_text(encoding="utf-8", errors="replace")
    subcircuit, order = subcircuitPins(spice)
    known = lefPins(Path(files["lef"]).read_text(encoding="utf-8", errors="replace"))
    pins = [known.get(name, Pin(name)) for name in order]
    # the well pins are often left without a use in the pin file
    wells = {"VPB": "Power", "VNB": "Ground"}
    pins = [Pin(p.name, p.direction, wells[p.name]) if p.name in wells and p.use == "Signal"
            else p for p in pins]
    netlist = cellFolder / f"{subcircuit}.spice"
    netlist.write_text(spice, encoding="utf-8")
    (cellFolder / "spice.json").write_text(json.dumps(
        [{"cellView": "spice"}, {"filePath": netlist.name},
         {"subcktParams": {"name": subcircuit, "pins": order, "params": {}}}], indent=4),
        encoding="utf-8")
    (cellFolder / "symbol.json").write_text(json.dumps(
        symbolItems(short, subcircuit, pins, netlist.name), indent=1), encoding="utf-8")
    return pins
