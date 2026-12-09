# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""SKY130 extraction of diodes and bipolar transistors, and device markers it cannot extract."""

from pathlib import Path

import gdstk

import revoedaEditor.common.lvsEngine as lvs

KIT = Path(lvs.__file__).resolve().parents[2] / "sky130_pdk"
TABLE = lvs.loadExtractTable(KIT / "rules" / "lvs_extract.json")


def rect(x0, y0, x1, y1):
    return gdstk.rectangle((x0, y0), (x1, y1))


def shapes(**layers):
    return {name.replace("__", "."): list(polys) for name, polys in layers.items()}


def models(netlist):
    return sorted(d.model for d in netlist.devices)


def test_a_pnp_is_extracted_with_its_size_model_and_terminals():
    # emitter 3.4 x 3.4 inside an n-well base, a p tap in the substrate as collector
    layout = shapes(
        nwell__drawing=[rect(-2000, -2000, 5400, 5400)],
        diff__drawing=[rect(0, 0, 3400, 3400)],
        tap__drawing=[rect(-1000, -1000, -500, -500), rect(7000, 0, 7500, 500)],
        pnp__drawing=[rect(-2500, -2500, 5900, 5900)])
    netlist = lvs.extract(TABLE, layout, [])
    pnps = [d for d in netlist.devices if "pnp" in d.model]
    assert [d.model for d in pnps] == ["sky130_fd_pr__pnp_05v5_W3p40L3p40"]
    collector, base, emitter = pnps[0].nets
    assert len({collector, base, emitter}) == 3
    assert netlist.netNames.get(collector) == "substrate"


def test_the_standard_cell_diode_and_its_flavors_are_extracted():
    layout = shapes(
        diff__drawing=[rect(0, 0, 500, 900), rect(2000, 0, 2500, 900), rect(4000, 0, 4500, 900)],
        areaid__diode=[rect(-100, -100, 600, 1000), rect(1900, -100, 2600, 1000),
                       rect(3900, -100, 4600, 1000)],
        hvi__drawing=[rect(1800, -200, 2700, 1100)],
        lvtn__drawing=[rect(3800, -200, 4700, 1100)])
    netlist = lvs.extract(TABLE, layout, [])
    assert models(netlist) == ["sky130_fd_pr__diode_pw2nd_05v5", "sky130_fd_pr__diode_pw2nd_05v5_lvt",
                               "sky130_fd_pr__diode_pw2nd_11v0"]
    anode, cathode = netlist.devices[0].nets
    assert netlist.netNames.get(anode) == "substrate" and cathode != anode


def test_a_p_diode_in_a_well_has_the_body_as_anode():
    layout = shapes(nwell__drawing=[rect(-1000, -1000, 2000, 2000)],
                    diff__drawing=[rect(0, 0, 500, 500)],
                    areaid__diode=[rect(-100, -100, 600, 600)])
    netlist = lvs.extract(TABLE, layout, [])
    assert models(netlist) == ["sky130_fd_pr__diode_pd2nw_05v5"]


def test_device_markers_the_kit_cannot_extract_are_reported():
    layout = shapes(capacitor__drawing=[rect(0, 0, 1000, 1000), rect(3000, 0, 4000, 1000)],
                    inductor__drawing=[rect(0, 5000, 1000, 6000)])
    problems = lvs.extract(TABLE, layout, []).problems
    assert any(p.startswith("NOT EXTRACTED: 2 finger capacitor areas") for p in problems)
    assert any(p.startswith("NOT EXTRACTED: 1 inductor area ") for p in problems)


def test_an_npn_in_deep_nwell_has_an_isolated_base_and_a_sized_model():
    # 1 x 1 emitter in a p-well isolated by deep n-well; a p tap there is the base
    layout = shapes(
        dnwell__drawing=[rect(-4000, -4000, 5000, 5000)],
        nwell__drawing=[rect(-4500, -4500, 5500, -3000)],          # ring piece: collector contact
        diff__drawing=[rect(0, 0, 1000, 1000)],
        tap__drawing=[rect(2000, 0, 2500, 500), rect(-4000, -4000, -3500, -3500), rect(8000, 0, 8500, 500)],
        npn__drawing=[rect(-500, -500, 3000, 1500)])
    netlist = lvs.extract(TABLE, layout, [])
    npns = [d for d in netlist.devices if "npn" in d.model]
    assert [d.model for d in npns] == ["sky130_fd_pr__npn_05v5_W1p00L1p00"]
    collector, base, emitter = npns[0].nets
    assert len({collector, base, emitter}) == 3
    # the isolated p-well is not the substrate
    assert netlist.netNames.get(base) != "substrate"


def test_varactor_flavors_follow_the_implant_over_the_gate():
    gates = [rect(x, 0, x + 500, 2000) for x in (0, 4000, 8000)]
    layout = shapes(nwell__drawing=[rect(-1000, -1000, 10000, 3000)],
                    tap__drawing=[rect(x - 400, 500, x + 900, 1500) for x in (0, 4000, 8000)],
                    poly__drawing=gates,
                    hvtp__drawing=[rect(3800, -200, 4700, 2200)],
                    hvi__drawing=[rect(7800, -200, 8700, 2200)])
    assert models(lvs.extract(TABLE, layout, [])) == [
        "sky130_fd_pr__cap_var", "sky130_fd_pr__cap_var_hvt", "sky130_fd_pr__cap_var_lvt"]


def test_a_metal_resistor_marker_splits_the_wire_into_two_nets():
    layout = shapes(met1__drawing=[rect(0, 0, 10000, 300)],
                    met1__res=[rect(4000, -100, 6000, 400)])
    netlist = lvs.extract(TABLE, layout, [])
    (res,) = netlist.devices
    assert res.model == "sky130_fd_pr__res_generic_m1"
    assert res.nets[0] != res.nets[1]


def test_narrow_standard_cell_transistors_take_the_special_model():
    def nfet(x, width):
        return [rect(x, 0, x + 1000, width)], [rect(x + 400, -200, x + 550, width + 200)]
    diffA, polyA = nfet(0, 360)
    diffB, polyB = nfet(3000, 360)
    layout = shapes(diff__drawing=diffA + diffB, poly__drawing=polyA + polyB,
                    areaid__standardc=[rect(2800, -500, 4200, 900)])
    assert models(lvs.extract(TABLE, layout, [])) == [
        "sky130_fd_pr__nfet_01v8", "sky130_fd_pr__special_nfet_01v8"]


def test_schematic_diodes_and_bipolars_are_compared_by_kind_and_nets():
    known = lvs.tableModels(TABLE)
    assert known["sky130_fd_pr__diode_pw2nd_05v5"] == "dio"
    assert known["sky130_fd_pr__pnp_05v5_W3p40L3p40"] == "bjt"
    schematic = lvs.parseNetlist("D1 0 OUT sky130_fd_pr__diode_pw2nd_05v5 area=0.43\n", known)
    assert [d.model for d in schematic.devices] == ["sky130_fd_pr__diode_pw2nd_05v5"]
