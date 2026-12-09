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
      <br /><strong>Simulate.</strong> Run (F7) picks the analyses from the schematic, runs
      them at every corner, and plots and summarizes the results, before or after layout.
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

**Drawing**

| Area | State |
| --- | --- |
| Schematic and symbol editors | Working. Drag with the middle mouse button to pan, in every editor. |
| Layout editor | Working, with parametric cells, flylines and cross-probing to the schematic. |
| Placement | **Create > Place From Schematic**: standard cells in folded, tapped rows with supply straps; transistors in n- and p-channel rows with shared diffusion, poly gate straps, and matched pairs mirrored on one axis. |
| Wiring | **Create > Route Wire** routes between two clicks, with a preview and optional bend points. **Create > Route All From Schematic** routes every open net and retries blocked ones. |
| Standard cells | SKY130: **File > Add Standard Cells** fetches foundry cells by name with layout, netlist and symbol. |
| Tiny Tapeout | SKY130 analog tiles from a template or an imported project. A ring oscillator tile with a divide-by-1024 passes Tiny Tapeout's precheck. |

**Checking**

| Area | State |
| --- | --- |
| Checks while drawing | Spacing, width and shorts against the kit's rules. Off, notify or enforce. |
| Design rule check | Built in; rules come from a table in the kit. |
| Layout versus schematic | Built in, for transistors, resistors, capacitors, diodes and bipolar transistors. Mismatches are highlighted, and a device the kit cannot extract is reported as NOT EXTRACTED. |
| Parasitic extraction | Built in: wiring resistance and capacitance, as a post-layout netlist. |
| Density fill | **Check > Generate Fill** adds fill squares to the layers that have a density rule and a fill layer in the kit, sized and spaced from the layer's own rules. |

The checks need no external layout tool.

**Simulating**

| Area | State |
| --- | --- |
| Run with no setup | Run Sim (F7) on a schematic chooses the analyses from its sources: a transient for a source that moves, a DC sweep of the input, a frequency sweep for an AC source, S-parameters between ports, and the operating point. Plot (F8) brings the last results back without running again. |
| Corners and Monte Carlo by default | A first run is repeated at every corner the kit declares and, where the kit has statistical models, at twelve Monte Carlo samples. The Corners tab lays the figures side by side with their spread; the Monte Carlo tab gives mean, standard deviation, lowest and highest. Both are settings of the testbench afterwards. |
| One simulation window | Setup and results share one window: Run across the top, conditions, analyses and outputs on the left, plots and the Summary, Corners and Monte Carlo tabs filling the rest. |
| Results summary | The Summary tab states what each analysis found: delay, rise and fall time, swing and frequency of a transient; switching threshold and peak gain of a DC sweep; gain, bandwidth and phase margin of a frequency sweep; S21, match, noise figure and stability of S-parameters; and the current and power drawn from each supply. |
| Operating point on the drawing | After a run the DC voltage of each net is written on its wire, and beside each transistor its region (SAT, LIN, SUB or OFF) and drain current. An edit grays the figures at once; with Live DC on, the operating point is solved again half a second after the last edit. |
| RF | `analogLib/port` is a source with a port number and reference impedance, so an S-parameter bench is drawn instead of typed. Results fill the S-Params and Smith tabs, with noise figure. |
| Noise, harmonics and stability | A noise analysis fills the Noise tab with output and input-referred density and the integrated totals. Harmonic balance puts each harmonic on the Spectrum tab with the distortion. A stability analysis breaks the loop at a probe source and reports loop gain, unity-gain frequency, phase margin and gain margin. The SKY130 example's `tb_loop` shows a buffer's margins with no setup. Stability and harmonic balance need the simulator shipped with the builds. |
| Before or after layout | A testbench runs on the schematic or on the extracted layout; the status line says which. |
| Simulators | Packaged builds carry their own simulator, used by default. Running from source uses `ngspice` from the path. Further simulators can be added as a folder with a small JSON description; `REVOEDA_SIMULATOR_PATH` names where to look. A deck that names a missing model file is refused instead of run. |

**Reading and writing other formats**

| Format | State |
| --- | --- |
| GDS and OASIS | Import and export, in the application and from the command line. The format is told from the file itself. Shapes on layers the kit lacks are not imported, and a red notice across the window names each layer and how many shapes it held; the command-line checks print the same as NOT CHECKED and put it in their report. |
| Xschem | **File > Import** reads schematics and symbols into native views, hierarchy included; what cannot be carried over is counted in the import's report. **File > Export Xschem Schematic** writes a schematic, its symbols and the schematics under it. |
| Magic | Reads and writes `.mag` layouts and the cells they place. Mask layers are worked out both ways by the rules in the kit's own technology file. |
| LEF and DEF | Reads LEF cell abstracts and DEF designs as layouts; writes a layout as DEF with nets found from the shapes. |
| CIF | Reads and writes, with layer names tied to mask layers by the kit's technology file. |

**From the command line**

| Command | What it does |
| --- | --- |
| `revoeda drc LAYOUT` | Runs the kit's design rules on a GDS or OASIS layout with no window. |
| `revoeda lvs LAYOUT NETLIST` | Compares a layout with a SPICE netlist. |
| `revoeda fill LAYOUT -o FILE` | Adds density fill. |
| `revoeda --example sky130_pdk --run-testbench work/tb_amp` | Opens a kit's example, runs a testbench with no window, and prints the status and summary figures. |

`--pdk` names the kit and `--report` writes the result as JSON. The exit status is 0 for clean,
matching or finished, 1 for violations, a mismatch or a failed run, and 2 when a check could not
be run.

**The application**

| Area | State |
| --- | --- |
| Dark by default | Dark on every desktop, so layer colors look the same to everyone. Options > Theme switches to light or to the desktop's colors; `REVOEDA_THEME` overrides it. |
| Update check | Once a day at start-up the app reads one small release file from revoeda.com and shows a quiet banner when a newer release is out. Nothing about you or the machine is sent. Help > Check for Updates Automatically turns it off. |
| Portable builds | Built for Linux and Windows on every release. Both were run on clean machines (Ubuntu 24.04, Windows Server 2022) through the SKY130 and IHP example testbenches. No macOS build. |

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

1. **File > Open Example** and pick a kit. Each opens a finished design with schematic,
   layout and testbench. SKY130 has `ring5en`, a five-stage ring oscillator with an enable and
   an output buffer; `tb_amp`, an amplifier between two 50 ohm ports; and `tb_loop`, an
   amplifier in feedback. The last two run every kind of analysis, so each result tab has
   something in it. IHP has an inverter,
   the ring oscillator and `tb_atten`, an attenuator between two ports.
2. Press F7 on a testbench. It runs with no setup and fills the result tabs.
3. **File > New Project** starts an empty project on any kit.

Running from source needs `ngspice` on the path.

## Known gaps

- **Scale.** Checked only on small cells: ten flip-flops (284 transistors) and a 4 x 4 SRAM array.
- **Outside comparison.** One ring oscillator tile passes Tiny Tapeout's precheck. An earlier
  version failed it on a well-tap rule RevoEDA lacked; others like it may be missing.
- **SKY130 rules.** 293 checks under 227 rule names, not the full periphery rule set.
- **Tiny Tapeout.** SKY130 analog tiles only; none fabricated. No whole-tile layout versus schematic.
- **Layout versus schematic.** Flat; no bipolar transistors or diodes.
- **Routing.** One net at a time, with a few retries for a blocked net. Supply wires are not
  sized for current; their vias get two cuts only where two fit. Antenna rules are checked only afterwards.
- **Placement.** Not optimized. Diffusion is shared only between like single-finger devices.
  Matching is mirroring only: no common centroid, dummies or guard rings.
- **Extraction.** Ideal diffusion, net-to-net coupling only, not compared with a reference.
- **Simulation.** SKY130 Monte Carlo draws device-to-device mismatch; SkyWater's open models define no chip-to-chip spread, so the corners cover that.
- **Builds.** No macOS build. The Windows build has had less use than the Linux one.

## License and origin

Mozilla Public License 2.0; see `LICENSE.txt`. RevoEDA is an independent fork of
[`eskiyerli/revolution-eda`](https://github.com/eskiyerli/revolution-eda). Bundled model files
keep their own licenses, listed in each kit's `NOTICE.md`.
