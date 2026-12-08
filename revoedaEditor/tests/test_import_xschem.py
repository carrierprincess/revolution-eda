"""Reading xschem schematics and symbols into native views."""

import json

import pytest

import revoedaEditor.fileio.importXschem as ix

FET = """v {xschem version=3.4.5 file_version=1.2}
K {type=nmos
format="@spiceprefix@name @pinlist kit__@model L=@L W=@W
+ nf=@nf ad=@ad m=@mult"
lvs_format="@spiceprefix@name @pinlist kit__@model L=@L W=@W"
template="name=M1
W=1
L=0.15
nf=1
mult=1
ad=\\\\"expr('int((@nf + 1)/2) * @W / @nf * 0.29')\\\\"
model=nfet
spiceprefix=X
"}
L 4 -20 0 2.5 0 {}
L 4 20 -30 20 -17.5 {}
L 4 20 17.5 20 30 {}
B 5 17.5 -32.5 22.5 -27.5 {name=D dir=inout}
B 5 -22.5 -2.5 -17.5 2.5 {name=G dir=in}
B 5 17.5 27.5 22.5 32.5 {name=S dir=inout}
B 5 19.9 -0.1 20.1 0.1 {name=B dir=in}
P 4 4 15 15 20 17.5 15 20 15 15 {fill=true}
A 4 0 0 5 0 360 {}
A 4 0 0 10 0 90 {}
T {@name} 5 -30 0 1 0.2 0.2 {}
T {@model} 30 -8.75 2 1 0.2 0.2 {}
T {D} 22.5 -17.5 2 1 0.15 0.15 {}
T {@W / @L} 30 10 0 0 0.2 0.2 {}
"""

GATE = """v {xschem version=3.1.0 file_version=1.2}
K {type=primitive
format="@name @@A @@B @VGND @VPWR @@Y @prefix\\\\\\\\nand2_1"
template="name=x1 VGND=VGND VPWR=VPWR prefix=lib__ "
extra="VGND VPWR prefix"}
L 4 -60 -20 -30 -20 {}
L 4 -30 -30 -30 30 {}
L 4 45 0 60 0 {}
B 5 -62.5 -22.5 -57.5 -17.5 {name=A dir=in}
B 5 -62.5 17.5 -57.5 22.5 {name=B dir=in}
B 5 57.5 -2.5 62.5 2.5 {name=Y dir=out}
"""

LABEL = """v {xschem version=3.4.5 file_version=1.2}
K {type=label
format="*.alias @lab"
template="name=p1 lab=xxx"}
L 4 -10 0 0 0 {}
B 5 -1.25 -1.25 1.25 1.25 {name=p dir=in}
"""


def library(tmp_path, sheets=None, **symbols):
    """A source folder ``cells`` with the given files, and an empty target."""
    source = tmp_path / "source" / "cells"
    source.mkdir(parents=True)
    for name, text in symbols.items():
        (source / f"{name}.sym").write_text(text)
    for name, text in (sheets or {}).items():
        (source / f"{name}.sch").write_text(text)
    return source, tmp_path / "target"


def view(target, cell, name, lib="cells"):
    return json.loads((target / lib / cell / f"{name}.json").read_text())


def ofType(items, kind):
    return [item for item in items if item.get("type") == kind]


# --- the file format ---------------------------------------------------------------

def test_a_record_is_a_letter_with_numbers_and_braced_texts():
    found = ix.records("N 10 -20 30 -20 {lab=a}\nC {lib/x.sym} 1 2 0 1 {name=M1\nW=2}\n")
    assert [(r.kind, r.fields) for r in found] == [("N", ["10", "-20", "30", "-20"]),
                                                   ("C", ["1", "2", "0", "1"])]
    assert found[1].blocks == ["lib/x.sym", "name=M1\nW=2"]


def test_a_backslash_keeps_a_brace_inside_a_text():
    (record,) = ix.records("T {a \\{b\\} c} 0 0 0 0 0.2 0.2 {}\n")
    assert record.blocks == ["a {b} c", ""]


def test_a_symbol_embedded_in_a_sheet_is_stepped_over():
    found = ix.records("C {a.sym} 0 0 0 0 {name=x1 embed=true}\n[\nL 4 0 0 1 1 {}\n]\nN 0 0 1 0 {}\n")
    assert [r.kind for r in found] == ["C", "[", "N"]


def test_properties_take_quotes_and_the_first_of_a_repeated_key():
    found = ix.properties('name=a_in[3:0] dir=in name=p1 value="1 2" flag note=\\"x')
    assert found == {"name": "a_in[3:0]", "dir": "in", "value": "1 2", "flag": "", "note": '"x'}


def test_bus_indexes_go_in_angle_brackets():
    assert ix.netName("D[7:0]") == "D<7:0>"
    assert ix.netName("Z[3]") == "Z<3>"
    assert ix.netName("plain") == "plain"


# --- values with formulas ------------------------------------------------------------

def test_a_formula_over_numbers_becomes_its_result():
    values, stuck = ix.settle({"W": "2", "nf": "3",
                               "ad": "expr('int((@nf + 1)/2) * @W / @nf * 0.29')"})
    # (3 + 1)/2 = 2 as integers; 2 * 2 / 3 as integers is 1; times 0.29
    assert stuck == [] and values["ad"] == "0.29"


def test_a_formula_naming_a_cell_parameter_is_left_to_the_simulator():
    values, stuck = ix.settle({"W": "W_N", "nf": "1", "ad": "expr('@W / @nf * 0.29')"})
    assert stuck == [] and values["ad"] == "'W_N / 1 * 0.29'"


def test_a_formula_is_arithmetic_only():
    values, _stuck = ix.settle({"x": "expr('__import__(\"os\").getcwd()')"})
    assert "import" in values["x"]  # kept as text, never run


# --- symbols --------------------------------------------------------------------------

def test_a_transistor_symbol_keeps_its_pins_values_and_netlist_line(tmp_path):
    source, _target = library(tmp_path, fet=FET)
    symbol = ix.readSymbol(source / "fet.sym", "cells")
    assert [(p[0], p[1]) for p in symbol.pins] == [("D", "Inout"), ("G", "Input"),
                                                  ("S", "Inout"), ("B", "Input")]
    pins = {p["nam"]: p["st"] for p in ofType(symbol.items, "pin")}
    assert pins == {"D": [40, -60], "G": [-40, 0], "S": [40, 60], "B": [40, 0]}
    attrs = {a["nam"]: a["def"] for a in ofType(symbol.items, "attr")}
    assert attrs["pinOrder"] == "D,G,S,B"
    # the drain area stays a formula over the instance's own values
    assert attrs["SpiceNetlistLine"] == (
        "X@instName %pinOrder kit__@model L=@L W=@W nf=@nf "
        "ad='int((@nf+1)/2)*@W/@nf*0.29' m=@mult")
    assert attrs["lvsNetlistLine"] == "X@instName %pinOrder kit__@model L=@L W=@W"
    labels = {item["nam"]: item for item in ofType(symbol.items, "label")}
    assert labels["@instName"]["vis"] and labels["@model"]["vis"]
    # "@W / @L" on the symbol: one label per value, shown as name=value
    assert labels["@W"]["vis"] and labels["@W"]["def"] == "[@W:W=%:W=1]"
    assert labels["@L"]["vis"] and labels["@L"]["st"][1] > labels["@W"]["st"][1]
    assert not labels["@nf"]["vis"] and labels["@nf"]["def"] == "[@nf:%:1]"
    assert "D" not in labels  # a text that repeats a pin name is not a note


def test_shapes_come_through_as_lines_a_polygon_and_a_circle(tmp_path):
    source, _target = library(tmp_path, fet=FET)
    symbol = ix.readSymbol(source / "fet.sym", "cells")
    assert ofType(symbol.items, "polygon")[0]["ps"] == [[30, 30], [40, 35], [30, 40]]
    assert ofType(symbol.items, "circle")[0] == {
        "type": "circle", "cen": [0, 0], "end": [10, 0], "loc": [0, 0], "ang": 0, "fl": [1, 1]}
    # three drawn lines, and a quarter arc as six short ones
    assert len(ofType(symbol.items, "line")) == 3 + 6


def test_supplies_taken_by_name_become_pins_that_follow_a_net(tmp_path):
    source, _target = library(tmp_path, nand2_1=GATE)
    symbol = ix.readSymbol(source / "nand2_1.sym", "cells")
    assert symbol.byName == ["VGND", "VPWR"]
    pins = {p["nam"]: p for p in ofType(symbol.items, "pin")}
    assert pins["VGND"]["nx"] == "[@VGND:VGND]" and pins["VPWR"]["nx"] == "[@VPWR:VPWR]"
    assert "nx" not in pins["A"]
    attrs = {a["nam"]: a["def"] for a in ofType(symbol.items, "attr")}
    assert attrs["pinOrder"] == "A,B,VGND,VPWR,Y"
    assert attrs["SpiceNetlistLine"] == "@instName %pinOrder lib__nand2_1"
    assert not any(item["nam"] == "@VGND" for item in ofType(symbol.items, "label"))


def test_a_label_symbol_writes_nothing_to_the_netlist(tmp_path):
    source, _target = library(tmp_path, lab_pin=LABEL)
    symbol = ix.readSymbol(source / "lab_pin.sym", "cells")
    assert symbol.kind == "label" and not symbol.placed
    assert symbol.aside == (-1, 0)


# --- orientation -------------------------------------------------------------------------

@pytest.mark.parametrize("rot", [0, 1, 2, 3])
@pytest.mark.parametrize("flip", [0, 1])
def test_our_angle_and_flip_put_a_pin_where_theirs_does(rot, flip):
    angle, (fx, fy) = ix.orientation(rot, flip)
    x, y = 30.0, -10.0
    # ours: turn by the angle, then flip
    ox, oy = x, y
    for _ in range(angle // 90):
        ox, oy = -oy, ox
    ox, oy = ox * fx, oy * fy
    assert (ox, oy) == ix.turned(x, y, rot, flip)


# --- schematics ---------------------------------------------------------------------------

INVERTER = """v {xschem version=3.4.5 file_version=1.2}
K {}
N 100 -100 100 -60 {lab=y}
N 100 -80 160 -80 {lab=y}
N 40 -130 80 -130 {lab=a}
C {fet.sym} 80 -30 0 0 {name=M1 W=2 model=nfet}
C {fet.sym} 80 -130 0 1 {name=M2 W=4 model=pfet}
C {lab_pin.sym} 100 0 0 0 {name=l1 lab=VSS}
C {lab_pin.sym} 100 -30 0 0 {name=l2 lab=VSS}
C {lab_pin.sym} 160 -80 0 0 {name=l3 lab=out[1]}
C {devices/ipin.sym} 40 -130 0 0 {name=p1 lab=a}
C {devices/gnd.sym} 60 -30 0 0 {name=l4 lab=GND}
C {devices/noconn.sym} 60 -160 0 0 {name=l5}
C {devices/title.sym} 0 0 0 0 {name=t1}
C {devices/code.sym} 300 -100 0 0 {name=s1 value=".tran 1n 10n"}
C {nowhere.sym} 0 0 0 0 {name=x9}
T {a note} 10 10 0 0 0.4 0.4 {}
"""


def inverter(tmp_path):
    source, target = library(tmp_path, {"inv": INVERTER}, fet=FET, lab_pin=LABEL)
    report = ix.importFiles([source / "inv.sch"], target)
    return view(target, "inv", "schematic"), report, target


def test_a_sheet_starts_with_the_two_header_records(tmp_path):
    items, _report, _target = inverter(tmp_path)
    assert items[0] == {"viewType": "schematic", "schemaVersion": "1.0"}
    assert "snapGrid" in items[1] and "type" not in items[1]


def test_instances_keep_place_orientation_and_values(tmp_path):
    items, _report, target = inverter(tmp_path)
    m1, m2 = ofType(items, "sys")
    assert (m1["lib"], m1["cell"], m1["nam"], m1["loc"]) == ("cells", "fet", "M1", [160, -60])
    assert (m1["ang"], m1["fl"]) == (0, [1, 1]) and (m2["ang"], m2["fl"]) == (0, [-1, 1])
    assert m1["ld"]["@W"] == ["2", True] and m2["ld"]["@model"] == ["pfet", True]
    assert m1["ld"]["@nf"] == ["1", False]
    assert "@ad" not in m1["ld"]  # worked out in the netlist line, from W and nf
    assert (target / "cells" / "revoeda.lib").is_file()
    assert view(target, "fet", "symbol")[0]["viewType"] == "symbol"


def test_a_label_names_the_wire_it_touches_and_a_bare_pin_gets_a_stub(tmp_path):
    items, _report, _target = inverter(tmp_path)
    wires = {(tuple(w["st"]), tuple(w["end"])): (w["nam"], w["ns"]) for w in ofType(items, "scn")}
    # the label at the end of the output wire names it, in our bus spelling
    assert wires[((200, -160), (320, -160))] == ("out<1>", 3)
    # the vertical wire was cut where the output wire meets its middle
    assert ((200, -200), (200, -160)) in wires and ((200, -160), (200, -120)) in wires
    # a label on M1's source with no wire there: a short named wire toward the label
    assert wires[((200, 0), (180, 0))] == ("VSS", 3)
    assert wires[((200, -60), (180, -60))] == ("VSS", 3)


def test_a_global_ground_label_names_our_ground(tmp_path):
    items, _report, _target = inverter(tmp_path)
    names = {w["nam"] for w in ofType(items, "scn")}
    assert "gnd!" in names and "GND" not in names


def test_ports_no_connects_notes_and_what_was_left_out(tmp_path):
    items, report, _target = inverter(tmp_path)
    (port,) = ofType(items, "scp")
    assert (port["pn"], port["pd"], port["st"]) == ("a", "Input", [80, -260])
    m2 = ofType(items, "sys")[1]
    assert m2["nc"] == ["D"]  # the no-connect mark sits on M2's flipped drain pin
    texts = [t["tc"] for t in ofType(items, "txt")]
    assert "a note" in texts and ".tran 1n 10n" in texts
    assert report.missing == {"nowhere.sym": 1}
    assert report.notes["simulation command text kept, written into the netlist"] == 1
    marked = [t for t in ofType(items, "txt") if t.get("nl")]
    assert [t["tc"] for t in marked] == [".tran 1n 10n"]
    assert report.notes["title, launcher or probe left out"] == 1
    assert report.schematics == [("cells", "inv")] and ("cells", "fet") in report.symbols


def test_a_gate_instance_overrides_a_supply_by_name(tmp_path):
    sheet = ("v {xschem version=3.4.5 file_version=1.2}\n"
             "C {nand2_1.sym} 0 0 0 0 {name=x1 VGND=VSS}\n"
             "C {nand2_1.sym} 200 0 0 0 {name=x2}\n")
    source, target = library(tmp_path, {"top": sheet}, nand2_1=GATE)
    ix.importFiles([source / "top.sch"], target)
    x1, x2 = ofType(view(target, "top", "schematic"), "sys")
    assert x1["nst"] == {"VGND": "VSS"} and "nst" not in x2
    assert "@VGND" not in x1["ld"]


BUS = """v {xschem version=3.4.5 file_version=1.2}
N 0 0 200 0 {lab=Z[3:0]}
N 60 -10 60 -60 {lab=Z[2]}
C {lab_pin.sym} 0 0 0 0 {name=l1 lab=Z[3:0]}
C {bus_tap.sym} 50 0 0 0 {name=l2 lab=[2]}
"""

TAP = """v {xschem version=3.4.5 file_version=1.2}
K {type=bus_tap
template="name=l1 lab=[0]"}
L 1 0 0 10 -10 {}
B 5 9.4 -10.6 10.6 -9.4 {name=tap dir=inout}
B 5 -0.6 -0.6 0.6 0.6 {name=bus dir=inout}
"""


def test_a_bus_tap_names_its_bit_after_the_bus(tmp_path):
    source, target = library(tmp_path, {"bus": BUS}, lab_pin=LABEL, bus_tap=TAP)
    ix.importFiles([source / "bus.sch"], target)
    wires = {(tuple(w["st"]), tuple(w["end"])): w["nam"]
             for w in ofType(view(target, "bus", "schematic"), "scn")}
    assert wires[((120, -20), (120, -120))] == "Z<2>"
    assert wires[((0, 0), (400, 0))] == "Z<3:0>"


def test_a_subcircuit_symbol_brings_its_schematic_and_its_by_name_ports(tmp_path):
    symbol = ('v {xschem version=3.4.5 file_version=1.2}\n'
              'K {type=subcircuit\nformat="@name @pinlist @VCCPIN @symname"\n'
              'template="name=x1 VCCPIN=VCC"\nextra="VCCPIN"}\n'
              'L 4 -40 0 40 0 {}\n'
              'B 5 -42.5 -2.5 -37.5 2.5 {name=a dir=in}\n')
    inner = ("v {xschem version=3.4.5 file_version=1.2}\n"
             "N 0 0 40 0 {lab=a}\nN 40 -40 40 0 {lab=VCCPIN}\n"
             "C {devices/ipin.sym} 0 0 0 0 {name=p1 lab=a}\n"
             "C {lab_pin.sym} 40 -40 0 0 {name=l1 lab=VCCPIN}\n")
    top = ("v {xschem version=3.4.5 file_version=1.2}\n"
           "C {buf.sym} 0 0 0 0 {name=x1}\n")
    source, target = library(tmp_path, {"buf": inner, "top": top}, buf=symbol, lab_pin=LABEL)
    report = ix.importFiles([source / "top.sch"], target)
    assert set(report.schematics) == {("cells", "top"), ("cells", "buf")}
    ports = {p["pn"]: p["pd"] for p in ofType(view(target, "buf", "schematic"), "scp")}
    assert ports == {"a": "Input", "VCCPIN": "Inout"}
    attrs = {a["nam"]: a["def"] for a in ofType(view(target, "buf", "symbol"), "attr")}
    assert attrs["pinOrder"] == "a,VCCPIN" and attrs["SpiceNetlistLine"] == "@instName %pinOrder buf"


def test_a_library_name_already_in_use_gets_a_suffix(tmp_path):
    source, target = library(tmp_path, {"inv": INVERTER}, fet=FET, lab_pin=LABEL)
    report = ix.importFiles([source / "inv.sch"], target, taken={"cells"})
    assert report.schematics == [("cells_xschem", "inv")]
    assert ofType(view(target, "inv", "schematic", "cells_xschem"), "sys")[0]["lib"] == \
        "cells_xschem"


def test_slanted_wires_are_redrawn_square_without_touching_each_other(tmp_path):
    # two crossing slanted wires, as in a cross-coupled latch
    sheet = ("v {xschem version=3.4.5 file_version=1.2}\n"
             "N 450 -480 570 -420 {lab=QN}\nN 450 -440 570 -500 {lab=Q}\n"
             "C {lab_pin.sym} 450 -480 0 0 {name=l1 lab=QN}\n"
             "C {lab_pin.sym} 450 -440 0 0 {name=l2 lab=Q}\n")
    source, target = library(tmp_path, {"latch": sheet}, lab_pin=LABEL)
    report = ix.importFiles([source / "latch.sch"], target)
    wires = ofType(view(target, "latch", "schematic"), "scn")
    assert all(w["st"][0] == w["end"][0] or w["st"][1] == w["end"][1] for w in wires)
    assert report.notes["slanted wire redrawn square"] == 2
    # follow each wire from its labeled end: the two never share a point
    def reach(start):
        seen, grew = {start}, True
        while grew:
            grew = False
            for w in wires:
                a, b = tuple(w["st"]), tuple(w["end"])
                if (a in seen) != (b in seen):
                    seen |= {a, b}
                    grew = True
        return seen
    qn, q = reach((900, -960)), reach((900, -880))
    assert (1140, -840) in qn and (1140, -1000) in q
    assert not qn & q
    for w in wires:  # and no end of one rests on the body of the other
        for point in (qn if tuple(w["st"]) in q else q):
            assert not ix._within(point, w["st"], w["end"])
