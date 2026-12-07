# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""File > New Project: name, folder and process kit of a new project."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)

import revoedaEditor.backend.kits as kits

_BAD_CHARACTERS = '/\\:*?"<>|'


class newProjectDialog(QDialog):
    """Creates the project on Create; ``project`` is its folder afterwards."""

    def __init__(self, parent, available: list, folder: Path):
        super().__init__(parent)
        self.setWindowTitle("New Project")
        self.setMinimumWidth(520)
        self.project: Path | None = None
        self._kits = available
        form = QFormLayout()
        self.nameEdit = QLineEdit("my_project")
        self.nameEdit.selectAll()
        form.addRow("Name", self.nameEdit)
        row = QHBoxLayout()
        self.folderEdit = QLineEdit(str(folder))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row.addWidget(self.folderEdit, 1)
        row.addWidget(browse)
        form.addRow("Folder", row)
        self.kitCombo = QComboBox()
        for kit in available:
            self.kitCombo.addItem(kit.title)
        self.kitCombo.currentIndexChanged.connect(self._describe)
        form.addRow("Process kit", self.kitCombo)
        self.kitNote = QLabel()
        self.kitNote.setWordWrap(True)
        form.addRow("", self.kitNote)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: #f85149;")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(buttons)
        self._describe()

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Folder for the project",
                                                  self.folderEdit.text())
        if chosen:
            self.folderEdit.setText(chosen)

    def _describe(self) -> None:
        if not self._kits:
            self.kitNote.setText("No process kit was found beside the application.")
            return
        kit = self._kits[self.kitCombo.currentIndex()]
        parts = [kit.technology] if kit.technology else []
        parts.append("device libraries: " + (", ".join(kit.libraries) or "none"))
        parts.append("simulation models included" if kit.hasModels else "no simulation models")
        self.kitNote.setText("; ".join(parts))

    def accept(self) -> None:
        name = self.nameEdit.text().strip()
        if not name or name in (".", "..") or any(c in name for c in _BAD_CHARACTERS):
            self.message.setText("Give the project a name that can be used as a folder name.")
            return
        if not self._kits:
            return
        try:
            self.project = kits.newProject(Path(self.folderEdit.text().strip()) / name,
                                           self._kits[self.kitCombo.currentIndex()])
        except OSError as error:
            self.message.setText(str(error))
            return
        super().accept()
