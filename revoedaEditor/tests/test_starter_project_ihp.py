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


def test_the_analog_library_has_an_rf_port(tmp_path):
    project = sp.ensureStarterProject(tmp_path / sp.IHP_STARTER_PROJECT_NAME, REPO)
    symbol = json.loads((project / "libraries/analogLib/port/symbol.json").read_text())
    attrs = {item["nam"]: item["def"] for item in symbol
             if isinstance(item, dict) and item.get("type") == "attr"}
    assert attrs["SpiceNetlistLine"] == "@instName %pinOrder DC @VDC AC @ACMAG @TRAN portnum @NUM z0 @Z0"
    assert attrs["pinOrder"] == "PLUS,MINUS"
    defaults = {p["name"]: p["default"] for p in json.loads(attrs["paramDefs"])}
    assert defaults == {"NUM": "1", "Z0": "50", "VDC": "0", "ACMAG": "1", "TRAN": ""}


def test_the_starter_has_a_two_port_bench_that_asks_for_s_parameters(tmp_path):
    project = sp.ensureStarterProject(tmp_path / sp.IHP_STARTER_PROJECT_NAME, REPO)
    cell = project / "libraries/ihp_demo/tb_atten"
    schematic = json.loads((cell / "schematic.json").read_text())
    ports = [item for item in schematic
             if isinstance(item, dict) and item.get("cell") == "port"]
    assert sorted(p["ld"]["@NUM"][0] for p in ports) == ["1", "2"]
    assert all(p["nam"].upper().startswith("V") for p in ports)  # a source to the simulator
    bench = json.loads((cell / "revbench.json").read_text())[1]
    assert bench["design"]["cell"] == "tb_atten" and bench["simulator"] == "Ngspice"
    assert [a["type"] for a in bench["analyses"]] == ["sp"]


def test_an_older_starter_project_gains_the_port_and_its_bench(tmp_path):
    import shutil
    project = sp.ensureStarterProject(tmp_path / sp.IHP_STARTER_PROJECT_NAME, REPO)
    shutil.rmtree(project / "libraries/analogLib/port")
    shutil.rmtree(project / "libraries/ihp_demo/tb_atten")
    resistor = project / "libraries/analogLib/res/symbol.json"
    resistor.write_text("[]")  # the user's own edit
    added = sp.addNewStarterCells(project)
    assert {"port", "tb_atten"} <= set(added)
    assert (project / "libraries/analogLib/port/symbol.json").is_file()
    assert resistor.read_text() == "[]"  # what was there is left alone
