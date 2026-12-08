# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Place From Schematic: the order, the rows, the taps, and runs in the application."""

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


def test_a_long_row_is_folded_toward_a_square_and_turns_at_each_end():
    rows = lplace.foldRows([8.74] * 10 + [1.84], 2.72)
    assert len(rows) == 6 and rows[0] == [0, 1] and rows[1] == [3, 2]
    assert sorted(index for row in rows for index in row) == list(range(11))


def test_a_short_row_stays_one_row_and_a_wide_aim_keeps_it_flat():
    assert lplace.foldRows([2.0, 2.0, 2.0], 2.72) == [[0, 1, 2]]
    assert lplace.foldRows([8.74] * 10, 2.72, aspect=40.0) == [list(range(10))]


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


@pytest.mark.parametrize("cell, devices, nets", [("inv", 2, 4), ("nand2", 4, 6), ("nand4", 8, 10)])
def test_transistors_are_placed_tapped_and_routed_to_match_the_schematic(run, cell, devices, nets):
    gate = run["gates"][cell]
    assert gate["devices"] == devices and gate["strips"] == 2 and gate["gates"] == devices
    assert {"VDD", "VSS", "Y"} <= set(gate["pins"])
    assert gate["placedHits"] == [] and gate["hits"] == [] and gate["failed"] == []
    assert gate["lvs"].startswith(f"Layout matches schematic: {devices} device(s), {nets} net(s)")


def test_a_blocked_net_gets_through_once_the_net_in_its_way_is_routed_again(run):
    without, withTries = run["retry"]["0"], run["retry"]["4"]
    assert without["failed"] == ["long"] and without["routed"] == 1 and without["flylines"] == 1
    assert withTries["failed"] == [] and withTries["routed"] == 2
    assert withTries["moved"] == [["long", "short"]]
    assert withTries["hits"] == [] and withTries["flylines"] == 0
    assert "made room for long by routing short again" in withTries["message"]


def test_folded_rows_get_each_supplys_rails_strapped_into_one_piece(run):
    straps = run["straps"]
    assert straps["rows"] >= 3, straps
    assert sorted(net for net, _rails in straps["straps"]) == ["VGND", "VPWR"], straps
    assert all(rails >= 2 for _net, rails in straps["straps"])
    assert straps["pieces"] == {"VGND": 1, "VPWR": 1}, straps
    assert straps["hits"] == [], straps
    # one via at each rail, none drawn twice
    assert straps["vias"] == straps["viaSpots"] == sum(rails for _net, rails in straps["straps"])


def test_supplies_are_routed_on_wide_wire_where_it_fits_and_the_summary_says_which(run):
    inv, nand = run["gates"]["inv"], run["gates"]["nand2"]
    assert inv["wide"] == ["VDD", "VSS"] and inv["narrow"] == []
    assert sorted(nand["wide"] + nand["narrow"]) == ["VDD", "VSS"]
    assert inv["hits"] == [] and nand["hits"] == []


def test_a_series_stack_and_its_parallel_partners_become_two_runs():
    ends = {"MN1": ("n1", "Y"), "MN2": ("n2", "n1"), "MN3": ("VSS", "n2"),
            "MP1": ("VDD", "Y"), "MP2": ("VDD", "Y"), "MP3": ("VDD", "Y")}
    kinds = {name: name[:2] for name in ends}
    assert lplace.chainRow(["MN1", "MN2", "MN3"], ends, kinds) == [
        [("MN1", True), ("MN2", True), ("MN3", True)]]
    # parallel devices alternate so each shared contact is one net
    assert lplace.chainRow(["MP1", "MP2", "MP3"], ends, kinds) == [
        [("MP1", False), ("MP2", True), ("MP3", False)]]


def test_devices_that_differ_or_share_no_net_do_not_join_a_run():
    ends = {"A": ("x", "y"), "B": ("y", "z"), "C": ("p", "q"), "D": ("z", "w")}
    kinds = {"A": 1, "B": 1, "C": 1, "D": 2}
    assert lplace.chainRow(["A", "B", "C", "D", "E"], ends, kinds) == [
        [("A", False), ("B", False)], [("C", False)], [("D", False)], [("E", False)]]


def test_abutted_transistors_share_contacts_and_gate_pairs_share_poly(run):
    nand2, nand4 = run["gates"]["nand2"], run["gates"]["nand4"]
    assert nand2["shared"] == 2 and nand2["gateStraps"] == 2
    assert nand4["shared"] == 6 and nand4["gateStraps"] == 4
    assert run["gates"]["inv"]["shared"] == 0 and run["gates"]["inv"]["gateStraps"] == 1


def test_transistors_stand_left_to_right_as_the_schematic_draws_them():
    records = [{"type": "sys", "nam": "M1", "loc": [500, 0]},
               {"type": "sys", "nam": "M2", "loc": [200, 300]},
               {"type": "sys", "nam": "M3", "loc": [200, 0]},
               {"type": "scn", "st": [0, 0], "end": [10, 0]}]
    assert lplace.schematicOrder(["M1", "M3", "M2"], records) == ["M3", "M2", "M1"]
    # one instance the schematic does not place: the order is left alone
    assert lplace.schematicOrder(["M1", "M9", "M2"], records) == ["M1", "M9", "M2"]


def test_a_pair_on_a_tail_and_a_mirror_are_found_and_plain_logic_is_not():
    ends = {"M1": ("tail", "x"), "M2": ("tail", "out"), "M5": ("VSS", "tail"),
            "M3": ("VDD", "x"), "M4": ("VDD", "out"),
            "N1": ("VSS", "a"), "N2": ("VSS", "b")}
    gates = {"M1": "inp", "M2": "inn", "M5": "bias", "M3": "x", "M4": "x", "N1": "b", "N2": "c"}
    kinds = {name: name[0] for name in ends}
    kinds.update(M3="p", M4="p")
    supplies = {"VDD", "VSS"}
    assert lplace.matchedPairs(["M1", "M2", "M5"], ends, gates, kinds, supplies) == [
        ("M1", "M2", "pair")]
    assert lplace.matchedPairs(["M3", "M4"], ends, gates, kinds, supplies) == [
        ("M3", "M4", "mirror")]
    # two logic devices with their sources on a supply are not a pair
    assert lplace.matchedPairs(["N1", "N2"], ends, gates, kinds, supplies) == []


def test_an_amplifiers_pairs_are_mirrored_about_one_axis_and_it_routes_clean(run):
    ota = run["gates"]["ota"]
    assert ota["devices"] == 5 and ota["placedHits"] == [] and ota["hits"] == []
    assert sorted(tuple(pair) for pair in ota["matched"]) == [
        ("M1", "M2", "pair"), ("M3", "M4", "mirror")]
    assert ota["offAxis"] == [0.0, 0.0]
    assert ota["failed"] == []
    assert ota["lvs"].startswith("Layout matches schematic: 5 device(s), 8 net(s)")
    # logic gets no pairs
    assert run["gates"]["nand4"]["matched"] == [] and run["gates"]["inv"]["matched"] == []


def test_a_wide_wire_over_other_metal_gets_two_cuts_in_each_via_on_full_pads(run):
    hop = run["hop"]
    assert hop["ok"], hop
    assert hop["cuts"] == [[2, 1], [2, 1]]
    assert hop["widths"] == [280.0, 340.0]  # twice the plain width on both layers
    assert hop["hits"] == []
