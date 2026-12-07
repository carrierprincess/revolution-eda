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
| Layout editor | Working, with parametric cells. Devices are created from the schematic and kept in step with it, with flylines and cross-probing; placing and wiring them is done by hand. |
| Design rule check | Built in; rules come from a table in the kit. |
| Layout versus schematic | Built in, for transistors, resistors and capacitors. Mismatches are listed and highlighted. |
| Parasitic extraction | Built in: wiring capacitance and resistance, written as a post-layout netlist. |
| Simulation | ngspice from a testbench, before or after layout, per process corner. Waveform viewer included. |
| GDS import and export | Working. Shapes on layers the kit lacks are skipped on import and listed. |
| Standard cells | SKY130: **File > Add Standard Cells** fetches foundry cells by name, each with its layout, netlist and a symbol, ready to place, simulate and compare. |
| Tiny Tapeout | SKY130 analog tiles: start from the tile template or import a published project from GitHub, then write the project folder. A [ring oscillator tile](https://github.com/carrierprincess/tt-revoeda-ring5) made this way passes Tiny Tapeout's precheck. |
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

- **Scale.** Checks have run only on small cells: ten transistors and a 4 x 4 SRAM array.
- **Outside comparison.** One ring oscillator tile passes both RevoEDA's rules and Tiny
  Tapeout's precheck. No layout with known errors has been run through both.
- **SKY130 rules.** 215 of the 601 published periphery rules are covered. Rules for devices the
  kit lacks, and for the inside of a memory core, are not. Density is checked; fill is not
  generated.
- **Tiny Tapeout.** SKY130 analog tiles only. No tile has entered a shuttle or been fabricated,
  and there is no layout versus schematic for a whole tile.
- **Layout versus schematic.** Compares placed cells flat; no bipolar transistors or diodes.
- **Extraction.** Diffusion is treated as ideal, coupling capacitance is placed between whole
  nets, and results have not been compared with a reference extractor.
- **Simulation.** One process corner per run; no Monte Carlo.

## License and origin

Mozilla Public License 2.0; see `LICENSE.txt`. RevoEDA is an independent fork of
[`eskiyerli/revolution-eda`](https://github.com/eskiyerli/revolution-eda). Bundled model files
keep their own licenses, listed in each kit's `NOTICE.md`.
