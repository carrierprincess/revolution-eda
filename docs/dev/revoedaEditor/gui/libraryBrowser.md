# `revoedaEditor\gui\libraryBrowser.py`

**Module:** `revoedaEditor.gui.libraryBrowser`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `libraryBrowser(QMainWindow)`
  - `writeLibDefFile()`
  - `openLibClick()`
  - `closeLibClick()`
  - `libraryEditorClick()`
  - `updateLibraryClick()`
  - `updateLibRefClick()`
  - `newCellClick()`
  - `deleteCellClick()`
  - `newCellViewClick()`
  - `selectCellView()`
  - `openCellViewClick()`
  - `deleteCellViewClick()`
  - `selectColumnViewClick()`
  - `selectTreeViewClick()`
  - `closeEvent()`
  - internals: `_createMenuBar()`, `_createActions()`, `_createTriggers()`, `_createToolBars()`
- `libraryBrowserContainer(QWidget)`
  - `initUI()`
  - `switchToTreeView()`
  - `switchToColumnView()`
- `libraryListView(QDialog)`
  - `accept()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\backend\startThread|revoedaEditor.backend.startThread]]
- [[revoedaEditor\gui\editFunctions|revoedaEditor.gui.editFunctions]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]

## Used by

- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
