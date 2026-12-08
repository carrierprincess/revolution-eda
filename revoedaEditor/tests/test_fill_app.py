"""Check > Generate Fill, run in the application on the SKY130 kit."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parent / "fillAppRun.py"
FILLED = {"li1.fill", "met1.fill", "met2.fill", "met3.fill", "met4.fill", "met5.fill"}


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    home = tmp_path_factory.mktemp("home_fill")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER)], env=env, cwd=str(home),
                          capture_output=True, text=True, timeout=240)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"no result:\n{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    assert "Traceback" not in done.stderr, done.stderr[-4000:]
    return json.loads(lines[-1][len("RESULT "):])


def test_the_check_menu_offers_fill_on_a_kit_with_density_rules(run):
    assert "Generate Fill" in run["checkMenu"]


def test_fill_is_placed_as_one_instance_of_a_cell_of_its_own(run):
    after = run["afterFirst"]
    assert run["before"]["instances"] == [] and run["before"]["fillShapes"] == {}
    assert after["instances"] == [["pad_fill", "FILL"]]
    assert set(after["fillShapes"]) == FILLED
    assert all(count > 0 for count in after["fillShapes"].values())
    assert run["fillCellInLibrary"] and run["fillRecords"] >= sum(after["fillShapes"].values())
    total = sum(after["fillShapes"].values())
    assert run["message"] == f"Placed {total} fill squares on 6 layer(s) as pad_fill."


def test_the_filled_layout_breaks_none_of_the_kits_rules(run):
    assert run["before"]["violations"] == []
    assert run["afterFirst"]["violations"] == []


def test_generating_again_replaces_the_fill(run):
    assert run["afterSecond"] == run["afterFirst"]
    assert run["cellsNamedFill"] == ["pad_fill"]


def test_undo_takes_the_fill_out(run):
    assert run["afterUndo"]["instances"] == [] and run["afterUndo"]["fillShapes"] == {}


def test_the_main_toolbar_runs_on_f7_and_plots_on_f8(run):
    assert run["runAndPlot"] == [["Testbench", "F7"], ["Plot", "F8"]]
    assert "Waveforms" not in run["toolbar"]
    # one button for the testbench, and the bar is icons with tooltips
    assert "Testbench" in run["toolbar"] and "Plot" not in run["toolbar"]
    assert run["toolbarStyle"] == "ToolButtonIconOnly"
