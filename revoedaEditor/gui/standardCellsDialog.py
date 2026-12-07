# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""File > Add Standard Cells: foundry cells fetched into a library of the project."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QVBoxLayout)

import revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.backend.standardCells as sc


def currentKit(mainW):
    """The kit of the open project, when it names a standard cell library."""
    import revoedaEditor.backend.kits as kits
    from revoedaEditor.backend.pdkLoader import _get_pdk_path

    try:
        kit = kits.readKit(Path(_get_pdk_path()))
    except (OSError, TypeError, ValueError):
        return None
    return kit if kit is not None and kit.standardCells else None


def addCells(mainW, settings: dict, names: list[str], download=sc._download) -> list[str]:
    """Fetch ``names`` into the kit's standard cell library of the open project:
    a layout, a netlist and a symbol for each. Returns the full cell names."""
    from revoedaEditor.fileio.importGDS import gdsImporter  # needs the project's kit loaded

    browser = mainW.libraryBrowser
    view = browser.designView
    library = settings["library"]
    with tempfile.TemporaryDirectory(prefix="revoeda_cells_") as scratch:
        fetched = {name: sc.fetch(name, settings, Path(scratch) / name, download)
                   for name in names}  # everything is fetched before the project is touched
        if libm.getLibItem(view.libraryModel, library) is None:
            folder = Path(mainW.runPath) / "libraries" / library
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "revoeda.lib").touch(exist_ok=True)
            view.libraryModel.populateLibrary(folder)
            libraries = view.libraryModel.libraryDict
            libraries[library] = folder
            browser.writeLibDefFile(libraries, browser.libFilePath)
            mainW.libraryDict = libraries
            view.reworkDesignLibrariesView(libraries)
        added = []
        for name, files in fetched.items():
            libItem = libm.getLibItem(view.libraryModel, library)  # rebuilt by each import
            cell = settings["prefix"] + name
            sc.writeViews(Path(libItem.libraryPath) / cell, name, files)
            (Path(libItem.libraryPath) / cell / "layout.json").unlink(missing_ok=True)  # replaced
            importer = gdsImporter(mainW, files["gds"], libItem)
            importer.mergeMode = True  # the cell's folder is there already, with its other views
            importer.importGDS()
            added.append(cell)
    mainW.logger.info(f"Added to {library}: {', '.join(added)}")
    return added


class addCellsDialog(QDialog):
    """Adds the cells on Add; ``added`` lists them afterwards."""

    def __init__(self, mainW, settings: dict):
        super().__init__(mainW)
        self.setWindowTitle("Add Standard Cells")
        self.setMinimumWidth(560)
        self.added: list[str] = []
        self._mainW = mainW
        self._settings = settings
        form = QFormLayout()
        self.cellsEdit = QLineEdit()
        self.cellsEdit.setPlaceholderText(settings.get("examples", "cell names"))
        form.addRow("Cells", self.cellsEdit)
        note = QLabel(f"{settings.get('title', settings['library'])}. Each cell is fetched with "
                      f"its layout, netlist and a symbol into the library "
                      f"{settings['library']} of this project.")
        note.setWordWrap(True)
        form.addRow("", note)
        self.message = QLabel()
        self.message.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        self._addButton = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._addButton.setText("Add")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(buttons)

    def _say(self, text: str, problem: bool) -> None:
        self.message.setStyleSheet("color: #f85149;" if problem else "")
        self.message.setText(text)

    def accept(self) -> None:
        try:
            names = sc.cellNames(self.cellsEdit.text(), self._settings["prefix"])
        except sc.CellError as error:
            self._say(str(error), True)
            return
        self._say("Fetching the cells...", False)
        self._addButton.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            self.added = addCells(self._mainW, self._settings, names)
        except (sc.CellError, OSError) as error:
            self._say(str(error), True)
            return
        finally:
            QApplication.restoreOverrideCursor()
            self._addButton.setEnabled(True)
        super().accept()
