<div align="center">
  <img src="docs/assets/revoeda-banner.png" alt="RevoEDA" width="100%" />

  <h3>Open Custom IC Schematic, Layout, SDL &amp; SPICE Design Suite</h3>
</div>

---

> [!WARNING]
> **Work in progress.** RevoEDA is under heavy development and is not ready for real design work.
> Do not rely on its results for a tapeout, and keep backups of any design you open with it.

RevoEDA is a desktop suite for custom integrated circuit design: schematic, symbol and layout
editors, layout generated from the schematic, built-in checks and SPICE simulation, in one
window. It is written in Python with PySide6.

## Status (December 2026)

| Area | State |
| --- | --- |
| Schematic and symbol editors | Working |
| Layout editor, parametric cells, layout from schematic | Working |
| Design rule check | Built in. Width, spacing, enclosure, end cap, area and a few more rule kinds, read from a table in the kit. |
| Layout versus schematic | Built in. Transistors, resistors and capacitors; flat cells. Problems are listed and highlighted in the layout. |
| Parasitic extraction | Built in. Wiring capacitance and wiring resistance, written as a post-layout netlist. Not compared with a reference extractor. |
| Simulation | ngspice, from a testbench, with a Post-layout switch. Waveform viewer included. |
| GDS import and export | Working |
| Windows and Linux portable builds | Scripts exist. The current build has not been tested on Windows. |

No external layout tool is needed for the checks above.

## Process kits

| Kit | Contents |
| --- | --- |
| IHP SG13G2 | Full device library, models, rule and extraction tables, capacitance data. The reference kit. |
| SKY130 (stub) | Two transistors with symbols, layout cells and typical-corner models; under twenty rules. |
| GF180MCU (stub) | Two transistors with symbols, layout cells and typical-corner models; under twenty rules. |
| Generic CMOS (`defaultPDK`) | Generic layers for trying the editors without a foundry kit. |

The stub kits exist to show that nothing in RevoEDA depends on one process. They are not
sign-off data.

## Try it

    poetry install
    poetry run revoeda

Then **File > Open Example** and pick a kit: each opens a finished inverter with schematic,
layout and testbench. **File > New Project** starts an empty project on any kit. Simulation
needs `ngspice` on the path.

## Known gaps

- Checks have been run on small cells only; rule tables are far smaller than a foundry deck.
- Layout versus schematic does not handle hierarchy in the layout, bipolar transistors or diodes.
- Extraction treats diffusion as ideal and places coupling capacitance between whole nets.
- No Monte Carlo or corner management beyond what the model files provide.

## License and origin

Mozilla Public License 2.0. RevoEDA is an independent fork of
[`eskiyerli/revolution-eda`](https://github.com/eskiyerli/revolution-eda); see `LICENSE.txt`. Bundled model files keep their own licenses (see each kit's `NOTICE.md`).
