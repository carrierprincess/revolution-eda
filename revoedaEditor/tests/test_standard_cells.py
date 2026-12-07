# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Foundry standard cells fetched into a project library."""

import json
import urllib.error
from pathlib import Path

import pytest

import revoedaEditor.backend.kits as kits
import revoedaEditor.backend.standardCells as sc
import revoedaEditor.common.lvsEngine as lvs

SETTINGS = {"library": "lib_sc", "prefix": "lib_sc__",
            "source": "https://cells.example/{family}/{cell}.{ext}"}
SPICE = """* a comment
.subckt lib_sc__inv_1 A VGND VNB
+ VPB VPWR Y
X0 Y A VGND VNB nfet w=650000u l=150000u
X1 Y A VPWR VPB pfet w=1e+06u l=150000u
.ends
"""
LEF = """MACRO lib_sc__inv_1
  PIN A
    DIRECTION INPUT ;
    USE SIGNAL ;
  END A
  PIN Y
    DIRECTION OUTPUT ;
  END Y
  PIN VPWR
    DIRECTION INOUT ;
    USE POWER ;
  END VPWR
  PIN VGND
    DIRECTION INOUT ;
    USE GROUND ;
  END VGND
END lib_sc__inv_1
"""


@pytest.mark.parametrize("text, expected", [
    ("dfxtp_1", ["dfxtp_1"]),
    ("inv_1, nand2_1  inv_1", ["inv_1", "nand2_1"]),
    ("lib_sc__dfxtp_1;lpflow_bleeder_1", ["dfxtp_1", "lpflow_bleeder_1"]),
])
def test_cell_names_are_read_with_or_without_the_prefix(text, expected):
    assert sc.cellNames(text, "lib_sc__") == expected


@pytest.mark.parametrize("text", ["", "inv", "bad name!", "../inv_1", "inv_1/x"])
def test_what_is_not_a_cell_name_is_refused(text):
    with pytest.raises(sc.CellError):
        sc.cellNames(text, "lib_sc__")


def test_subcircuit_pins_follow_continuation_lines():
    assert sc.subcircuitPins(SPICE) == ("lib_sc__inv_1", ["A", "VGND", "VNB", "VPB", "VPWR", "Y"])
    with pytest.raises(sc.CellError):
        sc.subcircuitPins("* nothing here\n")


def test_pin_file_gives_direction_and_use():
    pins = sc.lefPins(LEF)

    assert pins["A"] == sc.Pin("A", "Input", "Signal")
    assert pins["Y"] == sc.Pin("Y", "Output", "Signal")
    assert pins["VPWR"].use == "Power" and pins["VGND"].use == "Ground"


def _download(files, asked):
    def download(url):
        asked.append(url)
        name = url.rsplit("/", 1)[1]
        if name not in files:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return files[name]
    return download


def test_cell_files_are_fetched_from_the_family_folder(tmp_path):
    asked = []
    files = {"lib_sc__inv_1.gds": b"g", "lib_sc__inv_1.spice": SPICE.encode(),
             "lib_sc__inv_1.lef": LEF.encode()}

    got = sc.fetch("inv_1", SETTINGS, tmp_path / "dl", _download(files, asked))

    assert asked[0] == "https://cells.example/inv/lib_sc__inv_1.gds"
    assert got["spice"].read_text() == SPICE and got["gds"].read_bytes() == b"g"
    with pytest.raises(sc.CellError, match="no cell nosuch_1"):
        sc.fetch("nosuch_1", SETTINGS, tmp_path / "dl2", _download(files, asked))


def test_views_written_for_a_cell_carry_its_pins_in_netlist_order(tmp_path):
    (tmp_path / "in").mkdir()
    files = {"spice": tmp_path / "in" / "c.spice", "lef": tmp_path / "in" / "c.lef"}
    files["spice"].write_text(SPICE)
    files["lef"].write_text(LEF)

    pins = sc.writeViews(tmp_path / "lib" / "lib_sc__inv_1", "inv_1", files)

    assert [p.name for p in pins] == ["A", "VGND", "VNB", "VPB", "VPWR", "Y"]
    assert {p.name: p.use for p in pins}["VNB"] == "Ground"  # well pins count as supplies
    folder = tmp_path / "lib" / "lib_sc__inv_1"
    view = json.loads((folder / "spice.json").read_text())
    assert view[0] == {"cellView": "spice"} and (folder / view[1]["filePath"]).read_text() == SPICE
    symbol = json.loads((folder / "symbol.json").read_text())
    drawn = {i["nam"]: i for i in symbol if i.get("type") == "pin"}
    attrs = {i["nam"]: i["def"] for i in symbol if i.get("type") == "attr"}
    assert sorted(drawn) == ["A", "VGND", "VNB", "VPB", "VPWR", "Y"]
    assert drawn["A"]["st"][0] < 0 < drawn["Y"]["st"][0]  # input left, output right
    assert drawn["VPWR"]["st"][1] < 0 < drawn["VGND"]["st"][1]  # supply above, ground below
    assert len({tuple(i["st"]) for i in drawn.values()}) == 6
    assert all(c % 10 == 0 for i in drawn.values() for c in i["st"])  # on the schematic grid
    assert attrs["pinOrder"] == "A,VGND,VNB,VPB,VPWR,Y"
    assert attrs["SpiceIncludeLine"] == "lib_sc__inv_1.spice"
    assert attrs["SpiceNetlistLine"] == "@instName %pinOrder lib_sc__inv_1"


def test_a_cells_own_netlist_file_is_read_as_the_reference():
    models = {"nfet": "mos", "pfet": "mos"}

    alone = lvs.parseNetlist(SPICE, models, 1e-6, top="lib_sc__inv_1")
    assert [(d.model, round(d.width, 3), round(d.length, 3)) for d in alone.devices] == [
        ("nfet", 0.65, 0.15), ("pfet", 1.0, 0.15)]
    assert lvs.parseNetlist(SPICE, models, 1e-6).devices == []  # definitions only
    # a netlist with its own top level is read as before, whatever ``top`` says
    used = lvs.parseNetlist(SPICE + "X9 a 0 0 v v y lib_sc__inv_1\n", models, 1e-6,
                            top="lib_sc__inv_1")
    assert len(used.devices) == 2 and used.devices[0].name.startswith("X9/")


def test_sky130_kit_names_its_standard_cell_library():
    kit = next(k for k in kits.availableKits() if k.path.name == "sky130_pdk")

    assert kit.standardCells["library"] == "sky130_fd_sc_hd"
    assert "{family}" in kit.standardCells["source"] and "{cell}" in kit.standardCells["source"]
    assert all(not k.standardCells for k in kits.availableKits() if k.path.name != "sky130_pdk")


def test_included_netlist_files_are_read_into_the_reference(tmp_path):
    import revoedaEditor.gui.layoutLvs as llvs

    inner = tmp_path / "inner.spice"
    inner.write_text(SPICE)
    outer = tmp_path / "outer.spice"
    outer.write_text(f'.include {inner}\n')
    text = llvs.withIncludes(
        f'X1 a 0 0 v v y lib_sc__inv_1\n.INC "{outer}"\n.inc "{tmp_path / "missing.spice"}"\n')

    assert ".subckt lib_sc__inv_1" in text and "missing.spice" in text
    netlist = lvs.parseNetlist(text, {"nfet": "mos", "pfet": "mos"}, 1e-6)
    assert len(netlist.devices) == 2 and not netlist.problems
