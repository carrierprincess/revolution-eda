# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Every SKY130 transistor cell, alone in the application's layout editor."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parent / "skyDevicesRun.py"
KIT = Path(__file__).resolve().parents[2] / "sky130_pdk"
FETS = ["nfet_01v8", "nfet_01v8_lvt", "nfet_g5v0d10v5", "pfet_01v8", "pfet_01v8_hvt",
        "pfet_01v8_lvt", "pfet_g5v0d10v5"]
WIDTHS = {"0p35": 0.35, "0p69": 0.69, "1p41": 1.41, "2p85": 2.85, "5p73": 5.73}
RESISTORS = [f"res_{kind}_po_{tag}" for kind in ("high", "xhigh") for tag in WIDTHS]
CAPACITORS = ["cap_mim_m3_1", "cap_mim_m3_2"]
CELLS = sorted(FETS + RESISTORS + CAPACITORS)
LIBRARY = f'.lib "{KIT}/models/ngspice/sky130.lib.spice"'


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    home = tmp_path_factory.mktemp("sky_devices_home")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER)], env=env, cwd=str(home),
                          capture_output=True, text=True, timeout=300)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return json.loads(lines[-1][len("RESULT "):])


def of(run, kind):
    return [r for r in run["runs"] if r["kind"] == kind]


def simulate(tmp_path, lines, expression, corner="tt"):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    deck = tmp_path / "t.cir"
    deck.write_text("\n".join(["* device", f"{LIBRARY} {corner}", *lines, ".control", *expression, ".endc",
                               ".end", ""]))
    out = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True, text=True,
                         timeout=120).stdout
    line = next(ln for ln in out.splitlines() if ln.startswith("answer = "))
    return float(line.split("=")[1])


def test_library_holds_every_device(run):
    assert run["cells"] == CELLS
    assert sorted(p.name for p in (KIT / "sky130_fd_pr").iterdir() if p.is_dir()) == CELLS
    assert len(of(run, "mos")) == 6 * len(FETS)
    assert len(of(run, "res")) == 3 * len(RESISTORS)
    assert len(of(run, "cap")) == 3 * len(CAPACITORS)


def test_every_cell_passes_the_rules_at_every_size(run):
    # a transistor cell brings no tap, so on its own it breaks the tap rules and nothing else
    tapRules = {"pfet": ["lu.3", "nwell.4"], "nfet": ["lu.2"]}
    alone = {r["cell"]: tapRules.get(r["cell"][:4], []) for r in run["runs"]}
    dirty = [(r["cell"], r["width"], r["length"], r["violations"])
             for r in run["runs"] if r["violations"] != alone[r["cell"]]]
    assert dirty == []
    assert all(r["rules"] > 100 for r in run["runs"])
    assert [r for r in run["runs"] if r["problems"]] == []


def test_every_transistor_extracts_as_its_own_model_and_size(run):
    for r in of(run, "mos"):
        devices = r["devices"]
        assert len(devices) == r["fingers"], r
        finger = round(float(r["width"]) / r["fingers"], 3)
        for model, width, length, _nets in devices:
            assert model == f"sky130_fd_pr__{r['cell']}", r
            assert (width, length) == (finger, float(r["length"])), r


def test_fingers_of_a_cell_are_one_transistor(run):
    for r in of(run, "mos"):
        connections = {json.dumps(d[3]) for d in r["devices"]}
        assert len(connections) == 1, r  # every finger on the same nets
        roles = json.loads(connections.pop())  # [role, net] pairs: sd, sd, g, b
        diffusion = {net for role, net in roles if role == "sd"}
        gate = {net for role, net in roles if role == "g"}
        assert len(diffusion) == 2 and len(gate) == 1 and not gate & diffusion, r


def test_every_resistor_extracts_as_the_model_of_its_width(run):
    for r in of(run, "res"):
        assert len(r["devices"]) == 1, r
        model, width, length, nets = r["devices"][0]
        assert model == f"sky130_fd_pr__{r['cell']}", r
        assert (width, length) == (float(r["width"]), float(r["length"])), r
        ends = [net for role, net in nets if role == "t"]
        assert len(set(ends)) == 2, r  # two separate ends, not shorted through the body


def test_every_capacitor_extracts_with_its_plate_size(run):
    for r in of(run, "cap"):
        assert len(r["devices"]) == 1, r
        model, small, large, nets = r["devices"][0]
        assert model == f"sky130_fd_pr__{r['cell']}", r
        assert [small, large] == sorted([float(r["width"]), float(r["length"])]), r
        assert len({net for _role, net in nets}) == 2, r


def test_every_transistor_has_a_model_in_the_typical_library():
    library = KIT / "models" / "ngspice"
    text = "".join(p.read_text() for p in library.rglob("*.pm3.spice"))
    for cell in FETS:
        assert f".subckt  sky130_fd_pr__{cell} d g s b" in text, cell


def onCurrent(cell, tmp_path, corner="tt"):
    volts = "5" if "g5v0" in cell else "1.8"
    length = {"pfet_01v8_lvt": "0.35"}.get(cell, "0.5" if "g5v0" in cell else "0.15")
    if cell.startswith("n"):
        lines = [f"X1 d g 0 0 sky130_fd_pr__{cell} w=1 l={length} nf=1", f"vd d 0 {volts}",
                 f"vg g 0 {volts}"]
    else:
        lines = [f"X1 d g s s sky130_fd_pr__{cell} w=1 l={length} nf=1", f"vs s 0 {volts}",
                 "vd d 0 0", "vg g 0 0"]
    return simulate(tmp_path, lines, ["op", "let answer = abs(i(vd))", "print answer"], corner)


@pytest.mark.parametrize("cell", FETS)
def test_every_transistor_model_simulates(cell, tmp_path):
    assert 5e-5 < onCurrent(cell, tmp_path) < 2e-3  # on-current of a 1 um device


@pytest.mark.parametrize("cell", FETS)
def test_every_transistor_is_stronger_in_the_fast_corner_and_weaker_in_the_slow(cell, tmp_path):
    slow, typical, fast = (onCurrent(cell, tmp_path, corner) for corner in ("ss", "tt", "ff"))
    assert slow < 0.97 * typical and typical < 0.97 * fast


def test_the_kit_maps_the_five_corner_names_to_library_sections():
    settings = json.loads((KIT / "modelLibSettings.json").read_text())
    entry = settings["simulators"]["Ngspice"]["modelLibraries"][0]
    assert entry["cornerSections"] == {"TT": "tt", "FF": "ff", "SS": "ss", "SF": "sf", "FS": "fs"}
    text = (KIT / "models" / "ngspice" / "sky130.lib.spice").read_text()
    for section in entry["cornerSections"].values():
        assert f"\n.lib {section}\n" in text
    folder = KIT / "models" / "ngspice"
    for line in text.splitlines():
        if line.startswith(".include"):
            assert (folder / line.split('"')[1]).is_file(), line


@pytest.mark.parametrize("cell", RESISTORS)
def test_every_resistor_model_has_about_its_sheet_resistance(cell, tmp_path):
    width = WIDTHS[cell.rsplit("_", 1)[1]]
    ohms = simulate(tmp_path, [f"X1 a 0 0 sky130_fd_pr__{cell} w={width} l=20", "v1 a 0 0.1"],
                    ["op", "let answer = 0.1/abs(i(v1))", "print answer"])
    sheet = ohms * width / 20  # the ends add a little
    low, high = (1500, 2600) if "xhigh" in cell else (250, 450)
    assert low < sheet < high, (cell, ohms)


@pytest.mark.parametrize("cell", CAPACITORS)
def test_every_capacitor_model_is_about_two_femtofarads_a_square_micrometer(cell, tmp_path):
    farads = simulate(
        tmp_path, [f"X1 a 0 sky130_fd_pr__{cell} w=10 l=10", "i1 0 a 1u", ".ic v(a)=0"],
        ["tran 10p 10n uic", "meas tran va find v(a) at=10n", "let answer = 1e-14/va",
         "print answer"])
    assert 1.8e-13 < farads < 2.3e-13
