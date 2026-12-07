# `revoedaEditor\netlisting\vacaskNetlist.py`

**Module:** `revoedaEditor.netlisting.vacaskNetlist`

## Purpose

VACASK netlist generation for schematic editors.

## Classes

- `vacaskNetlist` — Generate VACASK-compatible netlists from schematic designs.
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
  - `createVacaskSymbolLine()`
  - `createSpiceLine()`
  - `createTextViewLine()`
  - `createVerilogaLine()`
  - `parseArrayNotation()`
  - `expandPinNames()`
  - internals: `__repr__()`, `_shouldIgnoreSymbol()`, `_exprDefsFor()`, `_processGlobalNet()`, `_collectModelLoadInfo()`, `_getCellItem()`, `_getSubcktParams()`, `_findViewFromSwitchList()`, `_isStopView()`, `_createNetlistLine()`, `_resolveVerilogaViewPath()`, `_quoteId()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]

## Used by

- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
