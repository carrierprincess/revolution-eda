# `revoedaEditor\fileio\exportGDS.py`

**Module:** `revoedaEditor.fileio.exportGDS`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `gdsExporter`
  - `layerMap()`
  - `layerMap()`
  - `cellNameMap()`
  - `cellNameMap()`
  - `flattenDepth()`
  - `flattenDepth()`
  - `gdsExport()`
  - `gdsExportThreaded()`
  - `oasExportThreaded()`
  - `createCells()`
  - `processPath()`
  - `extractPcellInstanceParameters()`
  - `unit()`
  - `unit()`
  - `precision()`
  - `precision()`
  - `dbu()`
  - `dbu()`
  - internals: `_emitLayer()`, `_mapCellName()`, `_buildLibrary()`, `_gdstk_transform()`, `_processInstance()`, `_processRectPin()`, `_processLabel()`, `_processPolygon()`, `_processViaArray()`, `_processViaEnclosure()`, `_processMultipart()`, `_process_custom_layout()`

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]

## Used by

- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\tests\test_layout_transforms|revoedaEditor.tests.test_layout_transforms]]
