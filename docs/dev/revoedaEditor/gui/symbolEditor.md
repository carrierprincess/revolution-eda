# `revoedaEditor\gui\symbolEditor.py`

**Module:** `revoedaEditor.gui.symbolEditor`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `symbolEditor(edw.editorWindow)`
  - `init_UI()`
  - `objPropClick()`
  - `selectPinClick()`
  - `selectShapeClick()`
  - `selectLabelClick()`
  - `selectTextClick()`
  - `removeSelectFilterClick()`
  - `checkSaveCell()`
  - `saveCell()`
  - `createRectClick()`
  - `createLineClick()`
  - `createPolyClick()`
  - `createArcClick()`
  - `createCircleClick()`
  - `editActivePlacementOptions()`
  - `createPinClick()`
  - `rotateItemClick()`
  - `viewPropClick()`
  - `loadSymbol()`
  - `createLabelClick()`
  - `closeEvent()`
  - internals: `_createShortcuts()`, `_createToolBars()`, `_addActions()`, `_createTriggers()`, `_symbolContextMenu()`, `_configureSymbolPin()`, `_configureSymbolLabel()`
- `symbolContainer(edw.editorContainer)`
  - `init_UI()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]

## Used by

- [[revoedaEditor\fileio\importXschemSym|revoedaEditor.fileio.importXschemSym]]
