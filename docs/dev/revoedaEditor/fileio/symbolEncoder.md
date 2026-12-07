# `revoedaEditor\fileio\symbolEncoder.py`

**Module:** `revoedaEditor.fileio.symbolEncoder`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `symbolAttribute(object)`
  - `name()`
  - `name()`
  - `definition()`
  - `definition()`
  - internals: `__str__()`, `__repr__()`
- `symbolEncoder(json.JSONEncoder)`
  - `default()`
  - internals: `_encodeSymbolRectangle()`, `_encodeSymbolLine()`, `_encodeSymbolCircle()`, `_encodeSymbolArc()`, `_encodeSymbolPolygon()`, `_encodeSymbolPin()`, `_encodeText()`, `_encodeSymbolLabel()`, `_encodeSymbolAttribute()`, `_subtract_point()`

## Depends on

- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]

## Used by

- [[revoedaEditor\fileio\importXschemSym|revoedaEditor.fileio.importXschemSym]]
- [[revoedaEditor\fileio\loadJSON|revoedaEditor.fileio.loadJSON]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
