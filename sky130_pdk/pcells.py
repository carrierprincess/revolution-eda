# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Parametric cells of the SKY130 kit: transistors, poly resistors, MIM capacitors.

Every transistor of the library is one class here. A cell draws diffusion,
its gates, the implants and wells its kind needs, and a contact column on
each source and drain. With more than one finger it also joins the gates
with a poly bar and the sources and the drains with local interconnect
bars, so the cell is one transistor to the layout-versus-schematic check.
``width`` is the total width, shared equally by ``nf`` fingers.
"""

from PySide6.QtCore import QPoint
from quantiphy import Quantity

import revoedaEditor.common.layoutShapes as lshp
from revoedaEditor.backend.pdkLoader import lazyPDKModule

laylyr = lazyPDKModule("layoutLayers")

_SIZE_UNIT = 1e-6  # meters per unit of a width or length written without a suffix
_GRID = 5  # nanometers
_CUT, _CUT_SPACE = 170, 170  # licon size and spacing
_ENCLOSURE = 60  # diffusion around a contact
_WIRE_END = 80  # li1 past the last contact of a column (li.5)
_TO_GATE = 60  # contact to gate
_END_CAP = 130  # gate past the diffusion
_IMPLANT = 125  # nsdm or psdm around the diffusion
_WELL, _WELL_HV = 180, 330  # nwell around p+ diffusion at 1.8 V and at 5 V
_WELL_MIN = 840  # narrowest nwell
_HVI, _HVNTM = 250, 185  # hvi and hvntm around 5 V n+ diffusion
_THRESHOLD = 180  # lvtn or hvtp around a gate
_BAR, _BAR_GAP = 170, 250  # strap bars: width, and distance from the diffusion
_POLY_BAR = 150
_LVTN_IN_WELL = 380  # nwell around lvtn
_RES_HEAD = 2080  # contacted head at each end of a resistor
_RES_CUT, _RES_CUT_LENGTH, _RES_CUT_SPACE = 190, 2000, 510  # slotted licon
_RES_CUT_END = 80  # poly past the slotted licon
_RES_IMPLANT, _RES_IMPLANT_MIN = 200, 1270  # rpm around the poly, and its narrowest
_RES_PSDM, _RES_NPC = 110, 95  # psdm and npc around the poly
_MIM_BOTTOM, _MIM_TAB = 140, 600  # bottom plate around the capacitor, and its contact tab


def _nanometers(value) -> int:
    meters = Quantity(str(value)).real * _SIZE_UNIT
    return int(round(meters * 1e9 / _GRID)) * _GRID


def _layer(name: str, purpose: str = "drawing"):
    return laylyr.LAYERS[(name, purpose)]


def _rect(x0: int, y0: int, x1: int, y1: int, layer) -> lshp.layoutRect:
    return lshp.layoutRect(QPoint(x0, y0), QPoint(x1, y1), _layer(layer))


def _pin(x0: int, y0: int, x1: int, y1: int, name: str, layer: str) -> lshp.layoutPin:
    return lshp.layoutPin(QPoint(x0, y0), QPoint(x1, y1), name, lshp.layoutPin.pinDirs[2],
                          lshp.layoutPin.pinTypes[0], _layer(layer, "pin"))


class _mosfet(lshp.layoutPcell):
    """A transistor; subclasses set its polarity, voltage class and threshold layer."""

    polarity = "n"
    highVoltage = False
    threshold = None  # "lvtn", "hvtp" or None
    defaults = ("1.0", "0.15", "1")

    def __init__(self, width: str | None = None, length: str | None = None,
                 nf: str | None = None):
        self.width = width or self.defaults[0]
        self.length = length or self.defaults[1]
        self.nf = nf or self.defaults[2]
        super().__init__([])

    def __call__(self, width: str, length: str, nf: str = "1"):
        self.width, self.length, self.nf = width, length, nf
        fingers = max(1, int(float(nf or 1)))
        finger = _nanometers(width) // fingers // _GRID * _GRID
        self.shapes = self._geometry(finger, _nanometers(length), fingers)

    def _geometry(self, w: int, gate: int, fingers: int) -> list:
        side = _ENCLOSURE + _CUT + _TO_GATE  # diffusion edge to the first gate
        pitch = gate + _TO_GATE + _CUT + _TO_GATE  # gate to gate
        right = 2 * side + fingers * gate + (fingers - 1) * (pitch - gate)
        shapes = [_rect(0, 0, right, w, "diff")]
        gates = [side + i * pitch for i in range(fingers)]
        for x in gates:
            shapes.append(_rect(x, -_END_CAP, x + gate, w + _END_CAP, "poly"))

        shapes.append(_rect(-_IMPLANT, -_IMPLANT, right + _IMPLANT, w + _IMPLANT,
                            "nsdm" if self.polarity == "n" else "psdm"))
        if self.polarity == "p":
            well = _WELL_HV if self.highVoltage else _WELL
            tall = max(well, -(-(_WELL_MIN - w) // 2 // _GRID) * _GRID)  # keep nwell.1
            wide = well
            if self.threshold == "lvtn":  # the well encloses lvtn by its own margin (lvtn.10)
                wide = max(wide, _LVTN_IN_WELL + _THRESHOLD - side)
                tall = max(tall, _LVTN_IN_WELL + _THRESHOLD)
            shapes.append(_rect(-wide, -tall, right + wide, w + tall, "nwell"))
            if self.highVoltage:  # hvi covers the whole well
                shapes.append(_rect(-wide, -tall, right + wide, w + tall, "hvi"))
        elif self.highVoltage:
            shapes.append(_rect(-_HVI, -_HVI, right + _HVI, w + _HVI, "hvi"))
            shapes.append(_rect(-_HVNTM, -_HVNTM, right + _HVNTM, w + _HVNTM, "hvntm"))
        if self.threshold is not None:
            shapes.append(_rect(gates[0] - _THRESHOLD, -_THRESHOLD,
                                gates[-1] + gate + _THRESHOLD, w + _THRESHOLD, self.threshold))

        count = max(1, (w - 2 * _ENCLOSURE + _CUT_SPACE) // (_CUT + _CUT_SPACE))
        span = count * _CUT + (count - 1) * _CUT_SPACE
        first = max(0, (w - span) // 2 // _GRID * _GRID)
        low, high = first - _WIRE_END, first + span + _WIRE_END
        columns = [_ENCLOSURE] + [x + gate + _TO_GATE for x in gates]
        for i, x in enumerate(columns):
            for k in range(count):
                y = first + k * (_CUT + _CUT_SPACE)
                shapes.append(_rect(x, y, x + _CUT, y + _CUT, "licon1"))
            name = "S" if i % 2 == 0 else "D"
            if fingers == 1:
                shapes.append(_rect(x, low, x + _CUT, high, "li1"))
                shapes.append(_pin(x, low, x + _CUT, high, name, "li1"))
            elif name == "S":  # sources reach up to their bar
                shapes.append(_rect(x, low, x + _CUT, w + _BAR_GAP + _BAR, "li1"))
            else:  # drains reach down to theirs
                shapes.append(_rect(x, -_BAR_GAP - _BAR, x + _CUT, high, "li1"))

        if fingers == 1:
            shapes.append(_pin(side, -_END_CAP, side + gate, 0, "G", "poly"))
            return shapes
        sources, drains = columns[0::2], columns[1::2]
        for name, xs, y in (("S", sources, w + _BAR_GAP), ("D", drains, -_BAR_GAP - _BAR)):
            x1 = max(xs[-1] + _CUT, xs[0] + 330)  # one column alone still needs li.6 area
            shapes.append(_rect(xs[0], y, x1, y + _BAR, "li1"))
            shapes.append(_pin(xs[0], y, x1, y + _BAR, name, "li1"))
        bar = (gates[0], -_END_CAP - _POLY_BAR, gates[-1] + gate, -_END_CAP)
        shapes.append(_rect(*bar, "poly"))
        shapes.append(_pin(*bar, "G", "poly"))
        return shapes


class nfet_01v8(_mosfet):
    """sky130_fd_pr__nfet_01v8: 1.8 V NMOS."""


class nfet_01v8_lvt(_mosfet):
    """sky130_fd_pr__nfet_01v8_lvt: 1.8 V low-threshold NMOS."""

    threshold = "lvtn"


class pfet_01v8(_mosfet):
    """sky130_fd_pr__pfet_01v8: 1.8 V PMOS."""

    polarity = "p"


class pfet_01v8_lvt(_mosfet):
    """sky130_fd_pr__pfet_01v8_lvt: 1.8 V low-threshold PMOS."""

    polarity = "p"
    threshold = "lvtn"
    defaults = ("1.0", "0.35", "1")


class pfet_01v8_hvt(_mosfet):
    """sky130_fd_pr__pfet_01v8_hvt: 1.8 V high-threshold PMOS."""

    polarity = "p"
    threshold = "hvtp"


class nfet_g5v0d10v5(_mosfet):
    """sky130_fd_pr__nfet_g5v0d10v5: 5 V NMOS."""

    highVoltage = True
    defaults = ("1.0", "0.5", "1")


class pfet_g5v0d10v5(_mosfet):
    """sky130_fd_pr__pfet_g5v0d10v5: 5 V PMOS."""

    polarity = "p"
    highVoltage = True
    defaults = ("1.0", "0.5", "1")


class _polyResistor(lshp.layoutPcell):
    """A precision poly resistor: a p+ poly strip of one fixed width.

    The body is ``length`` long between two contacted heads. ``implant`` is
    the resistor implant that sets the sheet resistance.
    """

    stripWidth = 350  # nanometers
    contacts = 1  # slotted contacts in each head
    implant = "rpm"
    defaults = ("5.0",)

    def __init__(self, length: str | None = None):
        self.length = length or self.defaults[0]
        super().__init__([])

    def __call__(self, length: str):
        self.length = length
        self.shapes = self._geometry(_nanometers(length))

    def _geometry(self, body: int) -> list:
        w, head = self.stripWidth, _RES_HEAD
        total = body + 2 * head
        shapes = [_rect(0, 0, w, total, "poly"),
                  lshp.layoutRect(QPoint(0, head), QPoint(w, head + body), _layer("poly", "res"))]
        side = max(_RES_IMPLANT, -(-(_RES_IMPLANT_MIN - w) // 2 // _GRID) * _GRID)
        shapes.append(_rect(-side, -_RES_IMPLANT, w + side, total + _RES_IMPLANT, self.implant))
        shapes.append(_rect(-_RES_PSDM, -_RES_PSDM, w + _RES_PSDM, total + _RES_PSDM, "psdm"))
        shapes.append(_rect(-_RES_NPC, -_RES_NPC, w + _RES_NPC, total + _RES_NPC, "npc"))
        span = self.contacts * _RES_CUT + (self.contacts - 1) * _RES_CUT_SPACE
        first = (w - span) // 2 // _GRID * _GRID
        for name, y in (("M", _RES_CUT_END), ("P", head + body)):
            for k in range(self.contacts):
                x = first + k * (_RES_CUT + _RES_CUT_SPACE)
                shapes.append(_rect(x, y, x + _RES_CUT, y + _RES_CUT_LENGTH, "licon1"))
            shapes.append(_rect(first, y, first + span, y + _RES_CUT_LENGTH, "li1"))
            shapes.append(_pin(first, y, first + span, y + _RES_CUT_LENGTH, name, "li1"))
        return shapes


class res_high_po_0p35(_polyResistor):
    """sky130_fd_pr__res_high_po_0p35: 300 ohm/square poly resistor, 0.35 um wide."""

    stripWidth, contacts, implant = 350, 1, "rpm"


class res_high_po_0p69(_polyResistor):
    """sky130_fd_pr__res_high_po_0p69: 300 ohm/square poly resistor, 0.69 um wide."""

    stripWidth, contacts, implant = 690, 1, "rpm"


class res_high_po_1p41(_polyResistor):
    """sky130_fd_pr__res_high_po_1p41: 300 ohm/square poly resistor, 1.41 um wide."""

    stripWidth, contacts, implant = 1410, 2, "rpm"


class res_high_po_2p85(_polyResistor):
    """sky130_fd_pr__res_high_po_2p85: 300 ohm/square poly resistor, 2.85 um wide."""

    stripWidth, contacts, implant = 2850, 4, "rpm"


class res_high_po_5p73(_polyResistor):
    """sky130_fd_pr__res_high_po_5p73: 300 ohm/square poly resistor, 5.73 um wide."""

    stripWidth, contacts, implant = 5730, 8, "rpm"


class res_xhigh_po_0p35(_polyResistor):
    """sky130_fd_pr__res_xhigh_po_0p35: 2000 ohm/square poly resistor, 0.35 um wide."""

    stripWidth, contacts, implant = 350, 1, "urpm"


class res_xhigh_po_0p69(_polyResistor):
    """sky130_fd_pr__res_xhigh_po_0p69: 2000 ohm/square poly resistor, 0.69 um wide."""

    stripWidth, contacts, implant = 690, 1, "urpm"


class res_xhigh_po_1p41(_polyResistor):
    """sky130_fd_pr__res_xhigh_po_1p41: 2000 ohm/square poly resistor, 1.41 um wide."""

    stripWidth, contacts, implant = 1410, 2, "urpm"


class res_xhigh_po_2p85(_polyResistor):
    """sky130_fd_pr__res_xhigh_po_2p85: 2000 ohm/square poly resistor, 2.85 um wide."""

    stripWidth, contacts, implant = 2850, 4, "urpm"


class res_xhigh_po_5p73(_polyResistor):
    """sky130_fd_pr__res_xhigh_po_5p73: 2000 ohm/square poly resistor, 5.73 um wide."""

    stripWidth, contacts, implant = 5730, 8, "urpm"


class _mimCapacitor(lshp.layoutPcell):
    """A metal-insulator-metal capacitor: a plate over ``bottom``, contacted from ``top``."""

    plate, bottom, cut, top = "capm", "met3", "via3", "met4"
    cutSize, cutSpace, cutInset = 200, 200, 140  # inset: plate and top metal around a cut
    defaults = ("5.0", "5.0")

    def __init__(self, width: str | None = None, length: str | None = None):
        self.width = width or self.defaults[0]
        self.length = length or self.defaults[1]
        super().__init__([])

    def __call__(self, width: str, length: str):
        self.width, self.length = width, length
        self.shapes = self._geometry(_nanometers(width), _nanometers(length))

    def _geometry(self, w: int, h: int) -> list:
        tab = _MIM_TAB  # bottom plate past the capacitor, to land a via on
        shapes = [_rect(-_MIM_BOTTOM, -_MIM_BOTTOM, w + _MIM_BOTTOM + tab, h + _MIM_BOTTOM,
                        self.bottom),
                  _rect(0, 0, w, h, self.plate)]
        pitch = self.cutSize + self.cutSpace
        for i in range(max(1, (w - 2 * self.cutInset + self.cutSpace) // pitch)):
            for j in range(max(1, (h - 2 * self.cutInset + self.cutSpace) // pitch)):
                x, y = self.cutInset + i * pitch, self.cutInset + j * pitch
                shapes.append(_rect(x, y, x + self.cutSize, y + self.cutSize, self.cut))
        shapes.append(_rect(0, 0, w, h, self.top))
        shapes.append(_pin(0, 0, w, h, "c0", self.top))
        shapes.append(_pin(w + _MIM_BOTTOM, -_MIM_BOTTOM, w + _MIM_BOTTOM + tab, h + _MIM_BOTTOM,
                           "c1", self.bottom))
        return shapes


class cap_mim_m3_1(_mimCapacitor):
    """sky130_fd_pr__cap_mim_m3_1: MIM capacitor between metal 3 and metal 4."""


class cap_mim_m3_2(_mimCapacitor):
    """sky130_fd_pr__cap_mim_m3_2: MIM capacitor between metal 4 and metal 5."""

    plate, bottom, cut, top = "cap2m", "met4", "via4", "met5"
    cutSize, cutSpace, cutInset = 800, 800, 310


# the registry the layout editor looks cells up in
pcells = {
    "nfet_01v8": nfet_01v8,
    "nfet_01v8_lvt": nfet_01v8_lvt,
    "pfet_01v8": pfet_01v8,
    "pfet_01v8_lvt": pfet_01v8_lvt,
    "pfet_01v8_hvt": pfet_01v8_hvt,
    "nfet_g5v0d10v5": nfet_g5v0d10v5,
    "pfet_g5v0d10v5": pfet_g5v0d10v5,
    "cap_mim_m3_1": cap_mim_m3_1,
    "cap_mim_m3_2": cap_mim_m3_2,
    "res_high_po_0p35": res_high_po_0p35,
    "res_high_po_0p69": res_high_po_0p69,
    "res_high_po_1p41": res_high_po_1p41,
    "res_high_po_2p85": res_high_po_2p85,
    "res_high_po_5p73": res_high_po_5p73,
    "res_xhigh_po_0p35": res_xhigh_po_0p35,
    "res_xhigh_po_0p69": res_xhigh_po_0p69,
    "res_xhigh_po_1p41": res_xhigh_po_1p41,
    "res_xhigh_po_2p85": res_xhigh_po_2p85,
    "res_xhigh_po_5p73": res_xhigh_po_5p73,
}
