# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""A new path takes the layer, width and net of the metal it starts on."""

import types

import pytest
from PySide6.QtCore import QPoint

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.gui.layoutTools as ltools
from revoedaEditor.connectivity.layout import LayRect, LayShape, NetGroup


def layer(name):
    return types.SimpleNamespace(name=name)


LAYERS = {name: layer(name) for name in ("met1", "met2", "met3")}
WIDTHS = {"met1": 0.14, "met2": 0.14, "met3": 0.3}


@pytest.fixture
def scene(monkeypatch):
    process = types.SimpleNamespace(dbu=1000, processPaths=[
        ddef.layoutPathDefTuple(name, LAYERS[name], "", WIDTHS[name], 10.0, 0.0, 0.0, 0.1, 10.0)
        for name in LAYERS])
    monkeypatch.setattr(ltools, "_process", lambda: process)

    def metal(name, x1, y1, x2, y2):
        return LayShape("rect", name, 0, LayRect(x1, y1, x2, y2))

    groups = [
        NetGroup(shapes=[metal("met1", 0, 0, 1000, 1000), metal("met3", 0, 0, 1000, 1000)],
                 name="clk"),
        NetGroup(shapes=[metal("met2", 5000, 0, 6000, 1000), metal("nwell", 5000, 0, 9000, 1000)]),
    ]
    return types.SimpleNamespace(
        connectivity=groups, selectEdLayer=None,
        newPathTuple=ddef.layoutPathTuple("", LAYERS["met2"], 0, 500.0, 250.0, 250.0))


def test_the_highest_metal_under_the_point_is_taken_with_its_net(scene):
    assert ltools.startOnMetal(scene, QPoint(500, 500)) == "met3"
    spec = scene.newPathTuple
    assert (spec.layer, spec.width, spec.name) == (LAYERS["met3"], 300.0, "clk")
    assert spec.startExtend >= 150.0 and spec.endExtend >= 150.0
    assert scene.selectEdLayer is LAYERS["met3"]


def test_metal_on_the_chosen_layer_keeps_a_wider_chosen_width(scene):
    assert ltools.startOnMetal(scene, QPoint(5500, 500)) == "met2"
    assert scene.newPathTuple == ddef.layoutPathTuple("", LAYERS["met2"], 0, 500.0, 250.0, 250.0)


def test_a_width_below_the_layers_smallest_is_raised(scene):
    scene.newPathTuple = scene.newPathTuple._replace(width=0.14, startExtend=0, endExtend=0)
    ltools.startOnMetal(scene, QPoint(5500, 500))
    assert scene.newPathTuple[3:] == (140.0, 70.0, 70.0)


def test_a_made_up_net_name_is_not_copied(scene):
    scene.connectivity[0].name = "net83"
    ltools.startOnMetal(scene, QPoint(500, 500))
    assert scene.newPathTuple.name == ""


@pytest.mark.parametrize("point", [QPoint(3000, 500), QPoint(8000, 500)])
def test_off_metal_nothing_changes(scene, point):
    before = scene.newPathTuple
    assert ltools.startOnMetal(scene, point) is None
    assert scene.newPathTuple is before
