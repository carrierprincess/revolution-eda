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
from revoedaEditor.rcextraction.fromLayout import buildDatabase, buildNetwork, rectangles
from revoedaEditor.rcextraction.resistance import sheetNetwork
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
    for model, width in (("sg13_lv_nmos", wn), ("sg13_lv_pmos", wp)):
        found = sizes[model]
        assert (found["w"], found["l"]) == (f"{width / 1000:g}u", f"{d['L'] / 1000:g}u")
        # source and drain diffusion, for the model's junction capacitance
        assert set(found) == {"w", "l", "ad", "pd", "as", "ps"}
        assert found["ad"] == found["as"] and found["ad"].endswith("p")
        assert float(found["pd"][:-1]) > 2 * width / 1000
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
    # fringe that lands on a neighbor is coupling; without coupling it stays
    # on the substrate figure, so nothing is lost by switching coupling off
    assert set(groundOnly) == set(ground)
    assert all(groundOnly[net] >= ground[net] for net in ground)
    assert any(groundOnly[net] > ground[net] for net in ground)


def test_capacitance_only_extraction_keeps_devices_on_the_named_nets():
    db, tech = database()
    result, _g, _b = capacitance(db, tech)
    assert result.total_r == 0
    nodes = {node for d in result.devices for node in d.terminals.values()}
    assert nodes == {"A", "Y", "VDD", "VSS"}


def test_only_kits_with_wiring_data_offer_extraction():
    offered = {kit for kit in cases.ALL if "parasitics" in cases.tables(kit)[1]}
    assert offered == {"ihp", "sky130"}
    for kit in offered:
        section = cases.tables(kit)[1]["parasitics"]
        tech = json.loads((cases.KITS[kit]["path"] / section["tech"]).read_text())
        names = {layer["name"] for layer in tech["layers"]}
        assert {spec["layer"] for spec in section["layers"].values()} <= names
        assert set(section["vias"].values()) <= {via["name"] for via in tech["vias"]}
        assert set(tech["corners"]) == {"nom", "hrhc", "lrhc", "hrlc", "lrlc"}


def test_straight_wire_is_sheet_resistance_times_squares():
    wire = [(0, 0), (2400, 0), (2400, 200), (0, 200)]
    found, same = sheetNetwork(wire, [(0, 0, 200, 200), (2200, 0, 2400, 200)], 0.11)
    assert same == []
    assert [(a, b) for a, b, _r in found] == [(0, 1)]
    assert found[0][2] == pytest.approx(0.11 * 2000 / 200, rel=1e-9)


def test_a_tap_across_the_wire_splits_it_and_hides_the_far_end():
    wire = [(0, 0), (4000, 0), (4000, 200), (0, 200)]
    found, _same = sheetNetwork(wire, [(0, 0, 0, 200), (1000, 0, 1000, 200),
                                       (4000, 0, 4000, 200)], 1.0)
    assert {(a, b): round(r, 6) for a, b, r in found} == {(0, 1): 5.0, (1, 2): 15.0}


def test_a_right_angle_bend_adds_about_half_a_square():
    bend = [(0, 0), (2200, 0), (2200, 2200), (2000, 2200), (2000, 200), (0, 200)]
    found, _same = sheetNetwork(bend, [(0, 0, 0, 200), (2000, 2200, 2200, 2200)], 1.0)
    assert found[0][2] == pytest.approx(10 + 10 + 0.56, rel=0.01)  # textbook corner: 0.56 sq


def test_overlapping_terminals_are_one_node():
    wire = [(0, 0), (1000, 0), (1000, 200), (0, 200)]
    found, same = sheetNetwork(wire, [(0, 0, 100, 200), (50, 0, 150, 200),
                                      (1000, 0, 1000, 200)], 1.0)
    assert same == [(0, 1)]
    assert [(a, b, round(r, 6)) for a, b, r in found] == [(0, 2, 4.25)]


def test_a_long_wire_stays_exact_and_fast():
    wire = [(0, 0), (1_000_000, 0), (1_000_000, 200), (0, 200)]
    found, _same = sheetNetwork(wire, [(0, 0, 0, 200), (1_000_000, 0, 1_000_000, 200)], 0.088)
    assert found[0][2] == pytest.approx(0.088 * 5000, rel=1e-6)


def network(**changes):
    _rules, table = cases.tables("ihp")
    shapes, pins, _wn, _wp = cases.inverter("ihp", **changes)
    layout = lvs.extract(table, shapes, pins)
    tech = IHP / table["parasitics"]["tech"]
    return buildNetwork(table, shapes, layout, "inv", ["A", "Y", "VDD", "VSS"], tech), tech


def reachable(result, start):
    seen, todo = {start}, [start]
    while todo:
        node = todo.pop()
        for r in result.resistors:
            for a, b in ((r.node1, r.node2), (r.node2, r.node1)):
                if a == node and b not in seen:
                    seen.add(b)
                    todo.append(b)
    return seen


def test_every_device_terminal_reaches_its_pin_through_resistors():
    (result, notes), _tech = network()
    assert notes["joined"] == 0
    assert result.resistors and all(r.value > 0 for r in result.resistors)
    for device in result.devices:
        for node in device.terminals.values():
            pin = node.split("__")[0]
            assert pin in {"A", "Y", "VDD", "VSS"}
            assert node in reachable(result, pin), f"{device.name} {node} is cut off from {pin}"
    for r in result.resistors:  # no resistor bridges two nets
        assert r.node1.split("__")[0] == r.node2.split("__")[0] == r.net


def test_a_contact_array_is_one_resistor_of_the_cut_resistance_over_its_count():
    (result, _notes), tech = network()
    perCut = json.loads(Path(tech).read_text())["corners"]["nom"]["via_resistance"]["Cont"]
    contacts = [r.value for r in result.resistors if r.layer == "Cont"]
    assert contacts
    for value in contacts:
        count = perCut / value
        assert count == pytest.approx(round(count), abs=1e-6) and round(count) >= 1


def test_resistance_does_not_change_the_capacitance_to_substrate():
    (result, _notes), tech = network()
    db, _tech = database()
    _flat, ground, between = capacitance(db, tech)
    perNet: dict = {}
    for c in result.capacitors:
        if c.node2 == "0":
            perNet[c.net1] = perNet.get(c.net1, 0.0) + c.value
    assert perNet == pytest.approx(ground, rel=1e-6)
    coupled = sum(c.value for c in result.capacitors if c.node2 != "0")
    assert coupled == pytest.approx(sum(between.values()), rel=1e-9)


def test_the_gate_is_fed_through_poly_resistance():
    (result, _notes), _tech = network()
    gates = {d.terminals["G"] for d in result.devices}
    assert all(node != "A" for node in gates)  # not shorted to the pin
    poly = [r for r in result.resistors if r.layer == "GatPoly"]
    assert poly and {r.net for r in poly} == {"A"}
    assert all(any(g in (r.node1, r.node2) for r in poly) for g in gates)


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
    # the panel says what was found, heaviest net first, in units that read
    totals = {net: ground + coupled for net, (ground, coupled) in run["rows"].items()}
    assert run["order"] == sorted(totals, key=lambda net: (-totals[net], net))
    assert run["headline"].startswith("The wiring adds ")
    assert f"Net {run['order'][0]} carries the most" in run["headline"]
    assert all(text.endswith(("aF", "fF", "pF")) for text in run["shown"].values())
    assert 98 <= sum(int(share.rstrip("%")) for share in run["shares"]) <= 102  # shares add up
    lines = [ln for ln in run["file"].splitlines() if ln and not ln.startswith("*")]
    assert lines[0] == ".subckt inv A Y VDD VSS"
    assert any(ln.startswith("XM1 ") and ln.endswith("sg13_lv_nmos w=2u l=0.13u") for ln in lines)
    assert any(ln.startswith("XM2 ") and ln.endswith("sg13_lv_pmos w=4u l=0.13u") for ln in lines)
    assert sum(ln.startswith("R") for ln in lines) == sum(run["resistors"].values()) > 0
    assert set(run["resistors"]) == {"A", "Y", "VDD", "VSS"}
    assert "wiring resistor(s)" in run["summary"]


def test_wiring_resistance_can_be_switched_off_in_the_panel(run):
    off = run["capOnly"]
    assert "no wiring resistance" in off["summary"]
    lines = [ln for ln in off["file"].splitlines() if ln and not ln.startswith("*")]
    assert not any(ln.startswith("R") for ln in lines)
    assert "XM1 Y A VSS VSS sg13_lv_nmos w=2u l=0.13u ad=0.68p pd=4.68u as=0.68p ps=4.68u" in lines
    assert "XM2 Y A VDD VDD sg13_lv_pmos w=4u l=0.13u ad=1.36p pd=8.68u as=1.36p ps=8.68u" in lines


def test_app_simulates_the_extracted_cell_only_when_post_layout_is_on(run):
    assert "post-layout" not in run["before"]["status"]
    assert run["post"]["status"].endswith("post-layout: inv")
    assert "post-layout" not in run["after"]["status"]
    assert "extracted from layout" in run["post"]["netlist"]
    assert "extracted from layout" not in run["before"]["netlist"]
    assert "extracted from layout" not in run["after"]["netlist"]


def test_extracted_wiring_slows_the_inverter_and_resistance_slows_it_more(run):
    before, post, after = (run[k]["crossings"] for k in ("before", "post", "after"))
    capOnly = run["capOnly"]["run"]["crossings"]
    assert len(before) == len(post) == len(after) == len(capOnly) == 2
    for a, b, c, d in zip(before, post, after, capOnly):
        assert 0.2e-12 < d - a < 10e-12  # capacitance alone: a few picoseconds at most
        assert d - a < b - a < 20e-12  # with resistance: more, still small for one gate
        assert abs(c - a) < 0.05e-12  # switching post-layout off restores the schematic result


def test_capacitance_reads_in_the_unit_that_fits():
    import revoedaEditor.gui.layoutPex as lpex
    assert lpex.capacitance(1.832) == "1.83 fF"
    assert lpex.capacitance(0.0312) == "31.2 aF"
    assert lpex.capacitance(2500.0) == "2.5 pF"
    assert lpex.capacitance(0.0) == "0 fF"


def test_nets_are_ranked_by_all_the_wiring_capacitance_on_them():
    import revoedaEditor.gui.layoutPex as lpex
    from pathlib import Path
    result = lpex.Extraction("inv", True, "", Path("inv.pex.spice"), 2,
                             ground={"Y": 1.0, "A": 0.5, "VDD": 0.2},
                             coupling={("A", "Y"): 0.4})
    assert lpex.netTotals(result) == [("Y", 1.4), ("A", 0.9), ("VDD", 0.2)]
    assert lpex.headline(result).startswith(
        "The wiring adds 2.1 fF to this cell. Net Y carries the most: 1.4 fF, then A with 900 aF")
