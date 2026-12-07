# `revoedaEditor\netlisting\spectreNetlist.py`

**Module:** `revoedaEditor.netlisting.spectreNetlist`

## Purpose

Spectre netlist generation for schematic editors.

## Classes

- `spectreNetlist` — Generate Cadence Spectre-compatible netlists from schematic designs.
  - `switchViewList()`
  - `switchViewList()`
  - `stopViewList()`
  - `stopViewList()`
  - `configDict()`
  - `configDict()`
  - `writeNetlist()`
  - `collectSubcircuitContent()`
  - `recursiveNetlisting()`
  - `processElementSymbol()`
  - `determineNetlistView()`
  - `createItemLine()`
  - `createSpectreSymbolLine()`
  - `createSpiceLine()`
  - `createTextViewLine()`
  - `createVerilogaLine()`
  - `parseArrayNotation()`
  - `expandPinNames()`
  - internals: `__repr__()`, `_shouldIgnoreSymbol()`, `_exprDefsFor()`, `_getCellItem()`, `_findViewFromSwitchList()`, `_isStopView()`, `_createNetlistLine()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]

## Used by

- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
