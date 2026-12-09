# SKY130 model files

These are the SkyWater SKY130 device models from the SkyWater open source PDK primitive
library (`google/skywater-pdk-libs-sky130_fd_pr`), Apache License 2.0; see `LICENSE`. They
are the ngspice form of that library as the open_pdks installer writes it, in which each
mismatch placeholder is already replaced by `MC_MM_SWITCH*AGAUSS(0,1.0,1)`.

The folder holds every file `sky130.lib.spice` reaches and nothing else:

- `sky130.lib.spice`: the corner sections. `tt`, `ff`, `ss`, `sf` and `fs` are the transistor
  corners; `ll`, `hh`, `hl` and `lh` (and `sf_ll` and so on) also move the resistors and
  capacitors; each `*_mm` section is the same corner with device mismatch switched on, and
  `mc` adds process variation.
- `corners/`, `parameters/`, `r+c/`, `capacitors/`, `parasitics/`, `sonos_e/`, `sonos_p/` and
  the files beside `sky130.lib.spice`: the corner, parameter and passive files of the library.
- `devices/`: the model file of each device.

The models cover every SKY130 device: the 1.8 V, 3.3 V native, 5 V, 5 V native, 10.5 V,
16 V and 20 V transistors, the RF transistors (1.8 V, 1.8 V low-threshold and 5 V/10.5 V
NMOS, 1.8 V and 1.8 V medium-threshold PMOS, in the fixed sizes and finger counts the library
gives them), the special SRAM and latch transistors, the ESD transistors, the SONOS cells,
diodes, NPN and PNP transistors, varactors, the precision and generic resistors, and the MIM
and finger capacitors. The library has no inductor models.

One change was made: the include lines were rewritten so they point at the files in this
folder.
