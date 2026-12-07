# `revoedaEditor\backend\hdlBackEnd.py`

**Module:** `revoedaEditor.backend.hdlBackEnd`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `verilogaC` — This class represents an imported verilog-A module.
  - `stripComments()`
  - `oneLiners()`
  - `findPinsParams()`
  - `pathObj()`
  - `pathObj()`
  - `pinOrder()`
  - `pinOrder()`
  - `netlistLine()`
  - `vaModule()`
  - internals: `_parseParameter()`
- `spiceC`
  - `pinOrder()`
  - `netlistLine()`
  - `subcktLineExtract()`
  - `extractSubcktParams()`
  - `pathObj()`
- `spectreC` — Parse a Spectre subcircuit file to extract name, pins, and parameters.
  - `pinOrder()`
  - `netlistLine()`
  - `subcktLineExtract()`
  - `extractSubcktParams()`
  - `pathObj()`
- `vacaskC` — Parse a VACASK subcircuit file to extract name, pins, and parameters.
  - `pinOrder()`
  - `netlistLine()`
  - `subcktLineExtract()`
  - `extractSubcktParams()`
  - `pathObj()`

## Used by

- [[revoedaEditor\fileio\createSymbols|revoedaEditor.fileio.createSymbols]]
