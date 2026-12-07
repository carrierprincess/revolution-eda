# `revoedaEditor\scenes\symbolScene.py`

**Module:** `revoedaEditor.scenes.symbolScene`

## Purpose

Module in `revoedaEditor\scenes`.

## Classes

- `symbolScene(editorScene)` — Scene for Symbol editor.
  - `drawMode()`
  - `mouseMoveEvent()`
  - `mouseReleaseEvent()`
  - `mouseDoubleClickEvent()`
  - `lineDraw()`
  - `rectDraw()`
  - `circleDraw()`
  - `arcDraw()`
  - `pinDraw()`
  - `labelDraw()`
  - `addProperty()`
  - `startPolygon()`
  - `finishPolygon()`
  - `moveBySelectedItems()`
  - `stretchSelectedItems()`
  - `itemProperties()`
  - `updateSymbolRectangle()`
  - `updateSymbolCircle()`
  - `updateSymbolLine()`
  - `updateSymbolArc()`
  - `updateSymbolLabel()`
  - `updateSymbolPin()`
  - `updateSymbolPolygon()`
  - `loadDesign()`
  - `createSymbolItems()`
  - `saveSymbolCell()`
  - `viewSymbolProperties()`
  - internals: `_handleMouseRelease()`, `_handleAlignItemLine()`, `_filterBySelectModes()`, `_itemPassesFilter()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\fileUtils|revoedaEditor.backend.fileUtils]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\backend\undoStack|revoedaEditor.backend.undoStack]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\params|revoedaEditor.common.params]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\connectivity\__init__|revoedaEditor.connectivity.__init__]]
- [[revoedaEditor\fileio\loadJSON|revoedaEditor.fileio.loadJSON]]
- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]
- [[revoedaEditor\fileio\symbolEncoder|revoedaEditor.fileio.symbolEncoder]]
- [[revoedaEditor\gui\alignItems|revoedaEditor.gui.alignItems]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]

## Used by

- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
