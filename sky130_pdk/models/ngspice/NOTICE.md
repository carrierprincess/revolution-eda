# SKY130 model files

The `sky130_fd_pr__*.spice` files and `lod.spice` are unmodified copies from the SkyWater
open source PDK primitive library (`google/skywater-pdk-libs-sky130_fd_pr`), Apache License
2.0; see `LICENSE`. They cover the typical corner of the 1.8 V NMOS and PMOS transistors only.

`parameters.spice` is the parameter section of that library's `models/all.spice` with the
includes of other devices removed. `sky130_tt.lib.spice` was written for this kit and includes
only the files above.
