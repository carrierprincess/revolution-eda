# `revoedaEditor\scenes\editorScene.py`

**Module:** `revoedaEditor.scenes.editorScene`

## Purpose

Module in `revoedaEditor\scenes`.

## Classes

- `editorScene(QGraphicsScene)`
  - `contextMenuEvent()`
  - `mousePressEvent()`
  - `mouseMoveEvent()`
  - `mouseReleaseEvent()`
  - `setSelectedItems()`
  - `snapToGrid()`
  - `snapToBase()`
  - `rotateSelectedItems()`
  - `rotateAnItem()`
  - `eventFilter()`
  - `copySelectionToClipboard()`
  - `pasteClipboard()`
  - `armedCopyScene()`
  - `beginClipboardPaste()`
  - `cancelArmedCopy()`
  - `rearmClipboardPaste()`
  - `flipHorizontal()`
  - `flipVertical()`
  - `selectAll()`
  - `deselectAll()`
  - `deleteSelectedItems()`
  - `stretchSelectedItems()`
  - `reloadScene()`
  - `loadDesign()`
  - `fitItemsInView()`
  - `zoomToRect()`
  - `zoomInBy2()`
  - `zoomOutBy2()`
  - `zoomToRect()`
  - `moveSceneLeft()`
  - `moveSceneRight()`
  - `moveSceneUp()`
  - `moveSceneDown()`
  - `centerViewOnPoint()`
  - `addUndoStack()`
  - `deleteUndoStack()`
  - `addListUndoStack()`
  - `deleteListUndoStack()`
  - `undoGroupMoveStack()`
  - `addUndoMacroStack()`
  - `moveBySelectedItems()`
  - `cellNameComplete()`
  - `viewNameComplete()`
  - `measureDuration()`
  - `draftPen()`
  - internals: `_filterBySelectModes()`, `_snapPoint()`, `_handleMouseRelease()`, `_clipboardRecords()`, `_clipboardAcceptable()`, `_clipboardShapes()`, `_clipboardShapesArray()`, `_fixClipboardShapes()`, `_clipboardTopLeft()`, `_commitCopyGroup()`, `_safeLoadDesign()`, `_fitBoundsRect()` … (+1)

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\undoStack|revoedaEditor.backend.undoStack]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]

## Used by

- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_selection_state|revoedaEditor.tests.test_selection_state]]
