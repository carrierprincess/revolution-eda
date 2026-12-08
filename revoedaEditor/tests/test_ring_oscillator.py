# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The example ring oscillators: a hierarchical cell through the whole flow.

``ring5`` is five placed copies of the example inverter with top-level wiring,
against a schematic of five inverter symbols. The IHP starter project and the
SKY130 example each ship one.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import revoedaEditor.backend.starterProject as starter

RUNNER = Path(__file__).resolve().parent / "ringAppRun.py"


TRANSISTORS = {"": ("sg13_lv_nmos", "sg13_lv_pmos"),
               "sky130_pdk": ("sky130_fd_pr__nfet_01v8", "sky130_fd_pr__pfet_01v8")}


@pytest.fixture(scope="module", params=["", "sky130_pdk"], ids=["ihp", "sky130"])
def run(request, tmp_path_factory):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    home = tmp_path_factory.mktemp("ring_home")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    command = [sys.executable, str(RUNNER)] + ([request.param] if request.param else [])
    done = subprocess.run(command, env=env, cwd=str(home), capture_output=True, text=True,
                          timeout=400)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return dict(json.loads(lines[-1][len("RESULT "):]), transistors=TRANSISTORS[request.param])


def test_placed_cells_pass_the_design_rules(run):
    assert run["rulesChecked"] > 50
    assert run["violations"] == []


def test_placed_cells_match_a_schematic_of_symbols(run):
    assert run["lvs"].startswith("Layout matches schematic: 10 device(s), 7 net(s).")


def test_extraction_covers_every_net_of_the_ring(run):
    assert "10 device(s)" in run["pex"] and "layout matches schematic" in run["pex"]
    rows = run["rows"]
    assert {"OUT", "VDD", "VSS"} <= set(rows) and len(rows) == 7
    assert all(ground > 0 and coupled > 0 and resistors > 0
               for ground, coupled, resistors in rows.values())
    stages = [rows[name] for name in rows if name not in ("OUT", "VDD", "VSS")]
    # identical stage links, but for what stands beside each one
    low, high = min(s[0] for s in stages), max(s[0] for s in stages)
    assert (high - low) / high < 0.05
    assert rows["OUT"][0] > stages[0][0]  # the feedback net also carries the return wire
    lines = [ln for ln in run["file"].splitlines() if ln and not ln.startswith("*")]
    assert lines[0] == ".subckt ring5 OUT VDD VSS"
    for model in run["transistors"]:
        assert sum(f" {model} " in ln for ln in lines) == 5


def test_the_ring_oscillates_rail_to_rail(run):
    before = run["before"]
    assert before["design"] == "tb_ring5"
    assert before["cycles"] >= 5
    assert before["low"] < 0.1 and before["high"] > 1.1
    assert 100e-12 < before["period"] < 1000e-12


def test_extracted_wiring_slows_the_ring_and_resistance_slows_it_more(run):
    before, post, capOnly = (run[k]["period"] for k in ("before", "post", "capOnly"))
    assert run["post"]["status"].endswith("post-layout: ring5")
    assert "post-layout" not in run["before"]["status"]
    assert before < capOnly < post
    assert post < 1.5 * before  # short wires: a slowdown, not a different circuit


def test_an_older_starter_project_gains_the_ring_without_losing_edits(tmp_path):
    project = tmp_path / starter.IHP_STARTER_PROJECT_NAME
    demo = project / "libraries" / "ihp_demo"
    (demo / "inv").mkdir(parents=True)
    (demo / "inv" / "layout.json").write_text("edited")
    assert starter.addNewStarterCells(project) == [
        "ring5", "tb_atten", "tb_inv", "tb_ring5"]
    assert (demo / "inv" / "layout.json").read_text() == "edited"
    assert (demo / "ring5" / "layout.json").is_file()
    assert starter.addNewStarterCells(project) == []


def test_other_projects_are_not_given_example_cells(tmp_path):
    project = tmp_path / "my_project"
    (project / "libraries" / "ihp_demo").mkdir(parents=True)
    assert starter.addNewStarterCells(project) == []
