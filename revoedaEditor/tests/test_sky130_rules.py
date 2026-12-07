"""SKY130 rules that no cell of the kit exercises, run on small drawn cases.

Each case draws the least that makes one rule apply, once breaking it and
once keeping it, against the kit's own rule table.
"""
from pathlib import Path

import gdstk
import pytest

from revoedaEditor.common import drcEngine as drc

TABLE = Path(__file__).resolve().parents[2] / "sky130_pdk" / "rules" / "drc_checks.json"


@pytest.fixture(scope="module")
def table():
    return drc.loadRuleTable(TABLE)


def rect(x0, y0, x1, y1):
    return gdstk.rectangle((x0, y0), (x1, y1))


def found(table, shapes, rule):
    return [v for v in drc.runTable(table, shapes, {rule})[0]]


def contact(x, y):
    """A licon with local interconnect over it, lower left at (x, y)."""
    return rect(x, y, x + 170, y + 170), rect(x - 80, y - 80, x + 250, y + 250)


def hvDrain():
    """A 1 um square of n+ diffusion marked as a high-voltage drain."""
    return {"diff.drawing": [rect(0, 0, 1000, 1000)], "diff.hv": [rect(-100, -100, 1100, 1100)]}


@pytest.mark.parametrize("gap, count", [(200, 1), (300, 0)])
def test_high_voltage_drain_keeps_its_distance_from_other_diffusion(table, gap, count):
    shapes = hvDrain()
    shapes["diff.drawing"].append(rect(1000 + gap, 0, 2000 + gap, 1000))
    assert len(found(table, shapes, "hv.diff.1a")) == count


@pytest.mark.parametrize("gap, count", [(200, 1), (300, 0)])
def test_two_high_voltage_drains_keep_their_distance(table, gap, count):
    shapes = hvDrain()
    shapes["diff.drawing"].append(rect(1000 + gap, 0, 2000 + gap, 1000))
    shapes["diff.hv"] = [rect(-100, -100, 2100 + gap, 1100)]
    assert len(found(table, shapes, "hv.diff.1a")) == count


@pytest.mark.parametrize("gap, count", [(400, 1), (550, 0)])
def test_high_voltage_n_drain_keeps_its_distance_from_nwell(table, gap, count):
    shapes = hvDrain()
    shapes["nwell.drawing"] = [rect(1000 + gap, 0, 3000 + gap, 1000)]
    assert len(found(table, shapes, "hv.diff.3a")) == count


def wiredToDrain(shapes, x, y, layer="diff.drawing"):
    """Join a second shape at (x, y) to the drain with local interconnect."""
    cutA, _ = contact(400, 400)
    cutB, _ = contact(x, y)
    shapes["licon1.drawing"] = [cutA, cutB]
    shapes["li1.drawing"] = [rect(320, 320, 650, 650), rect(x - 80, y - 80, x + 250, y + 250),
                             rect(320, 320, x + 250, 490) if y == 400 else
                             rect(320, 320, 490, y + 250), rect(320, y - 80, x + 250, y + 250)]
    return shapes


def test_diffusion_on_a_high_voltage_net_needs_the_marker(table):
    shapes = hvDrain()
    shapes["diff.drawing"].append(rect(5000, 0, 6000, 1000))
    wiredToDrain(shapes, 5400, 400)
    assert len(found(table, shapes, "hv.X.1")) == 1
    shapes["diff.hv"].append(rect(4900, -100, 6100, 1100))
    assert found(table, shapes, "hv.X.1") == []


def hvPoly(shapes, polyBox):
    """A poly shape on the drain's net, contacted at its lower left corner."""
    x, y = polyBox[0] + 100, polyBox[1] + 100
    shapes["poly.drawing"] = [rect(*polyBox)]
    return wiredToDrain(shapes, x, y)


@pytest.mark.parametrize("gap, count", [(200, 1), (300, 0)])
def test_high_voltage_poly_keeps_its_distance_from_diffusion(table, gap, count):
    shapes = hvPoly(hvDrain(), (0, 5000, 2000, 5400))
    shapes["diff.drawing"].append(rect(0, 5400 + gap, 2000, 6400 + gap))
    assert len(found(table, shapes, "hv.poly.2")) == count


@pytest.mark.parametrize("gap, count", [(400, 1), (550, 0)])
def test_high_voltage_poly_keeps_its_distance_from_nwell(table, gap, count):
    shapes = hvPoly(hvDrain(), (0, 5000, 2000, 5400))
    shapes["nwell.drawing"] = [rect(0, 5400 + gap, 2000, 7400 + gap)]
    assert len(found(table, shapes, "hv.poly.3")) == count


@pytest.mark.parametrize("margin, count", [(200, 1), (300, 0)])
def test_nwell_encloses_high_voltage_poly_inside_it(table, margin, count):
    shapes = hvPoly(hvDrain(), (0, 5000, 2000, 5400))
    shapes["nwell.drawing"] = [rect(-margin, 5000 - margin, 2000 + margin, 5400 + margin)]
    assert len(found(table, shapes, "hv.poly.4")) >= count
    if not count:
        assert found(table, shapes, "hv.poly.4") == []


@pytest.mark.parametrize("past, count", [(130, 1), (160, 0)])
def test_poly_extends_past_a_gate_beside_a_high_voltage_drain(table, past, count):
    shapes = {"diff.drawing": [rect(0, 0, 2500, 1000)], "diff.hv": [rect(1400, -100, 2600, 1100)],
              "poly.drawing": [rect(1000, -past, 1500, 1000 + past)]}
    assert (len(found(table, shapes, "hv.poly.6a")) > 0) == bool(count)


@pytest.mark.parametrize("gap, count", [(300, 1), (430, 0)])
def test_nwell_on_a_high_voltage_net_keeps_its_distance_from_n_diffusion(table, gap, count):
    shapes = hvDrain()
    shapes["nwell.drawing"] = [rect(4000, -1000, 7000, 2000)]
    shapes["tap.drawing"] = [rect(5000, 0, 6000, 1000)]
    shapes["nsdm.drawing"] = [rect(4875, -125, 6125, 1125)]
    wiredToDrain(shapes, 5400, 400)
    shapes["diff.drawing"].append(rect(7000 + gap, 0, 8000 + gap, 1000))
    assert len(found(table, shapes, "hv.diff.2")) == count


def test_density_counts_fill_and_needs_a_full_window(table):
    um = 1000
    chip = rect(0, 0, 800 * um, 800 * um)
    shapes = {"nwell.drawing": [chip], "met1.drawing": [rect(0, 0, 800 * um, 80 * um)]}
    low = found(table, shapes, "pd.met1")  # 10 percent of every window: too little
    assert low and all(v.limit == 0.35 for v in low)
    shapes["met1.fill"] = [rect(0, 80 * um, 800 * um, 400 * um)]  # fill brings it to half
    assert found(table, shapes, "pd.met1") == []
    shapes["met1.fill"] = [rect(0, 80 * um, 800 * um, 800 * um)]  # and now it is solid
    high = found(table, shapes, "pd.met1")
    assert high and all(v.limit == 0.6 for v in high)
    small = {"nwell.drawing": [rect(0, 0, 100 * um, 100 * um)], "met1.drawing": []}
    assert found(table, small, "pd.met1") == []


def test_precision_resistor_width_must_be_a_published_one(table):
    def resistor(width):
        return {"poly.drawing": [rect(0, 0, width, 6000)], "poly.res": [rect(0, 2000, width, 4000)],
                "urpm.drawing": [rect(-200, -200, width + 200, 6200)]}
    assert found(table, resistor(690), "rpm.1b") == []
    assert len(found(table, resistor(500), "rpm.1b")) == 1


@pytest.mark.parametrize("length, count", [(250, 1), (290, 0)])
def test_tap_abutting_one_diffusion_is_long_enough(table, length, count):
    shapes = {"diff.drawing": [rect(0, 0, 1000, 420)], "tap.drawing": [rect(1000, 0, 1000 + length, 420)]}
    assert len(found(table, shapes, "difftap.4")) == count


@pytest.mark.parametrize("length, count", [(350, 1), (400, 0)])
def test_tap_between_two_diffusions_is_long_enough(table, length, count):
    shapes = {"diff.drawing": [rect(0, 0, 1000, 420), rect(1000 + length, 0, 2000 + length, 420)],
              "tap.drawing": [rect(1000, 0, 1000 + length, 420)]}
    assert len(found(table, shapes, "difftap.5")) == count


def fetWithContact(gap, standardCell):
    """A gate over diffusion with a contact ``gap`` um from the gate's edge."""
    x = 1000 + 150 + round(gap * 1000)
    shapes = {"diff.drawing": [rect(0, 0, 2000, 1000)],
              "nsdm.drawing": [rect(-125, -125, 2125, 1125)],
              "poly.drawing": [rect(1000, -200, 1150, 1200)],
              "licon1.drawing": [rect(x, 400, x + 170, 570)]}
    if standardCell:
        shapes["areaid.standardc"] = [rect(-500, -500, 2500, 1500)]
    return shapes


@pytest.mark.parametrize("gap, standardCell, rule, count", [
    (0.055, False, "licon.11", 0), (0.050, False, "licon.11", 1),
    (0.050, True, "licon.11", 0), (0.050, True, "licon.11a", 0),
    (0.045, True, "licon.11a", 1), (0.045, True, "licon.11", 0)])
def test_contact_may_sit_closer_to_a_gate_in_a_standard_cell(table, gap, standardCell,
                                                              rule, count):
    assert len(found(table, fetWithContact(gap, standardCell), rule)) == count


@pytest.mark.parametrize("gap, hits", [(14000, 0), (16000, 1)])
def test_diffusion_far_from_a_tap_is_a_latch_up_hit(table, gap, hits):
    """Diffusion must have a tap of its own well type within 15 um."""
    shapes = {
        "tap.drawing": [rect(0, 0, 500, 500), rect(0, 10000, 500, 10500)],
        "nwell.drawing": [rect(-1000, 9000, 40000, 12000)],
        "diff.drawing": [rect(500 + gap, 0, 1500 + gap, 500),
                         rect(500 + gap, 10000, 1500 + gap, 10500)],
    }
    rules = sorted(v.rule for rule in ("lu.2", "lu.3") for v in found(table, shapes, rule))
    assert rules == ["lu.2", "lu.3"][:2 * hits]


def test_tap_distance_is_left_to_the_full_check(table):
    """While drawing, only the metal near the shape in hand is looked at; the
    nearest tap may be outside it."""
    live = {check["rule"]: check.get("live", True) for check in table["checks"]}
    assert live["lu.2"] is False and live["lu.3"] is False
    # a well's tap can equally lie outside what is looked at
    assert live["nwell.4"] is False
