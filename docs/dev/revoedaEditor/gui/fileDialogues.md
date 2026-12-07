# `revoedaEditor\gui\fileDialogues.py`

**Module:** `revoedaEditor.gui.fileDialogues`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `createCellDialog(QDialog)`
  - `init_UI()`
  - `selectLibrary()`
- `deleteCellDialog(createCellDialog)`
- `newCellViewDialog(createCellDialog)`
  - `setCurrentViewName()`
- `selectCellViewDialog(createCellDialog)`
  - `cellNameChanged()`
- `renameCellDialog(QDialog)`
  - `init_UI()`
- `copyCellDialog(QDialog)`
  - `init_UI()`
  - `selectLibrary()`
- `copyViewDialog(createCellDialog)`
- `closeLibDialog(QDialog)`
- `renameLibDialog(QDialog)`
- `renameViewDialog(QDialog)`
- `deleteSymbolDialog(QDialog)`
- `netlistExportDialogue(QDialog)`
  - `onDirButtonClicked()`
- `layoutExportDialogue(QDialog)`
  - `onDirButtonClicked()`
  - `layerMap()`
  - `cellNameMap()`
  - `flattenDepth()`
- `gdsExportDialogue(layoutExportDialogue)`
- `oasExportDialogue(layoutExportDialogue)`
- `gdsImportDialogue(QDialog)`
  - `onFileButtonClicked()`
- `goDownHierDialogue(QDialog)`
  - `onButtonClicked()`
- `importCellDialogue(QDialog)`
  - `changeCells()`
  - `onFileButtonClicked()`
  - internals: `_setup_ui()`
- `importVerilogaCellDialogue(importCellDialogue)`
  - `vaFileEdit()`
  - `vaViewName()`
  - `vaFileName()`
  - `vaFileName()`
- `importSpiceCellDialogue(importCellDialogue)`
  - `spiceFileEdit()`
  - `spiceViewName()`
  - `spiceFileName()`
  - `spiceFileName()`
- `importSpectreCellDialogue(importCellDialogue)`
  - `spectreFileEdit()`
  - `spectreViewName()`
- `importVacaskCellDialogue(importCellDialogue)`
  - `vacaskFileEdit()`
  - `vacaskViewName()`
- `createConfigViewDialogue(QDialog)`
- `appProperties(QDialog)`
  - `onRootPathButtonClicked()`
  - `onSimOutPathButtonClicked()`
  - `onSimInpPathButtonClicked()`
  - `onPluginsPathButtonClicked()`
- `libraryPathsModel(QStandardItemModel)`
- `libraryPathsTableView(QTableView)`
  - `contextMenuEvent()`
  - `removeLibraryPath()`
  - `addLibraryPath()`
- `libraryPathEditorDialog(QDialog)`
- `klayoutLaypImportDialogue(QDialog)`
  - `onFileButtonClicked()`
  - `onDirButtonClicked()`
- `klayoutLaytImportDialogue(QDialog)`
  - `onFileButtonClicked()`
- `xschemSymIimportDialogue(QDialog)`
  - `onFileButtonClicked()`
- `fileInfoDialogue(QDialog)`
- `imageExportDialog(QDialog)` — Dialog for exporting the current editor view as an image file.
  - `init_UI()`
  - `filePath()`
  - `colorMode()`
  - `dpi()`
  - `scale()`
  - `backgroundColor()`
  - `margin()`
  - `jpegQuality()`
  - `transparent()`
  - `exportScope()`
  - `includeGrid()`
  - `antialiasing()`
  - internals: `_onFormatChanged()`, `_onDpiChanged()`, `_onScaleChanged()`, `_onMarginChanged()`, `_onQualityChanged()`, `_onTransparentChanged()`, `_chooseBackgroundColor()`, `_browse()`, `_validateAndAccept()`

## Depends on

- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\gui\editFunctions|revoedaEditor.gui.editFunctions]]

## Used by

- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\fileio\importVeriloga|revoedaEditor.fileio.importVeriloga]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\libraryBrowser|revoedaEditor.gui.libraryBrowser]]
- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
