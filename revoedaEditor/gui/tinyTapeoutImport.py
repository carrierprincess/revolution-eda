# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""File > Import Tiny Tapeout Project: a published project becomes a new RevoEDA project."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout)

import revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.backend.tinyTapeoutFetch as ttf

_BAD_CHARACTERS = '/\\:*?"<>|'
SETTINGS_FILE = "tinytapeout.json"


class importProjectDialog(QDialog):
    """Fetches the project on Import; ``project`` is the new folder afterwards."""

    def __init__(self, parent, kit, folder: Path):
        super().__init__(parent)
        self.setWindowTitle("Import Tiny Tapeout Project")
        self.setMinimumWidth(560)
        self.project: Path | None = None
        self._kit = kit
        self._nameEdited = False
        form = QFormLayout()
        self.sourceEdit = QLineEdit()
        self.sourceEdit.setPlaceholderText("owner/repository or https://github.com/owner/repository")
        self.sourceEdit.textChanged.connect(self._suggestName)
        form.addRow("GitHub project", self.sourceEdit)
        self.nameEdit = QLineEdit()
        self.nameEdit.textEdited.connect(self._markNameEdited)
        form.addRow("Name", self.nameEdit)
        row = QHBoxLayout()
        self.folderEdit = QLineEdit(str(folder))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row.addWidget(self.folderEdit, 1)
        row.addWidget(browse)
        form.addRow("Folder", row)
        note = QLabel(f"The layout is fetched from the repository and opened in a new "
                      f"project on {kit.title}.")
        note.setWordWrap(True)
        form.addRow("", note)
        self.message = QLabel()
        self.message.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        self._importButton = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._importButton.setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(buttons)

    def _markNameEdited(self, _text: str) -> None:
        self._nameEdited = True

    def _suggestName(self, text: str) -> None:
        if self._nameEdited:
            return
        try:
            self.nameEdit.setText(ttf.parseSource(text)[1].replace("-", "_"))
        except ttf.FetchError:
            self.nameEdit.setText("")

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Folder for the project",
                                                  self.folderEdit.text())
        if chosen:
            self.folderEdit.setText(chosen)

    def _say(self, text: str, problem: bool) -> None:
        self.message.setStyleSheet("color: #f85149;" if problem else "")
        self.message.setText(text)

    def accept(self) -> None:
        name = self.nameEdit.text().strip()
        if not name or name in (".", "..") or any(c in name for c in _BAD_CHARACTERS):
            self._say("Give the project a name that can be used as a folder name.", True)
            return
        self._say("Fetching the project from GitHub...", False)
        self._importButton.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            self.project = ttf.startProject(
                self.sourceEdit.text(), Path(self.folderEdit.text().strip()) / name, self._kit)
        except (ttf.FetchError, OSError) as error:
            self._say(str(error), True)
            return
        finally:
            QApplication.restoreOverrideCursor()
            self._importButton.setEnabled(True)
        super().accept()


def finishImport(mainW) -> None:
    """Import the fetched layout into the project that has just opened, once."""
    from revoedaEditor.fileio.importGDS import gdsImporter  # needs the project's kit loaded

    project = Path(mainW.runPath)
    note = ttf.pending(project)
    if note is None:
        return
    libItem = libm.getLibItem(mainW.libraryModel, "work")
    gds = project / note["gds"]
    if libItem is None or not gds.is_file():
        mainW.logger.error("The fetched Tiny Tapeout layout could not be imported: "
                           "the work library or the layout file is missing.")
        return
    importer = gdsImporter(mainW, gds, libItem)
    importer.importGDS()
    ttf.done(project)
    top = note["top"]
    settings = {key: note[key] for key in ("top", "title", "author", "description", "tiles",
                                           "analogPins", "usesVapwr", "pinout")}
    settings["folder"] = ""
    cellFolder = Path(libItem.libraryPath) / top
    if cellFolder.is_dir():
        (cellFolder / SETTINGS_FILE).write_text(json.dumps(settings, indent=1))
    mainW.logger.info(f"Imported Tiny Tapeout project {note.get('source', '')}: {top}")
    mainW._restoreSessionViews([{"library": "work", "cell": top, "view": "layout"}])
