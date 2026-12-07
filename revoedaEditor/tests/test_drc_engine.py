# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Design rule engine: measurements and the bundled IHP SG13G2 rule table."""

from pathlib import Path

import gdstk

import revoedaEditor.common.drcEngine as drc

KIT = Path(drc.__file__).resolve().parents[2] / "ihp_pdk"


def rect(x0, y0, x1, y1):
    return gdstk.rectangle((x0, y0), (x1, y1))


def test_width_measures_the_narrow_side():
    region = drc.Region([rect(0, 0, 130, 1000)])
    pairs = drc.edgePairs(region, region, 160, "width")
    assert [round(p[2]) for p in pairs] == [130]
    assert drc.edgePairs(region, region, 130, "width") == []


def test_space_between_two_shapes_and_inside_a_notch():
    apart = drc.Region([rect(0, 0, 500, 500), rect(600, 0, 1100, 500)])
    assert [round(p[2]) for p in drc.edgePairs(apart, apart, 180, "space")] == [100]
    notch = drc.Region([rect(0, 0, 1000, 300), rect(0, 300, 400, 900), rect(500, 300, 1000, 900)])
    assert [round(p[2]) for p in drc.edgePairs(notch, notch, 180, "space")] == [100]


def test_corner_to_corner_space_is_measured_diagonally():
    # 150 apart in x and in y: 212 along the diagonal, which clears 180.
    region = drc.Region([rect(0, 0, 500, 500), rect(650, 650, 1150, 1150)])
    assert drc.edgePairs(region, region, 180, "space") == []
    close = drc.Region([rect(0, 0, 500, 500), rect(600, 600, 1100, 1100)])
    distances = {round(p[2]) for p in drc.edgePairs(close, close, 180, "space")}
    assert distances == {141}


def test_touching_shapes_merge_and_do_not_report_space():
    region = drc.Region([rect(0, 0, 500, 500), rect(500, 0, 900, 500)])
    assert len(region) == 1
    assert drc.edgePairs(region, region, 180, "space") == []


def test_ring_reports_its_wall_not_the_seam_to_its_hole():
    ring = drc.Region([rect(0, 0, 3000, 3000)]) - drc.Region([rect(300, 300, 2700, 2700)])
    assert drc.edgePairs(ring, ring, 300, "width") == []
    assert len(drc.edgePairs(ring, ring, 310, "width")) == 4
    assert round(abs(ring.holes().polys[0].area())) == 2400 * 2400


def test_enclosure_flags_the_short_side_only():
    inner = drc.Region([rect(100, 30, 260, 190)])
    outer = drc.Region([rect(0, 0, 1000, 220)])
    found = sorted(round(p[2]) for p in drc.edgePairs(inner, outer, 70, "enclosure"))
    assert found == [30, 30]
    flush = drc.Region([rect(0, 30, 160, 190)])
    assert 0 in [round(p[2]) for p in drc.edgePairs(flush, outer, 70, "enclosure")]


def test_shape_in_between_shields_a_pair():
    region = drc.Region([rect(0, 0, 100, 1000), rect(120, 0, 220, 1000), rect(240, 0, 340, 1000)])
    distances = sorted(round(p[2]) for p in drc.edgePairs(region, region, 400, "space"))
    assert distances == [20, 20]


def _table():
    return drc.loadRuleTable(KIT / "rules" / "drc_checks.json")


def test_bundled_table_loads_and_names_its_values():
    table = _table()
    rules = {check["rule"] for check in table["checks"]}
    assert {"Act.a", "Gat.c", "Cnt.c", "M1.a", "M1.b", "NW.a", "pSD.c", "V1.a", "M5.b"} <= rules
    for check in table["checks"]:
        if isinstance(check.get("value"), str):
            assert check["value"] in table["_values"], check
        for key in ("layer", "to", "by"):
            if key in check:
                assert check[key] in table["layers"] or any(
                    check[key] == d[0] for d in table["derived"]), check


def _rules(shapes):
    violations, checked = drc.runTable(_table(), shapes)
    assert len(checked) >= 60
    return sorted({v.rule for v in violations})


def test_bundled_table_on_metal_shapes():
    assert _rules({"Metal1.drawing": [rect(0, 0, 160, 600), rect(340, 0, 500, 600)]}) == []
    assert _rules({"Metal1.drawing": [rect(0, 0, 150, 700), rect(340, 0, 500, 600)]}) == ["M1.a"]
    assert _rules({"Metal1.drawing": [rect(0, 0, 160, 600), rect(330, 0, 490, 600)]}) == ["M1.b"]
    assert _rules({"Metal1.drawing": [rect(0, 0, 160, 500)]}) == ["M1.d"]


def test_bundled_table_on_contacts():
    # A lone piece of active has no tie nearby; latch-up is tested on its own.
    def _local(shapes):
        return [rule for rule in _rules(shapes) if not rule.startswith("LU.")]

    activ = [rect(0, 0, 1000, 300)]
    metal = [rect(0, 0, 1000, 300)]
    good = {"Activ.drawing": activ, "Metal1.drawing": metal,
            "Cont.drawing": [rect(100, 70, 260, 230)]}
    assert _local(good) == []
    assert _local(dict(good, **{"Cont.drawing": [rect(100, 40, 260, 200)]})) == ["Cnt.c"]
    oversized = _local(dict(good, **{"Cont.drawing": [rect(100, 70, 280, 250)]}))
    assert {"Cnt.a", "CntB.a"} <= set(oversized)
    bare = dict(good, **{"Metal1.drawing": [rect(400, 0, 1000, 300)]})
    assert _local(bare) == ["Cnt.h", "M1.c", "M1.c1"]
    lost = dict(good, **{"Cont.drawing": [rect(100, 70, 260, 230), rect(100, 1000, 260, 1160)],
                         "Metal1.drawing": metal + [rect(0, 900, 600, 1300)]})
    assert _local(lost) == ["Cnt.g"]


def test_enclosure_ignores_an_edge_lying_on_the_outer_boundary():
    # H-shaped inner region whose notch walls coincide with the outer strip's sides.
    inner = drc.Region([rect(0, 0, 300, 300), rect(430, 0, 730, 300), rect(0, 75, 730, 225)])
    outer = drc.Region([rect(300, -105, 430, 405)])
    assert drc.edgePairs(inner, outer, 180, "enclosure") == []
    crossing = drc.Region([rect(0, 0, 730, 300)])
    short = drc.Region([rect(300, -105, 430, 405)])
    assert sorted(round(p[2]) for p in drc.edgePairs(crossing, short, 180, "enclosure")) == [105, 105]


def test_abutting_regions_count_as_zero_space_only_when_asked():
    bar = drc.Region([rect(70, 0, 340, 160)])
    strip = drc.Region([rect(340, -200, 470, 400)])
    assert drc.edgePairs(bar, strip, 110, "space") == []
    assert [round(p[2]) for p in drc.edgePairs(bar, strip, 110, "space", touching=True)] == [0]


def _endcap(west, east, south, north):
    cut = drc.Region([rect(0, 0, 160, 160)])
    metal = drc.Region([rect(-west, -south, 160 + east, 160 + north)])
    return len(drc.endcapViolations(cut, metal, 50))


def test_endcap_allows_one_short_side_or_two_opposite():
    assert _endcap(50, 50, 50, 50) == 0
    assert _endcap(0, 50, 50, 50) == 0      # end of a line
    assert _endcap(0, 0, 50, 50) == 0       # line as wide as the cut
    assert _endcap(200, 200, 45, 45) == 0


def test_endcap_rejects_adjacent_short_sides_and_bare_cuts():
    assert _endcap(0, 50, 0, 50) == 1       # corner
    assert _endcap(49, 300, 49, 300) == 1
    assert _endcap(50, 300, 50, 300) == 0
    assert _endcap(10, 10, 10, 80) == 1
    assert _endcap(30, 30, 30, 30) == 1
    cut = drc.Region([rect(0, 0, 160, 160)])
    assert len(drc.endcapViolations(cut, drc.Region([rect(100, 0, 600, 160)]), 50)) == 1
    assert len(drc.endcapViolations(cut, drc.Region(), 50)) == 1


def test_endcap_with_a_minimum_enclosure():
    cut = drc.Region([rect(0, 0, 190, 190)])
    line = drc.Region([rect(-5, -60, 195, 250)])
    assert drc.endcapViolations(cut, line, 50, minimum=10) != []
    assert drc.endcapViolations(cut, line, 50, minimum=5) == []


def test_pin_must_sit_on_its_metal():
    metal = [rect(0, 0, 1000, 300)]
    assert _rules({"Metal1.drawing": metal, "Metal1.pin": [rect(100, 50, 400, 250)]}) == []
    assert _rules({"Metal1.drawing": metal, "Metal1.pin": [rect(800, 50, 1200, 250)]}) == ["Pin.e"]


def test_latch_up_wants_a_tie_within_reach():
    def nmos_with_tie(distance):
        tie = rect(distance, 0, distance + 300, 300)
        return {"Activ.drawing": [rect(0, 0, 1000, 500), tie],
                "pSD.drawing": [rect(distance - 30, -30, distance + 330, 330)]}

    assert "LU.b" not in _rules(nmos_with_tie(5000))
    assert "LU.b" in _rules(nmos_with_tie(30000))
    assert "LU.b" in _rules({"Activ.drawing": [rect(0, 0, 1000, 500)]})


def test_bent_gate_is_reported():
    straight = {"Activ.drawing": [rect(0, 0, 1000, 600)],
                "GatPoly.drawing": [rect(400, -200, 530, 800)]}
    assert "Gat.f" not in _rules(straight)
    bent = dict(straight, **{"GatPoly.drawing": [rect(400, -200, 530, 800), rect(400, 200, 800, 330)]})
    assert "Gat.f" in _rules(bent)


def test_whole_cell_rules_are_marked_as_not_for_live_feedback():
    whole_cell = {check["rule"] for check in _table()["checks"] if not check.get("live", True)}
    assert whole_cell == {"LU.a", "LU.b"}


def _smallTable(checks, **extra):
    return {"layers": {"cut": "cut.drawing", "core": "core.drawing"}, "derived": [],
            "checks": checks, "_values": {}, **extra}


def test_size_with_a_length_takes_a_slot_lying_either_way():
    check = {"rule": "slot", "kind": "size", "value": 0.19, "length": 2.0, "layer": "cut"}
    good = {"cut.drawing": [rect(0, 0, 190, 2000), rect(1000, 0, 3000, 190)]}
    assert drc.runTable(_smallTable([check]), good)[0] == []
    bad = {"cut.drawing": [rect(0, 0, 190, 1900), rect(1000, 0, 1190, 190)]}
    assert len(drc.runTable(_smallTable([check]), bad)[0]) == 2


def test_space_can_leave_out_edges_that_face_over_a_short_run():
    side = {"rule": "side", "kind": "space", "value": 0.51, "layer": "cut", "exempt_run": 0.19}
    ends = {"rule": "ends", "kind": "space", "value": 0.35, "layer": "cut"}
    table = _smallTable([side, ends])
    endToEnd = {"cut.drawing": [rect(0, 0, 190, 2000), rect(0, 2400, 190, 4400)]}
    assert drc.runTable(table, endToEnd)[0] == []  # 0.40 apart across the 0.19 ends
    sideBySide = {"cut.drawing": [rect(0, 0, 190, 2000), rect(590, 0, 780, 2000)]}
    assert {v.rule for v in drc.runTable(table, sideBySide)[0]} == {"side"}  # 0.40 along 2.0
    tooClose = {"cut.drawing": [rect(0, 0, 190, 2000), rect(0, 2300, 190, 4300)]}
    assert {v.rule for v in drc.runTable(table, tooClose)[0]} == {"ends"}  # 0.30 at the ends


def test_a_periphery_rule_is_not_reported_inside_the_memory_core():
    narrow = {"cut.drawing": [rect(0, 0, 100, 1000), rect(5000, 0, 5100, 1000)],
              "core.drawing": [rect(4000, -1000, 6000, 2000)]}
    everywhere = {"rule": "w", "kind": "width", "value": 0.15, "layer": "cut"}
    periphery = dict(everywhere, periphery=True)
    assert len(drc.runTable(_smallTable([everywhere], core="core"), narrow)[0]) == 2
    found = drc.runTable(_smallTable([periphery], core="core"), narrow)[0]
    assert len(found) == 1 and found[0].box[0] < 1000  # only the one outside the core
    assert len(drc.runTable(_smallTable([periphery]), narrow)[0]) == 2  # no core named: checked


def test_channel_measures_width_along_the_diffusion_and_length_across():
    gate = rect(0, 0, 150, 420)  # 0.15 long, 0.42 wide
    ends = [rect(-300, 0, 0, 420), rect(150, 0, 450, 420)]
    table = {"layers": {"gate": "g.drawing", "sd": "sd.drawing"}, "derived": [], "_values": {},
             "checks": [
                 {"rule": "w", "kind": "channel", "value": 0.42, "layer": "gate", "diff": "sd"},
                 {"rule": "l", "kind": "channel", "value": 0.15, "measure": "length",
                  "layer": "gate", "diff": "sd"}]}
    assert drc.runTable(table, {"g.drawing": [gate], "sd.drawing": ends})[0] == []
    narrow = {"g.drawing": [rect(0, 0, 150, 360)],
              "sd.drawing": [rect(-300, 0, 0, 360), rect(150, 0, 450, 360)]}
    found = drc.runTable(table, narrow)[0]
    assert [(v.rule, round(v.value, 2)) for v in found] == [("w", 0.36)]
    short = {"g.drawing": [rect(0, 0, 130, 420)],
             "sd.drawing": [rect(-300, 0, 0, 420), rect(130, 0, 430, 420)]}
    assert [(v.rule, round(v.value, 2)) for v in drc.runTable(table, short)[0]] == [("l", 0.13)]


def test_angles_and_grid_checks():
    slanted = gdstk.Polygon([(0, 0), (1000, 0), (1000, 500), (500, 1000), (0, 1000)])
    skewed = gdstk.Polygon([(0, 0), (1000, 0), (1000, 500), (700, 1000), (0, 1000)])
    table = {"layers": {"m": "m.drawing"}, "derived": [], "_values": {}, "checks": [
        {"rule": "90", "kind": "angles", "value": 90, "layer": "m"},
        {"rule": "45", "kind": "angles", "value": 45, "layer": "m"},
        {"rule": "grid", "kind": "grid", "value": 0.005, "layer": "m"}]}
    def rules(poly):
        return sorted(v.rule for v in drc.runTable(table, {"m.drawing": [poly]})[0])
    assert rules(rect(0, 0, 1000, 500)) == []
    assert rules(slanted) == ["90"]
    assert rules(skewed) == ["45", "90"]
    assert rules(rect(0, 0, 1002, 500)) == ["grid"]


def test_wide_metal_spacing_reaches_what_extends_from_it_but_not_its_own_wire():
    table = {"layers": {"m": "m.drawing"}, "_values": {}, "derived": [
        ["huge", "wide", "m", 3.0], ["reach", "within", "huge", 0.28], ["inReach", "and", "m", "reach"],
        ["near", "interacting", "inReach", "huge"], ["rest", "not", "m", "near"]],
        "checks": [{"rule": "wide", "kind": "separation", "value": 0.28, "layer": "near",
                    "to": "rest"}]}
    plate, tail = rect(0, 0, 4000, 4000), rect(4000, 1000, 6000, 1140)  # a wire leaving the plate
    assert drc.runTable(table, {"m.drawing": [plate, tail]})[0] == []
    close = rect(4200, 2000, 6000, 2140)  # another wire 0.2 from the plate
    assert len(drc.runTable(table, {"m.drawing": [plate, tail, close]})[0]) >= 1
    clear = rect(4300, 2000, 6000, 2140)  # 0.3 away: fine
    assert drc.runTable(table, {"m.drawing": [plate, tail, clear]})[0] == []
    narrowPair = [rect(0, 0, 1000, 140), rect(0, 280, 1000, 420)]  # ordinary wires 0.14 apart
    assert drc.runTable(table, {"m.drawing": narrowPair})[0] == []


def _antennaTable(**check):
    return {"layers": {"diff": "d.drawing", "poly": "p.drawing", "con": "c.drawing",
                       "m1": "m1.drawing", "tie": "t.drawing"},
            "derived": [["gate", "and", "poly", "diff"], ["sd", "not", "diff", "poly"],
                        ["short", "and", "sd", "tie"], ["diode", "not", "sd", "short"]],
            "_values": {}, "connect": [["con", "poly", "m1"], ["con", "sd", "m1"]],
            "antenna": {"gate": "gate", "gate_on": "poly", "diode": "diode", "diode_on": "sd",
                        "short": "short", "order": ["sd", "poly", "con", "m1"]},
            "checks": [{"rule": "ar", "kind": "antenna", "layer": "m1", "measure": "perimeter",
                        "thickness": 0.35, "value": 400, **check}]}


def _antennaShapes(wire: float) -> dict:
    """A 1 x 1 um gate whose poly is contacted to a metal wire ``wire`` um long."""
    return {"d.drawing": [rect(0, 0, 3000, 1000)], "p.drawing": [rect(1000, -500, 2000, 2000)],
            "c.drawing": [rect(1400, 1600, 1600, 1800)],
            "m1.drawing": [rect(1300, 1500, 1300 + wire * 1000, 1900)]}


def test_antenna_ratio_is_wire_sidewall_over_gate_area():
    table = _antennaTable()
    # perimeter 2 * (1000 + 0.4) um * 0.35 um over 1 um2 of gate = 700: too much
    found = drc.runTable(table, _antennaShapes(1000))[0]
    assert [(v.rule, round(v.value, 1)) for v in found] == [("ar", 700.3)]
    # 500 um of wire gives 350: allowed
    assert drc.runTable(table, _antennaShapes(500))[0] == []


def test_antenna_allows_more_with_a_diode_and_skips_a_tied_net():
    table = _antennaTable(k=400, bonus=2200)
    shapes = _antennaShapes(1000)
    # the long wire also lands on a separate 1 um2 diffusion: a diode on the net
    shapes["d.drawing"].append(rect(900000, 0, 901000, 1000))
    shapes["c.drawing"].append(rect(900400, 1600, 900600, 1800))
    shapes["d.drawing"][1] = rect(900000, 0, 901000, 2000)
    assert drc.runTable(table, shapes)[0] == []
    plain = _antennaTable()  # without the allowance the same layout fails
    assert len(drc.runTable(plain, shapes)[0]) == 1
    shapes["t.drawing"] = [rect(899000, -1000, 902000, 3000)]  # now it is a substrate tie
    assert drc.runTable(plain, shapes)[0] == []


def test_antenna_counts_only_what_exists_when_the_layer_is_etched():
    table = _antennaTable()
    table["checks"] = [{"rule": "poly", "kind": "antenna", "layer": "poly",
                        "measure": "perimeter", "thickness": 0.18, "value": 50},
                       {"rule": "cut", "kind": "antenna", "layer": "con", "measure": "area",
                        "value": 0.03}]
    found = drc.runTable(table, _antennaShapes(1000))[0]
    # poly: 7 um of edge * 0.18 = 1.26, fine; the 0.04 um2 contact is over 0.03
    assert [(v.rule, round(v.value, 2)) for v in found] == [("cut", 0.04)]


def test_connected_selects_shapes_by_net():
    table = {"layers": {"m1": "m1.drawing", "m2": "m2.drawing", "v": "v.drawing",
                        "tag": "tag.drawing"},
             "derived": [["tagged", "interacting", "m1", "tag"], ["hot", "connected", "m2", "tagged"],
                         ["cold", "not_connected", "m2", "tagged"]],
             "_values": {}, "connect": [["v", "m1", "m2"], ["tagged", "m1"]],
             "checks": [{"rule": "hot", "kind": "empty", "layer": "hot"},
                        {"rule": "cold", "kind": "empty", "layer": "cold"}]}
    shapes = {"m1.drawing": [rect(0, 0, 1000, 200), rect(0, 1000, 1000, 1200)],
              "tag.drawing": [rect(0, 0, 100, 100)],
              "v.drawing": [rect(800, 50, 900, 150), rect(800, 1050, 900, 1150)],
              "m2.drawing": [rect(700, 0, 3000, 200), rect(700, 1000, 3000, 1200)]}
    found = drc.runTable(table, shapes)[0]
    assert sorted((v.rule, v.box[1]) for v in found) == [("cold", 1000.0), ("hot", 0.0)]


def test_density_scans_windows_and_leaves_small_layouts_alone():
    table = {"layers": {"m": "m.drawing", "edge": "e.drawing"}, "derived": [], "_values": {},
             "checks": [{"rule": "low", "kind": "density", "layer": "m", "window": 100,
                         "step": 50, "min": 0.3},
                        {"rule": "high", "kind": "density", "layer": "m", "window": 100,
                         "step": 50, "max": 0.6}]}
    um = 1000
    frame = [rect(0, 0, 200 * um, 100 * um)]  # the layout's extent: 200 x 100 um
    # left half full, right half empty: windows at x = 0, 50, 100 hold 1.0, 0.5, 0.0
    shapes = {"e.drawing": frame, "m.drawing": [rect(0, 0, 100 * um, 100 * um)]}
    found = drc.runTable(table, shapes)[0]
    assert sorted((v.rule, v.box[0] / um, round(v.value, 2)) for v in found) == [
        ("high", 0.0, 1.0), ("low", 100.0, 0.0)]
    small = {"e.drawing": [rect(0, 0, 50 * um, 50 * um)], "m.drawing": [rect(0, 0, um, um)]}
    assert drc.runTable(table, small)[0] == []


def test_channel_can_ask_for_exact_sizes_and_a_number_of_neighbors():
    table = {"layers": {"body": "b.drawing", "end": "e.drawing"}, "derived": [], "_values": {},
             "checks": [{"rule": "exact", "kind": "channel", "value": 0.35, "allowed": [0.35, 0.69],
                         "layer": "body", "diff": "end"},
                        {"rule": "one", "kind": "channel", "value": 0.29, "measure": "length",
                         "ends": 1, "layer": "body", "diff": "end"},
                        {"rule": "two", "kind": "channel", "value": 0.4, "measure": "length",
                         "ends": 2, "layer": "body", "diff": "end"}]}
    def rules(width, length, both=True):
        ends = [rect(-500, 0, 0, width)] + ([rect(length, 0, length + 500, width)] if both else [])
        shapes = {"b.drawing": [rect(0, 0, length, width)], "e.drawing": ends}
        return sorted(v.rule for v in drc.runTable(table, shapes)[0])
    assert rules(690, 2000) == []
    assert rules(500, 2000) == ["exact"]
    assert rules(350, 300) == ["two"]  # 0.3 long between two neighbors: under 0.4
    assert rules(350, 300, both=False) == []  # one neighbor: 0.29 is enough
    assert rules(350, 250, both=False) == ["one"]


def test_region_joins_every_touching_piece():
    """Pieces that share an edge are one shape however many there are around them.

    The layout is cut from a published design where one union pass left the
    short stub apart from the bar it sits on."""
    def box(x0, y0, x1, y1):
        return gdstk.rectangle((x0, y0), (x1, y1))

    pieces = [box(128020, 206270, 128619.99999999999, 206300),
              box(123749.99999999999, 205670, 133050, 206270),
              box(128020, 205640, 128620, 205670),
              box(132670, 187720, 132900, 207720),
              box(123960, 187720, 124190, 207720)]

    region = drc.Region(pieces)

    assert len(region) == 1
    assert abs(sum(abs(p.area()) for p in region.polys)
               - sum(abs(p.area()) for p in gdstk.boolean(pieces, [], "or"))) < 1


def test_whole_stops_when_nothing_more_joins():
    apart = [gdstk.rectangle((0, 0), (10, 10)), gdstk.rectangle((20, 0), (30, 10))]

    assert len(drc._whole(apart)) == 2
    assert drc._whole([]) == []
