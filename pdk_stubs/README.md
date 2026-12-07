# Stub kits

Minimal kits for two other open processes. They exist to prove that RevoEDA does not
depend on any one PDK: each has its own layer names, layer stack and netlist conventions,
and the same checks and tests run on all of them.

| Kit | Process | What differs from the bundled IHP kit |
| --- | --- | --- |
| `sky130_stub` | SkyWater 130 nm | separate tap layer, local interconnect between contact and metal 1, netlist sizes written as bare micrometers |
| `gf180mcu_stub` | GlobalFoundries 180 nm | both implants drawn, pins on a label datatype, 3.3 V gate length |

Each kit holds layout layers, process settings, a short design rule table, a transistor
extraction table, a device library with one NMOS and one PMOS (symbol and single-finger
parametric cell), the typical-corner ngspice models from the process's open source PDK (see
each kit's `models/ngspice/NOTICE.md`) and an example inverter with a drawn layout.

**These are not sign-off data.** The layer numbers, rule names and rule values were compared
with the public process documentation on 2026-12-07, but each rule table covers under twenty
rules, and none of it has been run against the foundry decks.

To try one, use File > Open Example for the finished inverter, or File > New Project and pick
the kit. A project's `.env` (`REVOEDA_PDK_PATH`) decides its kit; a variable set in the shell
is overridden by it.
