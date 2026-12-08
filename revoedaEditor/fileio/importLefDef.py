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
"""Turns LEF cell abstracts and DEF designs into layouts.

LEF and DEF name layers the way the kit's place-and-route files do. The
kit's technology file says which of the editor's layers each of those is,
and its rules then give the mask layers (``magicTech``), so an abstract
comes out with the same pin shapes, pin text and blockage layers a full
layout carries.

No Qt here: files in, a layout library out.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import gdstk

import revoedaEditor.fileio.importMag as impmag
import revoedaEditor.fileio.lefDef as lefdef
import revoedaEditor.fileio.magicTech as mtech


@dataclass
class Report:
    cells: list = field(default_factory=list)
    notes: Counter = field(default_factory=Counter)

    def lines(self) -> list:
        return [f"{len(self.cells)} cell(s) read"] + \
            [f"{note}: {count}" for note, count in sorted(self.notes.items())]


def readLefFiles(paths) -> lefdef.Lef:
    """Several LEF files as one; technology files first, whatever the order
    given, since cells lean on the layers and vias they define."""
    lef = lefdef.Lef()
    texts = [Path(path).read_text(encoding="utf-8", errors="replace") for path in paths]
    for text in sorted(texts, key=lambda text: "\nMACRO " in "\n" + text):
        lefdef.readLef(text, lef)
    return lef


def _region(shape: lefdef.Shape) -> gdstk.Polygon:
    """A LEF shape in nanometers."""
    if shape.isRect:
        left, bottom, right, top = shape.box
        return gdstk.rectangle((round(left * 1000), round(bottom * 1000)),
                               (round(right * 1000), round(top * 1000)))
    return gdstk.Polygon([(round(x * 1000), round(y * 1000)) for x, y in shape.points])


def macroPaint(macro: lefdef.Macro, tech: mtech.Tech, notes: Counter):
    """A cell abstract on the editor's layers: what is drawn, and its pin labels."""
    paint = mtech.Paint(tech)
    labels = []
    for what, item in macro.order:
        if what == "pin":
            for port in item.ports:
                for shape in port:
                    kind = tech.lefLayers.get(shape.layer)
                    if kind is None:
                        notes[f"layer the technology does not place: {shape.layer}"] += 1
                        continue
                    paint.add(kind, [_region(shape)])
                    left, bottom, right, top = (round(v * 1000) for v in shape.box)
                    labels.append((kind, (left, bottom, right, top), item.name, True, 0))
        else:
            for shape in item:
                kind = tech.lefObstructions.get(shape.layer) or tech.lefLayers.get(shape.layer)
                if kind is None:
                    notes[f"layer the technology does not place: {shape.layer}"] += 1
                    continue
                paint.add(kind, [_region(shape)])
    return paint.layers, labels


def lefLibrary(lef: lefdef.Lef, techFile, names=None, styleName: str = ""):
    """Layout cells for the cell abstracts of a LEF, in microns, and a report."""
    tech = mtech.readTech(techFile)
    style = tech.outputStyle(styleName)
    report = Report()
    library = gdstk.Library(unit=1e-6, precision=1e-9)
    for name, macro in lef.macros.items():
        if names is not None and name not in names:
            continue
        paint, labels = macroPaint(macro, tech, report.notes)
        box = " ".join(str(round(value * 1000)) for value in macro.box)
        result = mtech.masks(tech, style, paint, labels, {"FIXED_BBOX": box}, 1.0)
        report.notes.update(result.notes)
        library.add(impmag.cellOf(name, result))
        report.cells.append(name)
    report.notes.update(tech.notes)
    return library, report


def _otherLayer(shapes: list, layer: str, routing: set) -> str:
    """The routing layer a via leads to from another."""
    for other, _box in shapes:
        if other != layer and other in routing:
            return other
    return layer


def designPaint(design: lefdef.Def, lef: lefdef.Lef, tech: mtech.Tech, style: mtech.Style,
                notes: Counter, progress=None):
    """A design's own wires, vias and pins on the editor's layers, in
    nanometers: what is drawn, the pin labels, and the outline as a property.
    ``progress(done, total)`` is called as the nets go by."""
    report = Report(notes=notes)
    scale = 1000 / design.units  # nanometers in a database unit
    routing = {name for name, layer in lef.layers.items() if layer.kind == "ROUTING"} \
        or set(tech.lefLayers)
    vias = {name: [(shape.layer, tuple(round(v * design.units) for v in shape.box))
                   for shape in shapes] for name, shapes in lef.vias.items()}
    vias.update(design.vias)
    labels = []
    boxes: dict = {}  # drawn layer -> its rectangles
    borders: dict = {}  # contact layer -> the border its cut rule keeps

    def add(layer: str, box: tuple) -> None:
        kind = tech.lefLayers.get(layer)
        if kind is None:
            report.notes[f"layer the technology does not place: {layer}"] += 1
            return
        left, bottom, right, top = (round(value * scale) for value in box)
        if kind in tech.contacts:  # a contact layer is drawn as the cut and its surround
            if kind not in borders:
                borders[kind] = -mtech.contactBox(tech, style, kind, (0, 0, 0, 0))[0]
            border = borders[kind]
            left, bottom, right, top = left - border, bottom - border, right + border, top + border
        if right > left and top > bottom:
            boxes.setdefault(kind, []).append(gdstk.rectangle((left, bottom), (right, top)))

    for count, net in enumerate(design.nets):
        if progress is not None and count % 500 == 0:
            progress(count, len(design.nets))
        for wire in net.wires:
            layer = wire.layer
            if wire.after:
                layer = _otherLayer(vias.get(wire.after, []), layer, routing)
            width = wire.width or round(
                (lef.layers[layer].width if layer in lef.layers else 0) * design.units)
            if not width:
                report.notes[f"wire on a layer with no width: {layer}"] += 1
                continue
            half = width / 2
            for (x0, y0, e0), (x1, y1, e1) in zip(wire.points, wire.points[1:]):
                # ordinary wires run half a width past their ends; supply wires stop at them
                reach0 = e0 if e0 is not None else (0 if net.special else half)
                reach1 = e1 if e1 is not None else (0 if net.special else half)
                if x0 == x1:
                    low, high = (y0 - reach0, y1 + reach1) if y0 <= y1 else (y1 - reach1, y0 + reach0)
                    add(layer, (x0 - half, low, x0 + half, high))
                elif y0 == y1:
                    low, high = (x0 - reach0, x1 + reach1) if x0 <= x1 else (x1 - reach1, x0 + reach0)
                    add(layer, (low, y0 - half, high, y0 + half))
                else:
                    report.notes["slanted wire: left out"] += 1
        for via in net.vias:
            shapes = vias.get(via.name)
            if shapes is None:
                report.notes[f"via not defined: {via.name}"] += 1
                continue
            for layer, (a, b, c, d) in shapes:
                add(layer, (via.at[0] + a, via.at[1] + b, via.at[0] + c, via.at[1] + d))
        for layer, box in net.rects:
            add(layer, box)
    for pin in design.pins:
        for layer, (a, b, c, d) in pin.shapes:
            (a, b), (c, d) = lefdef.turned((a, b), pin.orientation), lefdef.turned((c, d), pin.orientation)
            box = (pin.at[0] + min(a, c), pin.at[1] + min(b, d),
                   pin.at[0] + max(a, c), pin.at[1] + max(b, d))
            add(layer, box)
            kind = tech.lefLayers.get(layer)
            if kind is not None:
                labels.append((kind, tuple(round(v * scale) for v in box), pin.name, True, 0))
    # a contact stands over its metal whichever was drawn first, so each layer
    # is painted once: metal, then contacts
    paint = mtech.Paint(tech)
    for kind in sorted(boxes, key=lambda kind: kind in tech.contacts):
        paint.add(kind, boxes[kind])
    properties = {}
    if len(design.dieArea) >= 2:
        xs = [x for x, _y in design.dieArea]
        ys = [y for _x, y in design.dieArea]
        properties["FIXED_BBOX"] = " ".join(
            str(round(v * scale)) for v in (min(xs), min(ys), max(xs), max(ys)))
    return paint.layers, labels, properties


def defLibrary(design: lefdef.Def, lef: lefdef.Lef, techFile, styleName: str = "",
               progress=None):
    """A placed and routed design as a layout: one cell for the design, which
    places a cell for each kind of component it uses. Returns the library,
    the design cell's name and a report. ``progress(done, total, text)`` is
    called as the work goes on; a total of 0 means a step of unknown length."""
    tell = progress or (lambda done, total, text: None)
    tell(0, 0, "Reading the cells the design places")
    tech = mtech.readTech(techFile)
    style = tech.outputStyle(styleName)
    report = Report()
    library, _made = lefLibrary(lef, techFile, {c.macro for c in design.components}, styleName)
    report.notes.update(_made.notes)
    cells = {cell.name: cell for cell in library.cells}
    scale = 1000 / design.units  # nanometers in a database unit
    paint, labels, properties = designPaint(
        design, lef, tech, style, report.notes,
        lambda done, total: tell(done, total, "Drawing wires and vias"))
    tell(0, 0, "Working out mask layers")
    result = mtech.masks(tech, style, paint, labels, properties, 1.0)
    report.notes.update(result.notes)
    name = design.design or "design"
    top = impmag.cellOf(name, result)
    for count, component in enumerate(design.components):
        if count % 5000 == 0:
            tell(count, len(design.components), "Placing cells")
        if not component.status:
            report.notes["component not placed: left out"] += 1
            continue
        if component.macro not in cells:
            cells[component.macro] = gdstk.Cell(component.macro)
            library.add(cells[component.macro])
            report.notes[f"cell with no abstract: placed empty: {component.macro}"] += 1
        macro = lef.macros.get(component.macro)
        box = tuple(round(v * design.units) for v in macro.box) if macro else (0, 0, 0, 0)
        x, y = lefdef.placedOrigin(box, component.at, component.orientation)
        turns, mirrored = lefdef.ORIENTATIONS.get(component.orientation, (0, False))
        placed = gdstk.Reference(cells[component.macro], (x * scale / 1000, y * scale / 1000),
                                 rotation=turns * math.pi / 2, x_reflection=mirrored)
        placed.set_gds_property(61, component.name)  # the usual place for an instance's name
        top.add(placed)
    library.add(top)
    report.cells.append(name)
    return library, name, report
