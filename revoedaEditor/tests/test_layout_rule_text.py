# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Wording of live rule feedback."""

from PySide6.QtCore import QRectF

import revoedaEditor.gui.layoutRuleCheck as lrc


def test_box_check_text_names_layer_and_units():
    violation = lrc.Violation("spacing", "Metal1", QRectF(), 0.1, 0.18)
    assert violation.text() == "Metal1 spacing 0.100 < 0.180 µm"


def test_table_rule_text_names_the_rule():
    measured = lrc.Violation("M1.b", "", QRectF(), 0.01, 0.18, "Min. Metal1 space or notch")
    assert measured.text() == "M1.b Min. Metal1 space or notch: 0.010 < 0.18"
    presence = lrc.Violation("Cnt.h", "", QRectF(), None, None, "Cont must be covered with Metal1")
    assert presence.text() == "Cnt.h Cont must be covered with Metal1"
