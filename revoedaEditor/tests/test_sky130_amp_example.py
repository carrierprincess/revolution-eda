# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The SKY130 example's amplifier testbench: small-signal results with no setup."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
BENCH = SOURCE / "sky130_pdk" / "example" / "tb_amp"


def launch(home, *arguments):
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    return subprocess.run([sys.executable, str(SOURCE / "revoeda.py"), *arguments], env=env,
                          cwd=str(home), capture_output=True, text=True, timeout=300)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    home = tmp_path_factory.mktemp("amp_home")
    done = launch(home, "--example", "sky130_pdk", "--run-testbench", "work/tb_amp")
    return home, done


def test_the_bench_drives_one_transistor_between_two_ports():
    items = json.loads((BENCH / "schematic.json").read_text())
    placed = {item["nam"]: item for item in items if item.get("type") == "sys"}
    assert placed["MN1"]["lib"] == "sky130_fd_pr" and placed["MN1"]["cell"] == "nfet_01v8"
    ports = sorted(item["ld"]["@NUM"][0] for item in placed.values() if item["cell"] == "port")
    assert ports == ["1", "2"]
    nets = {item["nam"] for item in items if item.get("type") == "scn" and item["nam"]}
    assert nets == {"in", "gate", "drain", "out", "vdd"}


def test_the_bench_asks_for_s_parameters_gain_and_the_operating_point():
    bench = json.loads((BENCH / "revbench.json").read_text())[1]
    assert bench["design"] == {"lib": "work", "cell": "tb_amp", "view": "schematic"}
    enabled = [a["type"] for a in bench["analyses"] if a["enabled"]]
    assert enabled == ["sp", "ac", "op", "tran", "dc", "noise"]  # every result tab has something to show
    assert bench["analyses"][0]["params"]["noise"] is True


def test_the_example_project_contains_the_amplifier_bench(run):
    home, _done = run
    cell = home / "revoeda_projects" / "sky130_demo" / "libraries" / "work" / "tb_amp"
    assert (cell / "schematic.json").is_file() and (cell / "revbench.json").is_file()


def test_the_amplifier_bench_runs_from_the_command_line(run):
    _home, done = run
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-1500:]
    assert "Testbench: work/tb_amp" in done.stdout


def test_the_status_reports_the_s_parameter_analysis_complete(run):
    _home, done = run
    status = next(line for line in done.stdout.splitlines() if line.startswith("Status: "))
    # every corner of the kit finishes, with either simulator
    assert status.startswith("Status: Complete: 12 of 12 Monte Carlo samples, 5 of 5 corner points"), status
    assert "S-parameters: S21 max = " in done.stdout  # the analysis produced its figures


def test_the_deck_carries_the_ports_the_models_and_the_transistor(run):
    home, _done = run
    folder = home / "revoeda_projects" / "sky130_demo" / "sim_runs" / "work" / "tb_amp"
    deck = (folder / "tb_amp.cir").read_text()
    assert ".SP DEC 20 1Meg 10G 1" in deck and ".AC DEC 20 1Meg 10G" in deck and ".OP" in deck
    assert "portnum 1 z0 50" in deck and "portnum 2 z0 50" in deck
    assert "sky130.lib.spice\" tt" in deck
    assert "XMN1 drain gate 0 0 sky130_fd_pr__nfet_01v8" in deck
