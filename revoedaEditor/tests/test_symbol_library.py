"""The symbols the kits ship and the ones the app generates."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = sorted(path for path in ROOT.glob("**/symbol.json")
                 if not {"build", "dist", ".git"} & set(path.relative_to(ROOT).parts))


def _records(path):
    return [item for item in json.loads(path.read_text()) if isinstance(item, dict)]


def test_every_shipped_pin_has_a_direction_and_type_the_app_knows():
    import revoedaEditor.common.shapes as shp

    assert len(SHIPPED) > 60
    for path in SHIPPED:
        for item in _records(path):
            if item.get("type") == "pin":
                where = f"{path.parent.name}:{item['nam']}"
                assert item["pd"] in shp.symbolPin.pinDirs, where
                assert item["pt"] in shp.symbolPin.pinTypes, where


def test_body_and_substrate_pins_are_plain_connections():
    # nothing drives a transistor's body or a resistor's well through its symbol
    checked = 0
    for path in SHIPPED:
        name = path.parent.name
        if not any(word in name for word in ("fet", "mos", "res_", "npn")):
            continue
        for item in _records(path):
            if item.get("type") != "pin":
                continue
            body = item["nam"] == "B" and "npn" not in name
            substrate = item["nam"] in ("S", "T") and "npn" in name
            if body or substrate:
                assert item["pd"] == "Inout", f"{name}:{item['nam']}"
                checked += 1
            if item["nam"] == "G":
                assert item["pd"] == "Input", name
    assert checked >= 30


def test_resistor_symbols_draw_a_line_to_the_body_pin():
    cells = sorted(ROOT.glob("sky130_pdk/sky130_fd_pr/res_*/symbol.json"))
    assert len(cells) == 10
    for path in cells:
        items = _records(path)
        (body,) = [item["st"] for item in items if item.get("type") == "pin" and item["nam"] == "B"]
        ends = [point for item in items if item.get("type") == "line"
                for point in (item["st"], item["end"])]
        assert body in ends, path.parent.name


def test_kit_symbol_text_is_one_size_and_clear_of_the_drawing():
    for path in sorted(ROOT.glob("sky130_pdk/sky130_fd_pr/*/symbol.json")):
        items = _records(path)
        labels = [item for item in items if item.get("type") == "label" and item["vis"]]
        assert {item["ht"] for item in labels if item["nam"] != "@instName"} == {12}, path.parent.name
        spots = [tuple(item["loc"]) for item in labels]
        assert len(spots) == len(set(spots)), path.parent.name
        # no two lines of text closer than a line's height in one column
        for a in labels:
            for b in labels:
                if a is not b and a["loc"][0] == b["loc"][0]:
                    assert abs(a["loc"][1] - b["loc"][1]) >= 20, (path.parent.name, a["nam"], b["nam"])


def test_input_and_output_pins_both_point_the_way_the_signal_goes(qapp_or_none=None):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication
    import revoedaEditor.common.shapes as shp

    QApplication.instance() or QApplication([])
    for direction in ("Input", "Output"):
        pin = shp.schematicPin(QPoint(0, 0), "P", direction, "Signal")
        xs = [point.x() for point in pin.pinPolygon]
        tips = [point for point in pin.pinPolygon if point.y() == 0]
        assert len(tips) == 1 and tips[0].x() == max(xs), direction


def test_generated_box_symbol_keeps_supply_names_apart():
    import revoedaEditor.backend.standardCells as sc

    pins = [sc.Pin("CLK", "Input"), sc.Pin("D", "Input"), sc.Pin("Q", "Output"),
            sc.Pin("VPB", "Inout", "Power"), sc.Pin("VPWR", "Inout", "Power"),
            sc.Pin("VGND", "Inout", "Ground"), sc.Pin("VNB", "Inout", "Ground")]
    items = sc.symbolItems("dff", "dff", pins, "dff.spice")
    at = {item["nam"]: item["st"] for item in items if item.get("type") == "pin"}
    assert abs(at["VPB"][0] - at["VPWR"][0]) >= 40 and abs(at["VGND"][0] - at["VNB"][0]) >= 40
    assert all(x % 10 == 0 and y % 10 == 0 for x, y in at.values())
    box = [item for item in items if item.get("type") == "line"][:4]
    right = max(max(item["st"][0], item["end"][0]) for item in box)
    for name in ("@instName", "@cellName"):
        (label,) = [item for item in items if item.get("type") == "label" and item["nam"] == name]
        assert label["st"][0] > right


def test_closing_a_window_leaves_an_unchanged_file_alone(tmp_path):
    from revoedaEditor.gui.editorWindow import editorWindow

    file = tmp_path / "symbol.json"
    original = '[\n{"viewType": "symbol"},\n{"type": "line", "st": [0, 0], "end": [10, 0]}\n]'
    file.write_text(original)
    records = [{"viewType": "symbol"}, {"type": "line", "st": [0.0, 0.0], "end": [10.0, 0.0]}]

    def save(path, markClean=True):
        Path(path).write_text(json.dumps(records, indent=4))

    assert editorWindow.saveIfChanged(save, file) is False
    assert file.read_text() == original and sorted(p.name for p in tmp_path.iterdir()) == ["symbol.json"]
    records.append({"type": "line", "st": [0, 0], "end": [0, 10]})
    assert editorWindow.saveIfChanged(save, file) is True
    assert json.loads(file.read_text()) == records
    assert sorted(p.name for p in tmp_path.iterdir()) == ["symbol.json"]
