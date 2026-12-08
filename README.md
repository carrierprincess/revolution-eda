<div align="center">
  <img src="docs/assets/revoeda-banner.png" alt="RevoEDA" width="100%" />

  <h3>Open Custom IC Schematic, Layout, SDL &amp; SPICE Design Suite</h3>

  <p>
    <img alt="License: MPL 2.0" src="https://img.shields.io/badge/license-MPL--2.0-38bdf8?style=flat-square" />
    <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-f59e0b?style=flat-square" />
    <img alt="PySide6" src="https://img.shields.io/badge/ui-PySide6-22c55e?style=flat-square" />
    <img alt="Linux and Windows" src="https://img.shields.io/badge/platform-Linux%20%7C%20Windows-94a3b8?style=flat-square" />
    <img alt="Status: work in progress" src="https://img.shields.io/badge/status-work%20in%20progress-ef4444?style=flat-square" />
  </p>
</div>

---

> [!WARNING]
> **Work in progress.** RevoEDA is under heavy development and is not ready for real design work.
> Do not rely on its results for a tapeout, and keep backups of any design you open with it.

RevoEDA is a desktop suite for custom integrated circuit design. Draw the schematic, lay it
out, check it, extract it and simulate it in one window. It is written in Python with PySide6.

<p align="center">
  <img src="docs/assets/screenshots/overview.png" alt="Schematic and layout of a ring oscillator side by side" width="100%" />
  <br /><em>The SKY130 ring oscillator example: schematic and layout in one workspace.</em>
</p>

## One flow, one window

<p align="center">
  <img src="docs/assets/flow.svg" alt="Schematic, layout, check, extract, simulate" width="100%" />
</p>

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/schematic.png" alt="Schematic of a five-stage ring oscillator" />
      <br /><strong>Draw.</strong> The schematic of the ring oscillator: five inverters from the
      SKY130 device library.
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/layout.png" alt="Layout of the same ring oscillator" />
      <br /><strong>Lay out.</strong> The layout of that schematic, each layer in its own color
      and hatch.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/lvs.png" alt="Layout versus schematic panel with a net highlighted" />
      <br /><strong>Check.</strong> Layout versus schematic lists devices and nets; picking a net
      lights it up in the layout.
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/parasitics.png" alt="Parasitics panel listing capacitance per net" />
      <br /><strong>Extract.</strong> Wiring capacitance per net, to the substrate and to each
      neighbor, with wiring resistance.
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <img src="docs/assets/screenshots/waveforms.png" alt="Waveform viewer showing the ring oscillator running" />
      <br /><strong>Simulate.</strong> The testbench runs in ngspice and plots in the built-in
      waveform viewer, before or after layout.
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <img src="docs/assets/screenshots/routing.png" alt="A foundry flip-flop with routed wires and vias on it" />
      <br /><strong>Route.</strong> One stage of a ten-stage divider made of SkyWater flip-flops.
      The first-metal wires and their contacts were drawn by Route All From Schematic.
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <img src="docs/assets/screenshots/sram.png" alt="An array of SRAM cells in the layout editor" />
      <br /><strong>Import.</strong> SkyWater's SRAM cell with its strap and edge cells, tiled
      eight by eight and read in from a GDS file.
    </td>
  </tr>
</table>

## What works (December 2026)

| Area | State |
| --- | --- |
| Schematic and symbol editors | Working. |
| Layout editor | Working, with parametric cells. Devices are created from the schematic and kept in step with it, with flylines and cross-probing. |
| Placement | **Create > Place From Schematic** creates what the schematic holds and places it. Standard cells are abutted in rows folded toward a square, alternate rows upside down to share a supply rail, with well taps where the kit names a tap cell. Transistors go in an n-channel row and a p-channel row, each with a strip of taps. Transistors of one size that share a source or drain net are abutted on that contact, mirrored where needed, and an n-channel gate under a p-channel gate of the same net is joined to it by a strap of poly with one contact; other gates get a contact each. A differential pair or a current mirror found in the schematic is placed mirrored about its shared source, and the two rows' pairs stand on one axis. Straps join each supply's rails across folded cell rows. The layout's pins are made too. |
| Wiring | **Create > Route Wire** routes one wire between two clicked points, around other nets' metal and across layers with vias. Resting the pointer on the net to reach shows the route before it is drawn, and a click on empty space on the way adds a point the wire must pass. **Create > Route All From Schematic** does that for every net the schematic connects and the layout has not, the supplies last. A net that is blocked is tried again with a nearby net moved out of its way. A wire drawn by hand starts on the metal under the cursor at its legal width. |
| Checks while drawing | Spacing and width against the kit's rules, and shorts: joining two different nets is flagged, with unnamed nets known from the schematic. Off, notify or enforce. |
| Design rule check | Built in; rules come from a table in the kit. |
| Layout versus schematic | Built in, for transistors, resistors and capacitors. Mismatches are listed and highlighted. |
| Parasitic extraction | Built in: wiring capacitance and resistance, written as a post-layout netlist. |
| Simulation | ngspice from a testbench, before or after layout, per process corner. Waveform viewer included. |
| GDS import and export | Working. Shapes on layers the kit lacks are skipped on import and listed. |
| Standard cells | SKY130: **File > Add Standard Cells** fetches foundry cells by name, each with its layout, netlist and a symbol, ready to place, simulate and compare. |
| Tiny Tapeout | SKY130 analog tiles: start from the tile template or import a published project from GitHub, then write the project folder. A [ring oscillator tile](https://github.com/carrierprincess/tt-revoeda-ring5) made this way, with a divide-by-1024 built from foundry flip-flops, passes Tiny Tapeout's precheck. |
| Portable builds | Scripts exist for Linux and Windows. The current build is untested on Windows. |

The checks need no external layout tool.

## Process kits

| Kit | Contents |
| --- | --- |
| IHP SG13G2 | The reference kit: full device library, models, rule and extraction tables. |
| SKY130 | Nineteen devices in five corners, 293 design rule checks, extraction, and SkyWater's SRAM cell. Details and limits in [`sky130_pdk/README.md`](sky130_pdk/README.md). |
| GF180MCU | A stub: two transistors and under twenty rules. |
| Generic CMOS (`defaultPDK`) | Generic layers for trying the editors without a foundry kit. |

The stub and generic kits show that RevoEDA is not tied to one process. They are not sign-off
data.

## Try it

    poetry install
    poetry run revoeda

1. **File > Open Example** and pick a kit. Each opens a finished inverter with schematic,
   layout and testbench; IHP and SKY130 also include `ring5`, a five-stage ring oscillator, and SKY130 adds `ring5en`, the same ring with an enable and an output buffer.
2. **File > New Project** starts an empty project on any kit.

Simulation needs `ngspice` on the path.

## Known gaps

- **Scale.** Checks have run only on small cells: a row of ten flip-flops (284 transistors) and
  a 4 x 4 SRAM array.
- **Outside comparison.** One ring oscillator tile passes both RevoEDA's rules and Tiny
  Tapeout's precheck. An earlier version of it passed RevoEDA's rules and failed the precheck:
  its flip-flops stood too far from a well tap, a rule RevoEDA did not have. That rule has been
  added; others like it may be missing.
- **SKY130 rules.** 215 of the 601 published periphery rules are covered. Rules for devices the
  kit lacks, and for the inside of a memory core, are not. Density is checked; fill is not
  generated.
- **Tiny Tapeout.** SKY130 analog tiles only. No tile has entered a shuttle or been fabricated,
  and there is no layout versus schematic for a whole tile.
- **Layout versus schematic.** Compares placed cells flat; no bipolar transistors or diodes.
- **Routing.** One net at a time. The preview is computed when the pointer rests, in the
  window's own thread, so a large layout makes it lag. A net that is blocked gets a few more tries, each with one
  nearby net taken out and routed again; it does not search further than that, and what still
  fails is reported. Signal wires are the smallest legal width. Supplies get double-width wire
  where it fits, plain width where it does not, and a strap across folded cell rows; none of
  that is sized for a current, and vias on wide wire are still single cuts. Antenna rules are
  checked only afterwards. Layout
  cells are matched to the schematic by instance name.
- **Placement.** Cells are ordered by their wiring and transistors left to right as the
  schematic draws them; neither order is optimized, and only the schematic's x is used. Transistors share a
  contact only with a neighbor of the same cell and width that has one finger, the shared
  contact is always kept, and runs are found greedily, not as the longest possible. Matching
  goes no further than mirroring a pair about one axis: no common centroid, no dummies, no
  guard rings, and the wires of a pair are not routed to match; resistors and capacitors are
  only set side by side. Nothing is placed to a given outline.
- **Extraction.** Diffusion is treated as ideal, coupling capacitance is placed between whole
  nets, and results have not been compared with a reference extractor.
- **Simulation.** One process corner per run; no Monte Carlo.

## License and origin

Mozilla Public License 2.0; see `LICENSE.txt`. RevoEDA is an independent fork of
[`eskiyerli/revolution-eda`](https://github.com/eskiyerli/revolution-eda). Bundled model files
keep their own licenses, listed in each kit's `NOTICE.md`.
