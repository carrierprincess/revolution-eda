# `revoedaEditor\netlisting\xyceNetlist.py`

**Module:** `revoedaEditor.netlisting.xyceNetlist`

## Purpose

Xyce netlist generation for schematic editors.

## Classes

- `xyceNetlist` — Generate Xyce-compatible netlists from schematic designs.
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
  - `createXyceSymbolLine()`
  - `createSpiceLine()`
  - `createTextViewLine()`
  - `parseArrayNotation()`
  - `expandPinNames()`
  - internals: `__repr__()`, `_exprDefsFor()`, `_getCellItem()`, `_findViewFromSwitchList()`, `_isStopView()`, `_createNetlistLine()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]

## Used by

- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
- [[revoedaEditor\tests\test_netexpr|revoedaEditor.tests.test_netexpr]]
- [[revoedaEditor\tests\test_netlisting|revoedaEditor.tests.test_netlisting]]
