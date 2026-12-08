"""LEF and DEF: reading both, turning them into layouts by a technology
file's rules, and writing a layout back as DEF. The technology here is a
small made-up one."""

import gdstk
import pytest

import revoedaEditor.fileio.exportDef as expdef
import revoedaEditor.fileio.importLefDef as implef
import revoedaEditor.fileio.lefDef as lefdef
import revoedaEditor.fileio.magicTech as mtech

TECH = """
tech
  format 35
  demo
end
planes
  metal1,m1
  metal2,m2
  block
end
types
  metal1 metal1,m1
  metal1 via1,v1
  metal2 metal2,m2
  block obsm1
end
contact
  via1 metal1 metal2
end
aliases
  allm1 *m1
  allm2 *m2
end
lef
  routing m1 met1 MET1
  routing m2 met2
  cut v1 via VIA
  obs obsm1 met1
end
cifoutput
style plain
 scalefactor 10 nanometers
 gridlimit 5
 templayer BOUND
	boundary
 layer OUTLINE BOUND
	calma 235 4
 layer MET1 allm1
	calma 68 20
 layer MET1TXT
	labels allm1
	calma 68 5
 layer MET1PIN
	labels allm1 port
	calma 68 16
 layer MET1BLOCK obsm1
	calma 68 10
 layer VIA1 via1
	squares-grid 55 150 170
	calma 68 44
 layer MET2 allm2
	calma 69 20
 layer MET2TXT
	labels allm2
	calma 69 5
 layer MET2PIN
	labels allm2 port
	calma 69 16
end
"""

LEF = """
VERSION 5.7 ;
UNITS
  DATABASE MICRONS 1000 ;
END UNITS
MANUFACTURINGGRID 0.005 ;
LAYER met1
  TYPE ROUTING ;
  DIRECTION HORIZONTAL ;
  PITCH 0.34 ;
  WIDTH 0.14 ;     # the usual wire
END met1
LAYER via
  TYPE CUT ;
END via
LAYER met2
  TYPE ROUTING ;
  WIDTH 0.14 ;
END met2
VIA M1M2 DEFAULT
  LAYER via ;
  RECT -0.075 -0.075 0.075 0.075 ;
  LAYER met1 ;
  RECT -0.16 -0.13 0.16 0.13 ;
  LAYER met2 ;
  RECT -0.13 -0.16 0.13 0.16 ;
END M1M2
SITE core
  CLASS CORE ;
  SIZE 0.46 BY 2.72 ;
END core
MACRO buf
  CLASS CORE ;
  ORIGIN 0.000 0.000 ;
  SIZE 1.000 BY 2.000 ;
  SYMMETRY X Y ;
  SITE core ;
  PIN A
    DIRECTION INPUT ;
    USE SIGNAL ;
    PORT
      LAYER met1 ;
        RECT 0.100 0.800 0.300 1.200 ;
    END
  END A
  PIN Y
    DIRECTION OUTPUT ;
    PORT
      LAYER met1 ;
        RECT 0.700 0.800 0.900 1.200 ;
        POLYGON 0.700 1.200 0.900 1.200 0.900 1.500 0.700 1.500 ;
    END
  END Y
  OBS
      LAYER met1 ;
        RECT 0.400 0.100 0.600 0.300 ;
  END
END buf
END LIBRARY
"""

DEF = """
VERSION 5.8 ;
DESIGN chip ;
UNITS DISTANCE MICRONS 1000 ;
DIEAREA ( 0 0 ) ( 10000 6000 ) ;
ROW ROW_0 core 0 0 N DO 20 BY 1 STEP 460 0 ;
TRACKS X 170 DO 29 STEP 340 LAYER met1 ;
VIAS 1 ;
    - wide + VIARULE M1M2gen + CUTSIZE 150 150  + LAYERS met1 via met2  + CUTSPACING 170 170  + ENCLOSURE 85 165 55 85  + ROWCOL 1 2  ;
END VIAS
COMPONENTS 3 ;
    - u1 buf + PLACED ( 1000 1000 ) N ;
    - u2 buf + SOURCE TIMING + FIXED ( 5000 1000 ) FS ;
    - spare buf ;
END COMPONENTS
PINS 1 ;
    - in + NET in + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER met2 ( -70 -200 ) ( 70 200 )
        + PLACED ( 1200 5800 ) N ;
END PINS
SPECIALNETS 1 ;
    - vdd ( * VPWR ) + USE POWER
      + ROUTED met1 480 + SHAPE FOLLOWPIN ( 0 3000 ) ( 10000 * )
      NEW met2 0 + SHAPE STRIPE ( 9000 3000 ) wide ;
END SPECIALNETS
NETS 2 ;
    - in ( PIN in ) ( u1 A )
      + ROUTED met2 ( 1200 5800 ) ( * 2000 ) M1M2 ;
    - mid ( u1 Y ) ( u2 A ) + USE SIGNAL
      + ROUTED met1 ( 1800 2000 ) ( 3000 * ) M1M2 ( * 2100 0 ) ( 5200 * ) M1M2
      NEW met1 ( 5200 2100 ) RECT ( -100 -100 100 100 ) ;
END NETS
END DESIGN
"""


@pytest.fixture
def techFile(tmp_path):
    (tmp_path / "demo.tech").write_text(TECH)
    return tmp_path / "demo.tech"


def boxes(polygons):
    found = []
    for polygon in polygons:
        (x0, y0), (x1, y1) = polygon.bounding_box()
        found.append((round(x0 * 1000), round(y0 * 1000), round(x1 * 1000), round(y1 * 1000)))
    return sorted(found)


def onLayer(cell, layer, datatype):
    return [p for p in cell.polygons if (p.layer, p.datatype) == (layer, datatype)]


def test_lef_is_read():
    lef = lefdef.readLef(LEF)
    assert lef.units == 1000 and lef.grid == 0.005
    assert lef.layers["met1"].kind == "ROUTING" and lef.layers["met1"].width == 0.14
    assert lef.layers["met1"].direction == "HORIZONTAL" and lef.layers["met1"].pitch == (0.34, 0.34)
    assert [shape.layer for shape in lef.vias["M1M2"]] == ["via", "met1", "met2"]
    assert lef.sites["core"] == (0.46, 2.72)
    macro = lef.macros["buf"]
    assert macro.kind == "CORE" and macro.size == (1.0, 2.0) and macro.site == "core"
    assert macro.box == (0.0, 0.0, 1.0, 2.0)
    a, y = macro.pins
    assert (a.name, a.direction, a.use) == ("A", "INPUT", "SIGNAL")
    assert a.ports[0][0].box == (0.1, 0.8, 0.3, 1.2)
    assert [shape.isRect for shape in y.ports[0]] == [True, False]
    assert macro.obstructions[0].box == (0.4, 0.1, 0.6, 0.3)


def test_technology_names_the_place_and_route_layers(techFile):
    tech = mtech.readTech(techFile)
    assert tech.lefLayers["met1"] == "metal1" and tech.lefLayers["VIA"] == "via1"
    assert tech.lefLayers["m2"] == "metal2"  # the drawn layer's own name is understood
    assert tech.lefObstructions == {"met1": "obsm1"}
    numbers = mtech.maskLayers(tech, tech.outputStyle())
    assert numbers["metal1"] == {"draw": (68, 20), "text": (68, 5), "pin": (68, 16)}
    assert numbers["via1"]["draw"] == (68, 44)  # a contact's own layer is the one that cuts
    assert numbers[""]["draw"] == (235, 4)


def test_cell_abstract_becomes_a_layout(techFile):
    library, report = implef.lefLibrary(lefdef.readLef(LEF), techFile)
    assert report.cells == ["buf"]
    cell = library.cells[0]
    assert boxes(onLayer(cell, 235, 4)) == [(0, 0, 1000, 2000)]
    assert boxes(onLayer(cell, 68, 20)) == [(100, 800, 300, 1200), (700, 800, 900, 1500)]
    # the two shapes of pin Y are one pin shape, with a text on each
    assert boxes(onLayer(cell, 68, 16)) == [(100, 800, 300, 1200), (700, 800, 900, 1500)]
    assert boxes(onLayer(cell, 68, 10)) == [(400, 100, 600, 300)]  # the blockage has its own layer
    assert sorted((label.text, label.layer, label.texttype) for label in cell.labels) == [
        ("A", 68, 5), ("Y", 68, 5), ("Y", 68, 5)]


def test_def_is_read():
    design = lefdef.readDef(DEF)
    assert design.design == "chip" and design.units == 1000
    assert design.dieArea == [(0, 0), (10000, 6000)]
    assert len(design.rows) == 1 and len(design.tracks) == 1
    # a via given by rule: two cuts in a row, and the metal around them
    assert design.vias["wide"] == [
        ("via", (-235, -75, -85, 75)), ("via", (85, -75, 235, 75)),
        ("met1", (-320, -240, 320, 240)), ("met2", (-290, -160, 290, 160))]
    u1, u2, spare = design.components
    assert (u1.macro, u1.at, u1.orientation, u1.status) == ("buf", (1000, 1000), "N", "PLACED")
    assert (u2.at, u2.orientation, u2.status, u2.extras) == (
        (5000, 1000), "FS", "FIXED", [["SOURCE", "TIMING"]])
    assert spare.status == ""
    pin = design.pins[0]
    assert (pin.name, pin.net, pin.direction, pin.at) == ("in", "in", "INPUT", (1200, 5800))
    assert pin.shapes == [("met2", (-70, -200, 70, 200))]
    vdd, first, mid = design.nets
    assert vdd.special and vdd.use == "POWER" and vdd.terminals == [("*", "VPWR")]
    assert (vdd.wires[0].layer, vdd.wires[0].width, vdd.wires[0].shape) == ("met1", 480, "FOLLOWPIN")
    assert vdd.wires[0].points == [(0, 3000, None), (10000, 3000, None)]
    assert [(via.name, via.at, via.layer) for via in vdd.vias] == [("wide", (9000, 3000), "met2")]
    assert first.terminals == [("PIN", "in"), ("u1", "A")]
    # the wire carries on from the via, on the via's other layer, with an extension given
    assert [(wire.layer, wire.after, wire.points) for wire in mid.wires] == [
        ("met1", "", [(1800, 2000, None), (3000, 2000, None)]),
        ("met1", "M1M2", [(3000, 2000, None), (3000, 2100, 0), (5200, 2100, None)])]
    assert mid.rects == [("met1", (5100, 2000, 5300, 2200))]


@pytest.mark.parametrize("orientation,origin", [
    ("N", (100, 200)), ("S", (110, 220)), ("FN", (110, 200)), ("FS", (100, 220)),
    ("W", (120, 200)), ("E", (100, 210)), ("FW", (120, 210)), ("FE", (100, 200))])
def test_a_placed_cell_keeps_its_lower_left_corner(orientation, origin):
    # a cell 10 wide and 20 high, placed with its corner at (100, 200)
    assert lefdef.placedOrigin((0, 0, 10, 20), (100, 200), orientation) == origin


def test_written_def_reads_back_the_same():
    design = lefdef.readDef(DEF)
    again = lefdef.readDef(lefdef.writeDef(design))
    assert again.design == design.design and again.dieArea == design.dieArea
    assert again.rows == design.rows and again.tracks == design.tracks
    assert [(c.name, c.macro, c.at, c.orientation, c.status, c.extras) for c in again.components]         == [(c.name, c.macro, c.at, c.orientation, c.status, c.extras) for c in design.components]
    assert [(p.name, p.net, p.direction, p.use, p.shapes, p.at) for p in again.pins]         == [(p.name, p.net, p.direction, p.use, p.shapes, p.at) for p in design.pins]
    for before, after in zip(sorted(design.nets, key=lambda n: n.name),
                             sorted(again.nets, key=lambda n: n.name)):
        assert (after.name, after.special, after.use, after.terminals) == (
            before.name, before.special, before.use, before.terminals)
        assert [(w.layer, w.width, w.points, w.shape) for w in after.wires]             == [(w.layer, w.width, w.points, w.shape) for w in before.wires]
        assert sorted((v.name, v.at) for v in after.vias) == sorted((v.name, v.at) for v in before.vias)
        assert after.rects == before.rects
    # the via given by rule comes back as its shapes
    assert again.vias["wide"] == design.vias["wide"]


def test_design_becomes_a_layout(techFile):
    lef, design = lefdef.readLef(LEF), lefdef.readDef(DEF)
    library, top, report = implef.defLibrary(design, lef, techFile)
    assert top == "chip" and report.notes["component not placed: left out"] == 1
    cells = {cell.name: cell for cell in library.cells}
    chip = cells["chip"]
    placed = sorted((ref.get_gds_property(61).rstrip("\x00 "), ref.cell.name,
                     round(ref.origin[0] * 1000), round(ref.origin[1] * 1000), ref.x_reflection)
                    for ref in chip.references)
    # a cell flipped top to bottom has its origin at its top edge
    assert placed == [("u1", "buf", 1000, 1000, False), ("u2", "buf", 5000, 3000, True)]
    metal1 = gdstk.boolean(onLayer(chip, 68, 20), [], "or")
    # ordinary wires run half a width past their ends; the supply wire stops at its ends
    assert gdstk.inside([(1.735, 2.0), (1.725, 2.0), (0.0, 3.0), (-0.001, 3.0)], metal1) == (
        True, False, True, False)
    # each cut of a via is cut again by the rules, where the file put it
    assert boxes(onLayer(chip, 68, 44)) == [
        (1125, 1925, 1275, 2075), (2925, 1925, 3075, 2075), (5125, 2025, 5275, 2175),
        (8765, 2925, 8915, 3075), (9085, 2925, 9235, 3075)]
    assert boxes(onLayer(chip, 235, 4)) == [(0, 0, 10000, 6000)]
    assert boxes(onLayer(chip, 69, 16)) == [(1130, 5600, 1270, 6000)]
    assert [(label.text, label.layer, label.texttype) for label in chip.labels] == [("in", 69, 5)]


def test_layout_is_written_as_a_design(techFile):
    lef, design = lefdef.readLef(LEF), lefdef.readDef(DEF)
    library, top, _report = implef.defLibrary(design, lef, techFile)
    made, report = expdef.design(library, top, techFile)
    assert made.design == "chip" and made.dieArea == [(0, 0), (10000, 6000)]
    assert sorted((c.name, c.macro, c.at, c.orientation) for c in made.components) == [
        ("u1", "buf", (1000, 1000), "N"), ("u2", "buf", (5000, 1000), "FS")]
    # nets are found from the shapes: what touches is joined, text names it,
    # and the pins of placed cells that it reaches are picked up
    nets = {net.name: net for net in made.nets}
    assert nets["in"].terminals == [("PIN", "in"), ("u1", "A")]
    joined = next(net for net in made.nets if ("u1", "Y") in net.terminals)
    assert joined.terminals == [("u1", "Y"), ("u2", "A")]
    assert len(joined.vias) == 2 and {layer for layer, _box in joined.rects} == {"met1", "met2"}
    assert report.counts["net(s) reaching a pin of a placed cell"] == 2
    pin = made.pins[0]
    assert (pin.name, pin.at, pin.shapes) == ("in", (1200, 5800), [("met2", (-70, -200, 70, 200))])

    # written, read and built again, the layout is the same on every layer
    again, _top, _report = implef.defLibrary(lefdef.readDef(lefdef.writeDef(made)), lef, techFile)
    before = {cell.name: cell for cell in library.cells}["chip"]
    after = {cell.name: cell for cell in again.cells}["chip"]
    for key in ((68, 20), (68, 44), (69, 20), (69, 16), (235, 4)):
        assert not gdstk.boolean(onLayer(before, *key), onLayer(after, *key), "xor",
                                 precision=1e-4), key
    assert len(after.references) == 2
