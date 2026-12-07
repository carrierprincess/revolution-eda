# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout layers of the GF180MCU (stub) kit."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

import revoedaEditor.backend.dataDefinitions as ddef

# name, purpose, GDS layer, GDS datatype, color, kind (d drawing, v via, p pin, t text)
_LAYERS = [
    ('nwell', 'drawing', 21, 0, (120, 160, 120), 'd'),
    ('dnwell', 'drawing', 12, 0, (90, 120, 160), 'd'),
    ('comp', 'drawing', 22, 0, (90, 200, 110), 'd'),
    ('nplus', 'drawing', 32, 0, (200, 200, 90), 'd'),
    ('pplus', 'drawing', 31, 0, (210, 140, 90), 'd'),
    ('dualgate', 'drawing', 55, 0, (190, 110, 190), 'd'),
    ('poly2', 'drawing', 30, 0, (220, 70, 70), 'd'),
    ('contact', 'drawing', 33, 0, (230, 230, 230), 'v'),
    ('metal1', 'drawing', 34, 0, (80, 130, 230), 'd'),
    ('via1', 'drawing', 35, 0, (190, 190, 190), 'v'),
    ('metal2', 'drawing', 36, 0, (230, 110, 200), 'd'),
    ('metal1', 'label', 34, 10, (80, 130, 230), 'p'),
    ('metal2', 'label', 36, 10, (230, 110, 200), 'p'),
]

LAYERS = {}
pdkDrawingLayers, pdkViaLayers, pdkPinLayers, pdkTextLayers = [], [], [], []
for _z, (_name, _purpose, _gds, _datatype, _color, _kind) in enumerate(_LAYERS, start=1):
    _layer = ddef.layLayer(
        name=_name,
        purpose=_purpose,
        pcolor=QColor(*_color, 220),
        pwidth=1,
        pstyle=Qt.SolidLine,
        bcolor=QColor(*_color, 127),
        btexture=f"stipples/stipple{_z % 6 + 1}.txt",
        z=_z,
        visible=True,
        selectable=True,
        gdsLayer=_gds,
        datatype=_datatype,
    )
    LAYERS[(_name, _purpose)] = _layer
    {"d": pdkDrawingLayers, "v": pdkViaLayers, "p": pdkPinLayers, "t": pdkTextLayers}[_kind].append(_layer)

if not pdkTextLayers:
    pdkTextLayers = list(pdkPinLayers)
pdkLabelLayers = pdkTextLayers
pdkAllLayers = pdkDrawingLayers + pdkPinLayers + [
    layer for layer in pdkTextLayers if layer not in pdkPinLayers] + pdkViaLayers
