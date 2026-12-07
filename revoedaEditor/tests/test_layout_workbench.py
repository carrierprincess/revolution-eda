# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Workbench layout controls: the parts that need no window."""

from types import SimpleNamespace

from PySide6.QtCore import QRectF

import revoedaEditor.gui.layoutRuleCheck as lrc
import revoedaEditor.gui.layoutTools as ltools
import revoedaEditor.gui.layoutWorkbench as lwb


def _layer(name, purpose="drw"):
    return SimpleNamespace(name=name, purpose=purpose)


def test_routing_layers_are_drawing_metals_in_order():
    layers = [_layer("m2"), _layer("po"), _layer("m1"), _layer("m1", "pin"),
              _layer("via1"), _layer("metal3")]
    assert [layer.name for layer in lwb.routingLayers(layers)] == ["m1", "m2", "metal3"]


def test_keymap_has_no_key_twice():
    keys = [key for keys in lwb.KEYMAP.values() for key in keys] + lwb.CANVAS_KEYS
    assert len(keys) == len(set(keys))


def test_gap_region_between_side_by_side_boxes():
    gap = lrc._gapRegion(QRectF(0, 0, 100, 100), QRectF(150, 20, 100, 40))
    assert (gap.left(), gap.right(), gap.top(), gap.bottom()) == (100, 150, 20, 60)


def test_gap_region_between_diagonal_boxes():
    gap = lrc._gapRegion(QRectF(0, 0, 100, 100), QRectF(130, 140, 50, 50))
    assert (gap.left(), gap.right(), gap.top(), gap.bottom()) == (100, 130, 100, 140)


def test_stack_levels_put_layers_in_process_order():
    order = ["od", "po", "m1", "via1", "m2", "via2", "m3"]
    bottoms = [ltools.stackLevel(name)[0] for name in order]
    assert bottoms == sorted(bottoms)
    contact = ltools.stackLevel("contact")
    assert contact[0] == ltools.stackLevel("od")[1]
    assert contact[1] == ltools.stackLevel("m1")[0]
    assert ltools.stackLevel("text") is None


def test_violation_text_names_layer_rule_and_limit():
    violation = lrc.Violation("spacing", "m1", QRectF(), 0.05, 0.1)
    assert violation.text() == "m1 spacing 0.050 < 0.100 µm"
