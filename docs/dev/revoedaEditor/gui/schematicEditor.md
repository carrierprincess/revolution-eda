# `revoedaEditor\gui\schematicEditor.py`

**Module:** `revoedaEditor.gui.schematicEditor`

## Purpose

Schematic editor module for RevoEDA.

## Classes

- `schematicEditor(edw.editorWindow)` — Schematic editor window for creating and editing circuit schematics.
  - `init_UI()`
  - `createNetClick()`
  - `createBusClick()`
  - `createInstClick()`
  - `editActivePlacementOptions()`
  - `createPinClick()`
  - `createNoteClick()`
  - `createSymbolClick()`
  - `objPropClick()`
  - `renumberInstanceClick()`
  - `checkSaveCell()`
  - `saveCell()`
  - `loadSchematic()`
  - `createConfigView()`
  - `closeEvent()`
  - `createNetlistClick()`
  - `createNetlistObject()`
  - `goDownClick()`
  - `ignoreClick()`
  - `createNetNameClick()`
  - `hilightNetClick()`
  - `probeNetClick()`
  - `removeProbeNetClick()`
  - `showResolvedNamesClick()`
  - `removeAllProbesClick()`
  - `selectDeviceClick()`
  - `selectNetClick()`
  - `selectPinClick()`
  - `selectTextClick()`
  - `removeSelectFilterClick()`
  - `createSymbol()`
  - `generateSymbol()`
  - `checkRulesClick()`
  - `undoClick()`
  - `checkErrorsClick()`
  - `deleteErrorsClick()`
  - `findRelated()`
  - `findRelatedEditorsClick()`
  - `descendInPlaceClick()`
  - `ascendInPlaceClick()`
  - `saveInPlaceClick()`
  - `viewErrorsClick()`
  - `findClick()`
  - internals: `__repr__()`, `_createActions()`, `_addActions()`, `_createTriggers()`, `_createToolBars()`, `_schematicContextMenu()`, `_createShortcuts()`, `_configureSchematicInstanceParams()`, `_symbolParamDefs()`, `_configureSchematicPin()`, `_getNetlistableViews()`, `_startNetlisting()` … (+4)
- `schematicContainer(edw.editorContainer)`
  - `init_UI()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\checks\schematic|revoedaEditor.checks.schematic]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\params|revoedaEditor.common.params]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\loadJSON|revoedaEditor.fileio.loadJSON]]
- [[revoedaEditor\fileio\symbolEncoder|revoedaEditor.fileio.symbolEncoder]]
- [[revoedaEditor\gui\editorFactory|revoedaEditor.gui.editorFactory]]
- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]
- [[revoedaEditor\gui\findDialogue|revoedaEditor.gui.findDialogue]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\gui\toolsDialogues|revoedaEditor.gui.toolsDialogues]]
- [[revoedaEditor\netlisting\__init__|revoedaEditor.netlisting.__init__]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]

## Used by

- [[revoedaEditor\gui\configEditor|revoedaEditor.gui.configEditor]]
- [[revoedaEditor\tests\test_sdl_free_baseline|revoedaEditor.tests.test_sdl_free_baseline]]
