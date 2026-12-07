# `revoedaEditor\gui\configEditor.py`

**Module:** `revoedaEditor.gui.configEditor`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `configEditor(QMainWindow)`
  - `configDict()`
  - `configDict()`
  - `schViewItem()`
  - `schViewItem()`
  - `loadConfig()`
  - `updateClick()`
  - `updateConfigDict()`
  - `saveCell()`
  - `closeEvent()`
  - internals: `_splitViewList()`, `_uiSwitchViews()`, `_uiStopViews()`, `_configFromView()`, `_openSchematicView()`, `_onViewChanged()`, `_createMenuBar()`, `_createActions()`, `_addActions()`, `_createTriggers()`, `_refreshConfigTable()`
- `configEditorContainer(QWidget)`
- `configModel(QStandardItemModel)`
  - internals: `_normalizeEntry()`
- `configTable(QTableView)`
  - `updateModel()`
  - internals: `_addViewCombo()`, `_onComboChanged()`

## Functions

- `createNewConfigView()` — Create a new config view from dialog parameters.
- `openConfigEditWindow()` — Open an existing config view for editing.

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\gui\editFunctions|revoedaEditor.gui.editFunctions]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\resources\resources|revoedaEditor.resources.resources]]

## Used by

- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
