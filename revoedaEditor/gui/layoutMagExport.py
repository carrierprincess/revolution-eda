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
"""Writes the open layout as Magic layout files, as a DEF design or as
CIF, from the layout editor."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog

import revoedaEditor.fileio.cif as cif
import revoedaEditor.fileio.exportDef as expdef
import revoedaEditor.fileio.exportMag as expmag
import revoedaEditor.fileio.magicTech as mtech
import revoedaEditor.gui.layoutTinyTapeout as ltt

_lastTech: list = []  # the technology file picked last, kept for the session


def techFile(parent) -> str | None:
    """The kit's technology file: the one found, or the one the user picks."""
    if _lastTech:
        return _lastTech[0]
    found = mtech.techFiles()
    if len(found) == 1:
        picked = str(found[0])
    else:
        start = str(found[0].parent) if found else str(Path.home())
        picked, _ = QFileDialog.getOpenFileName(
            parent, "Technology File (in the kit's libs.tech folder)", start,
            "Technology file (*.tech)")
    if picked:
        _lastTech[:] = [picked]
    return picked or None


def plainNames(editor, library) -> dict:
    """The library's cells under the names they have in the project. A
    placed cell is exported as ``<library>_<cell>_<view>`` to keep cells of
    different libraries apart; files for other tools want the cell's own
    name, which is used wherever two cells do not end up sharing it."""
    libraries = sorted(getattr(editor, "libraryDict", {}) or {}, key=len, reverse=True)
    names, taken = {}, set()
    for cell in library.cells:
        plain = cell.name
        for name in libraries:
            if plain.startswith(f"{name}_") and plain.endswith("_layout"):
                plain = plain[len(name) + 1:-len("_layout")]
                break
        if plain in taken:
            plain = cell.name
        taken.add(plain)
        names[cell.name] = plain
    return names


def exportMag(editor, folder=None, tech=None):
    """Write the open layout and the cells it places as ``.mag`` files in a
    folder. Returns the writer's report, or None when nothing was chosen."""
    tech = tech or techFile(editor)
    if not tech:
        return None
    if folder is None:
        folder = QFileDialog.getExistingDirectory(
            editor, "Folder for the .mag Files", str(editor.gdsExportDirObj))
        if not folder:
            return None
    library, top = ltt.sceneLibrary(editor)
    report = expmag.write(library, folder, tech, names=plainNames(editor, library))
    for line in report.lines():
        editor.logger.info(f"Magic layout export: {line}")
    editor.logger.info(f"Magic layout export: top cell {top.name} in {folder}")
    return report


def exportDef(editor, path=None, tech=None):
    """Write the open layout as a DEF design: the cells it places, its pins
    and its wiring as nets. Returns the writer's report, or None when
    nothing was chosen."""
    tech = tech or techFile(editor)
    if not tech:
        return None
    if path is None:
        path, _ = QFileDialog.getSaveFileName(
            editor, "DEF File", str(Path(editor.gdsExportDirObj) / f"{editor.cellName}.def"),
            "DEF (*.def)")
        if not path:
            return None
    library, top = ltt.sceneLibrary(editor)
    for cell, plain in zip(library.cells, plainNames(editor, library).values()):
        cell.name = plain
    report = expdef.write(library, top.name, path, tech)
    for line in report.lines():
        editor.logger.info(f"DEF export: {line}")
    return report


def exportCif(editor, path=None, tech=None):
    """Write the open layout, and the cells it places, as one CIF file.
    Returns the writer's report, or None when nothing was chosen."""
    tech = tech or techFile(editor)
    if not tech:
        return None
    if path is None:
        path, _ = QFileDialog.getSaveFileName(
            editor, "CIF File", str(Path(editor.gdsExportDirObj) / f"{editor.cellName}.cif"),
            "CIF (*.cif)")
        if not path:
            return None
    library, _top = ltt.sceneLibrary(editor)
    text, report = cif.write(library, tech, names=plainNames(editor, library))
    Path(path).write_text(text, encoding="utf-8")
    for line in report.lines():
        editor.logger.info(f"CIF export: {line}")
    return report
