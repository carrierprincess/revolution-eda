# `revoedaEditor\gui\editorWindow.py`

**Module:** `revoedaEditor.gui.editorWindow`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `editorWindow(QMainWindow)` — Base class for editor windows.
  - `init_UI()`
  - `helpClick()`
  - `aboutClick()`
  - `retryCellviewLock()`
  - `autosaveCellview()`
  - `checkSaveCell()`
  - `saveCell()`
  - `dispConfigEdit()`
  - `configureGridSettings()`
  - `selectConfigEdit()`
  - `readOnlyCellClick()`
  - `updateDesignScene()`
  - `printClick()`
  - `printPreviewClick()`
  - `imageExportClick()`
  - `deleteClick()`
  - `selectAllClick()`
  - `deselectAllClick()`
  - `stretchClick()`
  - `moveClick()`
  - `constrainedMoveClick()`
  - `moveByClick()`
  - `rotateClick()`
  - `panView()`
  - `alignItemsClick()`
  - `goUpHierarchy()`
  - `fitToWindow()`
  - `copyClick()`
  - `pasteClick()`
  - `toggleCopyOptionsDialogue()`
  - `horizontalFlipClick()`
  - `verticalFlipClick()`
  - `zoomIn()`
  - `zoomOut()`
  - `closeWindow()`
  - `closeEvent()`
  - `moveOrigin()`
  - `undoClick()`
  - `redoClick()`
  - `rotateItemClick()`
  - `redraw()`
  - `addPluginAction()`
  - `measureDuration()`
  - internals: `__repr__()`, `_createMenuBar()`, `_createActions()`, `_createToolBars()`, `_addActions()`, `_createTriggers()`, `_createShortcuts()`, `_initSessionState()`, `_acquireCellviewLock()`, `_setLockReadOnlyActions()`, `_restoreLockActions()`, `_applyLockContention()` … (+16)
- `editorContainer(QWidget)`

## Depends on

- [[revoedaEditor\backend\bindkeys|revoedaEditor.backend.bindkeys]]
- [[revoedaEditor\backend\cellviewState|revoedaEditor.backend.cellviewState]]
- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\backend\processManager|revoedaEditor.backend.processManager]]
- [[revoedaEditor\backend\startThread|revoedaEditor.backend.startThread]]
- [[revoedaEditor\gui\alignItems|revoedaEditor.gui.alignItems]]
- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]
- [[revoedaEditor\gui\helpBrowser|revoedaEditor.gui.helpBrowser]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\resources\resources|revoedaEditor.resources.resources]]
- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]

## Used by

- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
- [[revoedaEditor\tests\test_platform_hardening|revoedaEditor.tests.test_platform_hardening]]
- [[revoedaEditor\tests\test_sdl_adapter|revoedaEditor.tests.test_sdl_adapter]]
- [[revoedaEditor\tests\test_sdl_free_baseline|revoedaEditor.tests.test_sdl_free_baseline]]
