# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The SKY130 example's loop testbench: a stability analysis with no setup."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
BENCH = SOURCE / "sky130_pdk" / "example" / "tb_loop"

# The suite runs on the fallback simulator, which has no stability analysis.
# The bench then stops at a one-line status and the command-line runner would
# sit out its full wait for a finish that cannot come, so the launch shortens
# that wait; everything else is the application's own start.
DRIVER = """
import runpy, sys
from revoedaEditor.checks import runBench
full = runBench.run
runBench.run = lambda window, target: full(window, target, wait=20.0)
sys.argv = [sys.argv[1], "--example", "sky130_pdk", "--run-testbench", "work/tb_loop"]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def launch(home):
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(SOURCE))
    env.pop("REVOEDA_PDK_PATH", None)
    return subprocess.run([sys.executable, "-c", DRIVER, str(SOURCE / "revoeda.py")], env=env,
                          cwd=str(home), capture_output=True, text=True, timeout=300)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    home = tmp_path_factory.mktemp("loop_home")
    return home, launch(home)


def placed():
    items = json.loads((BENCH / "schematic.json").read_text())
    return items, {item["nam"]: item for item in items if item.get("type") == "sys"}


def pinAt(item, x, y):
    """Where the symbol point (x, y) of a placed, possibly mirrored, part lands."""
    return [item["loc"][0] + item["fl"][0] * x, item["loc"][1] + item["fl"][1] * y]


def netThrough(items, point):
    """The name of the wire run that reaches ``point``, following joined ends."""
    wires = [item for item in items if item.get("type") == "scn"]
    reached, edge = set(), [tuple(point)]
    while edge:
        here = edge.pop()
        if here in reached:
            continue
        reached.add(here)
        for wire in wires:
            ends = (tuple(wire["st"]), tuple(wire["end"]))
            if here in ends:
                if wire["nam"]:
                    return wire["nam"]
                edge.extend(ends)
    return ""


def test_the_amplifier_is_five_kit_transistors_on_named_nets():
    items, parts = placed()
    cells = sorted(part["cell"] for part in parts.values() if part["lib"] == "sky130_fd_pr")
    assert cells == ["nfet_01v8"] * 4 + ["pfet_01v8"] * 2  # five and the bias diode
    assert all(part["ld"]["@m"][0] == "1" for part in parts.values()
               if part["lib"] == "sky130_fd_pr")
    nets = {item["nam"] for item in items if item.get("type") == "scn" and item["nam"]}
    assert {"inp", "fb", "out", "vdd", "tail"} <= nets


def test_the_probe_sits_between_the_output_and_the_feedback_input():
    items, parts = placed()
    probe = parts["VPROBE"]
    assert probe["lib"] == "analogLib" and probe["cell"] == "vdc"
    assert probe["ld"]["@VDC"][0] == "0"
    # the + pin on the driving side, the - pin on the loop input
    assert netThrough(items, pinAt(probe, 0, -40)) == "out"
    assert netThrough(items, pinAt(probe, 0, 40)) == "fb"
    # the loop input is the gate of the transistor that drives the output
    assert netThrough(items, pinAt(parts["MN2"], -80, 0)) == "fb"
    assert netThrough(items, pinAt(parts["MN2"], 80, -120)) == "out"
    assert netThrough(items, pinAt(parts["MN1"], -80, 0)) == "inp"


def test_the_bench_asks_for_stability_around_the_probe_and_the_operating_point():
    bench = json.loads((BENCH / "revbench.json").read_text())[1]
    assert bench["design"] == {"lib": "work", "cell": "tb_loop", "view": "schematic"}
    enabled = [a["type"] for a in bench["analyses"] if a["enabled"]]
    assert enabled == ["stb", "op", "tran", "dc", "noise", "sp"]  # every result tab has something to show
    assert bench["analyses"][0]["params"] == {
        "probe": "VPROBE", "sweepType": "DEC", "points": "20", "fstart": "1", "fstop": "10G"}
    assert bench["allCorners"] is True and bench["conditionsChosen"] is True


def test_the_example_project_contains_the_loop_bench(run):
    home, _done = run
    cell = home / "revoeda_projects" / "sky130_demo" / "libraries" / "work" / "tb_loop"
    assert (cell / "schematic.json").is_file() and (cell / "revbench.json").is_file()


def test_the_fallback_simulator_is_told_apart_in_one_line(run):
    _home, done = run
    assert "Testbench: work/tb_loop" in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    status = next(line for line in done.stdout.splitlines() if line.startswith("Status: "))
    assert status.startswith("Status: Stability analysis is not in "), status
    assert "Choose a simulator that runs it." in status
    assert "Phase margin" not in done.stdout  # no margins without a loop gain
    assert done.returncode == 1


def test_the_deck_carries_the_probe_and_the_stability_card(run):
    home, _done = run
    folder = home / "revoeda_projects" / "sky130_demo" / "sim_runs" / "work" / "tb_loop"
    deck = (folder / "tb_loop.cir").read_text()
    assert ".STB VPROBE dec 20 1 10G" in deck and ".OP" in deck
    assert "VPROBE out fb DC 0" in deck
    assert "XMN2 out fb tail 0 sky130_fd_pr__nfet_01v8" in deck
    assert "XMN1 mir inp tail 0 sky130_fd_pr__nfet_01v8" in deck
    assert "XMP2 out mir vdd vdd sky130_fd_pr__pfet_01v8" in deck
    assert "sky130.lib.spice\" tt" in deck
