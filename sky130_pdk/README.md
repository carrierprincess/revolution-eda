# SKY130 kit

A kit for SkyWater's open 130 nm CMOS process, being built up from the earlier stub. The layer
numbers and rule values are read from SkyWater's published process documents (Apache 2.0).

**This is not sign-off data.** The rule table is a reading of the published rules into
RevoEDA's table format. It has not been run against the foundry decks.

## What is here

| Part | State |
| --- | --- |
| Layers | The drawn stack from wells to metal 5, implants, resistor and device markers, pins and labels. |
| Design rules | 124 checks under 122 rule names: wells, diffusion and tap, poly, implants, contacts, local interconnect, metal 1 to 5 and their vias, 5 V and threshold layers. |
| Devices | `nfet_01v8` and `pfet_01v8` with symbols and single-finger layout cells. Extraction also recognizes the 5 V transistors. |
| Models | Typical corner only (see `models/ngspice/NOTICE.md`). |
| Wiring extraction | Not yet. |

## Rules that are not checked

These need measurements the rule engine does not have yet, or apply only to special cells:

- Minimum channel width (difftap.2) and 5 V gate length (hvpoly.13).
- Spacing of wide metal (m1.3, m2.3, m3.3, m4.5), slotting and pattern density.
- Tap width where it abuts diffusion (difftap.4, difftap.5, difftap.7).
- Implant enclosure margins (nsd.5, psd.5, psd.7); cover and overlap are checked.
- Deep nwell enclosure (nwell.5, nwell.6, nwell.7) and latch-up tap distance (nwell.4).
- Antenna, capacitor, inductor, pad, seal ring and memory-cell rules.

## Layer order

Saved layouts refer to a layer by its position in `layoutLayers.py`, so that list is
append-only: new layers go at the end.
