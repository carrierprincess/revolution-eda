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
