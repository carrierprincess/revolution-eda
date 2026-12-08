# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The operating point on the drawing: read, placed, grayed when stale, kept live."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF

import revoedaEditor.features.plot as plot
import revoedaEditor.features.sim as sim

RUNNER = Path(__file__).resolve().parent / "liveOpAppRun.py"

OP_FILE = """Title: bench
Date: today
Plotname: Operating Point
Flags: real
No. Variables: 7
No. Points: 1
Variables:
\t0\tv(vdd)\tvoltage
\t1\tv(out)\tvoltage
\t2\tvsup#branch\tcurrent
\t3\t@mn1.msky130_fd_pr__nfet_01v8[id]\tcurrent
\t4\t@mn1.msky130_fd_pr__nfet_01v8[vgs]\tvoltage
\t5\t@x1.xmp1.msky130_fd_pr__pfet_01v8[id]\tcurrent
\t6\t@x1.xmp1.msky130_fd_pr__pfet_01v8[vth]\tvoltage
Values:
 0\t1.8
\t0.9
\t-0.00075
\t0.00075
\t0.9
\t-0.00075
\t-0.58
"""


def test_an_operating_point_file_gives_every_node_and_each_transistors_values(tmp_path):
    path = tmp_path / "op.raw"
    path.write_text(OP_FILE)
    solved = plot.loadSimulationFile(path)
    # the first variable is a result, not a sweep
    assert solved.dcOpVoltages["vdd"] == 1.8 and solved.dcOpVoltages["out"] == 0.9
    assert solved.dcOpCurrents == {"vsup#branch": -0.00075}
    assert solved.dcOpDevices == {
        "mn1.msky130_fd_pr__nfet_01v8": {"id": 0.00075, "vgs": 0.9},
        "x1.xmp1.msky130_fd_pr__pfet_01v8": {"id": -0.00075, "vth": -0.58}}
    assert not any("@" in name for name in solved.dcOpVoltages)


@pytest.mark.parametrize("values, region", [
    ({"vgs": 0.9, "vth": 0.45, "vds": 1.2, "vdsat": 0.3}, "SAT"),
    ({"vgs": 0.9, "vth": 0.45, "vds": 0.1, "vdsat": 0.3}, "LIN"),
    ({"vgs": 0.46, "vth": 0.45, "vds": 1.2, "vdsat": 0.1}, "SUB"),
    ({"vgs": 0.0, "vth": 0.45, "vds": 1.8, "vdsat": 0.05}, "OFF"),
    ({"vgs": -0.9, "vth": -0.45, "vds": -1.2, "vdsat": 0.3}, "SAT"),   # a p-channel device
    ({"vgs": -0.9, "vth": 0.45, "vds": -1.2, "vdsat": 0.3}, "SAT"),    # its threshold given unsigned
    ({"vgs": 0.0, "vth": -0.45, "vds": -1.8, "vdsat": 0.05}, "OFF"),
    ({"vgs": 0.9, "vds": 1.2}, ""),                                     # not enough to tell
])
def test_a_transistors_region_is_read_from_its_solved_voltages(values, region):
    assert plot.deviceRegion(values) == region


def test_a_top_level_instance_finds_its_transistor_and_no_other():
    devices = {"xmn1.msky130_fd_pr__nfet_01v8": {"id": 1.0},
               "x1.xmn1.msky130_fd_pr__nfet_01v8": {"id": 2.0},
               "m.xmp7.msky130_fd_pr__pfet_01v8": {"id": 3.0}}
    assert plot.deviceOfInstance("MN1", devices) == {"id": 1.0}
    assert plot.deviceOfInstance("MP7", devices) == {"id": 3.0}
    assert plot.deviceOfInstance("X1", devices) is None   # a block, not a transistor
    assert plot.deviceOfInstance("MN2", devices) is None


def test_labels_are_placed_clear_of_each_other():
    taken = []
    size = QRectF(0, 0, 60, 10)
    spots = [plot._clearOf(taken, QPointF(100, 100), size) for _ in range(6)]
    boxes = [QRectF(spot.x(), spot.y(), 66, 13) for spot in spots]
    assert not any(boxes[a].intersects(boxes[b]) for a in range(6) for b in range(a))


def test_the_quick_solve_asks_for_the_operating_point_and_nothing_else():
    deck = ("* bench\n.TEMP 27\nV1 a 0 1\nR1 a 0 1k\n.tran 1p 1n 0\n.AC DEC 10 1 1G\n"
            ".DC V1 0 1 0.1\n.SP DEC 10 1 1G 1\n.IC V(a)=0\n.END\n")
    quick = sim.operatingPointOnly(deck)
    assert quick.splitlines()[-2:] == [".OP", ".END"]
    assert "V1 a 0 1" in quick and ".IC V(a)=0" in quick and ".TEMP 27" in quick
    assert not any(line.upper().startswith((".TRAN", ".AC", ".DC", ".SP"))
                   for line in quick.splitlines())


@pytest.fixture(scope="module")
def trial(tmp_path_factory):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    home = tmp_path_factory.mktemp("live")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER)], env=env, capture_output=True,
                          text=True, timeout=400)
    line = next((ln for ln in done.stdout.splitlines() if ln.startswith("REPORT ")), None)
    assert line, done.stdout[-1500:] + done.stderr[-2500:]
    return json.loads(line[len("REPORT "):])


def test_dragging_with_the_middle_button_slides_the_schematic(trial):
    assert trial["handWhileHeld"] and trial["cursorBack"]
    assert abs(trial["dragOffset"][0]) < 2 and abs(trial["dragOffset"][1]) < 2  # it follows the cursor
    assert trial["dragEdits"] == 0


def test_the_operating_point_is_stamped_grayed_by_an_edit_and_solved_again(trial):
    assert trial["run"].startswith(("Simulation complete", "Complete"))
    assert trial["status"].startswith("DC point on the drawing")
    assert any(label.startswith("vdd: 1.8") for label in trial["labels"])
    assert trial["overlaps"] == 0
    assert trial["staleAfterEdit"] and set(trial["dimmed"]) == {plot.STALE_OPACITY}
    assert not trial["staleAfterSolve"] and set(trial["fresh"]) == {1.0}
    assert trial["fullRunUntouched"]


def test_with_the_switch_off_an_edit_grays_the_figures_and_solves_nothing(trial):
    assert trial["offStaysStale"]


def test_a_cells_schematic_finds_the_blocks_it_was_placed_as_and_not_a_bigger_one():
    devices = {f"x1.{block}.{name}.msky130": {"id": 0.0}
               for block, names in (("x1", ("xmn1", "xmn2", "xmp1", "xmp2")),   # a nand
                                    ("x2", ("xmn1", "xmp1")), ("x3", ("xmn1", "xmp1")))
               for name in names}
    assert plot.blocksHolding(["MN1", "MP1"], devices) == [("x1", "x2"), ("x1", "x3")]
    assert plot.blocksHolding(["MN1", "MN2", "MP1", "MP2"], devices) == [("x1", "x1")]
    assert plot.blocksHolding(["X1", "VSUP"], devices) == []
    inside = plot.deviceOfInstance("MN1", {"x1.x2.xmn1.msky130": {"id": 5.0},
                                           "x1.x1.xmn1.msky130": {"id": 9.0}}, ("x1", "x2"))
    assert inside == {"id": 5.0}
