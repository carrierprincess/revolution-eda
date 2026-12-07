# `revoedaEditor\fileio\loadJSON.py`

**Module:** `revoedaEditor.fileio.loadJSON`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `symbolItems`
  - `create()`
  - `createRectItem()`
  - `createCircleItem()`
  - `createArcItem()`
  - `createLineItem()`
  - `createPinItem()`
  - `createLabelItem()`
  - `createTextItem()`
  - `createPolygonItem()`
  - `createSymbolAttribute()`
  - `createSimpleTextItem()`
  - `createQRectItem()`
  - `unknownItem()`
- `schematicItems`
  - `create()`
  - `createDraftSymbol()`
  - `unknownItem()`
  - internals: `_load_sym_json()`, `_createGroup()`, `_createText()`, `_createPin()`, `_createNet()`, `_createSymbolShape()`
- `PCellCache`
  - `getPCellDef()`
  - `getPCellClass()`
  - `clear_caches()`
- `layoutItems`
  - `create()`
  - `clear_caches()`
  - `createPcellInstance()`
  - `createLayoutInstance()`
  - `createRectShape()`
  - `createPathShape()`
  - `createRulerShape()`
  - `createLabelShape()`
  - `createPinShape()`
  - `createPolygonShape()`
  - `createViaArrayShape()`
  - `createMultipartShape()`
  - `createGroupShape()`
  - `unknownItem()`
  - internals: `_get_library_path()`, `_load_json_file()`, `_restoreSdlSource()`, `_set_common_attrs()`, `_localBoundsCacheKey()`, `_cachedLocalBounds()`, `_dictsBounds()`, `_applyRecordTransform()`, `_recordBounds()`, `_labelDictBounds()`, `_get_via_def()`

## Functions

- `clear_symbol_cache()` — Clear the symbol JSON loading cache.
- `makeSymbolPinLocator()` — Return a pinLocator for `connectivity.checkRecords`.

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\params|revoedaEditor.common.params]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]
- [[revoedaEditor\fileio\symbolEncoder|revoedaEditor.fileio.symbolEncoder]]

## Used by

- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_diagnostics|revoedaEditor.tests.test_diagnostics]]
- [[revoedaEditor\tests\test_layout_productivity|revoedaEditor.tests.test_layout_productivity]]
- [[revoedaEditor\tests\test_layout_transforms|revoedaEditor.tests.test_layout_transforms]]
- [[revoedaEditor\tests\test_sdl_persistence|revoedaEditor.tests.test_sdl_persistence]]
