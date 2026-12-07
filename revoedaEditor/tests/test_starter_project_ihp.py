# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""First-launch starter project when the IHP kit is bundled."""

import json
from pathlib import Path

import revoedaEditor.backend.starterProject as sp

REPO = Path(sp.__file__).resolve().parents[2]


def test_starter_is_the_ihp_inverter_when_the_kit_is_bundled(tmp_path):
    kit = sp.bundledIhpKit(REPO)
    assert kit is not None and kit.name == sp.IHP_KIT_DIR
    assert sp.starterProjectName(REPO) == sp.IHP_STARTER_PROJECT_NAME

    project = sp.ensureStarterProject(tmp_path / sp.IHP_STARTER_PROJECT_NAME, REPO)
    conf = json.loads((project / "revoeda.conf").read_text())
    assert conf["pdkPath"] == str(kit)
    assert [(v["cell"], v["view"]) for v in conf["openCellviews"]] == [
        ("inv", "schematic"), ("inv", "layout")]
    libs = json.loads((project / "library.json").read_text())["libdefs"]
    assert libs["sg13g2_pr"] == str(kit / "sg13g2_pr")
    for name in ("inv/schematic.json", "inv/symbol.json", "inv/layout.json",
                 "tb_inv/schematic.json", "tb_inv/revbench.json"):
        assert (project / "libraries" / "ihp_demo" / name).is_file(), name
    assert (project / "libraries" / "analogLib" / "vpulse" / "symbol.json").is_file()


def test_starter_layout_uses_the_kit_transistors(tmp_path):
    project = sp.ensureStarterProject(tmp_path / sp.IHP_STARTER_PROJECT_NAME, REPO)
    layout = json.loads((project / "libraries/ihp_demo/inv/layout.json").read_text())
    cells = sorted(item["cell"] for item in layout
                   if isinstance(item, dict) and item.get("type") == "Pcell")
    assert cells == ["sg13_lv_nmos", "sg13_lv_pmos"]


def test_without_the_kit_the_generic_starter_is_used(tmp_path):
    assert sp.bundledIhpKit(tmp_path) is None
    assert sp.starterProjectName(tmp_path) == sp.STARTER_PROJECT_NAME
    project = sp.ensureStarterProject(tmp_path / sp.STARTER_PROJECT_NAME, tmp_path)
    assert "cmos_demo" in json.loads((project / "library.json").read_text())["libdefs"]


def test_kit_declares_ngspice_models_that_exist():
    import revoedaEditor.features.sim as sim

    kit = sp.bundledIhpKit(REPO)
    data = json.loads((kit / "modelLibSettings.json").read_text())["simulators"]["Ngspice"]
    for entry in data["modelLibraries"]:
        assert Path(entry["modelPath"].replace("${PDK_ROOT}", str(kit))).is_file()
    for platform in ("linux", "windows"):
        for entry in data["osdi"]:
            path = entry.replace("${PDK_ROOT}", str(kit)).replace("${OSDI_PLATFORM}", platform)
            assert Path(path).is_file(), path
    assert callable(sim.simulatorModelSettings)
