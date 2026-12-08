# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout versus schematic: extraction with the IHP table and netlist comparison."""

from pathlib import Path

import gdstk

import revoedaEditor.common.lvsEngine as lvs

KIT = Path(lvs.__file__).resolve().parents[2] / "ihp_pdk"
TABLE = lvs.loadExtractTable(KIT / "rules" / "lvs_extract.json")
MODELS = {spec["model"] for spec in TABLE["devices"]}
INVERTER = ("XMN1 Y A VSS VSS sg13_lv_nmos w=1u l=0.13u ng=1 m=1\n"
            "XMP1 Y A VDD VDD sg13_lv_pmos w=2u l=0.13u ng=1 m=1\n")


def rect(x0, y0, x1, y1):
    return gdstk.rectangle((x0, y0), (x1, y1))


def inverter(gateContact=True, extraMetal=(), nmosWidth=1000, fingers=1):
    """A small inverter: NMOS at the bottom, PMOS in a well above, ties on both rails."""
    shapes = {"Activ.drawing": [], "GatPoly.drawing": [], "Cont.drawing": [],
              "Metal1.drawing": [], "pSD.drawing": [], "NWell.drawing": []}
    activ, poly, cont, metal = (shapes[k] for k in (
        "Activ.drawing", "GatPoly.drawing", "Cont.drawing", "Metal1.drawing"))
    right = 600 + 430 * fingers
    activ += [rect(0, 0, right, nmosWidth), rect(0, 3000, right, 5000)]
    shapes["pSD.drawing"] += [rect(-200, 2800, right + 200, 5200), rect(-200, -1500, right + 200, -900)]
    shapes["NWell.drawing"] += [rect(-500, 2500, right + 500, 6500)]
    for f in range(fingers):
        x = 300 + 430 * f
        poly.append(rect(x, -300, x + 130, 5300))
    poly.append(rect(-900, 1800, right, 2200))                    # input strap joins the gates
    # source/drain columns, alternating VSS/VDD and Y
    for column in range(fingers + 1):
        x = 70 + 430 * column
        net_is_supply = column % 2 == 0
        for y0, y1 in ((0, nmosWidth), (3000, 5000)):
            cont.append(rect(x, y0 + 70, x + 160, y0 + 230))
        if net_is_supply:
            metal += [rect(x, -1300, x + 160, 300), rect(x, 3000, x + 160, 6300)]
        else:
            metal.append(rect(x, 0, x + 160, 5000))                # output column
    metal += [rect(-500, -1500, right + 500, -1000), rect(-500, 5800, right + 500, 6300)]  # rails
    activ += [rect(0, -1400, right, -1000), rect(0, 5900, right, 6200)]                    # ties
    cont += [rect(70, -1280, 230, -1120), rect(70, 5970, 230, 6130)]
    if gateContact:
        cont.append(rect(-800, 1920, -640, 2080))
    metal.append(rect(-1200, 1850, -500, 2150))                   # input
    metal += [rect(*box) for box in extraMetal]
    labels = [("A", "Metal1.pin", -1000, 2000), ("Y", "Metal1.pin", 580, 2400),
              ("VSS", "Metal1.pin", -300, -1250), ("VDD", "Metal1.pin", -300, 6050)]
    return shapes, labels


def check(shapes, labels, schematic=INVERTER):
    layout = lvs.extract(TABLE, shapes, labels)
    return lvs.compare(layout, lvs.parseNetlist(schematic, MODELS)), layout


def test_extracts_both_transistors_with_sizes_and_nets():
    _result, layout = check(*inverter())
    found = sorted((d.model, round(d.width, 3), round(d.length, 3),
                    layout.name(d.gate), layout.name(d.bulk),
                    tuple(sorted((layout.name(d.source), layout.name(d.drain)))))
                   for d in layout.devices)
    assert found == [("sg13_lv_nmos", 1.0, 0.13, "A", "VSS", ("VSS", "Y")),
                     ("sg13_lv_pmos", 2.0, 0.13, "A", "VDD", ("VDD", "Y"))]
    assert layout.problems == []


def test_matching_layout_passes():
    result, _layout = check(*inverter())
    assert result.matched, result.problems
    assert sorted(result.netPairs) == [("A", "A"), ("VDD", "VDD"), ("VSS", "VSS"), ("Y", "Y")]


def test_fingers_merge_into_one_wide_device():
    shapes, labels = inverter(fingers=2)
    schematic = ("XMN1 Y A VSS VSS sg13_lv_nmos w=2u l=0.13u ng=2 m=1\n"
                 "XMP1 Y A VDD VDD sg13_lv_pmos w=4u l=0.13u ng=2 m=1\n")
    result, layout = check(shapes, labels, schematic)
    assert len(layout.devices) == 4
    assert result.matched, result.problems
    assert sorted(d.count for d, _s in result.devicePairs) == [2, 2]


def test_wrong_size_is_named():
    result, _layout = check(*inverter(nmosWidth=1500))
    assert not result.matched
    assert result.summary == "Connections match, but device sizes differ."
    assert any("W=1.500" in p and "W=1.000" in p for p in result.problems)


def test_short_between_output_and_ground_is_caught():
    result, _layout = check(*inverter(extraMetal=[(500, -1200, 660, 200)]))
    assert not result.matched
    assert any("same net" in p for p in result.problems)


def test_open_gate_is_caught():
    result, _layout = check(*inverter(gateContact=False))
    assert not result.matched
    assert any("Pin A is not connected to any transistor" in p for p in result.problems)


def test_schematic_differences_are_caught():
    shapes, labels = inverter()
    swapped = INVERTER.replace("Y A VSS VSS", "A Y VSS VSS").replace("Y A VDD VDD", "A Y VDD VDD")
    assert not check(shapes, labels, swapped)[0].matched
    bulk = INVERTER.replace("Y A VDD VDD", "Y A VDD VSS")
    assert not check(shapes, labels, bulk)[0].matched
    extra = INVERTER + "XMN2 Y A VSS VSS sg13_hv_nmos w=1u l=0.45u\n"
    assert not check(shapes, labels, extra)[0].matched
    resistor = INVERTER + "R1 Y VSS 1k\n"
    result = check(shapes, labels, resistor)[0]
    assert not result.matched and any("Not compared: R1" in p for p in result.problems)


def test_parallel_schematic_devices_equal_one_layout_device():
    split = ("XMN1 Y A VSS VSS sg13_lv_nmos w=0.5u l=0.13u m=2\n"
             "XMP1 Y A VDD VDD sg13_lv_pmos w=1u l=0.13u\n"
             "XMP2 Y A VDD VDD sg13_lv_pmos w=1u l=0.13u\n")
    assert check(*inverter(), split)[0].matched


def test_symmetric_circuit_pairs_up():
    # two identical NMOS in series between unnamed nets: nothing tells them apart
    a = lvs.parseNetlist("XM1 mid g1 lo sub sg13_lv_nmos w=1u l=0.13u\n"
                         "XM2 hi g2 mid sub sg13_lv_nmos w=1u l=0.13u\n", MODELS)
    b = lvs.parseNetlist("XA n2 in2 n3 b sg13_lv_nmos w=1u l=0.13u\n"
                         "XB n1 in1 n2 b sg13_lv_nmos w=1u l=0.13u\n", MODELS)
    a.netNames, b.netNames = {}, {}
    result = lvs.compare(a, b)
    assert result.matched, result.problems
    c = lvs.parseNetlist("XA n2 in1 n3 b sg13_lv_nmos w=1u l=0.13u\n"
                         "XB n1 in1 n2 b sg13_lv_nmos w=1u l=0.13u\n", MODELS)
    c.netNames = {}
    assert not lvs.compare(a, c).matched


def test_spice_numbers():
    assert lvs.spiceNumber("2u") == 2e-6
    assert lvs.spiceNumber("0.13U") == 0.13e-6
    assert lvs.spiceNumber("1meg") == 1e6
    assert lvs.spiceNumber("3") == 3.0


def test_net_shapes_follow_the_whole_net():
    _result, layout = check(*inverter())
    byName = {layout.name(n): shapes for n, shapes in layout.netShapes.items()}
    assert {"A", "Y", "VDD", "VSS"} <= set(byName)
    # the input net is its metal stub plus the poly strap and gate fingers
    assert len(byName["A"]) >= 2
    # ground reaches the tie and the NMOS source through metal
    assert len(byName["VSS"]) >= 3


def test_open_is_not_called_a_pin_swap():
    result, _layout = check(*inverter(gateContact=False))
    assert "open" in result.summary
    swapped = INVERTER.replace("Y A VSS VSS", "A Y VSS VSS").replace("Y A VDD VDD", "A Y VDD VDD")
    assert "wrong nets" in check(*inverter(), swapped)[0].summary


def test_failed_comparison_still_lists_layout_nets():
    result, _layout = check(*inverter(extraMetal=[(500, -1200, 660, 200)]))
    assert ("VSS", None) in result.netPairs or ("Y", None) in result.netPairs


ALL_MODELS = lvs.tableModels(TABLE)


def resistorLayout(model="rsil", width=500, length=3000):
    """A poly resistor between pins P and M, drawn the way the kit draws it."""
    shapes = {"GatPoly.drawing": [rect(0, -350, width, 0), rect(0, length, width, length + 350)],
              "PolyRes.drawing": [rect(0, 0, width, length)],
              "RES.drawing": [rect(0, 0, width, length)],
              "Cont.drawing": [rect(70, -280, width - 70, -120),
                               rect(70, length + 120, width - 70, length + 280)],
              "Metal1.drawing": [rect(20, -330, width - 20, -70),
                                 rect(20, length + 70, width - 20, length + 330)]}
    cover = [rect(-180, -530, width + 180, length + 530)]
    if model in ("rppd", "rhigh"):
        shapes["pSD.drawing"] = cover
    if model == "rhigh":
        shapes["nSD.drawing"] = cover
    labels = [("M", "Metal1.pin", width / 2, -200), ("P", "Metal1.pin", width / 2, length + 200)]
    return shapes, labels


def test_each_resistor_kind_is_recognized():
    for model in ("rsil", "rppd", "rhigh"):
        layout = lvs.extract(TABLE, *resistorLayout(model))
        assert [(d.model, round(d.width, 3), round(d.length, 3)) for d in layout.devices] == [
            (model, 0.5, 3.0)], model
        schematic = lvs.parseNetlist(f"XR1 M P sub! {model} w=0.5u l=3u m=1 b=0 ps=0.18u", ALL_MODELS)
        assert lvs.compare(layout, schematic).matched, model


def test_resistor_ends_may_swap_but_kind_and_size_may_not():
    layout = lvs.extract(TABLE, *resistorLayout("rppd"))

    def verdict(line):
        return lvs.compare(layout, lvs.parseNetlist(line, ALL_MODELS))

    assert verdict("XR1 P M sub! rppd w=0.5u l=3u").matched
    assert not verdict("XR1 M P sub! rhigh w=0.5u l=3u").matched
    wrong = verdict("XR1 M P sub! rppd w=0.5u l=6u")
    assert not wrong.matched and "sizes differ" in wrong.summary


def test_plate_capacitor():
    shapes = {"Metal5.drawing": [rect(-600, -600, 7600, 5600)],
              "MIM.drawing": [rect(0, 0, 7000, 5000)],
              "Vmim.drawing": [rect(765, 395, 1185, 815)],
              "TopMetal1.drawing": [rect(345, -25, 6645, 5015)]}
    labels = [("BOT", "Metal5.pin", -300, -300), ("TOP", "TopMetal1.pin", 3000, 2500)]
    layout = lvs.extract(TABLE, shapes, labels)
    assert [(d.model, d.width, d.length) for d in layout.devices] == [("cap_cmim", 5.0, 7.0)]
    assert lvs.compare(layout, lvs.parseNetlist("XC1 BOT TOP cap_cmim w=7u l=5u m=1", ALL_MODELS)).matched
    assert not lvs.compare(layout, lvs.parseNetlist("XC1 BOT TOP cap_cmim w=7u l=7u", ALL_MODELS)).matched
    del shapes["Vmim.drawing"]
    floating = lvs.extract(TABLE, shapes, labels)
    assert not lvs.compare(floating, lvs.parseNetlist("XC1 BOT TOP cap_cmim w=7u l=5u", ALL_MODELS)).matched


def test_narrow_transistor_under_wide_diffusion_keeps_its_width():
    # dog-bone: the diffusion widens past a 150 nm channel on both sides
    shapes = {"Activ.drawing": [rect(0, 0, 300, 400), rect(300, 125, 430, 275), rect(430, 0, 730, 400)],
              "GatPoly.drawing": [rect(300, -200, 430, 600)]}
    layout = lvs.extract(TABLE, shapes, [])
    assert [(round(d.width, 3), round(d.length, 3)) for d in layout.devices] == [(0.15, 0.13)]


def test_sub_circuits_are_expanded():
    hierarchical = (".SUBCKT inv A Y VDD VSS\n"
                    "XMN1 Y A VSS VSS sg13_lv_nmos w=1u l=0.13u ng=1 m=1\n"
                    "XMP1 Y A VDD VDD sg13_lv_pmos w=2u l=0.13u ng=1 m=1\n"
                    ".ENDS\n"
                    "XI0 in mid VDD VSS inv\n"
                    "XI1 mid out VDD VSS inv\n")
    flat = ("XA mid in VSS VSS sg13_lv_nmos w=1u l=0.13u\nXB mid in VDD VDD sg13_lv_pmos w=2u l=0.13u\n"
            "XC out mid VSS VSS sg13_lv_nmos w=1u l=0.13u\nXD out mid VDD VDD sg13_lv_pmos w=2u l=0.13u\n")
    a, b = lvs.parseNetlist(hierarchical, ALL_MODELS), lvs.parseNetlist(flat, ALL_MODELS)
    assert sorted(d.name for d in a.devices) == ["XI0/XMN1", "XI0/XMP1", "XI1/XMN1", "XI1/XMP1"]
    assert a.problems == []
    assert lvs.compare(a, b).matched
    # the same buffer with the second stage's input left on the first stage's input
    broken = flat.replace("XC out mid", "XC out in")
    assert not lvs.compare(a, lvs.parseNetlist(broken, ALL_MODELS)).matched
    bad = lvs.parseNetlist(hierarchical.replace("XI1 mid out VDD VSS inv", "XI1 mid out VDD inv"), ALL_MODELS)
    assert any("3 connections" in p for p in bad.problems)


def test_each_transistor_carries_its_source_and_drain_diffusion():
    # junction capacitance is the model's to compute, from area and perimeter
    _result, layout = check(*inverter())
    (nmos,) = [d for d in layout.devices if d.model == "sg13_lv_nmos"]
    sides = sorted((round(area, 4), round(edge, 4)) for area, edge in nmos.diffusion)
    assert sides == [(0.3, 2.6), (0.6, 3.2)]  # 0.3 and 0.6 um of diffusion beside a 1 um gate


def test_diffusion_between_two_gates_is_split_between_them():
    shapes, labels = inverter(fingers=2)
    layout = lvs.extract(TABLE, shapes, labels)
    nmos = [d for d in layout.devices if d.model == "sg13_lv_nmos"]
    assert len(nmos) == 2
    shared = [side for d in nmos for side in d.diffusion if round(side[0], 4) == 0.15]
    assert len(shared) == 2 and all(round(edge, 4) == 1.3 for _area, edge in shared)
    total = sum(area for d in nmos for area, _edge in d.diffusion)
    assert round(total, 4) == round(0.3 + 0.3 + 0.6, 4)  # all of the diffusion, once


def test_extracted_netlist_writes_diffusion_sizes_on_transistors():
    import revoedaEditor.rcextraction.fromLayout as fl

    assert fl._area(0.1972, 1e-6) == "0.1972" and fl._area(0.1972, 1.0) == "0.1972p"
