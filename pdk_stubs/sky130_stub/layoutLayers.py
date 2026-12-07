# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout layers of the SKY130 (stub) kit."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

import revoedaEditor.backend.dataDefinitions as ddef

# name, purpose, GDS layer, GDS datatype, color, kind (d drawing, v via, p pin, t text)
_LAYERS = [
    ('nwell', 'drawing', 64, 20, (120, 160, 120), 'd'),
    ('dnwell', 'drawing', 64, 18, (90, 120, 160), 'd'),
    ('diff', 'drawing', 65, 20, (90, 200, 110), 'd'),
    ('tap', 'drawing', 65, 44, (60, 150, 190), 'd'),
    ('nsdm', 'drawing', 93, 44, (200, 200, 90), 'd'),
    ('psdm', 'drawing', 94, 20, (210, 140, 90), 'd'),
    ('hvi', 'drawing', 75, 20, (190, 110, 190), 'd'),
    ('poly', 'drawing', 66, 20, (220, 70, 70), 'd'),
    ('licon1', 'drawing', 66, 44, (230, 230, 230), 'v'),
    ('li1', 'drawing', 67, 20, (200, 150, 110), 'd'),
    ('mcon', 'drawing', 67, 44, (210, 210, 210), 'v'),
    ('met1', 'drawing', 68, 20, (80, 130, 230), 'd'),
    ('via', 'drawing', 68, 44, (190, 190, 190), 'v'),
    ('met2', 'drawing', 69, 20, (230, 110, 200), 'd'),
    ('poly', 'pin', 66, 16, (220, 70, 70), 'p'),
    ('li1', 'pin', 67, 16, (200, 150, 110), 'p'),
    ('met1', 'pin', 68, 16, (80, 130, 230), 'p'),
    ('met2', 'pin', 69, 16, (230, 110, 200), 'p'),
    ('li1', 'label', 67, 5, (200, 150, 110), 't'),
    ('met1', 'label', 68, 5, (80, 130, 230), 't'),
    ('met2', 'label', 69, 5, (230, 110, 200), 't'),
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
