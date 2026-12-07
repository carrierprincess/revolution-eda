# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Process settings of the GF180MCU (stub) kit."""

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
        "contact", _L[("contact", "drawing")], "", "0.22", "10", "0.22", "10", "0.25", "10",
        bottomLayer=_L[("comp", "drawing")], topLayer=_L[("metal1", "drawing")],
        bottomEnclosure=0.06, topEnclosure=0.06,
    ),
    ddef.viaDefTuple(
        "via1", _L[("via1", "drawing")], "", "0.26", "10", "0.26", "10", "0.26", "10",
        bottomLayer=_L[("metal1", "drawing")], topLayer=_L[("metal2", "drawing")],
        bottomEnclosure=0.06, topEnclosure=0.06,
    ),
]
processViaNames = [item.name for item in processVias]

processPaths = [
    ddef.layoutPathDefTuple("poly2", _L[("poly2", "drawing")], "", 0.28, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("metal1", _L[("metal1", "drawing")], "", 0.23, 10.0, 0.0, 0.0, 0.1, 10.0),
    ddef.layoutPathDefTuple("metal2", _L[("metal2", "drawing")], "", 0.28, 10.0, 0.0, 0.0, 0.1, 10.0),
]
processPathNames = [item.name for item in processPaths]
