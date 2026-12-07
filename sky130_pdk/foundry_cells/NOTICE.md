# Foundry cells

`sram/sky130_fd_bd_sram__sram_sp_cell_opt1.gds` is SkyWater's single-port six-transistor
SRAM cell with its extracted netlist beside it, copied unchanged from
`cells/sram_sp_cell_opt1` of `google/skywater-pdk-libs-sky130_fd_bd_sram`
(Copyright 2020 The SkyWater PDK Authors, Apache License 2.0).

The cell is drawn to SkyWater's memory core rules, which are not published. It carries the
`areaid.core` marker, and it is meant to be tiled: every second column is mirrored left to
right and every second row top to bottom, so that neighbors share the contacts, wells and
rails cut by the cell's edge. On its own, or at the edge of an array without the library's
edge cells, it does not pass the periphery rules.
