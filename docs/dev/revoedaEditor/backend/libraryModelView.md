# `revoedaEditor\backend\libraryModelView.py`

**Module:** `revoedaEditor.backend.libraryModelView`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `BaseDesignLibrariesView(QWidget)`
  - `removeLibrary()`
  - `renameLib()`
  - `openView()`
  - `createNewCellView()`
  - `reworkDesignLibrariesView()`
  - `openCellView()`
  - `verilogaEditFinished()`
  - `spiceEditFinished()`
  - `spectreEditFinished()`
  - `vacaskEditFinished()`
  - internals: `_handle_text_view()`, `_handle_spice_view()`, `_handle_veriloga_view()`, `_handle_spectre_view()`, `_handle_vacask_view()`, `_handle_spef_view()`, `_handle_pcell_view()`
- `designLibrariesColumnView(BaseDesignLibrariesView)`
  - `onLibsListSelection()`
  - `recursive_clone()`
  - `onCellsListSelection()`
  - `createViewsListModel()`
  - `onViewsListSelection()`
  - `reworkDesignLibrariesView()`
  - `libsListContextMenuEvent()`
  - `cellsListContextMenuEvent()`
  - `viewsListContextMenuEvent()`
  - `createCell()`
  - `copyCell()`
  - `renameCell()`
  - `deleteCell()`
  - `copyView()`
  - `createCellView()`
  - `handleNewCellView()`
  - `renameView()`
  - `deleteView()`
  - `showClonedItemFileInfo()`
  - `showItemFileInfo()`
- `designLibrariesTreeView(BaseDesignLibrariesView)` — Deprecated for the moment. 4/3/2026.
  - `createCell()`
  - `copyCell()`
  - `renameCell()`
  - `deleteCell()`
  - `createCellView()`
  - `handleNewCellView()`
  - `copyView()`
  - `renameView()`
  - `deleteView()`
  - `reworkDesignLibrariesView()`
  - `showFileInfo()`
  - `contextMenuEvent()`
- `designLibrariesModel(QStandardItemModel)`
  - `initModel()`
  - `populateLibrary()`
  - `addLibraryToModel()`
  - `removeLibraryFromModel()`
  - `addCellToModel()`
  - `addViewToModel()`
  - `listLibraries()`
  - `listLibraryCells()`
  - `listCellViews()`
- `symbolViewsModel(designLibrariesModel)` — Initializes the object with the given `libraryDict` and `symbolViews`.
  - `populateLibrary()`
- `layoutViewsModel(designLibrariesModel)`
  - `populateLibrary()`
- `schematicViewsModel(designLibrariesModel)` — Model for selecting schematic views in Schematic-Driven Layout (SDL).
  - `populateLibrary()`
- `libraryCheckListView(QListView)`
  - `getCheckedLibraries()`

## Functions

- `updateJSONFieldInLibrary()` — Update a specific JSON field in all view files within a single library.
- `updateJSONFieldInCell()` — Update a specific JSON field in all view files within a single cell.

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]
- [[revoedaEditor\gui\configEditor|revoedaEditor.gui.configEditor]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]
- [[revoedaEditor\gui\layoutDialogues|revoedaEditor.gui.layoutDialogues]]
- [[revoedaEditor\gui\textEditor|revoedaEditor.gui.textEditor]]

## Used by

- [[revoedaEditor\fileio\importXschemSym|revoedaEditor.fileio.importXschemSym]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\libraryBrowser|revoedaEditor.gui.libraryBrowser]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\tests\test_netexpr|revoedaEditor.tests.test_netexpr]]
- [[revoedaEditor\tests\test_netlisting|revoedaEditor.tests.test_netlisting]]
