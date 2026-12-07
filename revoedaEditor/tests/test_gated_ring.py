# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The SKY130 example's gated ring oscillator.

``ring5en`` is a NAND gate and four inverters in a loop with a fifth inverter
as the output buffer: the enable stops the ring, the buffer keeps the load off
the loop. ``nand2`` is drawn from the same two columns as the inverter.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

RUNNER = Path(__file__).resolve().parent / "ringAppRun.py"
KIT = Path(__file__).resolve().parents[2] / "sky130_pdk"


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    home = tmp_path_factory.mktemp("gated_ring_home")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER), "sky130_pdk", "ring5en"], env=env,
                          cwd=str(home), capture_output=True, text=True, timeout=400)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return json.loads(lines[-1][len("RESULT "):])


def test_gated_ring_passes_the_design_rules(run):
    assert run["rulesChecked"] > 50
    assert run["violations"] == []


def test_gated_ring_matches_its_schematic(run):
    # a NAND gate of four transistors and five inverters of two
    assert run["lvs"].startswith("Layout matches schematic: 14 device(s), 10 net(s).")
    lines = [ln for ln in run["file"].splitlines() if ln and not ln.startswith("*")]
    assert lines[0] == ".subckt ring5en EN OUT VDD VSS"


def test_ring_waits_for_the_enable_and_then_runs(run):
    before = run["before"]
    assert before["design"] == "tb_ring5en"
    assert before["firstRise"] > 0.5e-9  # the testbench raises the enable at 0.5 ns
    assert before["cycles"] >= 5
    assert before["low"] < 0.1 and before["high"] > 1.7
    assert 100e-12 < before["period"] < 1000e-12


def test_extracted_wiring_slows_the_gated_ring(run):
    assert run["post"]["status"].endswith("post-layout: ring5en")
    assert run["before"]["period"] < run["capOnly"]["period"] < run["post"]["period"]


def test_nand_gate_drawing_has_its_two_inputs_on_separate_gates():
    items = json.loads((KIT / "example" / "nand2" / "layout.json").read_text())
    devices = {item["nam"]: item for item in items if item.get("type") == "Pcell"}
    pins = {item["pn"] for item in items if item.get("type") == "Pin"}

    assert sorted(devices) == ["MN1", "MN2", "MP1", "MP2"]
    assert pins == {"A", "B", "Y", "VDD", "VSS"}
    assert all(item["sdl"]["cell"] == "nand2" for item in devices.values())
    # A gates MP1 and MN2 in one column, B gates MP2 and MN1 in the other
    assert devices["MP1"]["loc"][0] == devices["MN2"]["loc"][0]
    assert devices["MP2"]["loc"][0] == devices["MN1"]["loc"][0] != devices["MP1"]["loc"][0]


def test_tile_dialog_keeps_the_digital_pins_it_is_given():
    import revoedaEditor.backend.tinyTapeout as tt
    import revoedaEditor.gui.layoutTinyTapeout as ltt

    _app = QApplication.instance() or QApplication([])
    rules = tt.tileRules(KIT)
    data = {"top": "tt_um_x", "analogPins": 1,
            "pinout": {"ua[0]": "out", "ui[0]": "enable", "uo[3]": "divided output"}}

    dialog = ltt.tileDialog(None, rules, data, askFolder=False)
    assert dialog.digitalEdit.text() == "ui[0]=enable; uo[3]=divided output"
    dialog.digitalEdit.setText("ui[1]=start; nonsense; uo[9]=no such pin; uio[2]=data")

    assert dialog.data()["pinout"] == {"ua[0]": "out", "ui[1]": "start", "uio[2]": "data"}
