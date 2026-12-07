# `revoedaEditor\fileio\schematicEncoder.py`

**Module:** `revoedaEditor.fileio.schematicEncoder`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `schematicEncoder(json.JSONEncoder)`
  - `default()`
  - internals: `_encodeSchematicSymbol()`, `_encodeSchematicGroup()`, `_encodeSchematicNet()`, `_encodeSchematicPin()`, `_encodeText()`, `_subtract_point()`

## Depends on

- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]

## Used by

- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
