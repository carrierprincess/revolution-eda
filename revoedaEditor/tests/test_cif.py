"""CIF: reading a file into a layout and writing a layout back, with layer
names tied to mask layers by a small made-up technology file."""

import math

import gdstk
import pytest

import revoedaEditor.fileio.cif as cif

TECH = """
tech
  format 35
  demo
end
planes
  metal1,m1
  metal2,m2
end
types
  metal1 metal1,m1
  metal2 metal2,m2
end
cifoutput
style plain
 scalefactor 10 nanometers
 layer MET1 m1
	calma 68 20
 layer MET1TXT
	labels m1
	calma 68 5
 layer MET2 m2
	calma 69 20
end
cifinput
style plain
 scalefactor 10 nanometers
 calma MET1 68 20
 calma MET1TXT 68 5
 calma OLDM2 69 20
 layer m1 MET1
	labels MET1TXT
 layer m2 OLDM2
end
"""

FILE = """
( a comment (with another inside) );
DS 2 1 20;
9 leaf;
L MET1;
    B 400 200 200 100;
    P 0 0 200 0 0 200;
94 out 200 100 MET1TXT;
94 nowhere 0 0;
DF;
DS 1 1 2;
9 top;
L OLDM2;
    B 40 20 20,10;
    W 20 0 100 100 100;
L NOSUCH;
    B 10 10 5 5;
91 first;
C 2 T 1000 0;
91 turned;
C 2 R 0 1 T 0 500;
C 2 MX R -1 0 T 0 -500;
DF;
C 1;
End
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


def test_layer_names_come_from_the_technology(techFile):
    tech = cif.mtech.readTech(techFile)
    numbers = cif.layerNumbers(tech)
    # the reading rules are asked first, then the writing rules
    assert numbers["MET1"] == (68, 20) and numbers["OLDM2"] == (69, 20) and numbers["MET2"] == (69, 20)
    assert cif.layerNames(tech) == {(68, 20): "MET1", (68, 5): "MET1TXT", (69, 20): "MET2"}


def test_file_is_read(techFile):
    library, report = cif.read(FILE, techFile)
    cells = {cell.name: cell for cell in library.cells}
    assert [cell.name for cell in library.cells] == ["top", "leaf"]  # in the order of their numbers
    leaf, top = cells["leaf"], cells["top"]
    # lengths are hundredths of a micron times the cell's own scale: 1/20 here
    assert boxes(p for p in leaf.polygons if len(p.points) == 4) == [(0, 0, 200, 100)]
    assert [len(p.points) for p in leaf.polygons] == [4, 3]
    assert [(label.text, label.layer, label.texttype) for label in leaf.labels] == [("out", 68, 5)]
    assert report.notes["text on no layer, or on one the technology does not have: left out"] == 1
    assert report.notes["layer the technology does not have: NOSUCH"] == 1
    # the other cell's scale is 1/2: a box, and a wire that runs half its width past its ends
    assert boxes(top.polygons) == [(-50, 450, 550, 550), (0, 0, 200, 100)]
    assert {(p.layer, p.datatype) for p in top.polygons} == {(69, 20)}
    placed = sorted((ref.get_gds_property(61) or "", round(ref.origin[0] * 1000),
                     round(ref.origin[1] * 1000), round(math.degrees(ref.rotation)) % 360,
                     ref.x_reflection) for ref in top.references)
    assert [(name.rstrip("\x00 "), *rest) for name, *rest in placed] == [
        ("", 0, -2500, 0, True),  # mirrored left to right and turned half round: flipped top to bottom
        ("first", 5000, 0, 0, False), ("turned", 0, 2500, 90, False)]


def test_layout_is_written_and_reads_back_the_same(techFile):
    library, _report = cif.read(FILE, techFile)
    text, report = cif.write(library, techFile)
    assert report.cells == ["top", "leaf"] and not report.notes
    assert "DS 2 1 20;\n9 leaf;\nL MET1;\n    B 400 200 200 100;\n    P 0 0 200 0 0 200;\n" in text
    assert "94 out 200 100 MET1TXT;\n" in text
    assert "L MET2;\n" in text  # written under the name the writing rules give the layer
    assert "91 first;\nC 2 T 10000 0;\n" in text and "91 turned;\nC 2 R 0 1 T 0 5000;\n" in text
    assert "C 2 MY T 0 -5000;\n" in text
    assert text.endswith("C 1;\nEnd\n")
    # the technology reads MET2 as well as it writes it, so the file reads back
    again, _report = cif.read(text, techFile)
    before = {cell.name: cell for cell in library.cells}
    after = {cell.name: cell for cell in again.cells}
    for name in ("leaf", "top"):
        for key in ((68, 20), (69, 20)):
            a = [p for p in before[name].get_polygons() if (p.layer, p.datatype) == key]
            b = [p for p in after[name].get_polygons() if (p.layer, p.datatype) == key]
            assert not gdstk.boolean(a, b, "xor", precision=1e-4), (name, key)


def test_a_box_with_no_whole_middle_is_written_as_a_polygon(techFile):
    library = gdstk.Library(unit=1e-6, precision=1e-9)
    cell = library.new_cell("odd")
    cell.add(gdstk.rectangle((0, 0), (0.0005, 0.001), layer=68, datatype=20),
             gdstk.rectangle((0, 0), (0.1, 0.1), layer=99, datatype=0))
    text, report = cif.write(library, techFile, names={"odd": "renamed"})
    assert "9 renamed;" in text and "    P 0 0 1 0 1 2 0 2;" in text
    assert report.notes["layer the technology has no CIF name for: 99/0"] == 1
