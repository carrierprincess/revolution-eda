# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Layout layers of the SKY130 kit, with SkyWater's published GDS numbers."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

import revoedaEditor.backend.dataDefinitions as ddef

# name, purpose, GDS layer, GDS datatype, color, kind (d drawing, v via, p pin, t text)
#
# Saved layouts refer to a layer by its position in this list, so the list is
# append-only: new layers go at the end and existing rows never move.
_LAYERS = [
    ('nwell', 'drawing', 64, 20, (120, 160, 120), 'd'),
    ('dnwell', 'drawing', 64, 18, (90, 120, 160), 'd'),
    ('diff', 'drawing', 65, 20, (90, 200, 110), 'd'),
    ('tap', 'drawing', 65, 44, (60, 150, 190), 'd'),
    ('nsdm', 'drawing', 93, 44, (200, 200, 90), 'd'),
    ('psdm', 'drawing', 94, 20, (210, 140, 90), 'd'),
    ('hvi', 'drawing', 75, 20, (190, 110, 190), 'd'),
    ('poly', 'drawing', 66, 20, (220, 70, 70), 'd'),
    ('li1', 'drawing', 67, 20, (200, 150, 110), 'd'),
    ('met1', 'drawing', 68, 20, (80, 130, 230), 'd'),
    ('met2', 'drawing', 69, 20, (230, 110, 200), 'd'),
    ('poly', 'pin', 66, 16, (220, 70, 70), 'p'),
    ('li1', 'pin', 67, 16, (200, 150, 110), 'p'),
    ('met1', 'pin', 68, 16, (80, 130, 230), 'p'),
    ('met2', 'pin', 69, 16, (230, 110, 200), 'p'),
    ('li1', 'label', 67, 5, (200, 150, 110), 't'),
    ('met1', 'label', 68, 5, (80, 130, 230), 't'),
    ('met2', 'label', 69, 5, (230, 110, 200), 't'),
    ('licon1', 'drawing', 66, 44, (230, 230, 230), 'v'),
    ('mcon', 'drawing', 67, 44, (210, 210, 210), 'v'),
    ('via', 'drawing', 68, 44, (190, 190, 190), 'v'),
    # upper metal stack
    ('via2', 'drawing', 69, 44, (180, 180, 200), 'v'),
    ('met3', 'drawing', 70, 20, (90, 210, 210), 'd'),
    ('via3', 'drawing', 70, 44, (170, 190, 170), 'v'),
    ('met4', 'drawing', 71, 20, (240, 190, 70), 'd'),
    ('via4', 'drawing', 71, 44, (200, 180, 160), 'v'),
    ('met5', 'drawing', 72, 20, (250, 120, 60), 'd'),
    ('met3', 'pin', 70, 16, (90, 210, 210), 'p'),
    ('met4', 'pin', 71, 16, (240, 190, 70), 'p'),
    ('met5', 'pin', 72, 16, (250, 120, 60), 'p'),
    ('met3', 'label', 70, 5, (90, 210, 210), 't'),
    ('met4', 'label', 71, 5, (240, 190, 70), 't'),
    ('met5', 'label', 72, 5, (250, 120, 60), 't'),
    ('poly', 'label', 66, 5, (220, 70, 70), 't'),
    # implants and device layers
    ('lvtn', 'drawing', 125, 44, (150, 220, 150), 'd'),
    ('hvtp', 'drawing', 78, 44, (220, 150, 150), 'd'),
    ('hvtr', 'drawing', 18, 20, (200, 130, 170), 'd'),
    ('hvntm', 'drawing', 125, 20, (170, 130, 210), 'd'),
    ('npc', 'drawing', 95, 20, (150, 150, 150), 'd'),
    ('rpm', 'drawing', 86, 20, (230, 170, 120), 'd'),
    ('urpm', 'drawing', 79, 20, (230, 130, 120), 'd'),
    ('ncm', 'drawing', 92, 44, (130, 170, 200), 'd'),
    ('capm', 'drawing', 89, 44, (120, 230, 190), 'd'),
    ('cap2m', 'drawing', 97, 44, (120, 200, 230), 'd'),
    ('pad', 'drawing', 76, 20, (240, 240, 150), 'd'),
    ('nsm', 'drawing', 61, 20, (160, 160, 120), 'd'),
    # device and area markers
    ('poly', 'res', 66, 13, (240, 110, 110), 'd'),
    ('diff', 'res', 65, 13, (130, 220, 150), 'd'),
    ('pwell', 'res', 64, 13, (170, 170, 110), 'd'),
    ('li1', 'res', 67, 13, (220, 180, 140), 'd'),
    ('met1', 'res', 68, 13, (120, 160, 240), 'd'),
    ('met2', 'res', 69, 13, (240, 150, 220), 'd'),
    ('met3', 'res', 70, 13, (130, 220, 220), 'd'),
    ('met4', 'res', 71, 13, (245, 205, 110), 'd'),
    ('met5', 'res', 72, 13, (250, 150, 100), 'd'),
    ('npn', 'drawing', 82, 20, (200, 100, 100), 'd'),
    ('pnp', 'drawing', 82, 44, (100, 100, 200), 'd'),
    ('capacitor', 'drawing', 82, 64, (100, 200, 200), 'd'),
    ('inductor', 'drawing', 82, 24, (200, 200, 100), 'd'),
    ('areaid', 'diode', 81, 23, (180, 120, 60), 'd'),
    ('areaid', 'standardc', 81, 4, (110, 110, 110), 'd'),
    ('areaid', 'esd', 81, 19, (200, 90, 150), 'd'),
    ('areaid', 'lowvt', 81, 108, (140, 200, 140), 'd'),
    ('areaid', 'substratecut', 81, 53, (160, 140, 120), 'd'),
    ('prBoundary', 'boundary', 235, 4, (255, 255, 255), 'd'),
    # layers real SKY130 designs carry that the editor shows but no check reads:
    # the standard-cell outline, poly short marker, tap labels and the low tap
    # density marker
    ('outline', 'drawing', 236, 0, (200, 200, 200), 'd'),
    ('poly', 'short', 66, 15, (240, 110, 110), 'd'),
    ('tap', 'label', 65, 5, (60, 150, 190), 't'),
    ('areaid', 'lowTapDensity', 81, 14, (150, 150, 150), 'd'),
    # seen in one shuttle design next to the redistribution layer; not a
    # published SKY130 layer, kept by number so nothing is lost
    ('rdl', 'unpublished21', 74, 21, (200, 200, 200), 't'),
    # the rest of the published SKY130 layer map: pins, labels, short and block
    # markers, alternate fill, fill blockages and marker layers
    ('ldntm', 'drawing', 11, 44, (160, 160, 160), 'd'),
    ('sonos', 'drawing', 80, 20, (160, 160, 160), 'd'),
    ('rdl', 'drawing', 74, 20, (210, 210, 160), 'd'),
    ('diff', 'label', 65, 6, (90, 200, 110), 't'),
    ('diff', 'pin', 65, 16, (90, 200, 110), 'p'),
    ('diff', 'block', 65, 98, (90, 200, 110), 'd'),
    ('diff', 'fillAlt', 65, 99, (90, 200, 110), 'd'),
    ('diff', 'cut', 65, 14, (90, 200, 110), 'd'),
    ('poly', 'block', 66, 98, (220, 70, 70), 'd'),
    ('poly', 'fillAlt', 66, 99, (220, 70, 70), 'd'),
    ('poly', 'cut', 66, 14, (220, 70, 70), 'd'),
    ('li1', 'short', 67, 15, (200, 150, 110), 'd'),
    ('li1', 'block', 67, 98, (200, 150, 110), 'd'),
    ('li1', 'fillAlt', 67, 99, (200, 150, 110), 'd'),
    ('met1', 'short', 68, 15, (80, 130, 230), 'd'),
    ('met1', 'block', 68, 98, (80, 130, 230), 'd'),
    ('met1', 'fillAlt', 68, 99, (80, 130, 230), 'd'),
    ('met2', 'short', 69, 15, (230, 110, 200), 'd'),
    ('met2', 'block', 69, 98, (230, 110, 200), 'd'),
    ('met2', 'fillAlt', 69, 99, (230, 110, 200), 'd'),
    ('met3', 'short', 70, 15, (90, 210, 210), 'd'),
    ('met3', 'block', 70, 98, (90, 210, 210), 'd'),
    ('met3', 'fillAlt', 70, 99, (90, 210, 210), 'd'),
    ('met4', 'short', 71, 15, (240, 190, 70), 'd'),
    ('met4', 'block', 71, 98, (240, 190, 70), 'd'),
    ('met4', 'fillAlt', 71, 99, (240, 190, 70), 'd'),
    ('met5', 'short', 72, 15, (250, 120, 60), 'd'),
    ('met5', 'block', 72, 98, (250, 120, 60), 'd'),
    ('met5', 'fillAlt', 72, 99, (250, 120, 60), 'd'),
    ('rdl', 'label', 74, 5, (210, 210, 160), 't'),
    ('rdl', 'pin', 74, 16, (210, 210, 160), 'p'),
    ('pad', 'label', 76, 5, (240, 240, 150), 't'),
    ('pad', 'pin', 76, 16, (240, 240, 150), 'p'),
    ('diff', 'fillBlock', 22, 24, (90, 200, 110), 'd'),
    ('poly', 'fillBlock', 33, 24, (220, 70, 70), 'd'),
    ('met1', 'fillBlock', 62, 24, (80, 130, 230), 'd'),
    ('met2', 'fillBlock', 105, 52, (230, 110, 200), 'd'),
    ('met3', 'fillBlock', 107, 24, (90, 210, 210), 'd'),
    ('met4', 'fillBlock', 112, 4, (240, 190, 70), 'd'),
    ('met5', 'fillBlock', 117, 4, (250, 120, 60), 'd'),
    ('areaid', 'seal', 81, 1, (150, 150, 150), 'd'),
    ('areaid', 'padCell', 81, 3, (150, 150, 150), 'd'),
    ('areaid', 'padDiff', 81, 6, (150, 150, 150), 'd'),
    ('areaid', 'padMetal', 81, 8, (150, 150, 150), 'd'),
    ('areaid', 'padCenter', 81, 20, (150, 150, 150), 'd'),
    ('areaid', 'extendedDrain', 81, 57, (150, 150, 150), 'd'),
    ('areaid', 'lowVoltage', 81, 60, (150, 150, 150), 'd'),
    ('areaid', 'hvNwell', 81, 63, (150, 150, 150), 'd'),
    ('areaid', 'photodiode', 81, 81, (150, 150, 150), 'd'),
    ('poly', 'gate', 66, 9, (220, 70, 70), 'd'),
    ('poly', 'model', 66, 83, (220, 70, 70), 'd'),
    ('pwell', 'pin', 122, 16, (170, 170, 110), 'p'),
    ('nwell', 'pin', 64, 16, (120, 160, 120), 'p'),
    ('pwell', 'label', 64, 59, (170, 170, 110), 't'),
    ('nwell', 'label', 64, 5, (120, 160, 120), 't'),
    ('text', 'label', 83, 44, (255, 255, 255), 't'),
    # memory core marker; periphery-only rules are not checked inside it
    ('areaid', 'core', 81, 2, (120, 120, 170), 'd'),
    ('diff', 'hv', 65, 8, (200, 150, 90), 'd'),
    ('diff', 'fill', 23, 28, (120, 200, 120), 'd'),
    ('poly', 'fill', 28, 28, (220, 70, 70), 'd'),
    ('li1', 'fill', 56, 28, (200, 150, 110), 'd'),
    ('met1', 'fill', 36, 28, (80, 130, 230), 'd'),
    ('met2', 'fill', 41, 28, (230, 110, 200), 'd'),
    ('met3', 'fill', 34, 28, (80, 200, 220), 'd'),
    ('met4', 'fill', 51, 28, (140, 110, 230), 'd'),
    ('met5', 'fill', 59, 28, (230, 190, 70), 'd'),
    ('cfom', 'maskAdd', 22, 21, (120, 200, 120), 'd'),
    ('cfom', 'maskDrop', 22, 22, (90, 150, 90), 'd'),
    ('cp1m', 'maskAdd', 33, 43, (220, 70, 70), 'd'),
    ('cp1m', 'maskDrop', 33, 42, (170, 60, 60), 'd'),
    ('cli1m', 'maskAdd', 115, 43, (200, 150, 110), 'd'),
    ('cli1m', 'maskDrop', 115, 42, (150, 110, 80), 'd'),
]

# How each layer is drawn. A conductor gets its own color and a line pattern; wells,
# implants and markers are a dashed outline with almost no fill, so they do not bury
# what is drawn inside them; cuts are bright. Layers not named here keep the color of
# their row above.
_COLORS = {
    "nwell": (234, 179, 8), "dnwell": (163, 230, 53), "diff": (34, 197, 94),
    "tap": (74, 222, 128), "nsdm": (217, 119, 6), "psdm": (245, 158, 11),
    "hvi": (192, 132, 252), "poly": (220, 38, 38), "li1": (20, 184, 166),
    "met1": (59, 130, 246), "met2": (236, 72, 153), "met3": (16, 185, 129),
    "met4": (250, 204, 21), "met5": (168, 85, 247),
    "licon1": (250, 250, 250), "mcon": (250, 250, 250), "via": (34, 211, 238),
    "via2": (56, 189, 248), "via3": (125, 211, 252), "via4": (165, 243, 252),
    "prBoundary": (56, 189, 248),
}
_PATTERNS = {
    "diff": "solid", "tap": "solid", "poly": "cross", "li1": "falling",
    "met1": "rising", "met2": "falling", "met3": "rising", "met4": "falling",
    "met5": "rising", "capm": "cross", "cap2m": "cross",
}


def _look(name, purpose, color, kind):
    """Color, pattern and pen style of one layer."""
    color = _COLORS.get(name, color)
    if kind == "v":
        return color, "cut", Qt.SolidLine
    if kind == "t":
        return color, "solid", Qt.SolidLine
    if kind == "p":
        return color, "outline", Qt.SolidLine
    if purpose == "fill":
        return color, "dots", Qt.DashLine
    if purpose == "drawing" and name in _PATTERNS:
        return color, _PATTERNS[name], Qt.SolidLine
    return color, "outline", Qt.DashLine


LAYERS = {}
pdkDrawingLayers, pdkViaLayers, pdkPinLayers, pdkTextLayers = [], [], [], []
for _z, (_name, _purpose, _gds, _datatype, _color, _kind) in enumerate(_LAYERS, start=1):
    _color, _pattern, _pen = _look(_name, _purpose, _color, _kind)
    _layer = ddef.layLayer(
        name=_name,
        purpose=_purpose,
        pcolor=QColor(*_color, 255),
        pwidth=1,
        pstyle=_pen,
        bcolor=QColor(*_color, 127),
        btexture=f"stipples/{_pattern}.txt",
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
pdkAllLayers = list(LAYERS.values())  # in _LAYERS order: see the note above
