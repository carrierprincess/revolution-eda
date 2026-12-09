# SKY130 kit

A kit for SkyWater's open 130 nm CMOS process, being built up from the earlier stub. The layer
numbers and rule values are read from SkyWater's published process documents (Apache 2.0).

**This is not sign-off data.** The rule table is a reading of the published rules into
RevoEDA's table format. It has not been run against the foundry decks.

## What is here

| Part | State |
| --- | --- |
| Layers | The full published SKY130 layer map, 142 layer and datatype pairs: the drawn stack from wells to metal 5 and the redistribution layer, implants, resistor, device and area markers, pins, labels, short and block markers, fill and fill blockages. |
| Design rules | 293 checks under 227 rule names: wells, diffusion and tap, poly, implants, contacts, local interconnect, metal 1 to 5 and their vias, 5 V and threshold layers. |
| Devices | Nineteen cells, each with a symbol, a layout cell and extraction. Seven transistors with multi-finger cells: 1.8 V NMOS and PMOS, their low-threshold versions, the high-threshold PMOS, and the 5 V NMOS and PMOS. Ten precision poly resistors: 300 and 2000 ohm/square, each in five fixed widths. Two MIM capacitors. Extraction knows the SKY130 devices: the 1.8 V transistors in standard, low and high threshold, the 3.3 V and 5 V native ones, the 5 V and 16 V extended-drain ones, and the narrow standard-cell transistors; the three varactors; all eight junction diodes and the photodiode; NPN and PNP bipolar transistors with their fixed-size models; and generic poly, diffusion, isolated p-well, local interconnect and metal 1 to 5 resistors. A p-well inside deep n-well is its own net, not the substrate. Medium-threshold, ESD, SONOS, SRAM and 20 V transistors follow the same rules but have no test layout yet, and an SRAM pull-down comes out as a pass transistor. Finger capacitors and inductors are reported as not extracted. |
| Models | Every device. The transistors come in five process corners (tt, ff, ss, sf, fs) and an `mc` section in which every transistor and poly resistor draws its own mismatch for Monte Carlo; resistors and capacitors are typical only. A testbench's first PVT corner picks the section. See `models/ngspice/NOTICE.md`. |
| Example | An inverter and a five-stage ring oscillator made of five placed inverters, each with a layout, a schematic and a testbench. |
| Wiring extraction | Resistance and capacitance of poly, local interconnect and metal 1 to 5, five corners. See the limits below. |

## The memory core

SkyWater publishes its periphery rules. Rules it flags as periphery-only are not reported
inside the `areaid.core` marker, and the published rules about that marker's boundary are
checked. The rules that apply inside a memory core are not published, so nothing is checked
there in their place.

Core cells are drawn with mask add and mask drop shapes on the diffusion, poly and local
interconnect masks. The kit has those layers, a contact may land on an added shape, and
such shapes outside a core marker are reported (x.9).

`foundry_cells/sram` holds SkyWater's single-port SRAM cell (see `foundry_cells/NOTICE.md`).
Tiled four by four with alternate columns and rows mirrored, no rule is broken inside the
array. The array's outer edge is reported, because the cell is cut for neighbors there; a
real array closes that edge with the library's edge cells, which the kit does not have yet.

## Antenna, density and high-voltage rules

- Antenna rules (`ar.*`) follow SkyWater's published ratios for the five-metal stack: the
  sidewall area of each wiring layer, or the area of each cut layer, against the gate area
  on the same net as it stands when that layer is etched. A diffusion on the net raises the
  limit as published, and a net tied to a substrate tap is not checked.
- Density (`pd.*`) is checked in 700 um windows stepped by 70 um, with the limits the open
  PDK installer's density check uses, counting each layer's drawn shapes together with its
  fill purpose, as that check does. SkyWater's published sheet names an oxide density
  without defining it, so its own figure is not used. A layout smaller than one window is
  not checked. The kit does not generate fill.
- The high-voltage rules (`hv.*`) apply to sources and drains marked with `diff.hv`, to
  poly and nwell on their nets, and to gates beside them. A source or drain wired to a
  marked one must carry the marker too (hv.X.1). No cell of the kit draws the marker;
  `revoedaEditor/tests/test_sky130_rules.py` breaks and keeps each of these rules on a
  small drawn case.

## Rules that are not checked

These need measurements the rule engine does not have yet, or apply only to special cells:

- Metal slotting, and the spacing of an edge where tap abuts diffusion (difftap.7).
- High-voltage rules that depend on a text tag or on a resistor or diode being on the net
  (hv.nwell.1, hv.diff.1b, hv.diff.3b), and the 12 V marker rules.
- MIM capacitor rules. SkyWater's published sheet gives no values for them; the capacitor
  cells use a 0.14 um bottom-plate and contact margin, which is not checked.
- Contact count of precision resistors (rpm.1g to rpm.1k). The 2000 ohm/square implant has
  no published sheet; it is checked with the 300 ohm/square rules.
- Rules of the copper metal option and the current-density comparisons, which do not
  apply to the aluminum process this kit describes.
- Rules of devices the kit does not have: extended-drain transistors, varactors, finger
  capacitors, the photodiode, fuses and the redistribution layer.
- Rules written for named foundry cells or for test modules.
- Inductor, pad, passivation and seal ring rules.

## Tiny Tapeout

`tinytapeout/` holds Tiny Tapeout's analog tile templates and the limits that go with them
(see the notice there). With this kit active, the layout editor has a Tiny Tapeout menu under
Utilities:

- **New Tile** makes a layout cell holding the frame of a tile: the boundary, every pin on
  metal 4 where the template puts it, the power stripes, and each unused digital output tied
  to ground through metal 3. Place the design in that cell and wire it to the `ua` pins and
  the stripes.
- **Write Project Folder** writes the open layout as a Tiny Tapeout project: `gds/`, `lef/`,
  `src/project.v`, `info.yaml`, `docs/info.md` and the workflow file. It then checks the top
  cell name, cell names, the layers a project may not use, the boundary, every pin, the power
  stripes, and that the analog pins wired are the analog pins asked for.

Tiny Tapeout's own design rule check runs in its workflow when the folder is pushed to a
GitHub repository made from its analog template. A five-stage ring oscillator tile written
this way passes that workflow, precheck included:
[carrierprincess/tt-revoeda-ring5](https://github.com/carrierprincess/tt-revoeda-ring5).
It has not been entered in a shuttle. The metal 4 keep-out in the LEF file leaves the pins
and stripes open and blocks the rest of the tile; the precheck reads the LEF file but does
not assemble a chip around it, so compare it with a LEF file from an accepted project
before a real submission.

## Wiring extraction

`pex/sky130.json` holds sheet and cut resistance and wire capacitance for poly, local
interconnect and the five metals, in five process corners (see `pex/NOTICE.md` for the
source). Limits:

- Capacitance is counted to the substrate and to the layer directly below only.
- Every contact to local interconnect uses the poly contact resistance; diffusion
  contacts are not separated.
- Diffusion and well resistance are not extracted.

## Layer order

Saved layouts refer to a layer by its position in `layoutLayers.py`, so that list is
append-only: new layers go at the end.
