"""A build can ship simulators the application was told nothing about."""

import json
import os
import stat
import sys

import pytest

import revoedaEditor.backend.bundledSimulators as bundled
import revoedaEditor.features.sim as sim

# the stand-in simulator is a shell script; the real one is run from the Windows package
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="stand-in simulator is a shell script")


@pytest.fixture
def shipped(tmp_path, monkeypatch):
    """A folder holding one simulator: a script that copies a canned result."""
    folder = tmp_path / "simulators"
    (folder / "toy" / "bin").mkdir(parents=True)
    (folder / "toy" / "lib").mkdir()
    program = folder / "toy" / "bin" / "toy"
    program.write_text("#!/bin/sh\nprintf 'ran %s\\n' \"$1\"\nprintf 'made by toy' > \"$3\"\n")
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    (folder / "toy.json").write_text(json.dumps({
        "name": "Toy", "executable": "toy/bin/toy", "arguments": ["{deck}", "-o", "{raw}"],
        "libraries": ["toy/lib"], "deck": "Ngspice", "analyses": ["tran", "dc"],
        "preferred": True}))
    (folder / "gone.json").write_text(json.dumps({"name": "Gone", "executable": "nowhere/bin"}))
    (folder / "broken.json").write_text("{ not json")
    monkeypatch.setenv("REVOEDA_SIMULATOR_PATH", str(folder))
    # only this folder: whatever the build under test ships is left out
    monkeypatch.setattr(bundled, "APP_FOLDER", tmp_path / "no_app_folder")
    return folder


def test_a_simulator_is_found_from_its_description(shipped, tmp_path):
    (toy,) = bundled.available()  # missing and broken ones are skipped
    assert toy.name == "Toy" and toy.executable == shipped / "toy" / "bin" / "toy"
    assert toy.command(tmp_path / "a.cir", tmp_path / "a.raw") == [
        str(tmp_path / "a.cir"), "-o", str(tmp_path / "a.raw")]
    assert toy.runs(["tran", "dc"]) and not toy.runs(["tran", "sp"])
    name = "LD_LIBRARY_PATH" if sys.platform.startswith("linux") else next(iter(toy.environment()))
    assert toy.environment()[name].split(os.pathsep)[0] == str(shipped / "toy" / "lib")


def test_shipped_simulators_can_be_turned_off(shipped, monkeypatch):
    monkeypatch.setenv("REVOEDA_SIMULATOR_PATH", "none")
    assert bundled.available() == []


def test_the_setup_window_lists_it_and_auto_prefers_it_when_it_can_run_the_analyses(
        shipped, qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    names = [bench.simCombo.itemText(i) for i in range(bench.simCombo.count())]
    assert names[-1] == "Toy" and names[0] == "Auto"
    bench.benchState["analyses"] = [{"type": "tran", "enabled": True, "params": {}}]
    assert bench._bundledSimulator().name == "Toy"
    assert bench._selectedSimulatorFlavor() == "Ngspice"  # the dialect it reads
    bench.benchState["analyses"].append({"type": "sp", "enabled": True, "params": {}})
    assert bench._bundledSimulator() is None  # it cannot do S-parameters: the usual choice
    bench.simCombo.setCurrentText("Toy")
    assert bench._bundledSimulator().name == "Toy"  # asked for by name
    bench.simCombo.setCurrentText("Ngspice")
    assert bench._bundledSimulator() is None


def test_monte_carlo_goes_to_a_simulator_that_draws_the_variation(shipped, qtbot, tmp_path):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.simCombo.setCurrentText("Toy")  # says nothing about statistics: it has none
    deck = tmp_path / "a.cir"
    usual = bench._simulatorCommand(deck, "Ngspice")
    drawn = bench._simulatorCommand(deck, "Ngspice", statistical=True)
    assert usual[0] == str(shipped / "toy" / "bin" / "toy")
    assert drawn[0] != usual[0] and drawn[1] == ["-b", "-r", str(deck.with_suffix(".raw")), str(deck)]
