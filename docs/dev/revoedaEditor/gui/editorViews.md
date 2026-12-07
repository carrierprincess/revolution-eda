# `revoedaEditor\gui\editorViews.py`

**Module:** `revoedaEditor.gui.editorViews`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `editorView(QGraphicsView)` — The qgraphicsview for qgraphicsscene. It is used for both schematic and layout editors.
  - `init_UI()`
  - `wheelEvent()`
  - `determineViewRect()`
  - `drawBackground()`
  - `findCoords()`
  - `keyPressEvent()`
  - `printView()`
  - `cycleSelection()`
  - `clearStretchItems()`
  - internals: `_drawPrintOverlays()`
- `symbolView(editorView)`
  - `keyPressEvent()`
- `schematicView(editorView)`
  - `mousePressEvent()`
  - `mouseReleaseEvent()`
  - `pruneShortNets()`
  - `mergeSplitViewNets()`
  - `drawBackground()`
  - `keyPressEvent()`
  - `mouseDoubleClickEvent()`
  - internals: `_drawPrintOverlays()`
- `layoutView(editorView)`
  - `keyPressEvent()`

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]

## Used by

- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
