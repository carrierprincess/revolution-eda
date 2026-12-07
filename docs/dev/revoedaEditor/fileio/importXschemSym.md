# `revoedaEditor\fileio\importXschemSym.py`

**Module:** `revoedaEditor.fileio.importXschemSym`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `importXschemSym` — Imports a xschem sym file
  - `importSymFile()`
  - `scaleFactor()`
  - `scaleFactor()`
  - `parseLineLine()`
  - `parseTextLine()`
  - `processFormatString()`
  - internals: `_createScaledPoint()`, `_createNLPLabel()`

## Depends on

- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\symbolEncoder|revoedaEditor.fileio.symbolEncoder]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]

## Used by

- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
