# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The whole application on kits other than the bundled one.

Each kit runs in its own process (see ``pdkAppRun.py``): a project that
selects the kit, a layout editor, the rule check panel, the layout versus
schematic panel, and layout cells created from the schematic.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import revoedaEditor.tests.test_pdk_agnostic as cases

RUNNER = Path(__file__).resolve().parent / "pdkAppRun.py"


@pytest.fixture(scope="module", params=cases.STUBS)
def run(request, tmp_path_factory):
    home = tmp_path_factory.mktemp(f"home_{request.param}")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER), request.param], env=env, cwd=str(home),
                          capture_output=True, text=True, timeout=240)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"no result from {request.param}:\n{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return request.param, json.loads(lines[-1][len("RESULT "):])


def sizes(kit):
    d = cases.KITS[kit]["dims"]
    return 4 * d["c"] / 1000, 8 * d["c"] / 1000, d["L"] / 1000


def test_project_selects_the_kit_and_offers_its_checks(run):
    kit, result = run
    assert result["kit"] == cases.KITS[kit]["path"].name
    assert {"Design Rule Check", "Layout vs Schematic"} <= set(result["checkMenu"])


def test_drawn_inverter_is_clean_and_matches(run):
    _kit, result = run
    clean = result["drawn"]["clean"]
    assert clean["rules"]["violations"] == [] and clean["rules"]["rules"] >= 17
    assert clean["lvs"]["matched"], clean["lvs"]


def test_narrow_gate_gets_markers_in_the_panel(run):
    kit, result = run
    narrow = result["drawn"]["narrowGate"]
    assert cases.KITS[kit]["polyWidthRule"] in narrow["violations"]
    assert narrow["markers"] >= 1


def test_short_and_open_fail_in_the_panel(run):
    _kit, result = run
    short, opened = result["drawn"]["short"], result["drawn"]["open"]
    assert not short["matched"] and any("same net" in p for p in short["problems"])
    assert not opened["matched"] and "open" in opened["summary"]


def test_cells_come_from_the_schematic_with_its_sizes(run):
    kit, result = run
    wn, wp, gate = sizes(kit)
    assert result["loaded"]["added"] == 2
    assert len(result["cells"]) == 2
    checked = {c["rule"] for c in cases.tables(kit)[0]["checks"]}
    for name, devices in result["alone"].items():
        # where the kit checks for taps, a transistor cell on its own has none yet
        tapRules = ["lu.3", "nwell.4"] if "pfet" in name else ["lu.2"]
        expected = [rule for rule in tapRules if rule in checked]
        assert devices["rules"]["violations"] == expected, name
        assert len(devices["devices"]) == 1
        _model, width, length = devices["devices"][0]
        assert (width, length) == ((wp if "pfet" in name else wn), gate), name


def test_wired_cells_match_until_one_is_resized(run):
    _kit, result = run
    assert result["wired"]["matched"], result["wired"]
    assert len(result["wired"]["devices"]) == 2
    resized = result["resized"]
    assert not resized["matched"] and "sizes differ" in resized["summary"]
    assert any("W=2.000" in p for p in resized["problems"])


def test_kits_with_wiring_data_extract_the_wired_inverter(run):
    kit, result = run
    offered = "parasitics" in cases.tables(kit)[1]
    assert ("parasitics" in result) == offered
    if not offered:
        return
    wiring = result["parasitics"]
    assert wiring["matched"] and wiring["devices"] == 2
    assert set(wiring["ground"]) == {"A", "Y", "VDD", "VSS"}
    assert all(0.01 < value < 5 for value in wiring["ground"].values())  # femtofarads
    assert wiring["coupling"] > 0
    assert all(wiring["resistors"][net] > 0 for net in ("A", "Y", "VDD", "VSS"))
    nmos, pmos = (line.split()[5] for line in wiring["text"].splitlines()
                  if line.startswith("XM"))
    assert (nmos, pmos) == tuple(d[0] for d in result["wired"]["devices"])


SIM_RUNNER = Path(__file__).resolve().parent / "pdkSimRun.py"


EXAMPLES = {
    "sky130_pdk": {"supply": 1.8, "library": 'sky130_pdk/models/ngspice/sky130.lib.spice" tt',
                    "lines": ["sky130_fd_pr__nfet_01v8 w=0.68 l=0.15",
                              "sky130_fd_pr__pfet_01v8 w=1.36 l=0.15"],
                    "devices": [["sky130_fd_pr__nfet_01v8", 0.68, 0.15],
                                ["sky130_fd_pr__pfet_01v8", 1.36, 0.15]]},
    "gf180mcu_stub": {"supply": 3.3,
                      "library": 'gf180mcu_stub/models/ngspice/gf180mcu_typical.lib.ngspice" typical',
                      "lines": ["nfet_03v3 W=0.88u L=0.28u", "pfet_03v3 W=1.76u L=0.28u"],
                      "devices": [["nfet_03v3", 0.88, 0.28], ["pfet_03v3", 1.76, 0.28]]},
}


@pytest.fixture(scope="module", params=list(EXAMPLES))
def example(request, tmp_path_factory):
    home = tmp_path_factory.mktemp(f"example_{request.param}")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(SIM_RUNNER), request.param], env=env,
                          cwd=str(home), capture_output=True, text=True, timeout=240)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return request.param, json.loads(lines[-1][len("RESULT "):])


def test_example_opens_with_a_clean_layout_that_matches_its_schematic(example):
    kit, result = example
    assert result["kit"] == kit
    assert result["opened"] == ["layout", "schematic"]
    layout = result["layout"]
    assert layout["rules"] > 10 and layout["violations"] == []
    assert layout["matched"], layout["summary"]
    assert layout["devices"] == EXAMPLES[kit]["devices"]


@pytest.mark.skipif(shutil.which("ngspice") is None, reason="ngspice is not installed")
def test_example_testbench_switches_rail_to_rail_on_the_kits_models(example):
    kit, result = example
    expected = EXAMPLES[kit]
    assert result["bench"] == ["work", "tb_inv"]
    assert "complete" in result["status"].lower(), result["status"]
    netlist = "\n".join(result["netlist"])
    assert expected["library"] in netlist
    for line in expected["lines"]:
        assert line in netlist
    assert "pre_osdi" not in netlist  # these kits declare no compiled models
    vout, supply = result["vout"], expected["supply"]
    assert vout["before"] > 0.95 * supply and vout["after"] > 0.95 * supply
    assert abs(vout["during"]) < 0.05


def test_file_menu_offers_a_new_project_and_an_example_per_kit(run):
    _kit, result = run
    menu = result["fileMenu"]
    assert menu.index("New Project...") < menu.index("Open Project...")
    assert "Open Example" in menu
    assert result["examples"] == ["Inverter on IHP SG13G2", "Inverter on SKY130",
                                  "Inverter on GF180MCU (stub)", "Inverter on Generic CMOS"]
