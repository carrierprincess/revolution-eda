# SKY130 model files

The `sky130_fd_pr__*.spice` files and `lod.spice` are copies from the SkyWater
open source PDK primitive library (`google/skywater-pdk-libs-sky130_fd_pr`), Apache License
2.0; see `LICENSE`. They cover:

- seven transistors in five process corners (tt, ff, ss, sf, fs): the 1.8 V NMOS and PMOS,
  their low-threshold versions, the high-threshold PMOS, and the 5 V NMOS and PMOS;
- the precision poly resistors `res_high_po` and `res_xhigh_po` in their five widths,
  typical corner;
- the two MIM capacitors `cap_mim_m3_1` and `cap_mim_m3_2`, typical corner.

One change was made to the copied model files. SkyWater marks each mismatch term with a
placeholder parameter that its own statistics block varies. Each use of a placeholder
is replaced by `MC_MM_SWITCH*AGAUSS(0,1.0,1)`, so every device draws its own value when
`mc_mm_switch` is 1 and the term is zero when it is 0. The corner sections set it to 0 and give
the same results as before; the `mc` section sets it to 1.

Three files were written for this kit:

- `parameters.spice` is the parameter section of that library's `models/all.spice` with the
  includes of other devices removed.
- `sky130_passives_tt.spice` holds the parameters the resistor and capacitor models read.
  The values are the typical-corner values from that library's
  `models/r+c/res_typical__cap_typical.spice`, `res_typical__cap_typical__lin.spice`,
  `sky130_fd_pr__model__r+c.model.spice` and `sky130_fd_pr__model__linear.model.spice`.
- `sky130.lib.spice` has one section per transistor corner and includes only the files in
  this folder.
