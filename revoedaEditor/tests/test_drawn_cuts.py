# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""A contact or via drawn as a plain rectangle joins the layers it cuts."""

import types

from PySide6.QtCore import QRectF

import revoedaEditor.backend.pdkLoader as pdkLoader
import revoedaEditor.connectivity as conn
import revoedaEditor.connectivity.adapters as adapters


def layer(name, purpose="drawing"):
    return types.SimpleNamespace(name=name, purpose=purpose, gdsLayer=0)


class layoutRect:
    """Named like the scene's rectangle, which is all the adapter looks at."""

    def __init__(self, layerName, x1, y1, x2, y2):
        self.layer = layer(layerName)
        self._box = QRectF(x1, y1, x2 - x1, y2 - y1)

    def sceneBoundingRect(self):
        return self._box


def groupsOf(items):
    return conn.analyzeLayoutItems(items, touchTolerance=1.0)[0]


def test_a_drawn_cut_joins_the_metal_under_and_over_it(monkeypatch):
    monkeypatch.setattr(adapters, "_cutLayers",
                        lambda: {("mcon", "drawing"): [("mcon", "li1", "met1")]})
    lower, upper = layoutRect("li1", 0, 0, 1000, 200), layoutRect("met1", 800, 0, 2000, 200)
    apart = groupsOf([lower, upper])
    joined = groupsOf([lower, upper, layoutRect("mcon", 850, 20, 950, 120)])
    assert len(apart) == 2 and len(joined) == 1
    assert {shape.item for shape in joined[0].shapes} == {lower, upper}


def test_a_rectangle_on_another_layer_is_still_a_shape(monkeypatch):
    monkeypatch.setattr(adapters, "_cutLayers", lambda: {})
    lower, upper = layoutRect("li1", 0, 0, 1000, 200), layoutRect("met1", 800, 0, 2000, 200)
    assert len(groupsOf([lower, upper, layoutRect("mcon", 850, 20, 950, 120)])) == 3


def test_contacts_down_to_diffusion_are_left_out(monkeypatch):
    def via(name, cut, bottom, top):
        return types.SimpleNamespace(name=name, layer=layer(cut),
                                     bottomLayer=layer(bottom), topLayer=layer(top))

    process = types.SimpleNamespace(processVias=[
        via("licon", "licon1", "diff", "li1"), via("polycon", "licon1", "poly", "li1"),
        via("mcon", "mcon", "li1", "met1")])
    monkeypatch.setattr(pdkLoader, "lazyPDKModule", lambda name: process)
    assert adapters._cutLayers() == {
        ("licon1", "drawing"): [("polycon", "poly", "li1")],
        ("mcon", "drawing"): [("mcon", "li1", "met1")]}
