# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The process kits shipped with the application, and projects made from them.

A kit is a folder with ``config.json`` and ``layoutLayers.py``. Kits are looked
for beside the application: ``ihp_pdk``, any other ``*_pdk`` folder, every
folder in ``pdk_stubs`` and ``defaultPDK``. A kit's ``config.json`` may describe an example inverter:

    "example": {"nmos": "<cell>", "pmos": "<cell>", "wn": "...", "wp": "...",
                "l": "...", "supply": "<volts>"}

Views in the kit's ``example/<cell>/`` folder, such as a drawn layout, are
copied into the example as they are.

``newProject`` writes an empty project that selects a kit; ``exampleProject``
writes (once) and returns the kit's example project.
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

import revoedaEditor.backend.starterProject as starter

LIBRARY_MARKERS = ("revoeda.lib", "reveda.lib")
_SWITCH_VIEWS = ["schematic", "veriloga", "spice", "spectre", "vacask", "symbol"]


@dataclass
class Kit:
    name: str  # folder name
    title: str
    path: Path
    technology: str = ""
    libraries: dict = field(default_factory=dict)  # device library name -> folder
    example: dict = field(default_factory=dict)
    standardCells: dict = field(default_factory=dict)  # see backend/standardCells.py
    hasModels: bool = False

    @property
    def exampleName(self) -> str:
        if self.name == starter.IHP_KIT_DIR:
            return starter.IHP_STARTER_PROJECT_NAME
        if self.name == "defaultPDK":
            return starter.STARTER_PROJECT_NAME
        return f"{self.name.removesuffix('_pdk')}_demo"

    @property
    def hasExample(self) -> bool:
        return bool(self.example) or self.name in (starter.IHP_KIT_DIR, "defaultPDK")


def applicationRoot() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])).resolve()


def readKit(path: Path) -> Kit | None:
    path = Path(path)
    if not ((path / "config.json").is_file() and (path / "layoutLayers.py").is_file()):
        return None
    try:
        config = json.loads((path / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    libraries = {child.name: child for child in sorted(path.iterdir())
                 if child.is_dir() and any((child / m).exists() for m in LIBRARY_MARKERS)}
    return Kit(name=path.name, title=str(config.get("pdk_name") or path.name), path=path.resolve(),
               technology=str(config.get("technology", "")), libraries=libraries,
               example=dict(config.get("example") or {}),
               standardCells=dict(config.get("standardCells") or {}),
               hasModels=(path / "modelLibSettings.json").is_file())


def availableKits(root: Path | None = None) -> list[Kit]:
    """Kits shipped beside the application, the full kits first."""
    root = Path(root) if root is not None else applicationRoot()
    folders = [root / starter.IHP_KIT_DIR]
    folders += sorted(p for p in root.glob("*_pdk") if p.is_dir() and p not in folders)
    if (root / "pdk_stubs").is_dir():
        folders += sorted(p for p in (root / "pdk_stubs").iterdir() if p.is_dir())
    folders.append(root / "defaultPDK")
    return [kit for kit in map(readKit, folders) if kit is not None]


def isProject(folder: Path) -> bool:
    return any((Path(folder) / name).exists() for name in ("library.json", "revoeda.conf"))


def _writeProjectFiles(project: Path, kit: Kit, libraries: dict, openViews: list) -> None:
    libdefs = {name: str(path) for name, path in kit.libraries.items()}
    libdefs["analogLib"] = "libraries/analogLib"
    libdefs.update(libraries)
    starter._write_json(project / "library.json", {"libdefs": libdefs})
    (project / ".env").write_text(
        f"REVOEDA_PDK_PATH={kit.path}\nREVOEDA_PLUGIN_PATH=plugins\n", encoding="utf-8")
    starter._write_json(project / "revoeda.conf", {
        "runPath": str(project), "pdkPath": str(kit.path),
        "outputPrefixPath": str(project / "testbenches"),
        "switchViewList": _SWITCH_VIEWS, "stopViewList": ["symbol"],
        "windowGeometry": [40, 40, 1720, 980], "autosaveEnabled": True,
        "autosaveIntervalSec": 300, "openCellviews": openViews})


def newProject(project: Path, kit: Kit) -> Path:
    """An empty project on ``kit``: its device libraries, analogLib and a ``work`` library."""
    project = Path(project).expanduser().resolve()
    if isProject(project):
        raise FileExistsError(f"{project} already holds a project.")
    if project.exists() and any(project.iterdir()):
        raise FileExistsError(f"{project} is not empty.")
    project.mkdir(parents=True, exist_ok=True)
    starter._write_analog_lib(project)
    work = project / "libraries" / "work"
    work.mkdir(parents=True)
    (work / "revoeda.lib").write_text("", encoding="utf-8")
    _writeProjectFiles(project, kit, {"work": "libraries/work"}, [])
    return project


def _rewriteForKit(source: Path, target: Path, kit: Kit) -> None:
    """Copy one view of the inverter example, swapped onto ``kit``'s transistors."""
    example = kit.example
    deviceLibrary = next(iter(kit.libraries))
    items = json.loads(source.read_text(encoding="utf-8"))
    for item in items:
        if item.get("type") == "sys" and item["lib"] not in ("analogLib", "ihp_demo"):
            isP = "pmos" in item["cell"]
            item["lib"] = deviceLibrary
            item["cell"] = example["pmos"] if isP else example["nmos"]
            item["ld"] = {"@instName": item["ld"]["@instName"],
                          "@w": [example["wp"] if isP else example["wn"], True],
                          "@l": [example["l"], True], "@m": ["1", True]}
        elif item.get("type") == "sys":
            if item["lib"] == "ihp_demo":
                item["lib"] = "work"
            for label in ("@VDC", "@V2"):
                if label in item.get("ld", {}):
                    item["ld"][label][0] = example["supply"]
        if isinstance(item.get("design"), dict):
            item["design"]["lib"] = "work"
    starter._write_json(target, items)


def exampleProject(projectsDir: Path, kit: Kit, root: Path | None = None) -> Path:
    """The kit's example project in ``projectsDir``; written the first time only."""
    root = Path(root) if root is not None else applicationRoot()
    project = (Path(projectsDir).expanduser() / kit.exampleName).resolve()
    if isProject(project):
        return project
    if not kit.example:
        if not kit.hasExample:
            raise ValueError(f"{kit.title} has no example.")
        return starter.ensureStarterProject(project, root)
    if not kit.libraries:
        raise ValueError(f"{kit.title} has no device library.")
    project.mkdir(parents=True, exist_ok=True)
    starter._write_analog_lib(project)
    work = project / "libraries" / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "revoeda.lib").write_text("", encoding="utf-8")
    source = starter._IHP_STARTER_FILES / "ihp_demo"
    _rewriteForKit(source / "inv" / "schematic.json", work / "inv" / "schematic.json", kit)
    _rewriteForKit(source / "inv" / "symbol.json", work / "inv" / "symbol.json", kit)
    views = [{"library": "work", "cell": "inv", "view": "schematic"}]
    if kit.hasModels:  # a testbench is only useful where the kit can simulate
        for name in ("schematic.json", "revbench.json"):
            _rewriteForKit(source / "tb_inv" / name, work / "tb_inv" / name, kit)
    drawn = kit.path / "example"  # views the kit ships ready-made, such as a layout
    if (drawn / "ring5" / "layout.json").is_file():  # a drawn ring oscillator brings its cell
        for name in ("schematic.json", "symbol.json"):
            _rewriteForKit(source / "ring5" / name, work / "ring5" / name, kit)
        if kit.hasModels:
            for name in ("schematic.json", "revbench.json"):
                _rewriteForKit(source / "tb_ring5" / name, work / "tb_ring5" / name, kit)
    if drawn.is_dir():
        shutil.copytree(drawn, work, dirs_exist_ok=True)
        if (work / "inv" / "layout.json").is_file():
            views.append({"library": "work", "cell": "inv", "view": "layout"})
    _writeProjectFiles(project, kit, {"work": "libraries/work"}, views)
    return project

