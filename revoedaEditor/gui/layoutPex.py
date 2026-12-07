# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Parasitic extraction for the layout editor.

Extracts the open layout's devices and nets, compares them with the cell's
schematic, computes the wiring capacitance of each net to the substrate and
to the other nets, and writes the result into the cell as an extracted view
(``<cell>.pex.spice``) that a testbench can simulate in place of the
schematic. A docked panel lists the capacitance per net.

With wiring resistance on (the default), every piece of wiring becomes a
resistor network between its contacts, pins and device terminals.
"""

from __future__ import annotations

import json
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDockWidget, QHBoxLayout, QLabel, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import revoedaEditor.backend.libBackEnd as libb
import revoedaEditor.common.lvsEngine as lvs
import revoedaEditor.gui.layoutDrc as ldrc
import revoedaEditor.gui.layoutLvs as llvs
from revoedaEditor.backend.pdkLoader import _get_pdk_path
from revoedaEditor.rcextraction.extractor import extract
from revoedaEditor.rcextraction.fromLayout import buildDatabase, buildNetwork
from revoedaEditor.rcextraction.netlist import get_writer
from revoedaEditor.rcextraction.tech import load_tech_file

VIEW_NAME = "pex_spice"
SUFFIX = ".pex.spice"


def techPath() -> Path | None:
    """The active PDK's parasitics technology file, or None when it has none."""
    table = llvs.extractTablePath()
    if table is None:
        return None
    section = lvs.loadExtractTable(table).get("parasitics") or {}
    if not section.get("tech"):
        return None
    path = _get_pdk_path() / section["tech"]
    return path if path.is_file() else None


@dataclass
class Extraction:
    cellName: str
    matched: bool
    comparison: str
    path: Path
    devices: int
    ground: dict = field(default_factory=dict)  # net -> fF to the substrate
    coupling: dict = field(default_factory=dict)  # (net, net) -> fF
    resistors: dict = field(default_factory=dict)  # net -> number of resistors
    withResistance: bool = False
    seconds: float = 0.0

    @property
    def total(self) -> float:
        return sum(self.ground.values()) + sum(self.coupling.values())


def schematicPorts(schematicEditor) -> list:
    """Pin names of the cell in the order its sub-circuit lists them."""
    from revoedaEditor.netlisting.xyceNetlist import xyceNetlist
    path = Path(tempfile.mkdtemp(prefix="revoeda_pex_")) / f"{schematicEditor.cellName}.cir"
    xyceNetlist(schematicEditor, path, False, True).writeNetlist()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        tokens = line.split()
        if (len(tokens) > 1 and tokens[0].lower() == ".subckt"
                and tokens[1].lower() == schematicEditor.cellName.lower()):
            return [t for t in tokens[2:] if "=" not in t]
    return []


def symbolPinOrder(editor) -> list:
    """The cell symbol's ``pinOrder``: the order instances of the cell are netlisted in."""
    path = Path(editor.cellItem.cellPath) / "symbol.json"
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    for item in items:
        if isinstance(item, dict) and item.get("type") == "attr" and item.get("nam") == "pinOrder":
            return [name.strip() for name in str(item.get("def", "")).split(",") if name.strip()]
    return []


def extractEditor(editor, coupling: bool = True, resistance: bool = True) -> Extraction:
    """Extract the editor's layout and write the cell's extracted view."""
    started = time.perf_counter()
    tablePath, tech = llvs.extractTablePath(), techPath()
    if tablePath is None or tech is None:
        raise FileNotFoundError("The active PDK has no parasitics technology file.")
    table = lvs.loadExtractTable(tablePath)
    scene = editor.centralW.scene
    shapes = ldrc.sceneShapes(scene)
    layout = lvs.extract(table, shapes, llvs.scenePins(scene))
    ports = sorted(name for name in layout.netNames.values() if name != "substrate")
    matched, verdict, rename = False, "No schematic to compare with.", {}
    schematic = llvs.schematicEditorFor(editor)
    if schematic is not None:
        netlist = lvs.parseNetlist(llvs.schematicNetlistText(schematic), lvs.tableModels(table),
                                   float(table.get("netlist_scale", 1.0)))
        result = lvs.compare(layout, netlist)
        matched, verdict = result.matched, result.summary
        if matched:
            rename = {a: b for a, b in result.netPairs if a and b}
        ports = symbolPinOrder(editor) or schematicPorts(schematic) or ports
    if resistance:
        extracted, _notes = buildNetwork(table, shapes, layout, editor.cellName, ports, tech,
                                         rename, coupling)
    else:
        database = buildDatabase(table, shapes, layout, editor.cellName, ports, tech, matched,
                                 rename)
        extracted = extract(database, load_tech_file(tech, corner="nom"), coupling=coupling,
                            resistance=False)
    cellDir = Path(editor.cellItem.cellPath)
    path = cellDir / f"{editor.cellName}{SUFFIX}"
    get_writer("spice").write(extracted, path)
    stub = cellDir / f"{VIEW_NAME}.json"
    stub.write_text(json.dumps([{"viewType": VIEW_NAME}, {"filePath": path.name}], indent=2),
                    encoding="utf-8")
    cellItem = editor.cellItem
    if not any(cellItem.child(row).viewName == VIEW_NAME for row in range(cellItem.rowCount())):
        cellItem.appendRow(libb.viewItem(stub))
    out = Extraction(editor.cellName, matched, verdict, path, len(extracted.devices),
                     withResistance=resistance)
    for resistor in extracted.resistors:
        out.resistors[resistor.net] = out.resistors.get(resistor.net, 0) + 1
    for capacitor in extracted.capacitors:
        a, b = str(capacitor.net1 or capacitor.node1), str(capacitor.net2 or capacitor.node2)
        if b in ("0", "gnd", "GND"):
            out.ground[a] = out.ground.get(a, 0.0) + capacitor.value
        elif a in ("0", "gnd", "GND"):
            out.ground[b] = out.ground.get(b, 0.0) + capacitor.value
        else:
            key = tuple(sorted((a, b)))
            out.coupling[key] = out.coupling.get(key, 0.0) + capacitor.value
    out.seconds = time.perf_counter() - started
    return out


class pexPanel(QDockWidget):
    """Extracted capacitance per net, docked in a layout editor."""

    def __init__(self, editor):
        super().__init__("Parasitics", editor)
        self.editor = editor
        self.setObjectName("layoutParasiticsPanel")
        self.lastResult: Extraction | None = None
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        self.summary = QLabel("Not run yet.")
        self.summary.setWordWrap(True)
        bar.addWidget(self.summary, 1)
        self.resistanceCheck = QCheckBox("Wiring resistance")
        self.resistanceCheck.setChecked(True)
        self.resistanceCheck.setToolTip("Off: wiring capacitance only, each net one node")
        self.resistanceCheck.toggled.connect(lambda _on: self.run())
        bar.addWidget(self.resistanceCheck)
        self.runButton = QPushButton("Run again")
        self.runButton.clicked.connect(self.run)
        bar.addWidget(self.runButton)
        layout.addLayout(bar)
        self.tree = QTreeWidget(body)
        self.tree.setHeaderLabels(["Net", "To substrate (fF)", "To other nets (fF)", "Resistors"])
        layout.addWidget(self.tree, 1)
        self.setWidget(body)

    def run(self) -> None:
        self.tree.clear()
        try:
            result = extractEditor(self.editor, resistance=self.resistanceCheck.isChecked())
        except Exception as error:  # noqa: BLE001 - report instead of crashing the editor
            self.lastResult = None
            self.summary.setText(f"Could not extract: {error}")
            self.summary.setStyleSheet("")
            self.editor.logger.error(f"Parasitic extraction failed: {error}")
            return
        self.lastResult = result
        state = "layout matches schematic" if result.matched else f"NOT verified: {result.comparison}"
        self.summary.setText(
            f"{result.devices} device(s), {result.total:.3f} fF of wiring capacitance, "
            + (f"{sum(result.resistors.values())} wiring resistor(s), "
               if result.withResistance else "no wiring resistance, ")
            + f"written to {result.path.name} ({state}; {result.seconds:.2f} s).")
        self.summary.setStyleSheet(
            "font-weight: bold; color: %s;" % ("#3fb950" if result.matched else "#d29922"))
        nets = sorted(set(result.ground) | {n for pair in result.coupling for n in pair}
                      | set(result.resistors))
        for net in nets:
            partners = {(a if b == net else b): value
                        for (a, b), value in result.coupling.items() if net in (a, b)}
            row = QTreeWidgetItem([net, f"{result.ground.get(net, 0.0):.4f}",
                                   f"{sum(partners.values()):.4f}",
                                   str(result.resistors.get(net, 0))
                                   if result.withResistance else ""])
            self.tree.addTopLevelItem(row)
            for other, value in sorted(partners.items(), key=lambda item: -item[1]):
                row.addChild(QTreeWidgetItem([f"to {other}", "", f"{value:.4f}"]))
        self.tree.expandAll()  # size the first column for the indented partner rows too
        for column in range(4):
            self.tree.resizeColumnToContents(column)
        self.tree.collapseAll()
        self.editor.logger.info(
            f"Parasitics of {result.cellName}: {result.total:.3f} fF, {result.path}")


def runParasiticExtraction(editor) -> pexPanel:
    """Check ▸ Extract Parasitics: extract, write the view and show the panel."""
    panel = getattr(editor, "_pexPanel", None)
    if panel is None:
        panel = pexPanel(editor)
        editor._pexPanel = panel
        editor.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, panel)
        for other in (getattr(editor, "_lvsPanel", None), getattr(editor, "_drcPanel", None)):
            if other is not None:
                editor.tabifyDockWidget(other, panel)
                break
    panel.show()
    panel.raise_()
    panel.run()
    return panel
