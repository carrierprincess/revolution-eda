# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The wire router: around other nets' metal, over it, or not at all."""

import pytest

from revoedaEditor.common import wireRouter as wr

LAYERS = [wr.Layer("m1", 140, 140, direction="h"), wr.Layer("m2", 140, 140, direction="v"),
          wr.Layer("m3", 300, 300, area=240000.0, direction="h")]
VIAS = [wr.Via("v1", 150, 320, 320), wr.Via("v2", 200, 370, 330)]
START = (0, 0, "m1")
TARGET = {"m1": [(5000, -100, 5400, 100)]}


def metal(result, layer):
    """Boxes of everything the route draws on a layer."""
    boxes = [(min(x1, x2) - w / 2, min(y1, y2) - w / 2, max(x1, x2) + w / 2, max(y1, y2) + w / 2)
             for name, x1, y1, x2, y2, w in result.segments if name == layer]
    for name, x, y in result.vias:
        index = [v.name for v in VIAS].index(name)
        for which, pad in ((index, VIAS[index].lowerPad), (index + 1, VIAS[index].upperPad)):
            if LAYERS[which].name == layer:
                boxes.append((x - pad / 2, y - pad / 2, x + pad / 2, y + pad / 2))
    boxes += [tuple(box[1:]) for box in result.landings if box[0] == layer]
    return boxes


def gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0)
    dy = max(a[1] - b[3], b[1] - a[3], 0)
    return max(dx, dy) if dx == 0 or dy == 0 else (dx * dx + dy * dy) ** 0.5


def clear(result, foreign):
    return all(gap(mine, other) >= layer.space - 1e-6
               for layer in LAYERS for mine in metal(result, layer.name)
               for other in foreign.get(layer.name, ()))


def test_nothing_in_the_way_is_one_straight_wire():
    result = wr.route(LAYERS, VIAS, {}, {}, START, TARGET)
    assert result.ok and result.vias == []
    (name, x1, y1, x2, y2, width), = result.segments
    assert (name, x1, y1, y2, width) == ("m1", 0.0, 0.0, 0.0, 140) and 5000 <= x2 <= 5400


def test_a_short_wall_is_walked_around_on_the_same_layer():
    foreign = {"m1": [(2400, -600, 2600, 600)]}
    result = wr.route(LAYERS, VIAS, foreign, {}, START, TARGET, wr.Options(viaCost=60))
    assert result.ok and result.vias == [] and len(result.segments) > 1
    assert clear(result, foreign)


def test_a_long_wall_is_crossed_on_the_layer_above():
    foreign = {"m1": [(2400, -50000, 2600, 50000)]}
    result = wr.route(LAYERS, VIAS, foreign, {}, START, TARGET)
    assert result.ok and [name for name, _x, _y in result.vias] == ["v1", "v1"]
    assert clear(result, foreign)
    assert {name for name, *_rest in result.segments} == {"m1", "m2"}


def test_walls_on_two_layers_send_it_to_the_third_with_enough_metal_there():
    foreign = {"m1": [(2400, -50000, 2600, 50000)], "m2": [(2400, -50000, 2600, 50000)]}
    result = wr.route(LAYERS, VIAS, foreign, {}, START, TARGET)
    assert result.ok and sorted(name for name, _x, _y in result.vias) == ["v1", "v1", "v2", "v2"]
    assert clear(result, foreign)
    # a via's own pad on m3 is under the layer's smallest area: a landing makes it up
    sides = {round(x2 - x1) for name, x1, _y1, x2, _y2 in result.landings if name == "m3"}
    assert sides == {490}


def test_walls_on_every_layer_cannot_be_passed():
    wall = [(2400, -50000, 2600, 50000)]
    result = wr.route(LAYERS, VIAS, {"m1": wall, "m2": wall, "m3": wall}, {}, START, TARGET)
    assert not result.ok and "No way through" in result.message


def test_the_nets_own_metal_is_not_in_the_way():
    foreign = {"m1": [(2400, 150, 2600, 50000), (2400, -50000, 2600, -150)]}
    own = {"m1": [(-70, -70, 5400, 70)]}
    assert wr.route(LAYERS, VIAS, foreign, {}, START, TARGET).vias != []
    result = wr.route(LAYERS, VIAS, foreign, own, START, TARGET)
    assert result.ok and result.vias == []


def test_a_narrow_target_off_the_grid_is_still_reached():
    target = {"m2": [(3333, 815, 3473, 2000)]}
    result = wr.route(LAYERS, VIAS, {}, {}, START, target)
    assert result.ok
    _name, _x1, _y1, x2, y2, _w = result.segments[-1]
    assert 3333 <= x2 <= 3473 and 815 <= y2 <= 2000


@pytest.mark.parametrize("start, targets, text", [
    ((0, 0, "poly"), TARGET, "not a wire layer"),
    (START, {"poly": [(0, 0, 1, 1)]}, "no metal on a wire layer"),
])
def test_what_cannot_be_routed_says_why(start, targets, text):
    result = wr.route(LAYERS, VIAS, {}, {}, start, targets)
    assert not result.ok and text in result.message


def test_a_via_on_the_nets_own_metal_needs_only_its_pad():
    # a pin boxed in on its own layer: the only way out is straight up, and the
    # landing an open-space via would need on m3 does not fit beside the wall
    layers = [wr.Layer("m2", 140, 140), wr.Layer("m3", 300, 300, area=240000.0)]
    vias = [wr.Via("v2", 200, 370, 330)]
    pin = (-200, -200, 200, 200)
    foreign = {"m2": [(-1000, 400, 1000, 600), (-1000, -600, 1000, -400),
                      (400, -600, 600, 600), (-600, -600, -400, 600)],
               "m3": [(-1000, 480, 1000, 800)]}
    own = {"m2": [pin], "m3": [(-200, -200, 5000, 200)]}
    target = {"m3": [(4000, -200, 5000, 200)]}
    result = wr.route(layers, vias, foreign, own, (0, 0, "m2"), target)
    assert result.ok and [name for name, _x, _y in result.vias] == ["v2"]
    assert result.landings == []
    assert not wr.route(layers, vias, foreign, {"m2": [pin]}, (0, 0, "m2"), target).ok


def test_stacked_vias_get_metal_on_the_layer_between_them():
    # the middle layer is blocked everywhere but over the start: up twice in one place
    layers = [wr.Layer("m1", 140, 140), wr.Layer("m2", 140, 140), wr.Layer("m3", 300, 300)]
    vias = [wr.Via("v1", 150, 260, 260), wr.Via("v2", 200, 300, 400)]
    foreign = {"m1": [(1000, -3000, 1200, 3000)], "m2": [(600, -3000, 800, 3000)]}
    target = {"m3": [(4000, -200, 5000, 200)]}
    result = wr.route(layers, vias, foreign, {"m1": [(-200, -200, 200, 200)]}, (0, 0, "m1"), target)
    assert result.ok
    names = [name for name, _x, _y in result.vias]
    assert names[:2] == ["v1", "v2"] and result.vias[0][1:] == result.vias[1][1:]
    x, y = result.vias[0][1:]
    assert any(name == "m2" and x1 < x < x2 and y1 < y < y2
               for name, x1, y1, x2, y2 in result.landings)


def test_a_wire_does_not_run_beside_its_own_metal_closer_than_the_spacing():
    # straight down from the pin is blocked, so the wire steps aside first: it
    # must step far enough that no notch is left between it and the pin
    layers = [wr.Layer("m1", 170, 170)]
    pin = (185, 135, 355, 805)
    foreign = {"m1": [(325, -340, 655, -170)]}
    target = {"m1": [(165, -890, 575, -720)]}
    own = {"m1": [pin, target["m1"][0]]}
    result = wr.route(layers, [], foreign, own, (270, 470, "m1"), target)
    assert result.ok
    for _name, x1, y1, x2, y2, width in result.segments:
        if x1 == x2:  # a vertical run beside the pin
            left, right = x1 - width / 2, x1 + width / 2
            overlapsInY = min(y1, y2) < pin[3] and max(y1, y2) > pin[1]
            gap = max(pin[0] - right, left - pin[2])
            assert not overlapsInY or gap <= 0 or gap >= 170, (x1, gap)


def test_a_via_pad_does_not_stand_just_off_its_own_nets_metal():
    # the net already has upper metal 115 from where a via straight up would
    # put its pad: the via must go where the pad touches that metal or clears it
    layers = [wr.Layer("m1", 170, 170), wr.Layer("m2", 140, 140, area=83000.0)]
    vias = [wr.Via("v1", 170, 170, 290)]
    piece = (260, -400, 500, 400)  # own m2, its edge 115 from a pad centered on x=0
    own = {"m1": [(-85, -85, 85, 85)], "m2": [piece, (3000, -200, 4000, 200)]}
    target = {"m2": [(3000, -200, 4000, 200)]}
    result = wr.route(layers, vias, {}, own, (0, 0, "m1"), target)
    assert result.ok
    for _name, x, y in result.vias:
        gap = piece[0] - (x + 145)
        assert gap <= 0 or gap >= 140, (x, gap)


def test_two_pads_of_one_route_closer_than_the_spacing_are_filled():
    # a hop up and straight back down a short way on: the two pads on the
    # lower layer would stand a notch apart beside the wire between them
    layers = [wr.Layer("m1", 140, 140), wr.Layer("m2", 140, 140)]
    vias = [wr.Via("v1", 150, 290, 290)]
    own = {"m1": [(-70, -70, 70, 70)], "m2": [(1000, -70, 1400, 70)]}
    wall = {"m1": [(150, -2000, 250, 2000)]}  # forces the hop to m2 right away
    out = wr.route(layers, vias, wall, own, (0, 0, "m1"), {"m2": [(1000, -70, 1400, 70)]})
    assert out.ok
    pads = {}
    for name, x, y in out.vias:
        pads.setdefault("m2", []).append((x - 145, y - 145, x + 145, y + 145))
    for a in pads.get("m2", []):
        for b in pads["m2"]:
            gapX = max(a[0], b[0]) - min(a[2], b[2])
            if 0 < gapX < 140:
                assert any(l[0] == "m2" and l[1] <= min(a[0], b[0]) and l[3] >= max(a[2], b[2])
                           for l in out.landings)


def test_a_new_cut_keeps_clear_of_a_cut_that_is_already_there():
    layers = [wr.Layer("m1", 170, 170), wr.Layer("m2", 140, 140)]
    vias = [wr.Via("v1", 170, 170, 290)]
    own = {"m1": [(-85, -85, 600, 85)], "m2": [(3000, -200, 4000, 200)]}
    target = {"m2": [(3000, -200, 4000, 200)]}
    # an existing cut 5 off the start point, grown by a spacing of 190
    old = (-80 - 190, -85 - 190, 90 + 190, 85 + 190)
    free = wr.route(layers, vias, {}, own, (0, 0, "m1"), target)
    kept = wr.route(layers, vias, {}, own, (0, 0, "m1"), target, None, {"v1": [old]})
    assert free.ok and kept.ok
    for _name, x, y in kept.vias:
        assert not (old[0] < x + 85 and x - 85 < old[2] and old[1] < y + 85 and y - 85 < old[3])


def test_a_route_ends_squarely_on_a_narrow_target_not_on_its_edge():
    # a column as wide as the wire, reached from below and to the side: the
    # last stretch must run up the column's center line, not overlap its edge
    layers = [wr.Layer("m1", 170, 170)]
    column = (240, 2475, 410, 3825)
    own = {"m1": [(460, 2000, 630, 2170), column]}
    result = wr.route(layers, [], {}, own, (545, 2085, "m1"), {"m1": [column]})
    assert result.ok
    _name, _x1, _y1, x2, y2, _width = result.segments[-1]
    assert x2 == 325 and y2 >= 2475 + 85
