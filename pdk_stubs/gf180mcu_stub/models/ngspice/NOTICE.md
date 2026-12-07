# GF180MCU model files

`design.ngspice` and `sm141064.ngspice` are copies, unchanged except for line endings, from the GlobalFoundries
GF180MCU open source PDK primitive library (`globalfoundries-pdk-libs-gf180mcu_fd_pr`),
Apache License 2.0; see `LICENSE`.

`gf180mcu_typical.lib.ngspice` was written for this kit. It selects the typical corner. The
kit's device library only has symbols and layout cells for the 3.3 V NMOS and PMOS
transistors, although the model file describes more devices.
