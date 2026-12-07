# `revoedaEditor\fileio\importGDS.py`

**Module:** `revoedaEditor.fileio.importGDS`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `gdsImporter`
  - `importGDS()`
  - internals: `_cellItemFor()`, `_viewItemFor()`, `_processInstance()`, `_sceneValue()`, `_scenePoint()`, `_isConstantWidth()`, `_pathExtensions()`, `_processGdsPath()`, `_processShapes()`

## Functions

- `__getattr__()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\fileio\layoutEncoder|revoedaEditor.fileio.layoutEncoder]]
- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]

## Used by

- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
- [[revoedaEditor\tests\test_import_gds|revoedaEditor.tests.test_import_gds]]
