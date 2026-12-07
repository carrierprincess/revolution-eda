"""SkyWater's SRAM cell, tiled, against the SKY130 rule table."""
import collections
import importlib.util
import math
from pathlib import Path

import gdstk
import pytest

from revoedaEditor.common import drcEngine as drc

KIT = Path(__file__).resolve().parents[2] / "sky130_pdk"
CELL = KIT / "foundry_cells" / "sram" / "sky130_fd_bd_sram__sram_sp_cell_opt1.gds"
WIDTH, HEIGHT = 1.2, 1.58


def layerNames() -> dict:
    spec = importlib.util.spec_from_file_location("sky130LayoutLayers", KIT / "layoutLayers.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = {}
    for layer in module.pdkAllLayers:
        names.setdefault((layer.gdsLayer, layer.datatype), f"{layer.name}.{layer.purpose}")
    return names


@pytest.fixture(scope="module")
def array():
    """Shapes of a 4 x 4 array: odd columns mirrored left-right, odd rows top-bottom."""
    lib = gdstk.read_gds(str(CELL))
    cell = lib.top_level()[0]
    top = lib.new_cell("array")
    for column in range(4):
        for row in range(4):
            mirrorX, mirrorY = column % 2 == 1, row % 2 == 1
            origin = ((column + mirrorX) * WIDTH, (row + mirrorY) * HEIGHT)
            # a left-right mirror is a top-bottom mirror turned half way round
            top.add(gdstk.Reference(cell, origin, rotation=math.pi if mirrorX else 0.0,
                                    x_reflection=mirrorX != mirrorY))
    return drc.shapesFromLibrary(lib, layerNames(), "array")


def interior(violations, margin=300.0):
    """Violations that lie clear of the array's outer edge (nanometers)."""
    right, top = 4 * WIDTH * 1000.0, 4 * HEIGHT * 1000.0
    return [v for v in violations
            if v.box[0] > margin and v.box[1] > margin
            and v.box[2] < right - margin and v.box[3] < top - margin]


def test_the_cell_carries_the_core_marker_and_its_mask_layers(array):
    assert array["areaid.core"]
    assert array["cfom.maskAdd"] and array["cp1m.maskAdd"]
    assert len(array["poly.drawing"]) == 16 * 6


def test_inside_the_array_no_rule_is_broken(array):
    table = drc.loadRuleTable(KIT / "rules" / "drc_checks.json")
    violations, checked = drc.runTable(table, array)
    assert len(checked) > 200
    # the sample holds bit cells only: the well-strap cells that bring the n-taps are not in it
    assert collections.Counter(v.rule for v in interior(violations)) == {"lu.3": 4}


def test_without_the_core_marker_the_periphery_rules_apply(array):
    table = drc.loadRuleTable(KIT / "rules" / "drc_checks.json")
    bare = {name: polys for name, polys in array.items() if name != "areaid.core"}
    rules = {v.rule for v in interior(drc.runTable(table, bare)[0])}
    assert {"poly.2", "difftap.2", "li.3", "licon.5a"} <= rules
