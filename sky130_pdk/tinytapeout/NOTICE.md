# Tiny Tapeout tile templates

The four `tt_analog_*.def` files are Tiny Tapeout's analog tile templates for SKY130, copied
unchanged from `tech/sky130A/def/analog` of `TinyTapeout/tt-support-tools`
(Copyright Tiny Tapeout LTD, Apache License 2.0). Each one gives the size of a tile and the
place of every pin on metal 4.

`tile.json` holds what the templates do not say: the layer numbers, the layers a project may
not use, and the limits on power stripes and analog pins, taken from Tiny Tapeout's analog
specification and from the checks its submission workflow runs. Tiny Tapeout changes these
between shuttles, so compare with the current specification before a submission.
