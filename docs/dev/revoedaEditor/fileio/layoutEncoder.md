# `revoedaEditor\fileio\layoutEncoder.py`

**Module:** `revoedaEditor.fileio.layoutEncoder`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `layoutEncoder(json.JSONEncoder)`
  - `default()`
  - internals: `_layerIndexFor()`, `_encodeMultipart()`, `_addArrayFields()`, `_encodeLayoutInstance()`, `_addSdlField()`, `_encodeLayoutRect()`, `_encodeLayoutPath()`, `_encodeLayoutViaArray()`, `_encodeLayoutPin()`, `_encodeLayoutLabel()`, `_encodeLayoutPolygon()`, `_encodeLayoutRuler()` … (+2)
- `gdsImportEncoder(layoutEncoder)` — Use the canonical layout encoder for GDS-imported JSON.

## Functions

- `_pcell_parameter_names()` — Return constructor parameters once per PCell class.

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]

## Used by

- [[revoedaEditor\fileio\importGDS|revoedaEditor.fileio.importGDS]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\tests\test_layout_productivity|revoedaEditor.tests.test_layout_productivity]]
- [[revoedaEditor\tests\test_layout_transforms|revoedaEditor.tests.test_layout_transforms]]
- [[revoedaEditor\tests\test_sdl_persistence|revoedaEditor.tests.test_sdl_persistence]]
