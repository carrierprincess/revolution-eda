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
    layout = shapes(npn__drawing=[rect(0, 0, 1000, 1000), rect(3000, 0, 4000, 1000)],
                    inductor__drawing=[rect(0, 5000, 1000, 6000)])
    problems = lvs.extract(TABLE, layout, []).problems
    assert any(p.startswith("NOT EXTRACTED: 2 NPN bipolar transistor areas") for p in problems)
    assert any(p.startswith("NOT EXTRACTED: 1 inductor area ") for p in problems)


def test_schematic_diodes_and_bipolars_are_compared_by_kind_and_nets():
    known = lvs.tableModels(TABLE)
    assert known["sky130_fd_pr__diode_pw2nd_05v5"] == "dio"
    assert known["sky130_fd_pr__pnp_05v5_W3p40L3p40"] == "bjt"
    schematic = lvs.parseNetlist("D1 0 OUT sky130_fd_pr__diode_pw2nd_05v5 area=0.43\n", known)
    assert [d.model for d in schematic.devices] == ["sky130_fd_pr__diode_pw2nd_05v5"]
