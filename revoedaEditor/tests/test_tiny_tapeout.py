"""A Tiny Tapeout tile on SKY130: the frame, the project files and the checks."""
import importlib.util
from pathlib import Path

import gdstk
import pytest

import revoedaEditor.backend.tinyTapeout as tt
from revoedaEditor.common import drcEngine as drc

KIT = Path(__file__).resolve().parents[2] / "sky130_pdk"
MET4, VIA3, MET5 = (71, 20), (70, 44), (72, 20)


@pytest.fixture(scope="module")
def rules():
    return tt.tileRules(KIT)


def layerNames() -> dict:
    spec = importlib.util.spec_from_file_location("sky130LayoutLayers", KIT / "layoutLayers.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = {}
    for layer in module.pdkAllLayers:
        names.setdefault((layer.gdsLayer, layer.datatype), f"{layer.name}.{layer.purpose}")
    return names


def written(folder, rules, project, shapes=()):
    """Write a project whose design is a few rectangles; return its problems."""
    template = tt.templateFor(rules, project)
    design = None
    if shapes:
        design = gdstk.Cell("block")
        for (layer, datatype), box in shapes:
            design.add(gdstk.rectangle(box[:2], box[2:], layer=layer, datatype=datatype))
    library = tt.tileLibrary(project, template, rules, design)
    tt.writeSubmission(folder, project, template, rules, library)
    return tt.checkSubmission(folder, project, template, rules)


def wire(rules, project, index=0):
    """A strip of metal 4 running up out of an analog pin."""
    left, _, right, top = tt.templateFor(rules, project).analogPins()[index].box
    return (MET4, (left / 1000, 0.5, right / 1000, top / 1000 + 2.0))


def test_template_gives_the_tile_and_its_pins(rules):
    template = tt.templateFor(rules, tt.Project("tt_um_test"))
    assert (template.width, template.height) == (161000, 225760)
    assert len(template.pins) == 51
    assert template.pins["ua[0]"].box == (151810, 0, 152710, 1000)
    assert template.pins["clk"].direction == "INPUT"
    assert [pin.name for pin in template.analogPins()] == [f"ua[{i}]" for i in range(8)]
    wide = tt.templateFor(rules, tt.Project("tt_um_test", tiles="2x2", usesVapwr=True))
    assert (wide.width, wide.height) == (319240, 225760)


def test_an_empty_tile_is_a_whole_project(tmp_path, rules):
    project = tt.Project("tt_um_test", title="Empty", author="Someone")
    assert written(tmp_path, rules, project) == []
    for name in ("gds/tt_um_test.gds", "lef/tt_um_test.lef", "src/project.v", "info.yaml",
                 "docs/info.md", ".github/workflows/gds.yaml"):
        assert (tmp_path / name).is_file(), name
    lef = (tmp_path / "lef" / "tt_um_test.lef").read_text()
    assert "MACRO tt_um_test" in lef and "SIZE 161.000 BY 225.760 ;" in lef
    assert "PIN VGND\n    DIRECTION INOUT ;\n    USE GROUND ;" in lef
    assert "PIN VDPWR\n    DIRECTION INOUT ;\n    USE POWER ;" in lef
    assert "RECT 151.810 0.000 152.710 1.000 ;" in lef
    assert "module tt_um_test (" in (tmp_path / "src" / "project.v").read_text()
    info = (tmp_path / "info.yaml").read_text()
    assert 'top_module:  "tt_um_test"' in info and "analog_pins: 0" in info


def test_the_frame_passes_the_rule_table_and_ties_unused_outputs_low(rules):
    project = tt.Project("tt_um_test", pinout={"uo[0]": "Something"})
    template = tt.templateFor(rules, project)
    unused = {pin.name for pin in tt.unusedOutputs(project, template)}
    assert len(unused) == 23 and "uo_out[0]" not in unused and "uio_oe[0]" in unused
    table = drc.loadRuleTable(KIT / "rules" / "drc_checks.json")
    shapes = drc.shapesFromLibrary(tt.tileLibrary(project, template, rules), layerNames(),
                                   project.top)
    violations, _ = drc.runTable(table, shapes)
    assert [v.rule for v in violations] == []
    regions = drc.buildRegions(table, shapes)
    find = drc.Nets.of(table, regions).groups()

    def net(pin):
        x = (template.pins[pin].box[0] + template.pins[pin].box[2]) / 2
        y = (template.pins[pin].box[1] + template.pins[pin].box[3]) / 2
        return next(find(("met4", i)) for i, poly in enumerate(regions["met4"].polys)
                    if poly.contain((x, y)))

    ground = tt.stripeBox(project.stripes[1], template, rules)
    low = next(find(("met4", i)) for i, poly in enumerate(regions["met4"].polys)
               if poly.contain(((ground[0] + 1) * 1000, 100000)))
    assert net("uo_out[1]") == low and net("uio_oe[0]") == low
    assert net("uo_out[0]") != low and net("ui_in[0]") != low and net("clk") != low


def test_analog_pins_must_match_what_is_asked_for(tmp_path, rules):
    asked = tt.Project("tt_um_test", analogPins=1, pinout={"ua[0]": "Output"})
    assert written(tmp_path / "a", rules, asked, [wire(rules, asked)]) == []
    assert any("ua[0] is asked for" in p for p in written(tmp_path / "b", rules, asked))
    silent = tt.Project("tt_um_test")
    assert any("ua[0] is wired but only 0" in p
               for p in written(tmp_path / "c", rules, silent, [wire(rules, silent)]))
    unnamed = tt.Project("tt_um_test", analogPins=1)
    assert any("no description" in p
               for p in written(tmp_path / "d", rules, unnamed, [wire(rules, unnamed)]))


def test_layout_mistakes_are_named(tmp_path, rules):
    project = tt.Project("tt_um_test")
    assert any("met5.drawing" in p for p in written(
        tmp_path / "a", rules, project, [(MET5, (20.0, 20.0, 24.0, 24.0))]))
    assert any("outside" in p for p in written(
        tmp_path / "b", rules, project, [(MET4, (-1.0, 20.0, 3.0, 24.0))]))
    assert any("tt_um_" in p for p in written(tmp_path / "c", rules, tt.Project("ring")))
    thin = tt.Project("tt_um_test", stripes=[tt.Stripe("VDPWR", 1.0, 1.0), tt.Stripe("VGND", 4.0)])
    assert any("narrower" in p for p in written(tmp_path / "d", rules, thin))
    assert any("no VGND stripe" in p for p in written(
        tmp_path / "e", rules, tt.Project("tt_um_test", stripes=[tt.Stripe("VDPWR", 1.0)])))


def test_the_second_supply_needs_its_own_template_stripe_and_port(tmp_path, rules):
    project = tt.Project("tt_um_test", usesVapwr=True, analogPins=1, pinout={"ua[0]": "In"},
                         stripes=[tt.Stripe("VDPWR", 1.0), tt.Stripe("VGND", 4.0)])
    assert project.templateKey() == "1x2_3v3"
    problems = written(tmp_path / "a", rules, project, [wire(rules, project)])
    assert problems == ["There is no VAPWR stripe."]
    project.stripes.append(tt.Stripe("VAPWR", 7.0))
    assert written(tmp_path / "b", rules, project, [wire(rules, project)]) == []
    module = (tmp_path / "b" / "src" / "project.v").read_text()
    assert "\n    input  wire       VAPWR," in module
    assert "PIN VAPWR" in (tmp_path / "b" / "lef" / "tt_um_test.lef").read_text()
    assert "uses_vapwr: true" in (tmp_path / "b" / "info.yaml").read_text()
