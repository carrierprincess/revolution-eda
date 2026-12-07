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

RevoEDA is a desktop suite for custom integrated circuit design: schematic, symbol and layout
editors, layout generated from the schematic, built-in checks and SPICE simulation, in one
window. It is written in Python with PySide6.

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
      <img src="docs/assets/screenshots/sram.png" alt="An array of SRAM cells in the layout editor" />
      <br /><strong>Import.</strong> SkyWater's SRAM cell with its strap and edge cells, tiled
      eight by eight and read in from a GDS file.
    </td>
  </tr>
</table>

## Status (December 2026)

| Area | State |
| --- | --- |
| Schematic and symbol editors | Working |
| Layout editor, parametric cells, layout from schematic | Working |
| Design rule check | Built in, read from a table in the kit. Width, spacing, enclosure, end cap, area, channel size, angles and grid; antenna ratios traced by net; density in windows; rules that apply only outside a memory core marker. |
| Layout versus schematic | Built in. Transistors, resistors and capacitors; flat cells. Problems are listed and highlighted in the layout. |
| Parasitic extraction | Built in. Wiring capacitance and wiring resistance, written as a post-layout netlist. Not compared with a reference extractor. |
| Simulation | ngspice, from a testbench, with a Post-layout switch and a choice of process corner where the kit has them. Waveform viewer included. |
| GDS import and export | Working. Shapes on layers the kit does not have are left out on import and listed. |
| Tiny Tapeout | SKY130 analog tiles: start a layout from Tiny Tapeout's tile template, then write the project folder (layout, LEF, Verilog module, `info.yaml`, workflow). Names, layers, boundary, pins and analog pins are checked on the spot. A [ring oscillator tile](https://github.com/carrierprincess/tt-revoeda-ring5) written this way passes Tiny Tapeout's precheck. |
| Windows and Linux portable builds | Scripts exist. The current build has not been tested on Windows. |

No external layout tool is needed for the checks above.

## Process kits

| Kit | Contents |
| --- | --- |
| IHP SG13G2 | Full device library, models, rule and extraction tables, capacitance data. The reference kit. |
| SKY130 | Layer stack to metal 5 and nineteen devices (seven transistors, ten precision poly resistors, two MIM capacitors) with symbols, layout cells, extraction and models in five corners. 290 design rule checks under 224 rule names, taken from SkyWater's published rules: 213 of the 601 published periphery rules, the 13 antenna rules, and density. Wiring resistance and capacitance extraction. SkyWater's SRAM cell is included and passes the rules inside a tiled array. See `sky130_pdk/README.md` for what is and is not checked. |
| GF180MCU (stub) | Two transistors with symbols, layout cells and typical-corner models; under twenty rules. |
| Generic CMOS (`defaultPDK`) | Generic layers for trying the editors without a foundry kit. |

The stub kits exist to show that nothing in RevoEDA depends on one process. They are not
sign-off data.

## Try it

    poetry install
    poetry run revoeda

Then **File > Open Example** and pick a kit: each opens a finished inverter with schematic,
layout and testbench. The IHP and SKY130 examples also hold `ring5`, a five-stage ring
oscillator built from five placed copies of that inverter. **File > New Project** starts an empty project on any kit. Simulation
needs `ngspice` on the path.

## Known gaps

- Checks have been run on small cells only (ten transistors, and a 4 x 4 SRAM array). The only
  outside comparison is one ring oscillator tile, which passes both this table and the design rule
  checks in Tiny Tapeout's precheck; a layout with known errors has not been run through both.
- The SKY130 table leaves out the rules of devices the kit does not have, and the rules
  for the inside of a memory core, which SkyWater does not publish. Density is checked
  but fill is not generated.
- Tiny Tapeout: one small tile has passed Tiny Tapeout's precheck; none has been entered in a shuttle
  or fabricated. There is no top-level schematic or layout versus schematic for a whole tile. SKY130
  analog tiles only.
- Layout versus schematic compares placed cells flat, and does not handle bipolar transistors
  or diodes.
- Extraction treats diffusion as ideal and places coupling capacitance between whole nets.
- No Monte Carlo. A testbench runs one process corner at a time.

## License and origin

Mozilla Public License 2.0. RevoEDA is an independent fork of
[`eskiyerli/revolution-eda`](https://github.com/eskiyerli/revolution-eda); see `LICENSE.txt`. Bundled model files keep their own licenses (see each kit's `NOTICE.md`).
