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
| Layout editor | Working, with parametric cells, flylines and cross-probing to the schematic. |
| Placement | **Create > Place From Schematic**: standard cells in folded, tapped rows with supply straps; transistors in n- and p-channel rows with shared diffusion, poly gate straps, and matched pairs mirrored on one axis. |
| Wiring | **Create > Route Wire** routes between two clicks, with a preview and optional bend points. **Create > Route All From Schematic** routes every open net and retries blocked ones. |
| Checks while drawing | Spacing, width and shorts against the kit's rules. Off, notify or enforce. |
| Design rule check | Built in; rules come from a table in the kit. |
| Layout versus schematic | Built in, for transistors, resistors and capacitors. Mismatches are highlighted. |
| Parasitic extraction | Built in: wiring resistance and capacitance, as a post-layout netlist. |
| Simulation | ngspice from a testbench, before or after layout, per corner. Waveform viewer included. |
| GDS import and export | Working. Layers the kit lacks are skipped on import and listed. |
| Xschem import and export | **File > Import** reads xschem schematics and symbols into native views, hierarchy included. Simulation command blocks come in as netlist text. What cannot be carried over is counted in the import's report. The schematic editor's **File > Export Xschem Schematic** writes a schematic, its symbols and the schematics under it as `.sch` and `.sym` files. |
| Checks from the command line | `revoeda drc LAYOUT` and `revoeda lvs LAYOUT NETLIST` run the kit's design rules, or compare a GDS or OASIS layout with a SPICE netlist, with no window. `--pdk` names the kit, `--report` writes the result as JSON, and the exit status is 0 for clean or matching, 1 for violations or a mismatch, and 2 when the check could not be run, so a script or a build can act on it. |
| Density fill | **Check > Generate Fill** in the layout editor, and `revoeda fill LAYOUT -o FILE` from the command line, add fill squares to the layers that have a density rule and a fill layer in the kit, so that every window comes within the rule. The squares are sized and spaced from the layer's own width, space and area rules, keep their distance from what is drawn, and are held back beside large solid areas. They go in a cell of their own, `<cell>_fill`, placed once in the layout, so the fill is one item to select or delete, and generating again in the editor replaces it. It is a plain pattern made to pass the kit's rules, not a foundry's fill recipe, and it does not fill diffusion or poly. |
| Dark by default | The application is dark on every desktop, whatever the system's own colors, so layouts and layer colors look the same to everyone. Options > Theme switches to light or to the desktop's own colors at once and remembers the choice; `REVOEDA_THEME` (`dark`, `light` or `system`) in the environment or a project's `.env` overrides it. |
| RF port symbol | `analogLib/port` is a source with its own port number and reference impedance, so an S-parameter bench is drawn instead of typed. The starter project's `tb_atten` puts a 3 dB attenuator between two of them; Run Sim (F7) fills the S-Params and Smith tabs. Plot (F8) brings the last results back without running again. |
| Run with no setup | Run Sim (F7) on a schematic chooses the analyses from its sources: a transient for a source that moves, a DC sweep of the input, a frequency sweep for an AC source, S-parameters between ports, and the operating point. The setup window leads with three steps (add an analysis with one press, Run, Show Results), states each analysis as a sentence, and holds corner, temperature and variables in a Conditions form. The waveform window shows a tab only for an analysis that has results. |
| Results summary | The waveform window's Summary tab states what each analysis found: delay, rise and fall time, swing and frequency of a transient; switching threshold and peak gain of a DC sweep; gain, bandwidth and phase margin of a frequency sweep; S21, match, noise figure and stability of S-parameters; and the current and power drawn from each supply. A figure the run did not produce is left out. |
| One simulation window | The setup and the results share one window: Run and its companions across the top, the conditions, analyses and outputs in a column on the left, and the plots and the Summary, Corners and Monte Carlo tabs filling the rest. A button folds the setup away. Buttons are icons that say what they do in a tooltip. |
| Testbench from the command line | `revoeda --example sky130_pdk --run-testbench work/tb_ring5en` opens a kit's example, runs the testbench with no window, prints the status and the summary figures, and exits 0 when the simulation finished. |
| Drag to pan | Holding the middle mouse button and dragging slides the drawing in the schematic, symbol and layout editors alike. |
| Operating point on the drawing | After a run the DC voltage of each net is written on its wire, and beside each transistor its region (SAT, LIN, SUB or OFF) and drain current, colored by region. A cell's own schematic shows the block it was placed as. An edit grays the figures at once; with the Live DC switch on the testbench, the operating point is solved again half a second after the last edit and the figures come back up to date. |
| Update check | Once a day at start-up the app reads one small release file from revoeda.com and shows a quiet banner when a newer release is out. Nothing about you or the machine is sent. Help > Check for Updates Automatically turns it off; Help > Check for Updates asks on the spot. |
| Corners and temperatures | Tick "and every other corner" or name further temperatures in the setup window and a finished run is repeated at each point, several at a time. The Corners tab lays every figure of the summary side by side, one column a point, with the spread and where its ends fall. The IHP SG13G2 and SKY130 kits declare TT, FF, SS, SF and FS. |
| Monte Carlo | Set a number of samples in the setup window and a finished run is repeated that many times with the kit's process variation drawn at random (a different seed each time, on the kit's statistical model sections). The Monte Carlo tab gives each figure as designed, then its mean, standard deviation, lowest and highest over the samples. The IHP SG13G2 kit declares its statistical sections; a kit that names none is said so, not run. |
| Simulators shipped with a build | A build may carry simulators in a `simulators` folder beside the application, each described by a small JSON file (name, executable, arguments, libraries, netlist dialect, analyses). They appear in the simulator list with no change to the application; one marked preferred is used on Auto when it can run every analysis asked for. `REVOEDA_SIMULATOR_PATH` names further folders, or `none` to turn them off. |
| Magic layout import and export | **File > Import** reads `.mag` layouts and the cells they place; the layout editor's **Export** menu writes them. Mask layers (implants, wells, contact cuts) are worked out both ways by the rules in the kit's own technology file. |
| LEF and DEF | **File > Import** reads LEF cell abstracts (pins, blockages, outline) and DEF designs (placed cells, pins, wires and vias) as layouts. The layout editor's **Export** menu writes a layout as DEF: nets are found from the shapes, named from their text, and pick up the pins of placed cells they reach. |
| CIF | **File > Import** reads CIF layouts and the layout editor's **Export** menu writes them, with layer names tied to mask layers by the kit's technology file. |
| Standard cells | SKY130: **File > Add Standard Cells** fetches foundry cells by name with layout, netlist and symbol. |
| Tiny Tapeout | SKY130 analog tiles from a template or an imported project. A ring oscillator tile with a divide-by-1024 passes Tiny Tapeout's precheck. |
| Portable builds | Scripts for Linux and Windows. Untested on Windows. |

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

- **Scale.** Checked only on small cells: ten flip-flops (284 transistors) and a 4 x 4 SRAM array.
- **Outside comparison.** One ring oscillator tile passes Tiny Tapeout's precheck. An earlier
  version failed it on a well-tap rule RevoEDA lacked; others like it may be missing.
- **SKY130 rules.** 218 of 601 periphery rules. No fill generation.
- **Tiny Tapeout.** SKY130 analog tiles only; none fabricated. No whole-tile layout versus schematic.
- **Layout versus schematic.** Flat; no bipolar transistors or diodes.
- **Routing.** One net at a time, with a few retries for a blocked net. Supply wires are not
  sized for current; their vias get two cuts only where two fit. Antenna rules are checked only afterwards.
- **Placement.** Not optimized. Diffusion is shared only between like single-finger devices.
  Matching is mirroring only: no common centroid, dummies or guard rings.
- **Extraction.** Ideal diffusion, net-to-net coupling only, not compared with a reference.
- **Simulation.** One process corner per run; no Monte Carlo.

## License and origin

Mozilla Public License 2.0; see `LICENSE.txt`. RevoEDA is an independent fork of
[`eskiyerli/revolution-eda`](https://github.com/eskiyerli/revolution-eda). Bundled model files
keep their own licenses, listed in each kit's `NOTICE.md`.
