"""Writing native schematics and symbols as xschem files."""

import json

import pytest

import revoedaEditor.fileio.exportXschem as ex
import revoedaEditor.fileio.importXschem as ix
from revoedaEditor.tests.test_import_xschem import FET, GATE, LABEL, library

PORT = """v {xschem version=3.4.5 file_version=1.2}
K {type=ipin
format="*.ipin @lab"
template="name=p1 lab=xxx"}
L 4 -10 0 0 0 {}
B 5 -1.25 -1.25 1.25 1.25 {name=p dir=out}
"""

SHEET = """v {xschem version=3.4.5 file_version=1.2}
N 100 -30 100 -60 {lab=OUT}
N 40 0 80 0 {lab=IN}
N 100 30 100 60 {lab=LOW}
N 100 0 140 0 {lab=LOW}
C {cells/fet.sym} 80 0 0 0 {name=M7 W=2 L=0.5 nf=1 mult=1 model=nfet spiceprefix=X}
C {cells/port.sym} 40 0 0 0 {name=p1 lab=IN}
C {cells/label.sym} 100 -60 0 0 {name=l1 lab=OUT}
C {cells/label.sym} 100 60 0 0 {name=l2 lab=LOW}
"""


def imported(tmp_path, sheets, **symbols):
    source, target = library(tmp_path, sheets, **symbols)
    files = sorted(source.glob("*.sym")) + sorted(source.glob("*.sch"))
    ix.importFiles(files, target, [source.parent], set())
    return {path.name: path for path in target.iterdir() if path.is_dir()}


def records(path):
    return [ix.properties(r.blocks[-1]) | {"kind": r.kind, "fields": r.fields}
            for r in ix.records(path.read_text())]


@pytest.mark.parametrize("rot", range(4))
@pytest.mark.parametrize("flip", (0, 1))
def test_an_orientation_comes_back_as_it_went_in(rot, flip):
    angle, flipped = ix.orientation(rot, flip)
    assert ex.orientation(angle, flipped) == (rot, flip)


def test_a_top_bottom_flip_is_a_left_right_flip_turned_half_round():
    assert ex.orientation(0, [1, -1]) == (2, 1)
    assert ex.orientation(90, [1, -1]) == ex.orientation(270, [-1, 1])


def test_bus_names_take_square_brackets():
    assert ex.busName("D<7:0>") == "D[7:0]"
    assert ex.busName("x<3>") == "x[3]"
    assert ix.netName(ex.busName("D<7:0>")) == "D<7:0>"


def test_a_symbol_keeps_its_pins_values_and_netlist_line(tmp_path):
    libraries = imported(tmp_path, {"top": SHEET}, fet=FET, port=PORT, label=LABEL)
    report = ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    text = (tmp_path / "out" / "cells" / "fet.sym").read_text()
    assert tmp_path / "out" / "cells" / "fet.sym" in report.files
    header = next(r for r in ix.records(text) if r.kind == "K")
    about = ix.properties(header.blocks[0])
    assert about["type"] == "primitive"
    assert about["format"].startswith("X@name @pinlist kit__@model L=@L W=@W nf=@nf")
    template = ix.properties(about["template"])
    assert template["W"] == "1" and template["model"] == "nfet"
    pins = [ix.properties(r.blocks[0]) for r in ix.records(text) if r.kind == "B"
            and r.fields[0] == "5"]
    assert [pin["name"] for pin in pins] == ["D", "G", "S", "B"]
    assert pins[1]["dir"] == "in"


def test_a_formula_leaves_a_space_after_each_value(tmp_path):
    libraries = imported(tmp_path, {"top": SHEET}, fet=FET, port=PORT, label=LABEL)
    ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    text = (tmp_path / "out" / "cells" / "fet.sym").read_text()
    about = ix.properties(next(r for r in ix.records(text) if r.kind == "K").blocks[0])
    formula = about["format"].split("ad=")[1].split("'")[1]
    assert "@nf +1" in formula and "@W /" in formula


def test_a_sheet_keeps_its_instance_wires_port_and_net_names(tmp_path):
    libraries = imported(tmp_path, {"top": SHEET}, fet=FET, port=PORT, label=LABEL)
    ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    text = (tmp_path / "out" / "top.sch").read_text()
    found = list(ix.records(text))
    placed = {r.blocks[0]: (r.fields, ix.properties(r.blocks[1])) for r in found if r.kind == "C"}
    fields, about = placed["cells/fet.sym"]
    assert fields[:4] == ["80", "0", "0", "0"]
    assert about["name"] == "M7" and about["W"] == "2" and about["L"] == "0.5"
    assert placed["devices/ipin.sym"][1]["lab"] == "IN"
    labels = sorted(ix.properties(r.blocks[1])["lab"] for r in found
                    if r.kind == "C" and r.blocks[0] == "devices/lab_wire.sym")
    assert labels == ["IN", "LOW", "OUT"]
    wires = [r for r in found if r.kind == "N"]
    assert ["100", "-30", "100", "-60"] in [r.fields[:4] for r in wires]


def test_a_supply_taken_by_name_goes_back_to_a_value_of_the_instance(tmp_path):
    sheet = """v {xschem version=3.4.5 file_version=1.2}
N -100 -20 -60 -20 {lab=A}
N -100 20 -60 20 {lab=B}
N 60 0 100 0 {lab=Y}
C {cells/gate.sym} 0 0 0 0 {name=x3 VGND=VSS VPWR=VCC prefix=lib__}
"""
    libraries = imported(tmp_path, {"top": sheet}, gate=GATE)
    ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    symbol = (tmp_path / "out" / "cells" / "gate.sym").read_text()
    about = ix.properties(next(r for r in ix.records(symbol) if r.kind == "K").blocks[0])
    assert "@@A @@B @VGND @VPWR @@Y" in about["format"]
    drawn = [ix.properties(r.blocks[0])["name"] for r in ix.records(symbol)
             if r.kind == "B" and r.fields[0] == "5"]
    assert drawn == ["A", "B", "Y"]
    sheetText = (tmp_path / "out" / "top.sch").read_text()
    placed = next(ix.properties(r.blocks[1]) for r in ix.records(sheetText)
                  if r.kind == "C" and r.blocks[0] == "cells/gate.sym")
    assert placed["VGND"] == "VSS" and placed["VPWR"] == "VCC"


def test_what_is_written_reads_back_as_the_same_sheet(tmp_path):
    libraries = imported(tmp_path, {"top": SHEET}, fet=FET, port=PORT, label=LABEL)
    ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    again = tmp_path / "again"
    out = tmp_path / "out"
    ix.importFiles(sorted(out.rglob("*.sym")) + [out / "top.sch"], again,
                   [out] + ix.stockFolders(), set())
    first = json.loads((libraries["cells"] / "top" / "schematic.json").read_text())
    second = json.loads(next(again.rglob("top/schematic.json")).read_text())

    def wires(items):
        return sorted((tuple(i["st"]), tuple(i["end"])) for i in items if i.get("type") == "scn")

    def placed(items):
        return sorted((i["cell"], i["nam"], tuple(i["loc"]), i["ang"]) for i in items
                      if i.get("type") == "sys")

    assert placed(second) == placed(first)
    assert set(wires(first)) <= set(wires(second))


def test_a_missing_symbol_is_noted_and_the_rest_is_written(tmp_path):
    libraries = imported(tmp_path, {"top": SHEET}, fet=FET, port=PORT, label=LABEL)
    (libraries["cells"] / "fet" / "symbol.json").unlink()
    report = ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    assert report.notes["symbol not found: cells/fet"] == 1
    assert (tmp_path / "out" / "top.sch").exists()


def test_by_name_supplies_are_listed_as_extra_pins(tmp_path):
    sheet = """v {xschem version=3.4.5 file_version=1.2}
C {cells/gate.sym} 0 0 0 0 {name=x3 VGND=VSS VPWR=VCC prefix=lib__}
"""
    libraries = imported(tmp_path, {"top": sheet}, gate=GATE)
    ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    symbol = (tmp_path / "out" / "cells" / "gate.sym").read_text()
    about = ix.properties(next(r for r in ix.records(symbol) if r.kind == "K").blocks[0])
    assert about["extra"].split() == ["VGND", "VPWR"]


def test_a_symbol_that_writes_nothing_stays_on_the_sheet():
    items = [{"type": "pin", "st": [0, 0], "nam": "A", "pd": "Input"},
             {"type": "attr", "nam": "NetlistIgnore", "def": "1"}]
    text = ex.symbolText(items, "probe", False, ex.Report().notes)
    about = ix.properties(next(r for r in ix.records(text) if r.kind == "K").blocks[0])
    assert about["type"] == "primitive" and about["spice_ignore"] == "true"
    assert "format" not in about


def test_simulation_commands_go_out_as_a_code_block(tmp_path):
    libraries = imported(tmp_path, {"top": SHEET}, fet=FET, port=PORT, label=LABEL)
    path = libraries["cells"] / "top" / "schematic.json"
    items = json.loads(path.read_text())
    items.append({"type": "txt", "st": [0, 200], "tc": '.tran 1n 1u\n.param x="a b"',
                  "th": 10, "nl": True})
    path.write_text(json.dumps(items))
    ex.exportSchematic(libraries, "cells", "top", tmp_path / "out")
    found = ix.records((tmp_path / "out" / "top.sch").read_text())
    block = next(r for r in found if r.kind == "C" and r.blocks[0] == "devices/code_shown.sym")
    assert ix.properties(block.blocks[1])["value"] == '.tran 1n 1u\n.param x="a b"'
