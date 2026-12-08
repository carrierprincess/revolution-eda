"""Density fill: sized from a kit's own rules, and clean by those rules."""

import io
import json
from pathlib import Path

import gdstk
import numpy as np
import pytest

import revoedaEditor.checks.commandLine as commandLine
import revoedaEditor.common.drcEngine as drc
import revoedaEditor.common.fillEngine as fillEngine

KIT = Path(__file__).resolve().parents[2] / "sky130_pdk"

# a small kit: one metal, 10 um density windows stepped by 5 um
TABLE = {
    "name": "test",
    "layers": {"m": "m.drawing", "pd_m": ["m.drawing", "m.fill"]},
    "derived": [],
    "checks": [
        {"rule": "m.w", "kind": "width", "text": "width", "value": 0.1, "layer": "m"},
        {"rule": "m.s", "kind": "space", "text": "space", "value": 0.1, "layer": "m"},
        {"rule": "m.a", "kind": "area", "text": "area", "value": 0.05, "layer": "m"},
        {"rule": "pd.m", "kind": "density", "text": "least", "layer": "pd_m",
         "window": 10, "step": 5, "min": 0.3},
        {"rule": "pd.m", "kind": "density", "text": "most", "layer": "pd_m",
         "window": 10, "step": 5, "max": 0.6},
    ],
}


def box(x0, y0, x1, y1):
    return gdstk.rectangle((x0 * 1000.0, y0 * 1000.0), (x1 * 1000.0, y1 * 1000.0))


def frame(size):
    """Thin wires around a square, so the layout has an extent and little metal."""
    return [box(0, 0, size, 0.2), box(0, size - 0.2, size, size),
            box(0, 0, 0.2, size), box(size - 0.2, 0, size, size)]


def filled(shapes, results):
    after = dict(shapes)
    after["m.fill"] = [gdstk.rectangle((x0, y0), (x1, y1))
                       for result in results for x0, y0, x1, y1 in result.squares]
    return after


def test_the_layers_and_sizes_come_from_the_rule_table():
    (layer,) = fillEngine.fillLayers(TABLE)
    assert (layer.name, layer.drawn, layer.fillKey) == ("pd_m", ["m.drawing"], "m.fill")
    assert (layer.width, layer.space, layer.area) == (100.0, 100.0, 50000.0)
    assert (layer.window, layer.step, layer.low, layer.high) == (10000.0, 5000.0, 0.3, 0.6)
    assert layer.low < layer.target < layer.high


def test_a_table_without_density_rules_has_nothing_to_fill():
    bare = dict(TABLE, checks=[c for c in TABLE["checks"] if c["kind"] != "density"])
    assert fillEngine.fillLayers(bare) == []
    assert fillEngine.fill(bare, {"m.drawing": frame(40)}) == []


def test_an_empty_layout_is_filled_clean_by_the_kits_own_rules():
    shapes = {"m.drawing": frame(40)}
    before, _ = drc.runTable(TABLE, shapes)
    assert {v.rule for v in before} == {"pd.m"}
    (result,) = fillEngine.fill(TABLE, shapes)
    assert result.squares and result.short == 0 and result.over == 0
    after, checked = drc.runTable(TABLE, filled(shapes, [result]))
    assert set(checked) == {"m.w", "m.s", "m.a", "pd.m"}
    assert after == []


def test_fill_keeps_its_distance_from_what_is_drawn_and_from_the_edge():
    wire = box(10, 19.9, 30, 20.1)
    shapes = {"m.drawing": frame(40) + [wire]}
    (result,) = fillEngine.fill(TABLE, shapes)
    squares = np.array(result.squares)
    assert result.keepAway == 300.0  # three times the least space
    assert squares[:, 0].min() >= 200.0 + result.keepAway - 1e-6
    assert squares[:, 2].max() <= 40000.0 - 200.0 - result.keepAway + 1e-6
    # no square comes nearer the wire than the keep-away distance
    dx = np.maximum(np.maximum(10000.0 - squares[:, 2], squares[:, 0] - 30000.0), 0.0)
    dy = np.maximum(np.maximum(19900.0 - squares[:, 3], squares[:, 1] - 20100.0), 0.0)
    assert np.hypot(dx, dy).min() >= result.keepAway - 1e-6


def test_fill_is_held_back_beside_a_large_solid_area():
    # a solid block: filling everything else to the target would put the
    # windows that take in part of the block over the most allowed
    shapes = {"m.drawing": frame(40) + [box(10, 10, 20, 20)]}
    # squares small against the 5 um cells, as they are against a real kit's
    (result,) = fillEngine.fill(TABLE, shapes, tile=250.0, gap=100.0)
    # the block is one whole window of solid metal: that window alone stays over
    assert result.over == 1 and result.short == 0
    found, _ = drc.runTable(TABLE, filled(shapes, [result]), only={"pd.m"})
    assert len(found) == 1 and found[0].value > 0.99


def test_what_is_dense_enough_gets_no_fill():
    stripes = [box(0, y, 40, y + 0.5) for y in np.arange(0.0, 40.0, 1.0)]
    (result,) = fillEngine.fill(TABLE, {"m.drawing": stripes})
    assert result.squares == [] and result.before[0] == pytest.approx(0.5)


def test_sizes_can_be_given_and_are_put_on_the_grid():
    (result,) = fillEngine.fill(TABLE, {"m.drawing": frame(40)}, tile=2001.0, gap=500.0,
                                keepAway=1000.0)
    assert (result.tile, result.pitch, result.keepAway) == (2005.0, 2505.0, 1000.0)
    x0, y0, x1, y1 = result.squares[0]
    assert (x1 - x0, y1 - y0) == (2005.0, 2005.0)


def test_planned_fill_takes_windows_over_the_limit_back_down():
    (layer,) = fillEngine.fillLayers(TABLE)
    drawn = np.zeros((6, 6))
    drawn[2:4, 2:4] = 1.0
    extra = fillEngine.planned(drawn, layer, span=2)
    seen = fillEngine._windows(drawn + extra, 2)
    solid = np.zeros_like(seen, dtype=bool)
    solid[2, 2] = True  # the window that is all block: nothing to be done about it
    assert seen[~solid].max() <= layer.high + 1e-9
    assert seen.min() >= layer.low - 1e-9
    assert extra[0, 0] == pytest.approx(layer.target)  # far from the block: the full target
    assert extra[1, 2] < extra[0, 0]  # beside it: held back
    assert extra.min() >= 0.0


def test_the_command_fills_a_layout_into_a_cell_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("REVOEDA_PDK_PATH", str(KIT))
    lib = gdstk.Library(unit=1e-6, precision=1e-9)
    cell = lib.new_cell("pad")
    for x0, y0, x1, y1 in ((0, 0, 60, 1), (0, 59, 60, 60), (0, 0, 1, 60), (59, 0, 60, 60)):
        cell.add(gdstk.rectangle((x0, y0), (x1, y1), layer=68, datatype=20))  # met1 drawing
    source, made, report = tmp_path / "pad.gds", tmp_path / "filled.gds", tmp_path / "fill.json"
    lib.write_gds(str(source))
    out = io.StringIO()
    status = commandLine.main(["fill", str(source), "-o", str(made), "--pdk", str(KIT),
                               "--layer", "pd_met1", "--report", str(report)], out=out)
    assert status == 0, out.getvalue()
    assert "on met1.fill" in out.getvalue() and "every window within" in out.getvalue()
    written = gdstk.read_gds(str(made))
    assert [c.name for c in written.top_level()] == ["pad"]
    fillCell = next(c for c in written.cells if c.name == "pad_fill")
    assert {(p.layer, p.datatype) for p in fillCell.polygons} == {(36, 28)}
    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["withinRules"] is True and saved["layers"][0]["squares"] == len(fillCell.polygons)
    # the kit's own rules on the filled file: fill breaks none of the metal's
    drcOut = io.StringIO()
    assert commandLine.main(["drc", str(made), "--pdk", str(KIT), "--rule", "m1.1",
                             "--rule", "m1.2", "--rule", "m1.6"], out=drcOut) == 0
    # filling twice is refused, not doubled
    assert commandLine.main(["fill", str(made), "-o", str(tmp_path / "again.gds"),
                             "--pdk", str(KIT)], out=io.StringIO()) == 2
    assert commandLine.main(["fill", str(source), "-o", str(made), "--pdk", str(KIT),
                             "--layer", "pd_nothing"], out=io.StringIO()) == 2
