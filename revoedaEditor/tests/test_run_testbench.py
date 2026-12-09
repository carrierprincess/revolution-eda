# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Running a testbench from the command line, with no window."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]


def launch(home, *arguments):
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    return subprocess.run([sys.executable, str(SOURCE / "revoeda.py"), *arguments], env=env,
                          cwd=str(home), capture_output=True, text=True, timeout=300)


def test_the_example_ring_oscillator_runs_and_reports_from_the_command_line(tmp_path):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    done = launch(tmp_path, "--example", "sky130_pdk", "--run-testbench", "work/tb_ring5en")
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-1500:]
    assert "Testbench: work/tb_ring5en" in done.stdout
    # a first run covers the kit's corners as well as the typical case
    assert "Status: Complete: 12 of 12 Monte Carlo samples, 5 of 5 corner points" in done.stdout
    assert "Frequency of V(vout) = " in done.stdout  # it oscillates, and says how fast


def test_a_testbench_that_is_not_there_is_said_so_and_fails(tmp_path):
    done = launch(tmp_path, "--example", "sky130_pdk", "--run-testbench", "work/no_such_cell")
    assert done.returncode == 1
    assert "No schematic work/no_such_cell" in done.stdout


def test_a_kit_the_build_does_not_have_is_refused(tmp_path):
    done = launch(tmp_path, "--example", "no_such_kit", "--run-testbench", "work/x")
    assert done.returncode == 2 and "no kit named no_such_kit" in done.stderr


def test_a_deck_names_its_files_with_forward_slashes_on_every_system():
    import revoedaEditor.features.sim as sim
    assert sim.deckPath(r"C:\tools\revoeda\sky130_pdk/models/sky130.lib.spice") == \
        "C:/tools/revoeda/sky130_pdk/models/sky130.lib.spice"
    assert sim.deckPath(Path("/opt/kit/models.lib")) == "/opt/kit/models.lib"


def test_a_deck_that_names_a_model_file_that_is_not_there_is_caught(tmp_path):
    import revoedaEditor.features.sim as sim
    there = tmp_path / "models.lib"
    there.write_text("* models\n")
    gone = tmp_path / "gone.lib"
    deck = (f'.LIB "{there.as_posix()}" tt\n.include "{gone.as_posix()}"\n'
            f".control\npre_osdi {tmp_path.as_posix()}/gone.osdi\n.endc\n"
            '.include "beside_the_deck.inc"\n* .lib "/a/comment.lib" tt\nR1 a 0 1k\n')
    assert sim.missingDeckFiles(deck) == [gone.as_posix(), f"{tmp_path.as_posix()}/gone.osdi"]
