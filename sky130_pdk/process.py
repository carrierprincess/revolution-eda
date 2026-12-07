# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Process settings of the SKY130 kit."""

from quantiphy import Quantity

import revoedaEditor.backend.dataDefinitions as ddef
from revoedaEditor.backend.pdkLoader import lazyPDKModule

_L = lazyPDKModule("layoutLayers").LAYERS

dbu = 1000  # scene units per micrometer
snapGrid = 0.005
majorGrid = 0.1
layoutScaler = 1e6 * dbu
gdsUnit = Quantity("1 um")
gdsPrecision = Quantity("1 nm")

processVias = [
    ddef.viaDefTuple(
        "licon", _L[("licon1", "drawing")], "", "0.17", "10", "0.17", "10", "0.17", "10",
        bottomLayer=_L[("diff", "drawing")], topLayer=_L[("li1", "drawing")],
        bottomEnclosure=0.06, topEnclosure=0.08,
    ),
    ddef.viaDefTuple(
        "polycon", _L[("licon1", "drawing")], "", "0.17", "10", "0.17", "10", "0.17", "10",
        bottomLayer=_L[("poly", "drawing")], topLayer=_L[("li1", "drawing")],
        bottomEnclosure=0.08, topEnclosure=0.08,
    ),
    ddef.viaDefTuple(
        "mcon", _L[("mcon", "drawing")], "", "0.17", "10", "0.17", "10", "0.19", "10",
        bottomLayer=_L[("li1", "drawing")], topLayer=_L[("met1", "drawing")],
        bottomEnclosure=0.0, topEnclosure=0.06,
    ),
    ddef.viaDefTuple(
        "via", _L[("via", "drawing")], "", "0.15", "10", "0.15", "10", "0.17", "10",
        bottomLayer=_L[("met1", "drawing")], topLayer=_L[("met2", "drawing")],
        bottomEnclosure=0.085, topEnclosure=0.085,
    ),
    ddef.viaDefTuple(
        "via2", _L[("via2", "drawing")], "", "0.2", "10", "0.2", "10", "0.2", "10",
        bottomLayer=_L[("met2", "drawing")], topLayer=_L[("met3", "drawing")],
        bottomEnclosure=0.085, topEnclosure=0.065,
    ),
    ddef.viaDefTuple(
        "via3", _L[("via3", "drawing")], "", "0.2", "10", "0.2", "10", "0.2", "10",
        bottomLayer=_L[("met3", "drawing")], topLayer=_L[("met4", "drawing")],
        bottomEnclosure=0.09, topEnclosure=0.065,
    ),
    ddef.viaDefTuple(
        "via4", _L[("via4", "drawing")], "", "0.8", "10", "0.8", "10", "0.8", "10",
        bottomLayer=_L[("met4", "drawing")], topLayer=_L[("met5", "drawing")],
        bottomEnclosure=0.19, topEnclosure=0.31,
    ),
]
processViaNames = [item.name for item in processVias]

processPaths = [
    ddef.layoutPathDefTuple("poly", _L[("poly", "drawing")], "", 0.15, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("li1", _L[("li1", "drawing")], "", 0.17, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("met1", _L[("met1", "drawing")], "", 0.14, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("met2", _L[("met2", "drawing")], "", 0.14, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("met3", _L[("met3", "drawing")], "", 0.3, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("met4", _L[("met4", "drawing")], "", 0.3, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("met5", _L[("met5", "drawing")], "", 1.6, 10.0, 0.0, 0.0, 0.1, 10.0),
]
processPathNames = [item.name for item in processPaths]

# The layers a wire may be routed on, lowest first. Poly is a path layer but
# not one to route on: it would cross diffusion and make transistors.
processRouteLayers = ["li1", "met1", "met2", "met3", "met4", "met5"]

# A strip of taps beside a row of transistors, in database units: how far from
# the devices it starts, its size, its implant and well margins, and its row of
# contacts with the wire over them. ``between`` separates the two rows.
processTapStrip = {
    "grid": 5, "offset": 600, "height": 410, "minWidth": 730, "implant": 125, "well": 180,
    "cut": 170, "cutInset": 120, "cutPitch": 340, "wireEnd": 80, "minWire": 330,
    "between": 1400,
}

# A contact on a transistor's gate, in database units: a poly pad ``pad`` wide
# reaching ``polyEnd`` past the cut, the cut ``fromGate`` beyond the gate's
# end, and the layer that must cover a cut on poly with its margin.
processGateContact = {
    "grid": 5, "cut": 170, "pad": 330, "fromGate": 170, "polyEnd": 80,
    "cover": 100, "coverLayer": "npc",
}
