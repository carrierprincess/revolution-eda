# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The same inverter, drawn in each kit's own layers, through the same checks.

Nothing in the rule check or the extraction may depend on one PDK: every kit
here names its layers differently, stacks them differently and writes its
netlists differently, and each must give the same verdicts.
"""

import importlib.util
import json
from pathlib import Path

import gdstk
import pytest

import revoedaEditor.common.drcEngine as drc
import revoedaEditor.common.lvsEngine as lvs

REPO = Path(lvs.__file__).resolve().parents[2]


def rect(x0, y0, x1, y1):
    return gdstk.rectangle((x0, y0), (x1, y1))


# Per kit: where it lives, the drawing sizes in nanometers (gate length L, cut size c, cut
# enclosure e by diffusion and poly, wire enclosure ew, cut-to-gate g, space s, end cap ec,
# well enclosure we, implant enclosure ie), how the abstract shapes map to its layers, and
# how its netlist names the two transistors.
KITS = {
    "ihp": dict(
        path=REPO / "ihp_pdk",
        dims=dict(L=130, c=160, e=70, ew=0, g=110, s=300, ec=180, we=310, ie=180),
        layers=dict(active="Activ.drawing", tap="Activ.drawing", poly="GatPoly.drawing",
                    cut="Cont.drawing", wire="Metal1.drawing", well="NWell.drawing",
                    nimplant=None, pimplant="pSD.drawing", pin="Metal1.pin"),
        netlist="XMN1 Y A VSS VSS sg13_lv_nmos w={wn}u l={l}u ng=1 m=1\n"
                "XMP1 Y A VDD VDD sg13_lv_pmos w={wp}u l={l}u ng=1 m=1\n",
        polyWidthRule="Gat.a"),
    "sky130": dict(
        path=REPO / "sky130_pdk",
        # SKY130 asks for more room around a contact on two opposite sides
        # than on the others: on tap (te), on poly (pe) and in the wire (end)
        dims=dict(L=150, c=170, e=60, ew=0, g=60, s=270, ec=130, we=180, ie=125,
                  te=120, pe=80, end=80, polycut=100),
        layers=dict(active="diff.drawing", tap="tap.drawing", poly="poly.drawing",
                    cut="licon1.drawing", wire="li1.drawing", well="nwell.drawing",
                    nimplant="nsdm.drawing", pimplant="psdm.drawing", pin="li1.pin",
                    polycut="npc.drawing"),
        netlist="XM1 Y A VSS VSS sky130_fd_pr__nfet_01v8 w={wn} l={l}\n"
                "XM2 Y A VDD VDD sky130_fd_pr__pfet_01v8 w={wp} l={l}\n",
        polyWidthRule="poly.1a"),
    "gf180mcu": dict(
        path=REPO / "pdk_stubs" / "gf180mcu_stub",
        dims=dict(L=280, c=220, e=70, ew=5, g=150, s=280, ec=220, we=430, ie=160),
        layers=dict(active="comp.drawing", tap="comp.drawing", poly="poly2.drawing",
                    cut="contact.drawing", wire="metal1.drawing", well="nwell.drawing",
                    nimplant="nplus.drawing", pimplant="pplus.drawing", pin="metal1.label"),
        netlist="XM1 Y A VSS VSS nfet_03v3 W={wn}u L={l}u\n"
                "XM2 Y A VDD VDD pfet_03v3 W={wp}u L={l}u\n",
        polyWidthRule="PL.2"),
}


def inverter(kit, polyWidth=None, bridge=False, gateContact=True):
    """Shapes and pins of an inverter in ``kit``'s layers, and its transistor widths."""
    d, layers = KITS[kit]["dims"], KITS[kit]["layers"]
    L, c, e, ew, g, s, ec, we, ie = (d[k] for k in ("L", "c", "e", "ew", "g", "s", "ec", "we", "ie"))
    shapes: dict = {}

    def add(kind, *box):
        if layers.get(kind) is not None:
            shapes.setdefault(layers[kind], []).append(rect(*box))

    a = g + c + e                       # diffusion on each side of the gate
    gateWidth = polyWidth or L
    right = 2 * a + gateWidth
    wn, wp = 4 * c, 8 * c
    yp = wn + 4 * s + 2 * we            # bottom of the PMOS
    top = yp + wp
    te, pe = d.get("te", e), d.get("pe", e)   # enclosure of a cut by tap, by poly
    end = max(ew, d.get("end", 0))            # wire past the last cut, along the wire
    tapPad, pad = c + 2 * te, c + 2 * pe      # landing pads for one cut
    reach = ec + 3 * s                  # device to tap
    tapLow, tapHigh = -reach - tapPad, top + reach

    add("active", 0, 0, right, wn)
    add("active", 0, yp, right, top)
    add("tap", 0, tapLow, right, tapLow + tapPad)
    add("tap", 0, tapHigh, right, tapHigh + tapPad)
    add("well", -we, yp - we, right + we, tapHigh + tapPad + we)
    add("nimplant", -ie, -ie, right + ie, wn + ie)
    add("pimplant", -ie, yp - ie, right + ie, top + ie)
    add("pimplant", -ie, tapLow - ie, right + ie, tapLow + tapPad + ie)
    add("nimplant", -ie, tapHigh - ie, right + ie, tapHigh + tapPad + ie)

    add("poly", a, -ec, a + gateWidth, top + ec)
    mid = (wn + yp) // 2
    padLeft = -(pad + s)
    add("poly", padLeft, mid - pad // 2, a, mid - pad // 2 + pad)
    gateCut = (padLeft + pe, mid - c // 2, padLeft + pe + c, mid - c // 2 + c)
    if gateContact:
        add("cut", *gateCut)
        if "polycut" in d:
            m = d["polycut"]
            add("polycut", gateCut[0] - m, gateCut[1] - m, gateCut[2] + m, gateCut[3] + m)
    add("wire", gateCut[0] - end, gateCut[1] - ew, gateCut[2] + end, gateCut[3] + ew)

    source, drain = e, a + gateWidth + g
    for y in (e, yp + e, tapLow + te, tapHigh + te):
        add("cut", source, y, source + c, y + c)
    for y in (e, yp + e):
        add("cut", drain, y, drain + c, y + c)
    add("wire", source - ew, tapLow + te - end, source + c + ew, e + c + end)           # VSS
    add("wire", source - ew, yp + e - end, source + c + ew, tapHigh + te + c + end)     # VDD
    add("wire", drain - ew, e - end, drain + c + ew, yp + e + c + end)                  # output
    if bridge:                                                                         # output to VSS
        add("wire", source, e - ew, drain + c, e + c + ew)

    half = c // 2
    pins = [("A", layers["pin"], gateCut[0] + half, mid),
            ("Y", layers["pin"], drain + half, mid),
            ("VSS", layers["pin"], source + half, tapLow + te + half),
            ("VDD", layers["pin"], source + half, tapHigh + te + half)]
    return shapes, pins, wn, wp


def tables(kit):
    rules = KITS[kit]["path"] / "rules"
    return drc.loadRuleTable(rules / "drc_checks.json"), lvs.loadExtractTable(rules / "lvs_extract.json")


def compare(kit, **changes):
    _rules, extract = tables(kit)
    shapes, pins, wn, wp = inverter(kit, **changes)
    layout = lvs.extract(extract, shapes, pins)
    text = KITS[kit]["netlist"].format(wn=wn / 1000, wp=wp / 1000, l=KITS[kit]["dims"]["L"] / 1000)
    schematic = lvs.parseNetlist(text, lvs.tableModels(extract),
                                 float(extract.get("netlist_scale", 1.0)))
    return lvs.compare(layout, schematic), layout


def kitLayerNames(kit):
    path = KITS[kit]["path"] / "layoutLayers.py"
    spec = importlib.util.spec_from_file_location(f"_layers_{kit}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {f"{layer.name}.{layer.purpose}" for layer in module.pdkAllLayers}, module


ALL = sorted(KITS)
STUBS = [kit for kit in ALL if kit != "ihp"]


@pytest.mark.parametrize("kit", ALL)
def test_tables_use_only_layers_the_kit_defines(kit):
    names, _module = kitLayerNames(kit)
    rules, extract = tables(kit)
    for table in (rules, extract):
        for value in table["layers"].values():
            for name in ([value] if isinstance(value, str) else value):
                assert name in names, f"{kit}: {name}"
    for pinLayer in extract["pins"]:
        assert pinLayer in names
    known = set(extract["layers"]) | {row[0] for row in extract["derived"]}
    for conductor in extract["conductors"]:
        assert conductor in known


@pytest.mark.parametrize("kit", ALL)
def test_each_gds_number_belongs_to_one_layer(kit):
    _names, module = kitLayerNames(kit)
    seen: dict = {}
    for layer in module.pdkAllLayers:
        key = (layer.gdsLayer, layer.datatype)
        label = f"{layer.name}.{layer.purpose}"
        assert seen.setdefault(key, label) == label, f"{kit}: {key} is both {seen[key]} and {label}"


@pytest.mark.parametrize("kit", ALL)
def test_inverter_matches_its_schematic(kit):
    result, layout = compare(kit)
    assert result.matched, (kit, result.summary, result.problems)
    assert len(layout.devices) == 2
    assert sorted(result.netPairs) == [("A", "A"), ("VDD", "VDD"), ("VSS", "VSS"), ("Y", "Y")]


@pytest.mark.parametrize("kit", ALL)
def test_extracted_sizes_are_the_drawn_sizes(kit):
    _result, layout = compare(kit)
    d = KITS[kit]["dims"]
    sizes = sorted((round(dev.width, 3), round(dev.length, 3)) for dev in layout.devices)
    assert sizes == [(4 * d["c"] / 1000, d["L"] / 1000), (8 * d["c"] / 1000, d["L"] / 1000)]
    kinds = sorted(dev.model for dev in layout.devices)
    assert "n" in kinds[0] and "p" in kinds[1]


@pytest.mark.parametrize("kit", ALL)
def test_short_and_open_are_caught(kit):
    short, _layout = compare(kit, bridge=True)
    assert not short.matched
    assert any("same net" in p for p in short.problems), (kit, short.problems)
    opened, _layout = compare(kit, gateContact=False)
    assert not opened.matched
    assert "open" in opened.summary, (kit, opened.summary)


@pytest.mark.parametrize("kit", ALL)
def test_wrong_gate_length_is_caught(kit):
    longer = KITS[kit]["dims"]["L"] + 100
    result, _layout = compare(kit, polyWidth=longer)
    assert not result.matched
    assert "sizes differ" in result.summary, (kit, result.summary)


@pytest.mark.parametrize("kit", STUBS)
def test_clean_inverter_passes_the_kit_rules(kit):
    rules, _extract = tables(kit)
    shapes, _pins, _wn, _wp = inverter(kit)
    violations, checked = drc.runTable(rules, shapes)
    assert len(checked) == len({check["rule"] for check in rules["checks"]})
    assert [(v.rule, v.box) for v in violations] == []


@pytest.mark.parametrize("kit", ALL)
def test_narrow_poly_breaks_the_kit_width_rule(kit):
    rules, _extract = tables(kit)
    shapes, _pins, _wn, _wp = inverter(kit, polyWidth=KITS[kit]["dims"]["L"] - 30)
    violations, _checked = drc.runTable(rules, shapes)
    assert KITS[kit]["polyWidthRule"] in {v.rule for v in violations}


@pytest.mark.parametrize("kit", STUBS)
def test_crowded_wires_break_the_kit_space_rule(kit):
    rules, _extract = tables(kit)
    shapes, _pins, _wn, _wp = inverter(kit)
    wire = KITS[kit]["layers"]["wire"]
    box = shapes[wire][-1].bounding_box()
    shapes[wire].append(rect(box[1][0] + 60, box[0][1], box[1][0] + 60 + 400, box[1][1]))
    violations, _checked = drc.runTable(rules, shapes)
    spaceRules = {c["rule"] for c in rules["checks"]
                  if c["kind"] == "space" and rules["layers"].get(c["layer"]) == wire}
    assert spaceRules & {v.rule for v in violations}


def test_netlist_scale_is_what_separates_bare_numbers_from_meters():
    models = {"m": "mos"}
    bare = lvs.parseNetlist("X1 d g s b m w=0.68 l=0.15", models, 1e-6)
    suffixed = lvs.parseNetlist("X1 d g s b m w=0.68u l=0.15u", models)
    assert (round(bare.devices[0].width, 6), round(bare.devices[0].length, 6)) == (0.68, 0.15)
    assert (round(suffixed.devices[0].width, 6), round(suffixed.devices[0].length, 6)) == (0.68, 0.15)


def test_stub_kits_say_what_they_are_and_carry_only_licensed_models():
    for kit in STUBS:
        path = KITS[kit]["path"]
        config = json.loads((path / "config.json").read_text())
        assert ("stub" in config["pdk_name"].lower()) == ("pdk_stubs" in path.parts)
        models = path / "models"
        assert models.exists() == (path / "modelLibSettings.json").exists()
        if models.exists():
            settings = json.loads((path / "modelLibSettings.json").read_text())
            for entry in settings["simulators"]["Ngspice"]["modelLibraries"]:
                library = Path(entry["modelPath"].replace("${PDK_ROOT}", str(path)))
                assert library.is_file()
                assert f".lib {entry['modelSection']}" in library.read_text()
                assert (library.parent / "LICENSE").is_file()
                assert (library.parent / "NOTICE.md").is_file()


def test_fallback_kit_gives_each_layer_its_own_gds_number():
    spec = importlib.util.spec_from_file_location("_layers_default", REPO / "defaultPDK" / "layoutLayers.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    seen: dict = {}
    for layer in module.pdkAllLayers:
        key = (layer.gdsLayer, layer.datatype)
        label = f"{layer.name}.{layer.purpose}"
        assert seen.setdefault(key, label) == label, f"{key} is both {seen[key]} and {label}"


@pytest.mark.parametrize("kit", STUBS)
def test_stub_symbols_netlist_as_models_the_extraction_knows(kit):
    path = KITS[kit]["path"]
    _rules, extract = tables(kit)
    models = lvs.tableModels(extract)
    libraries = [p for p in path.iterdir() if (p / "reveda.lib").exists()]
    assert len(libraries) == 1
    symbols = sorted(libraries[0].glob("*/symbol.json"))
    assert len(symbols) >= 2
    inExample = 0
    for symbol in symbols:
        attrs = {item["nam"]: item["def"] for item in json.loads(symbol.read_text())
                 if item.get("type") == "attr"}
        assert attrs["modelName"] in models
        assert attrs["modelName"].endswith(symbol.parent.name)
        inExample += f" {attrs['modelName']} " in KITS[kit]["netlist"]
        if models[attrs["modelName"]] == "mos":
            assert attrs["pinOrder"] == "D, G, S, B"
    assert inExample == 2


@pytest.mark.parametrize("kit", STUBS)
def test_stub_cells_are_wired_to_their_symbols(kit):
    path = KITS[kit]["path"]
    source = (path / "pcells.py").read_text()
    mapping = json.loads((path / "pcellParameterMap.json").read_text())["mappings"]
    library = next(p for p in path.iterdir() if (p / "reveda.lib").exists())
    for cell in sorted(p for p in library.iterdir() if p.is_dir()):
        reference = json.loads((cell / "pcell.json").read_text())[1]["reference"]
        assert f"class {reference}(" in source
        labels = {item["nam"] for item in json.loads((cell / "symbol.json").read_text())
                  if item.get("type") == "label"}
        assert mapping[cell.name]["length"] == "@l"
        if "fet" in cell.name:
            assert mapping[cell.name]["width"] == "@w"
        assert set(mapping[cell.name].values()) <= labels


def test_stub_cell_modules_register_their_cells_for_the_layout_loader():
    for kit in STUBS:
        path = KITS[kit]["path"]
        spec = importlib.util.spec_from_file_location(f"_cells_{kit}", path / "pcells.py")
        text = (path / "pcells.py").read_text()
        mapped = json.loads((path / "pcellParameterMap.json").read_text())["mappings"]
        registry = text[text.index("\npcells = {"):]
        assert spec is not None
        for cell in mapped:
            assert f'"{cell}": {cell}' in registry
