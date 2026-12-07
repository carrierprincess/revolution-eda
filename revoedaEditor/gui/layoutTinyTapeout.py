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

"""Tiny Tapeout from the layout editor: start a tile, write the submission."""

from __future__ import annotations

import re
import json
import tempfile
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QHBoxLayout, QLineEdit,
                               QPushButton, QSpinBox, QVBoxLayout, QFileDialog)

import gdstk

import revoedaEditor.backend.tinyTapeout as tt
import revoedaEditor.fileio.exportGDS as gdse
from revoedaEditor.backend.pdkLoader import _get_pdk_path, importPDKModule

SETTINGS_FILE = "tinytapeout.json"


def tileRules() -> dict | None:
    """The active PDK's Tiny Tapeout data, or None when it has none."""
    try:
        return tt.tileRules(_get_pdk_path())
    except Exception:  # noqa: BLE001 - no PDK configured
        return None


def projectToDict(project: tt.Project, folder: str = "") -> dict:
    return {"top": project.top, "title": project.title, "author": project.author,
            "description": project.description, "tiles": project.tiles,
            "analogPins": project.analogPins, "usesVapwr": project.usesVapwr,
            "pinout": project.pinout, "folder": folder,
            "stripes": [[s.net, s.x, s.width] for s in project.stripes]}


def projectFromDict(data: dict) -> tt.Project:
    project = tt.Project(data["top"])
    for key in ("title", "author", "description", "tiles", "analogPins", "usesVapwr",
                "pinout"):
        if key in data:
            setattr(project, key, data[key])
    if data.get("stripes"):
        project.stripes = [tt.Stripe(net, float(x), float(width))
                           for net, x, width in data["stripes"]]
    return project


def loadSettings(cellFolder: Path, cellName: str) -> dict:
    path = Path(cellFolder) / SETTINGS_FILE
    if path.is_file():
        try:
            return json.loads(path.read_text())
        except ValueError:
            pass
    top = cellName if cellName.startswith("tt_um_") else f"tt_um_{cellName}"
    return projectToDict(tt.Project(top))


def saveSettings(cellFolder: Path, data: dict) -> None:
    (Path(cellFolder) / SETTINGS_FILE).write_text(json.dumps(data, indent=1))


class tileDialog(QDialog):
    """The settings of a Tiny Tapeout project."""

    def __init__(self, parent, rules: dict, data: dict, askFolder: bool):
        super().__init__(parent)
        self.setWindowTitle("Tiny Tapeout")
        self.setMinimumWidth(520)
        form = QFormLayout()
        self.topEdit = QLineEdit(data["top"])
        self.titleEdit = QLineEdit(data.get("title", ""))
        self.authorEdit = QLineEdit(data.get("author", ""))
        self.descriptionEdit = QLineEdit(data.get("description", ""))
        self.tilesCombo = QComboBox()
        self.tilesCombo.addItems(sorted(k for k in rules["templates"] if "_" not in k))
        self.tilesCombo.setCurrentText(data.get("tiles", "1x2"))
        self.vapwrCheck = QCheckBox("Uses the 3.3 V supply (VAPWR)")
        self.vapwrCheck.setChecked(bool(data.get("usesVapwr")))
        self.analogSpin = QSpinBox()
        self.analogSpin.setRange(0, rules["analog"]["usable"])
        self.analogSpin.setValue(int(data.get("analogPins", 0)))
        form.addRow("Top cell", self.topEdit)
        form.addRow("Title", self.titleEdit)
        form.addRow("Author", self.authorEdit)
        form.addRow("Description", self.descriptionEdit)
        form.addRow("Tiles", self.tilesCombo)
        form.addRow("", self.vapwrCheck)
        form.addRow("Analog pins", self.analogSpin)
        self.analogEdits = []
        for index in range(rules["analog"]["usable"]):
            edit = QLineEdit(data.get("pinout", {}).get(f"ua[{index}]", ""))
            edit.setPlaceholderText("what this pin carries")
            self.analogEdits.append(edit)
            form.addRow(f"ua[{index}]", edit)
        # the digital pins the design uses; an output named here is not tied to ground
        self.digitalEdit = QLineEdit("; ".join(
            f"{name}={use}" for name, use in data.get("pinout", {}).items()
            if use and not name.startswith("ua[")))
        self.digitalEdit.setPlaceholderText("ui[0]=enable; uo[0]=divided output")
        form.addRow("Digital pins", self.digitalEdit)
        self.analogSpin.valueChanged.connect(self._enablePins)
        self._enablePins(self.analogSpin.value())
        self.stripeSpins = {}
        stripes = {net: (x, width) for net, x, width in data.get("stripes", [])}
        for net, x in (("VDPWR", 1.0), ("VGND", 4.0), ("VAPWR", 7.0)):
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 400.0)
            spin.setDecimals(3)
            spin.setSuffix(" µm")
            spin.setValue(stripes.get(net, (x, 2.0))[0])
            self.stripeSpins[net] = spin
            form.addRow(f"{net} stripe, left edge", spin)
        self.vapwrCheck.toggled.connect(self.stripeSpins["VAPWR"].setEnabled)
        self.stripeSpins["VAPWR"].setEnabled(self.vapwrCheck.isChecked())
        self.folderEdit = QLineEdit(data.get("folder", ""))
        if askFolder:
            row = QHBoxLayout()
            row.addWidget(self.folderEdit)
            browse = QPushButton("…")
            browse.clicked.connect(self._browse)
            row.addWidget(browse)
            form.addRow("Project folder", row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _enablePins(self, count: int) -> None:
        for index, edit in enumerate(self.analogEdits):
            edit.setEnabled(index < count)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Project folder",
                                                  self.folderEdit.text())
        if folder:
            self.folderEdit.setText(folder)

    def data(self) -> dict:
        count = self.analogSpin.value()
        pinout = {f"ua[{i}]": edit.text().strip()
                  for i, edit in enumerate(self.analogEdits)
                  if i < count and edit.text().strip()}
        for entry in self.digitalEdit.text().split(";"):
            name, found, use = entry.partition("=")
            name = name.strip()
            if found and use.strip() and re.fullmatch(r"(ui|uo|uio)\[[0-7]\]", name):
                pinout[name] = use.strip()
        nets = ["VDPWR", "VGND"] + (["VAPWR"] if self.vapwrCheck.isChecked() else [])
        return {"top": self.topEdit.text().strip(), "title": self.titleEdit.text().strip(),
                "author": self.authorEdit.text().strip(),
                "description": self.descriptionEdit.text().strip(),
                "tiles": self.tilesCombo.currentText(),
                "usesVapwr": self.vapwrCheck.isChecked(), "analogPins": count,
                "pinout": pinout, "folder": self.folderEdit.text().strip(),
                "stripes": [[net, self.stripeSpins[net].value(), 2.0] for net in nets]}


def sceneLibrary(editor):
    """The open layout as a library in microns, and the name of its top cell."""
    scene = editor.centralW.scene
    items = [item for item in scene.items()
             if item.parentItem() is None and isinstance(item, tuple(scene.LAYOUT_SHAPES))]
    process = importPDKModule("process")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"{scene.cellName}.gds"
        exporter = gdse.gdsExporter(scene.cellName, items, path)
        # the exporter writes scene units; say what one of them is, then read it in microns
        exporter.unit = exporter.precision = 1e-6 / float(getattr(process, "dbu", 1000))
        exporter._buildLibrary().write_gds(str(path))
        library = gdstk.read_gds(str(path), unit=1e-6)
    for cell in library.cells:
        for label in cell.labels:  # reading in microns rescales positions but not text heights
            label.magnification *= exporter.unit / 1e-6
    top = next(cell for cell in library.cells if cell.name == exporter._topCell.name)
    return library, top


def newTile(editor) -> None:
    """Make a layout cell that holds the frame of a tile, ready to draw in."""
    rules = tileRules()
    if rules is None:
        return
    dialog = tileDialog(editor, rules, loadSettings(editor.file.parent, "project"), False)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    data = dialog.data()
    project = projectFromDict(data)
    template = tt.templateFor(rules, project)
    import revoedaEditor.fileio.importGDS as igds
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"{project.top}.gds"
        tt.tileLibrary(project, template, rules).write_gds(str(path))
        importer = igds.gdsImporter(editor.appMainW, path, editor.libItem)
        importer.importGDS()
    saveSettings(Path(editor.libItem.libraryPath) / project.top, data)
    editor.logger.info(
        f"Tiny Tapeout tile {project.top} made in library {editor.libName}: "
        f"{template.width / 1000:g} by {template.height / 1000:g} µm, "
        f"{len(template.pins)} pins on {rules['pinLayer']['name']}.")


def writeSubmission(editor) -> list[str] | None:
    """Write the open layout as a Tiny Tapeout project folder and check it."""
    rules = tileRules()
    if rules is None:
        return None
    cellFolder = editor.file.parent
    dialog = tileDialog(editor, rules, loadSettings(cellFolder, editor.cellName), True)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    data = dialog.data()
    if not data["folder"]:
        data["folder"] = str(Path.home() / data["top"])
    saveSettings(cellFolder, data)
    project = projectFromDict(data)
    template = tt.templateFor(rules, project)
    library, design = sceneLibrary(editor)
    if design.name == project.top:
        design.name = f"{project.top}_design"
    tile = tt.tileLibrary(project, template, rules, design)
    folder = Path(data["folder"])
    tt.writeSubmission(folder, project, template, rules, tile)
    problems = tt.checkSubmission(folder, project, template, rules)
    editor.logger.info(f"Tiny Tapeout project written to {folder}.")
    for problem in problems:
        editor.logger.error(problem)
    if not problems:
        editor.logger.info(
            "Names, layers, boundary, pins and analog pins are as Tiny Tapeout asks. "
            "Its own design rule check runs when the folder is pushed to GitHub.")
    return problems
