# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor

from quantiphy import Quantity

import revoedaEditor.backend.dataDefinitions as ddef
from revoedaEditor.backend.pdkLoader import lazyPDKModule

fabproc = lazyPDKModule("process")

laylyr = lazyPDKModule("layoutLayers")

# common process parameters
dbu = 1000  # distance between two points, 1um/1000=1n
snapGrid = 0.05  # 0.05 um
majorGrid = 0.1  # 0.1 um
layoutScaler = 1e6 * dbu
gdsUnit = Quantity("1 um")
gdsPrecision = Quantity("1 nm")

# Some predefined rules
# via defintions
# The optional bottomLayer/topLayer plus enclosure values (in um) let a via
# render its connecting metal layers with enough coverage around the cut.
con = ddef.viaDefTuple(
    "con", laylyr.contactLayer_drw, "", "0.1", "10", "0.1", "10", "0.1", "10",
    bottomLayer=laylyr.activeLayer_drw,
    topLayer=laylyr.m1Layer_drw,
    bottomEnclosure=0.0,
    topEnclosure=0.06,
)
v1 = ddef.viaDefTuple(
    "v1", laylyr.via1Layer_drw, "", "0.2", "10", "0.2", "10", "0.1", "10",
    bottomLayer=laylyr.m1Layer_drw,
    topLayer=laylyr.m2Layer_drw,
    bottomEnclosure=0.06,
    topEnclosure=0.06,
)
processVias = [con, v1]
processViaNames = [item.name for item in processVias]

po_path = ddef.layoutPathDefTuple(
    "po", laylyr.poLayer_drw, "", 0.13, 10.0, 0.0, 0.0, 0.1, 10.0
)
m1_path = ddef.layoutPathDefTuple(
    "m1", laylyr.m1Layer_drw, "", 0.2, 10.0, 0.0, 0.0, 0.1, 10.0
)
m2_path = ddef.layoutPathDefTuple(
    "m2", laylyr.m2Layer_drw, "", 0.2, 10.0, 0.0, 0.0, 0.1, 10.0
)
processPaths = [m1_path, m2_path, po_path]
processPathNames = [item.name for item in processPaths]
