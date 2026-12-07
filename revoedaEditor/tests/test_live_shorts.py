# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""While drawing, a shape that joins two differently named nets is a short."""

import types

import pytest
from PySide6.QtCore import QRectF

import revoedaEditor.connectivity as conn
import revoedaEditor.gui.layoutRuleCheck as lrc
from revoedaEditor.connectivity.layout import LayRect, LayShape, NetGroup


def metal(layer, x1, y1, x2, y2):
    return LayShape("rect", layer, 0, LayRect(x1, y1, x2, y2))


GROUPS = [
    NetGroup(shapes=[metal("met1", 0, 0, 100, 1000)], name="VDD"),
    NetGroup(shapes=[metal("met1", 900, 0, 1000, 1000), metal("met2", 400, 0, 500, 1000)],
             name="VSS"),
    NetGroup(shapes=[metal("met1", 400, 0, 500, 1000)], name="net7"),
]


class Held:
    """A stand-in for the path or rectangle being drawn."""

    def __init__(self, name, layer, x1, y1, x2, y2):
        self.name = name
        self.layer = types.SimpleNamespace(name=layer)
        self.box = QRectF(x1, y1, x2 - x1, y2 - y1)

    def parentItem(self):
        return None


held = Held


@pytest.fixture
def scene(monkeypatch):
    monkeypatch.setattr(conn, "analyzeLayoutItems",
                        lambda items, touchTolerance=1.0: (GROUPS, {}, [], [], [], []))
    monkeypatch.setattr(lrc, "footprint", lambda item: item.box)
    lrc._netCache.clear()
    return types.SimpleNamespace(items=lambda: [],
                                 undoStack=types.SimpleNamespace(index=lambda: 0))


def test_reaching_from_one_named_net_to_another_is_a_short(scene):
    found = lrc.shorts(scene, [held("", "met1", 50, 400, 950, 500)])
    assert [v.text() for v in found] == ["short joins net VDD to net VSS"]
    assert found[0].region == QRectF(900, 400, 50, 100)


def test_the_wires_own_net_name_counts(scene):
    found = lrc.shorts(scene, [held("VDD", "met1", 600, 400, 950, 500)])
    assert [v.text() for v in found] == ["short joins net VDD to net VSS"]


@pytest.mark.parametrize("box", [
    (50, 400, 450, 500),     # a named net to an unnamed one: a connection
    (50, 400, 800, 500),     # stops short of the second named net
    (950, 400, 990, 500),    # inside one net only
])
def test_connections_are_not_shorts(scene, box):
    assert lrc.shorts(scene, [held("", "met1", *box)]) == []


def test_another_layer_passing_over_is_not_a_short(scene):
    assert lrc.shorts(scene, [held("VDD", "met3", 0, 400, 1000, 500)]) == []


def test_an_unnamed_net_is_known_by_the_schematic_net_of_its_pins():
    pinA, pinB, pinC, pinD = (object() for _ in range(4))

    def piece(name, item, x):
        shape = metal("met1", x, 0, x + 100, 100)
        shape.item = item
        return NetGroup(shapes=[shape], name=name)

    named, bare, second, mixed = (piece("OUT", pinA, 0), piece("net12", pinB, 200),
                                  piece("", pinC, 400), piece("", pinD, 600))
    spare = NetGroup(shapes=[metal("met1", 800, 0, 900, 100)], name="net9")
    nets = {"y": [pinA, pinC], "mid": [pinB], "other": [pinD], "more": [pinD]}
    scene = types.SimpleNamespace(schematicNetPins=lambda: nets)
    labels = {id(group): name for name, group in
              lrc._labeled(scene, [named, bare, second, mixed, spare])}
    # the layout's own name stands for the whole schematic net; a piece that
    # already holds two schematic nets, and metal on no pin, stay unknown
    assert labels == {id(named): "OUT", id(second): "OUT", id(bare): "mid"}
