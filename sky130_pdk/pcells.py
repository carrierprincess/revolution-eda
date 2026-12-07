# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Parametric cells of the SKY130 kit: one single-finger transistor of each polarity."""

from PySide6.QtCore import QPoint
from quantiphy import Quantity

import revoedaEditor.common.layoutShapes as lshp
from revoedaEditor.backend.pdkLoader import lazyPDKModule

laylyr = lazyPDKModule("layoutLayers")

_SIZE_UNIT = 1e-6  # meters per unit of a width or length written without a suffix
_GRID = 5  # nanometers
_CUT, _CUT_SPACE = 170, 170  # contact size and spacing
_ENCLOSURE = 60  # diffusion around a contact
_WIRE = 0  # wire around a contact
_WIRE_END = 80  # wire past the last contact of a column (li.5)
_TO_GATE = 60  # contact to gate
_END_CAP = 130  # gate past the diffusion
_WELL, _IMPLANT = 180, 125  # well and implant around the diffusion
_ACTIVE, _POLY, _CUT_LAYER, _WIRE_LAYER, _WELL_LAYER = ('diff', 'poly', 'licon1', 'li1', 'nwell')
_IMPLANTS = {'n': 'nsdm', 'p': 'psdm'}
_WIRE_PIN = ('li1', 'pin')
_POLY_PIN = ('poly', 'pin')


def _nanometers(value) -> int:
    meters = Quantity(str(value)).real * _SIZE_UNIT
    return int(round(meters * 1e9 / _GRID)) * _GRID


def _layer(name: str, purpose: str = "drawing"):
    return laylyr.LAYERS[(name, purpose)]


def _rect(x0: int, y0: int, x1: int, y1: int, layer) -> lshp.layoutRect:
    return lshp.layoutRect(QPoint(x0, y0), QPoint(x1, y1), layer)


class _mosfet(lshp.layoutPcell):
    """Single-finger transistor: diffusion, gate, a contact column on each side and pins."""

    polarity = "n"

    def __init__(self, width: str, length: str):
        self.width, self.length = width, length
        super().__init__([])

    def _build(self, width: str, length: str) -> None:
        self.width, self.length = width, length
        self.shapes = self._geometry(_nanometers(width), _nanometers(length))

    def _geometry(self, w: int, gate: int) -> list:
        side = _TO_GATE + _CUT + _ENCLOSURE
        right = 2 * side + gate
        shapes = [_rect(0, 0, right, w, _layer(_ACTIVE)),
                  _rect(side, -_END_CAP, side + gate, w + _END_CAP, _layer(_POLY))]
        implant = _IMPLANTS[self.polarity]
        if implant is not None:
            shapes.append(_rect(-_IMPLANT, -_IMPLANT, right + _IMPLANT, w + _IMPLANT,
                                _layer(implant)))
        if self.polarity == "p":
            shapes.append(_rect(-_WELL, -_WELL, right + _WELL, w + _WELL, _layer(_WELL_LAYER)))
        count = max(1, (w - 2 * _ENCLOSURE + _CUT_SPACE) // (_CUT + _CUT_SPACE))
        span = count * _CUT + (count - 1) * _CUT_SPACE
        first = max(0, (w - span) // 2 // _GRID * _GRID)
        for name, x in (("S", _ENCLOSURE), ("D", side + gate + _TO_GATE)):
            for i in range(count):
                y = first + i * (_CUT + _CUT_SPACE)
                shapes.append(_rect(x, y, x + _CUT, y + _CUT, _layer(_CUT_LAYER)))
            box = (x - _WIRE, first - _WIRE_END, x + _CUT + _WIRE, first + span + _WIRE_END)
            shapes.append(_rect(*box, _layer(_WIRE_LAYER)))
            shapes.append(lshp.layoutPin(
                QPoint(box[0], box[1]), QPoint(box[2], box[3]), name,
                lshp.layoutPin.pinDirs[2], lshp.layoutPin.pinTypes[0], _layer(*_WIRE_PIN)))
        if _POLY_PIN is not None:
            shapes.append(lshp.layoutPin(
                QPoint(side, -_END_CAP), QPoint(side + gate, 0), "G",
                lshp.layoutPin.pinDirs[2], lshp.layoutPin.pinTypes[0], _layer(*_POLY_PIN)))
        return shapes


class nfet_01v8(_mosfet):
    """sky130_fd_pr__nfet_01v8."""

    polarity = "n"

    def __init__(self, width: str = "1.0", length: str = "0.15"):
        super().__init__(width, length)

    def __call__(self, width: str, length: str):
        self._build(width, length)


class pfet_01v8(_mosfet):
    """sky130_fd_pr__pfet_01v8."""

    polarity = "p"

    def __init__(self, width: str = "1.0", length: str = "0.15"):
        super().__init__(width, length)

    def __call__(self, width: str, length: str):
        self._build(width, length)


# the registry the layout editor looks cells up in
pcells = {"nfet_01v8": nfet_01v8, "pfet_01v8": pfet_01v8}
