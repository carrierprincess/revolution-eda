# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Place Row From Schematic: the order, the taps, and a run in the application."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import revoedaEditor.gui.layoutPlace as lplace

RUNNER = Path(__file__).resolve().parent / "placeAppRun.py"


def test_a_chain_is_laid_out_end_to_end():
    nets = {"a": ["X3", "X1"], "b": ["X1", "X4"], "c": ["X4", "X2"]}
    assert lplace.rowOrder(["X1", "X2", "X3", "X4"], nets) == ["X2", "X4", "X1", "X3"]


def test_names_sort_by_number_and_wide_nets_do_not_order_the_row():
    names = [f"X{i}" for i in range(1, 12)]
    nets = {f"q{i}": [f"X{i}", f"X{i + 1}"] for i in range(1, 11)}
    nets["VPWR"] = list(names)
    assert lplace.rowOrder(names, nets) == names


def test_unconnected_cells_follow_in_name_order():
    assert lplace.rowOrder(["B", "A", "C"], {}) == ["A", "B", "C"]


def test_taps_go_at_both_ends_and_wherever_the_run_gets_too_long():
    assert lplace.tapPositions([8, 8, 8, 8, 2], 20) == [0, 2, 5]
    assert lplace.tapPositions([8, 8, 8, 8, 8], 20) == [0, 2, 4, 5]
    assert lplace.tapPositions([5], 20) == [0, 1]
    assert lplace.tapPositions([30, 30], 20) == [0, 1, 2]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    home = tmp_path_factory.mktemp("place_row_home")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER)], env=env, cwd=str(home),
                          capture_output=True, text=True, timeout=400)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return json.loads(lines[-1][len("RESULT "):])


def test_the_cells_are_created_and_abutted_in_connection_order(run):
    assert run["placed"] == 3 and run["created"] == 3
    assert [name for name, _left, _right in run["row"]] == ["TAP1", "X2", "X1", "X3", "TAP2"]
    for (_a, _l, right), (_b, left, _r) in zip(run["row"], run["row"][1:]):
        assert right == left
    assert run["row"][0][1] == 0 and run["width"] == run["row"][-1][2]


def test_the_schematics_pins_are_made_on_the_cells_they_reach(run):
    assert run["pins"] == ["IN", "OUT"]
    assert run["flylines"] == 2


def test_placing_again_keeps_the_row_and_does_not_pile_up_taps(run):
    assert run["again"] == run["row"] and run["againPins"] == []


def test_route_all_then_finishes_the_row(run):
    assert run["routed"] == 2 and run["failed"] == []
    assert run["violations"] == [] and run["flylinesAfter"] == 0
