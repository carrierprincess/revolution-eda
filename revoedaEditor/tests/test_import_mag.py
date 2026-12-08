"""Reading Magic layouts: the technology file, the layout file, and the
mask layers worked out from the two. The technology here is a small made-up
one; the expected numbers for cut placement and corner bridging are the
source tool's own results for the same shapes and rules."""

import gdstk
import pytest

import revoedaEditor.fileio.importMag as impmag
import revoedaEditor.fileio.magicTech as mtech

TECH = """
tech
  format 35
  demo
end
planes
  well,w
  active,a
  metal1,m1
  metal2,m2
end
types
  well nwell,nw
  active ndiff,nd
  active ptap,psd
  active nfet
  active ndc,ndcontact
  metal1 metal1,m1
  metal1 via1,v1
 -metal2 metal2,m2
end
contact
  ndc ndiff metal1
  via1 metal1 metal2
end
aliases
  allm1 *m1
  nactive *ndiff,nfet
end
include demo-out
"""

OUT = """
cifoutput
style plain variants (),(other)
 scalefactor 10 nanometers
 gridlimit 5
 templayer BOUND
	boundary
 layer OUTLINE BOUND
	calma 235 4
 layer NWELL nwell
	calma 64 20
 layer DIFF nactive
	calma 65 20
 layer TAPIMP
	bloat-or ptap * 125 nactive 0
	mask-hints TAPIMP
	calma 94 20
 layer FETAREA
	bloat-all nfet *ndiff
	calma 81 1
 layer WELLOVER
	bloat-all nfet nwell
	calma 81 2
 layer MET1 allm1
	calma 68 20
 layer MET1TXT
	labels allm1
	calma 68 5
 layer MET1PIN
	labels allm1 port
	calma 68 16
 layer VIA1 via1
	squares-grid 55 150 170
	calma 68 44
 layer JOINED m2
	bridge 380 380
	calma 201 0
 layer CLOSED m2
	close 265000
	calma 202 0
 layer RING m2
	grow 100
	shrink 300
	and-not VIA1
	calma 203 0
 variants (other)
 layer EXTRA m2
	calma 204 0
 variants *
end
"""


@pytest.fixture
def techFile(tmp_path):
    (tmp_path / "demo.tech").write_text(TECH)
    (tmp_path / "demo-out.tech").write_text(OUT)
    return tmp_path / "demo.tech"


def mag(folder, name, body, scale="magscale 1 2"):
    path = folder / f"{name}.mag"
    path.write_text(f"magic\ntech demo\n{scale}\ntimestamp 1\n{body}<< end >>\n")
    return path


def boxes(polygons):
    """Bounding boxes in nanometers, sorted."""
    found = []
    for polygon in polygons:
        (x0, y0), (x1, y1) = polygon.bounding_box()
        found.append((round(x0), round(y0), round(x1), round(y1)))
    return sorted(found)


def masksFor(techFile, paint, **more):
    tech = mtech.readTech(techFile)
    drawn = {layer: [gdstk.rectangle((a, b), (c, d)) for a, b, c, d in rects]
             for layer, rects in paint.items()}
    return mtech.masks(tech, tech.outputStyle(), drawn, **more)


def test_technology_file_is_read_with_its_include(techFile):
    tech = mtech.readTech(techFile)
    assert tech.name == "demo"
    assert tech.types["nd"] == "ndiff" and tech.planeOf["metal2"] == "metal2"
    assert tech.contacts["via1"] == {"metal1", "metal2"}
    # a star takes in the contacts that join the layer; an alias stands for its list
    assert tech.expand("*m1") == {"metal1", "ndc", "via1"}
    assert tech.expand("nactive") == {"ndiff", "ndc", "nfet"}
    style = tech.outputStyle()
    assert style.name == "plain" and style.gridLimit == 5
    assert "EXTRA" not in [block.name for block in style.blocks]
    assert style.unit == 5  # every distance in the style is a multiple of 5 nm


def test_layout_file_is_read(tmp_path):
    path = mag(tmp_path, "top", """<< metal1 >>
rect 0 0 100 20
tri 100 0 120 20 sw
<< labels >>
rlabel metal1 s 0 0 100 20 1 VSS
port 2 nsew ground bidirectional
flabel metal1 10 4 30 16 0 FreeSans 200 0 0 0 a net
use child  child_0
transform 0 -1 500 1 0 40
array 0 2 60 0 1 80
<< properties >>
string FIXED_BBOX 0 0 100 20
""")
    cell = impmag.readMag(path)
    assert cell.tech == "demo" and cell.scale == (1, 2)
    assert cell.paint["metal1"] == [(0, 0, 100, 20)]
    assert cell.slanted["metal1"] == [(100, 0, 120, 20, "sw")]
    first, second = cell.labels
    assert (first.text, first.box, first.port, first.about[1]) == \
        ("VSS", (0, 0, 100, 20), 2, "ground")
    assert (second.text, second.box, second.size, second.port) == \
        ("a net", (10, 4, 30, 16), 200, None)
    use = cell.uses[0]
    assert (use.cell, use.name) == ("child", "child_0")
    assert use.transform == (0, -1, 500, 1, 0, 40) and use.array == (0, 2, 60, 0, 1, 80)
    assert cell.properties["FIXED_BBOX"] == "0 0 100 20"


def test_plain_layers_contacts_and_the_boundary(techFile):
    result = masksFor(techFile, {"nwell": [(0, 0, 1000, 1000)], "ndc": [(100, 100, 400, 400)]},
                      properties={"FIXED_BBOX": "0 0 200 200"}, unit=5.0)
    assert boxes(result.shapes[(64, 20)]) == [(0, 0, 1000, 1000)]
    # a contact is its lower layer and its upper layer at once
    assert boxes(result.shapes[(65, 20)]) == [(100, 100, 400, 400)]
    assert boxes(result.shapes[(68, 20)]) == [(100, 100, 400, 400)]
    assert boxes(result.shapes[(235, 4)]) == [(0, 0, 1000, 1000)]  # file units of 5 nm


def test_edges_grow_by_what_is_beside_them(techFile):
    # a tap butted against n diffusion: its cover grows on the three free
    # sides, corners filled, and stops at the diffusion
    result = masksFor(techFile, {"ptap": [(0, 0, 300, 300)], "ndiff": [(300, 0, 1000, 300)]})
    assert boxes(result.shapes[(94, 20)]) == [(-125, -125, 300, 425)]
    alone = masksFor(techFile, {"ptap": [(0, 0, 300, 300)]})
    assert boxes(alone.shapes[(94, 20)]) == [(-125, -125, 425, 425)]
    hinted = masksFor(techFile, {"ptap": [(0, 0, 300, 300)]},
                      properties={"MASKHINTS_TAPIMP": "100 0 200 20"}, unit=5.0)
    # a hint in the cell's properties is added to the layer
    assert boxes(hinted.shapes[(94, 20)]) == [(-125, -125, 425, 425), (500, 0, 1000, 100)]


def test_connected_material_is_found_by_touching_or_by_overlap(techFile):
    paint = {"nfet": [(100, 0, 150, 400)], "ndiff": [(0, 0, 100, 400), (150, 0, 250, 400),
                                                     (2000, 0, 2100, 400)],
             "nwell": [(-200, -200, 500, 600), (3000, 0, 4000, 500)]}
    result = masksFor(techFile, paint)
    # same plane: the gate is kept and takes the diffusion on both sides, not the far piece
    assert boxes(result.shapes[(81, 1)]) == [(0, 0, 250, 400)]
    # another plane: the well under the gate, without the gate
    assert boxes(result.shapes[(81, 2)]) == [(-200, -200, 500, 600)]


def test_cuts_fill_a_contact_area(techFile):
    square = masksFor(techFile, {"via1": [(0, 0, 260, 260)]})
    assert boxes(square.shapes[(68, 44)]) == [(55, 55, 205, 205)]
    tall = masksFor(techFile, {"via1": [(0, 0, 265, 595)]})
    assert boxes(tall.shapes[(68, 44)]) == [(55, 60, 205, 210), (55, 380, 205, 530)]
    # an L: each arm is filled along its length, then the corner
    bent = masksFor(techFile, {"via1": [(0, 0, 1000, 300), (0, 300, 300, 1000)]})
    assert boxes(bent.shapes[(68, 44)]) == [
        (75, 75, 225, 225), (75, 445, 225, 595), (75, 765, 225, 915),
        (445, 75, 595, 225), (765, 75, 915, 225)]
    below = masksFor(techFile, {"via1": [(-1500, -2500, -895, -2215)]})
    assert boxes(below.shapes[(68, 44)]) == [(-1435, -2435, -1285, -2285),
                                             (-1115, -2435, -965, -2285)]
    assert (68, 44) not in masksFor(techFile, {"via1": [(0, 0, 200, 200)]}).shapes


@pytest.mark.parametrize("second, patch", [
    ((550, 600, 1050, 1100), (125, 350, 925, 750)),      # a small step apart
    ((500, 500, 1000, 1000), (150, 300, 850, 700)),      # touching at the corner
    ((500, 700, 1000, 1200), (125, 400, 875, 800)),      # straight above the corner
    ((650, 750, 1150, 1250), (125, 425, 1025, 825)),
    ((850, 550, 1350, 1050), (475, 100, 875, 950)),      # mostly sideways
])
def test_corners_close_together_are_bridged(techFile, second, patch):
    first = (0, 0, 500, 500)
    result = masksFor(techFile, {"metal2": [first, second]})
    added = gdstk.boolean(result.shapes[(201, 0)],
                          [gdstk.rectangle(first[:2], first[2:]),
                           gdstk.rectangle(second[:2], second[2:])], "not")
    whole = gdstk.boolean(added + [gdstk.rectangle(first[:2], first[2:]),
                                   gdstk.rectangle(second[:2], second[2:])], [], "or")
    expected = gdstk.boolean([gdstk.rectangle(patch[:2], patch[2:]),
                              gdstk.rectangle(first[:2], first[2:]),
                              gdstk.rectangle(second[:2], second[2:])], [], "or")
    assert not gdstk.boolean(whole, expected, "xor")


def test_far_corners_and_thin_necks(techFile):
    apart = masksFor(techFile, {"metal2": [(0, 0, 500, 500), (900, 900, 1400, 1400)]})
    assert boxes(apart.shapes[(201, 0)]) == [(0, 0, 500, 500), (900, 900, 1400, 1400)]
    # two notches that pinch the shape between them: the neck is thickened
    pinched = masksFor(techFile, {"metal2": [(0, 0, 1005, 910), (1500, 0, 2000, 910),
                                             (0, 910, 2000, 1000), (0, 1000, 500, 1500),
                                             (1000, 1000, 2000, 1500)]})
    drawn = [gdstk.rectangle((a, b), (c, d)) for a, b, c, d in
             [(0, 0, 1005, 910), (1500, 0, 2000, 910), (0, 910, 2000, 1000),
              (0, 1000, 500, 1500), (1000, 1000, 2000, 1500)]]
    added = gdstk.boolean(pinched.shapes[(201, 0)], drawn, "not")
    assert boxes(added) == [(700, 1000, 1000, 1150), (1005, 750, 1300, 910)]


def test_small_holes_are_closed(techFile):
    def ring(hole):
        return {"metal2": [(0, 0, 2000, 500), (0, 500, 500, 500 + hole),
                           (500 + hole, 500, 2000, 500 + hole), (0, 500 + hole, 2000, 2000)]}
    assert boxes(masksFor(techFile, ring(500)).shapes[(202, 0)]) == [(0, 0, 2000, 2000)]
    kept = gdstk.boolean([gdstk.rectangle((0, 0), (2000, 2000))],
                         masksFor(techFile, ring(1200)).shapes[(202, 0)], "not")
    assert boxes(kept) == [(500, 500, 1700, 1700)]


def test_labels_become_texts_and_pin_boxes(techFile):
    result = masksFor(techFile, {"metal1": [(0, 0, 500, 100)]}, labels=[
        ("metal1", (0, 0, 500, 100), "VSS", True, 0),
        ("metal1", (145, -85, 315, 80), "sig", False, 25.0),
        ("nwell", (0, 0, 10, 10), "lost", False, 0)])
    assert boxes(result.shapes[(68, 16)]) == [(0, 0, 500, 100)]
    assert (68, 5, "VSS", 250, 50, 0) in result.texts
    assert (68, 5, "sig", 230, -2, 25.0) in result.texts  # centers drop the half
    assert len(result.texts) == 2
    assert result.notes["label on a layer with no mask layer for text: left out"] == 1


def test_a_layout_and_the_cells_it_places(techFile, tmp_path):
    mag(tmp_path, "child", "<< metal1 >>\nrect 0 0 20 10\n<< labels >>\n"
                           "flabel metal1 0 0 20 10 0 FreeSans 80 0 0 0 pin\nport 1 nsew\n")
    top = mag(tmp_path, "top", """<< metal1 >>
rect 0 0 100 20
tri 100 0 120 20 sw
use child  c0
transform 1 0 200 0 1 0
use child  c1
transform 0 -1 400 1 0 40
array 0 2 60 0 1 80
use gone  g0
transform 1 0 0 0 1 0
""")
    library, report = impmag.library([top], techFile)
    cells = {cell.name: cell for cell in library.cells}
    assert sorted(cells) == ["child", "top"] and report.missing == {"gone": 1}
    assert len(cells["top"].references) == 1 + 3 * 2
    child = cells["child"]
    assert sorted((p.layer, p.datatype) for p in child.polygons) == [(68, 16), (68, 20)]
    label = child.labels[0]
    assert (label.text, label.layer, label.texttype) == ("pin", 68, 5)
    assert label.origin == pytest.approx((0.05, 0.025)) and label.magnification == pytest.approx(0.05)
    # the slanted piece keeps its square corner at the lower left
    merged = gdstk.boolean(cells["top"].polygons, [], "or")
    assert sum(p.area() for p in merged) == pytest.approx(0.5 * 0.1 + 0.1 * 0.1 / 2)
    assert gdstk.inside([(0.51, 0.01)], merged)[0] and not gdstk.inside([(0.59, 0.09)], merged)[0]
    rotated = [r for r in cells["top"].references if abs(r.rotation) > 1][0]
    assert rotated.origin[0] == pytest.approx(2.0) and not rotated.x_reflection
    lines = report.lines()
    assert lines[0] == "2 cell(s) read"
    assert any("placed cell not found: gone" in line for line in lines)


def test_the_technology_file_is_looked_for_by_name(techFile, tmp_path, monkeypatch):
    kit = tmp_path / "kits" / "demo" / "libs.tech" / "magic"
    kit.mkdir(parents=True)
    (kit / "demo.tech").write_text(TECH.replace("include demo-out", ""))
    monkeypatch.setenv("PDK_ROOT", str(tmp_path / "kits"))
    assert mtech.findTech("demo") == kit / "demo.tech"
    assert mtech.findTech("other") is None
    lone = tmp_path / "elsewhere"
    lone.mkdir()
    path = mag(lone, "x", "<< metal1 >>\nrect 0 0 1 1\n").with_suffix(".mag")
    path.write_text(path.read_text().replace("tech demo", "tech nowhere"))
    with pytest.raises(FileNotFoundError):
        impmag.library([path])


# ---------------------------------------------------------------------------
# writing

IN = """
cifinput
style plain
 scalefactor 10 nanometers
 gridlimit 5
 calma NWELL 64 20
 calma DIFF 65 20
 calma POLY 66 20
 calma CONT 66 44
 calma MET1 68 20
 calma MET1TXT 68 5
 calma MET1PIN 68 16
 calma VIA1 68 44
 calma MET2 69 20
 calma TAPIMP 94 20
 calma OUTLINE 235 4
 calma UNUSED 81 *
 ignore UNUSED
 layer nwell NWELL
 templayer gates POLY
	and DIFF
 layer nfet gates
 layer ndiff DIFF
	and-not POLY
 templayer cuts CONT
	and DIFF
 layer ndc cuts
	grow 55
 layer metal1 MET1,MET1TXT,MET1PIN
	labels MET1
	labels MET1PIN port
	labels MET1TXT text
 layer via1 VIA1
	grow 55
 layer metal2 MET2
 templayer edge OUTLINE
	boundary
end
"""


@pytest.fixture
def bothWays(techFile):
    with (techFile.parent / "demo-out.tech").open("a") as file:
        file.write(IN)
    return techFile


def test_masks_are_turned_back_into_drawn_layers(bothWays):
    tech = mtech.readTech(bothWays)
    shapes = {(65, 20): [gdstk.rectangle((0, 0), (1000, 400))],
              (66, 20): [gdstk.rectangle((450, -100), (550, 500))],
              (66, 44): [gdstk.rectangle((100, 100), (250, 250))],
              (68, 20): [gdstk.rectangle((0, 0), (400, 400))],
              (68, 16): [gdstk.rectangle((0, 0), (400, 400)), gdstk.rectangle((50, 50), (150, 150))],
              (235, 4): [gdstk.rectangle((0, 0), (1000, 400))],
              (99, 0): [gdstk.rectangle((0, 0), (10, 10))]}
    texts = [(68, 5, "A", 200, 200, 0), (68, 5, "A", 100, 100, 50.0), (68, 5, "note", 390, 390, 0)]
    result = mtech.drawn(tech, tech.inputStyle(), shapes, texts)
    assert boxes(result.paint["nfet"]) == [(450, 0, 550, 400)]
    # the contact replaces the diffusion under it and keeps the metal over it
    assert boxes(result.paint["ndc"]) == [(45, 45, 305, 305)]
    assert not gdstk.boolean(result.paint["ndiff"], result.paint["ndc"], "and")
    assert not gdstk.boolean(result.paint["metal1"], result.paint["ndc"], "and")
    assert sum(p.area() for p in result.paint["metal1"]) == 400 * 400 - 260 * 260
    assert result.boundary == (0, 0, 1000, 400)
    # each text takes the pin shape centered on it; a text on no pin is a plain label
    assert ("metal1", (0, 0, 400, 400), "A", True, 0) in result.labels
    assert ("metal1", (50, 50, 150, 150), "A", True, 50.0) in result.labels
    assert ("metal1", (390, 390, 390, 390), "note", False, 0) in result.labels
    assert result.notes["mask layer the technology does not read: 99/0"] == 1


def test_contacts_between_different_planes_stack(bothWays):
    tech = mtech.readTech(bothWays)
    assert tech.painted("ndiff", "ndc") == "ndc" and tech.painted("ndc", "metal1") == "ndc"
    assert tech.painted("ndc", "via1") == ""  # both stay
    assert tech.painted("poly" if "poly" in tech.types else "ndiff", "nfet") == "nfet"


def test_a_written_layout_reads_back_the_same(bothWays, tmp_path):
    import revoedaEditor.fileio.exportMag as expmag

    library = gdstk.Library(unit=1e-6, precision=1e-9)
    child = library.new_cell("child")
    child.add(gdstk.rectangle((0, 0), (0.4, 0.4), layer=68, datatype=20),
              gdstk.rectangle((0, 0), (0.4, 0.4), layer=68, datatype=16),
              gdstk.Label("pin", (0.2, 0.2), layer=68, texttype=5, magnification=0.05))
    top = library.new_cell("top")
    top.add(gdstk.rectangle((0, 0), (1.0, 0.4), layer=65, datatype=20),
            gdstk.rectangle((0.45, -0.1), (0.55, 0.5), layer=66, datatype=20),
            gdstk.rectangle((0, 0), (1.0, 0.4), layer=235, datatype=4),
            gdstk.rectangle((-0.5, -0.5), (1.5, 0.9), layer=94, datatype=20),
            gdstk.Reference(child, (2.0, 0.0)),
            gdstk.Reference(child, (3.0, 1.0), rotation=1.5707963267948966),
            gdstk.Reference(child, (4.0, 0.0), x_reflection=True))
    out = tmp_path / "written"
    report = expmag.write(library, out, bothWays)
    assert sorted(path.name for path in report.files) == ["child.mag", "top.mag"]
    text = (out / "top.mag").read_text()
    assert "<< nfet >>\nrect 90 0 110 80\n" in text
    assert "use child  child_0\ntimestamp 0\ntransform 1 0 400 0 1 0\nbox 0 0 80 80\n" in text
    assert "transform 0 -1 600 1 0 200\n" in text and "transform 1 0 800 0 -1 0\n" in text
    assert "string FIXED_BBOX 0 0 200 80\n" in text
    # the implant is wider than the rules would make it: the extra is kept as a hint
    assert "string MASKHINTS_TAPIMP -100 -100 300 180\n" in text
    pin = (out / "child.mag").read_text()
    assert "flabel metal1 s 0 0 80 80 0 FreeSans 80 0 0 0 pin\nport 1 nsew\n" in pin

    again, _report = impmag.library([out / "top.mag"], bothWays)
    cells = {cell.name: cell for cell in again.cells}

    def layers(cell):
        found = {}
        for polygon in cell.get_polygons():
            found.setdefault((polygon.layer, polygon.datatype), []).append(polygon)
        return found

    before, after = layers(top), layers(cells["top"])
    for key in ((65, 20), (68, 20), (68, 16), (235, 4), (94, 20)):
        assert not gdstk.boolean(before[key], after[key], "xor", precision=1e-4), key
    assert len(cells["top"].references) == 3
    label = cells["child"].labels[0]
    assert (label.text, label.layer, label.texttype) == ("pin", 68, 5)
    assert label.magnification == pytest.approx(0.05)
