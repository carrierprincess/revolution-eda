# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Parasitic extraction: geometry bridge, netlist substitution and the application."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import revoedaEditor.common.lvsEngine as lvs
import revoedaEditor.features.sim as sim
import revoedaEditor.tests.test_pdk_agnostic as cases
from revoedaEditor.rcextraction.extractor import extract
from revoedaEditor.rcextraction.fromLayout import buildDatabase, rectangles
from revoedaEditor.rcextraction.tech import load_tech_file

RUNNER = Path(__file__).resolve().parent / "pexAppRun.py"
IHP = cases.KITS["ihp"]["path"]


def area(boxes):
    return sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in boxes)


def test_rectangles_cover_an_l_shape_exactly():
    shape = [(0, 0), (300, 0), (300, 100), (100, 100), (100, 400), (0, 400)]
    boxes = rectangles([shape])
    assert len(boxes) == 2
    assert area(boxes) == 300 * 100 + 100 * 300


def test_rectangles_keep_a_plain_rectangle_whole():
    assert rectangles([[(0, 0), (50, 0), (50, 20), (0, 20)]]) == [(0.0, 0.0, 50.0, 20.0)]


def database(**changes):
    _rules, table = cases.tables("ihp")
    shapes, pins, _wn, _wp = cases.inverter("ihp", **changes)
    layout = lvs.extract(table, shapes, pins)
    tech = IHP / table["parasitics"]["tech"]
    return buildDatabase(table, shapes, layout, "inv", ["A", "Y", "VDD", "VSS"], tech), tech


def capacitance(db, tech, coupling=True):
    result = extract(db, load_tech_file(tech, corner="nom"), coupling=coupling, resistance=False)
    ground, between = {}, {}
    for c in result.capacitors:
        if c.node2 == "0":
            ground[c.node1] = ground.get(c.node1, 0.0) + c.value
        else:
            key = tuple(sorted((c.node1, c.node2)))
            between[key] = between.get(key, 0.0) + c.value
    return result, ground, between


def test_every_pin_net_gets_wiring_and_the_gate_is_not_counted_as_wire():
    db, tech = database()
    nets = {net.name: net for net in db.nets}
    assert {"A", "Y", "VDD", "VSS"} <= set(nets)
    d = cases.KITS["ihp"]["dims"]
    poly = [s for s in nets["A"].shapes if s.layer == "GatPoly"]
    assert poly, "the input net has poly wiring"
    over = sum((s.coordinates[2] - s.coordinates[0]) * (s.coordinates[3] - s.coordinates[1])
               for s in poly)
    _rules, table = cases.tables("ihp")
    shapes, _pins, wn, wp = cases.inverter("ihp")
    drawn = sum(abs(polygon.area()) for polygon in shapes[cases.KITS["ihp"]["layers"]["poly"]])
    assert over == pytest.approx(drawn - d["L"] * (wn + wp), rel=1e-6)


def test_devices_carry_the_sizes_measured_in_the_layout():
    db, _tech = database()
    sizes = {d.model: d.params for d in db.devices}
    d = cases.KITS["ihp"]["dims"]
    _shapes, _pins, wn, wp = cases.inverter("ihp")
    assert sizes["sg13_lv_nmos"] == {"w": f"{wn / 1000:g}u", "l": f"{d['L'] / 1000:g}u"}
    assert sizes["sg13_lv_pmos"] == {"w": f"{wp / 1000:g}u", "l": f"{d['L'] / 1000:g}u"}
    assert [t.name for t in db.devices[0].terminals] == ["D", "G", "S", "B"]


def test_metal_capacitance_matches_the_technology_file_by_hand():
    db, tech = database()
    numbers = json.loads(Path(tech).read_text())["corners"]["nom"]["capacitance"]
    net = next(n for n in db.nets if n.name == "Y")
    expected = 0.0
    for s in net.shapes:
        x0, y0, x1, y1 = (v / 1000 for v in s.coordinates)
        expected += (numbers[s.layer]["area_cap"] * (x1 - x0) * (y1 - y0)
                     + numbers[s.layer]["fringe_cap"] * 2 * ((x1 - x0) + (y1 - y0)))
    _result, ground, _between = capacitance(db, tech, coupling=False)
    assert ground["Y"] == pytest.approx(expected, rel=1e-6)
    assert ground["Y"] > 0


def test_coupling_is_reported_between_neighbors_and_is_optional():
    db, tech = database()
    _r, ground, between = capacitance(db, tech)
    assert between and all(value > 0 for value in between.values())
    assert all(a != b for a, b in between)
    _r, groundOnly, none = capacitance(db, tech, coupling=False)
    assert none == {}
    assert groundOnly == pytest.approx(ground)


def test_capacitance_only_extraction_keeps_devices_on_the_named_nets():
    db, tech = database()
    result, _g, _b = capacitance(db, tech)
    assert result.total_r == 0
    nodes = {node for d in result.devices for node in d.terminals.values()}
    assert nodes == {"A", "Y", "VDD", "VSS"}


def test_stub_kits_do_not_offer_extraction():
    for kit in cases.STUBS:
        _rules, table = cases.tables(kit)
        assert "parasitics" not in table


NETLIST = """* bench
.SUBCKT inv A Y VDD VSS
XM1 Y A VSS VSS nfet w=1u l=0.13u
XM2 Y A VDD VDD pfet w=2u l=0.13u
.ENDS
.SUBCKT buf A Y VDD VSS
X1 A M VDD VSS inv
X2 M Y VDD VSS inv
.ENDS
X1 in out vdd 0 buf
"""


def extractedCell(tmp_path, header, name="inv"):
    cell = tmp_path / "lib" / name
    cell.mkdir(parents=True)
    (cell / f"{name}.pex.spice").write_text(
        f"* comment\n{header}\nXM1 Y A VSS VSS nfet w=1u l=0.13u\n"
        "XM2 Y A VDD VDD pfet w=2u l=0.13u\nC1 Y 0 0.5f\n.ends inv\n")
    return [tmp_path / "lib"]


def test_extracted_cell_replaces_its_sub_circuit_and_nothing_else(tmp_path):
    text, used = sim.withExtractedCells(NETLIST, extractedCell(tmp_path, ".subckt inv A Y VDD VSS"))
    assert used == ["inv"]
    assert text.count("C1 Y 0 0.5f") == 1
    assert text.count(".SUBCKT inv A Y VDD VSS") == 1
    assert "X1 A M VDD VSS inv" in text and "X1 in out vdd 0 buf" in text
    assert text.lower().count(".ends") == 2


def test_extracted_cell_keeps_the_pin_order_instances_were_written_for(tmp_path):
    text, used = sim.withExtractedCells(NETLIST, extractedCell(tmp_path, ".subckt inv Y VSS A VDD"))
    assert used == ["inv"]
    assert ".SUBCKT inv A Y VDD VSS" in text
    assert ".subckt inv Y VSS A VDD" not in text


def test_extracted_cell_with_other_pins_is_left_alone(tmp_path):
    text, used = sim.withExtractedCells(NETLIST, extractedCell(tmp_path, ".subckt inv A Y VDD"))
    assert used == []
    assert text.strip() == NETLIST.strip()


def test_netlist_without_extracted_cells_is_unchanged(tmp_path):
    text, used = sim.withExtractedCells(NETLIST, [tmp_path])
    assert used == [] and text.strip() == NETLIST.strip()


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    if shutil.which("ngspice") is None:
        pytest.skip("ngspice is not installed")
    home = tmp_path_factory.mktemp("pex_home")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER)], env=env, cwd=str(home),
                          capture_output=True, text=True, timeout=300)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return json.loads(lines[-1][len("RESULT "):])


def test_app_extracts_the_starter_inverter_and_writes_its_view(run):
    assert "Extract Parasitics" in run["menu"]
    assert run["matched"]
    assert "layout matches schematic" in run["summary"]
    assert "pex_spice" in run["views"]
    assert set(run["rows"]) == {"A", "Y", "VDD", "VSS"}
    assert all(ground > 0 for ground, _coupled in run["rows"].values())
    lines = [ln for ln in run["file"].splitlines() if ln and not ln.startswith("*")]
    assert lines[0] == ".subckt inv A Y VDD VSS"
    assert "XM1 Y A VSS VSS sg13_lv_nmos w=2u l=0.13u" in lines
    assert "XM2 Y A VDD VDD sg13_lv_pmos w=4u l=0.13u" in lines
    assert not any(ln.startswith("R") for ln in lines)


def test_app_simulates_the_extracted_cell_only_when_post_layout_is_on(run):
    assert "post-layout" not in run["before"]["status"]
    assert run["post"]["status"].endswith("post-layout: inv")
    assert "post-layout" not in run["after"]["status"]
    assert "extracted from layout" in run["post"]["netlist"]
    assert "extracted from layout" not in run["before"]["netlist"]
    assert "extracted from layout" not in run["after"]["netlist"]


def test_extracted_wiring_slows_the_inverter_slightly(run):
    before, post, after = (run[k]["crossings"] for k in ("before", "post", "after"))
    assert len(before) == len(post) == len(after) == 2
    for a, b, c in zip(before, post, after):
        assert 0.2e-12 < b - a < 10e-12  # wiring adds delay, a few picoseconds at most
        assert abs(c - a) < 0.05e-12  # switching it off restores the schematic result
