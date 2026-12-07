# SKY130 wiring data

`sky130.json` holds the sheet and cut resistances and the wire capacitances of the SKY130
stack for five process corners. The values were read from the extraction section of the
open_pdks SKY130 technology file (`sky130/magic/sky130-extract.tech` in
`RTimothyEdwards/open_pdks`, Copyright (c) 2020 R. Timothy Edwards, Apache License 2.0)
and converted to ohms, fF/um^2 and fF/um. Only capacitance between a layer and the one
directly below it, and between a layer and the substrate, is included.
