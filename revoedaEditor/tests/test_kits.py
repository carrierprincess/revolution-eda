# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Shipped process kits, new projects and example projects."""

import json
import shutil
from pathlib import Path

import pytest

import revoedaEditor.backend.kits as kits

ROOT = Path(__file__).resolve().parents[2]
KITS = {kit.name: kit for kit in kits.availableKits(ROOT)}


def test_every_shipped_kit_is_found_with_its_device_libraries():
    assert list(KITS) == ["ihp_pdk", "sky130_pdk", "gf180mcu_stub", "defaultPDK"]
    assert list(KITS["ihp_pdk"].libraries) == ["sg13g2_pr"]
    assert list(KITS["sky130_pdk"].libraries) == ["sky130_fd_pr"]
    assert list(KITS["gf180mcu_stub"].libraries) == ["gf180mcu_fd_pr"]
    assert KITS["defaultPDK"].libraries == {}
    assert KITS["sky130_pdk"].hasModels and KITS["gf180mcu_stub"].hasModels
    assert not KITS["defaultPDK"].hasModels
    assert all(kit.hasExample for kit in KITS.values())


def test_a_folder_without_layers_is_not_a_kit(tmp_path):
    (tmp_path / "config.json").write_text("{}")
    assert kits.readKit(tmp_path) is None


@pytest.mark.parametrize("name", list(KITS))
def test_new_project_selects_the_kit_and_lists_its_libraries(tmp_path, name):
    kit = KITS[name]
    project = kits.newProject(tmp_path / "mine", kit)
    assert (project / ".env").read_text().splitlines()[0] == f"REVOEDA_PDK_PATH={kit.path}"
    libdefs = json.loads((project / "library.json").read_text())["libdefs"]
    assert list(libdefs) == [*kit.libraries, "analogLib", "work"]
    for folder in libdefs.values():
        path = Path(folder) if Path(folder).is_absolute() else project / folder
        assert path.is_dir()
    assert (project / "libraries" / "work" / "revoeda.lib").is_file()
    assert json.loads((project / "revoeda.conf").read_text())["openCellviews"] == []


def test_new_project_refuses_a_folder_that_is_in_use(tmp_path):
    kits.newProject(tmp_path / "mine", KITS["sky130_pdk"])
    with pytest.raises(FileExistsError):
        kits.newProject(tmp_path / "mine", KITS["sky130_pdk"])
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "notes.txt").write_text("keep")
    with pytest.raises(FileExistsError):
        kits.newProject(tmp_path / "busy", KITS["sky130_pdk"])
    assert (tmp_path / "busy" / "notes.txt").read_text() == "keep"


@pytest.mark.parametrize("name", ["sky130_pdk", "gf180mcu_stub"])
def test_stub_example_is_an_inverter_of_the_kits_own_transistors(tmp_path, name):
    kit = KITS[name]
    project = kits.exampleProject(tmp_path, kit, ROOT)
    assert project.name == f"{name.removesuffix('_pdk')}_demo"
    schematic = json.loads((project / "libraries/work/inv/schematic.json").read_text())
    placed = {(i["lib"], i["cell"]): i["ld"] for i in schematic if i.get("type") == "sys"}
    library = next(iter(kit.libraries))
    assert set(placed) == {(library, kit.example["nmos"]), (library, kit.example["pmos"])}
    assert placed[(library, kit.example["pmos"])]["@w"][0] == kit.example["wp"]
    for cell in (kit.example["nmos"], kit.example["pmos"]):
        assert (kit.libraries[library] / cell / "symbol.json").is_file()
    assert (project / "libraries/work/tb_inv/schematic.json").is_file()
    assert (project / "libraries/work/tb_inv/revbench.json").is_file()
    layout = json.loads((project / "libraries/work/inv/layout.json").read_text())
    cells = {(i["lib"], i["cell"]) for i in layout if i.get("type") == "Pcell"}
    assert cells == set(placed)
    opened = json.loads((project / "revoeda.conf").read_text())["openCellviews"]
    assert opened == [{"library": "work", "cell": "inv", "view": "schematic"},
                      {"library": "work", "cell": "inv", "view": "layout"}]


def test_a_kit_without_models_gets_no_testbench(tmp_path):
    bare = tmp_path / "bare_stub"
    shutil.copytree(KITS["sky130_pdk"].path, bare,
                    ignore=shutil.ignore_patterns("models", "modelLibSettings.json", "example"))
    project = kits.exampleProject(tmp_path / "projects", kits.readKit(bare), ROOT)
    assert (project / "libraries/work/inv/schematic.json").is_file()
    assert not (project / "libraries/work/tb_inv").exists()
    assert not (project / "libraries/work/inv/layout.json").exists()


def test_opening_an_example_again_keeps_what_is_there(tmp_path):
    project = kits.exampleProject(tmp_path, KITS["sky130_pdk"], ROOT)
    marker = project / "libraries/work/inv/schematic.json"
    marker.write_text("[]")
    assert kits.exampleProject(tmp_path, KITS["sky130_pdk"], ROOT) == project
    assert marker.read_text() == "[]"


def test_full_kits_open_their_existing_starters(tmp_path):
    ihp = kits.exampleProject(tmp_path, KITS["ihp_pdk"], ROOT)
    assert ihp.name == "ihp_inverter_demo"
    assert (ihp / "libraries/ihp_demo/inv/layout.json").is_file()
    plain = kits.exampleProject(tmp_path, KITS["defaultPDK"], ROOT)
    assert plain.name == "cmos_inverter_demo"
    assert (plain / "libraries/cmos_demo/cmos_inverter/schematic.json").is_file()


def test_dialog_creates_the_project_and_reports_a_bad_name_inline(qtbot, tmp_path):
    from revoedaEditor.gui.newProject import newProjectDialog
    dialog = newProjectDialog(None, list(KITS.values()), tmp_path)
    qtbot.addWidget(dialog)
    assert [dialog.kitCombo.itemText(i) for i in range(dialog.kitCombo.count())] == [
        kit.title for kit in KITS.values()]
    dialog.kitCombo.setCurrentIndex(list(KITS).index("sky130_pdk"))
    assert "sky130_fd_pr" in dialog.kitNote.text()
    assert "simulation models included" in dialog.kitNote.text()
    dialog.nameEdit.setText("a/b")
    dialog.accept()
    assert dialog.project is None and dialog.message.text()
    dialog.nameEdit.setText("amp")
    dialog.accept()
    assert dialog.project == (tmp_path / "amp").resolve()
    assert "sky130_pdk" in (dialog.project / ".env").read_text()
