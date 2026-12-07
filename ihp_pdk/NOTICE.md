# IHP SG13G2 kit bundled with RevoEDA

This folder is a trimmed copy of two upstream projects, kept under their own licenses:

- `eskiyerli/ihp_pdk` (IHP SG13G2 PDK for Revolution EDA): layers, parametric cells, callbacks,
  the `sg13g2_pr` device library, the compiled model binaries in `models/osdi` and the Verilog-A
  sources they are built from in `models/verilog-a` (with the build scripts). See `LICENSE.txt`.
- `IHP-GmbH/IHP-Open-PDK`: the ngspice model libraries in `models/ngspice` and the rule values in
  `rules/sg13g2_drc_rules.json`. See `models/ngspice/LICENSE`.

`rules/drc_checks.json` is RevoEDA's own table. It describes a subset of the SG13G2 design rules
for RevoEDA's rule checker and takes its numbers from `rules/sg13g2_drc_rules.json`.

Changes made for RevoEDA: editor imports use the `revoedaEditor` package name, the external
DRC/LVS runners and their rule decks are left out, and `modelLibSettings.json` describes the
ngspice setup.
