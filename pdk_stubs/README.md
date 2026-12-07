# Stub kits

Minimal kits for two other open processes. They exist to prove that RevoEDA does not
depend on any one PDK: each has its own layer names, layer stack and netlist conventions,
and the same checks and tests run on all of them.

| Kit | Process | What differs from the bundled IHP kit |
| --- | --- | --- |
| `sky130_stub` | SkyWater 130 nm | separate tap layer, local interconnect between contact and metal 1, netlist sizes written as bare micrometers |
| `gf180mcu_stub` | GlobalFoundries 180 nm | both implants drawn, pins on a label datatype, 3.3 V gate length |

Each kit holds layout layers, process settings, a short design rule table, a transistor
extraction table and a device library with one NMOS and one PMOS symbol, enough to draw a
schematic and compare a layout with it. There are no parametric cells and no simulation models.

**These are not sign-off data.** The layer numbers and rule values were entered by hand from
the public process documentation and have not been checked against the foundry decks. The rule
tables cover a handful of rules each.

To try one, set `REVOEDA_PDK_PATH` to the kit's folder in the `.env` file of a project and
open that project. The project's `.env` decides the kit; a variable set in the shell is
overridden by it.
