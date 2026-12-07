# `revoedaEditor\backend\libBackEnd.py`

**Module:** `revoedaEditor.backend.libBackEnd`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `libraryItem(QStandardItem)`
  - `type()`
  - `libraryPath()`
  - `libraryPath()`
  - `libraryName()`
  - internals: `__str__()`, `__repr__()`
- `cellItem(QStandardItem)`
  - `type()`
  - `delete()`
  - `cellName()`
  - `clone()`
  - `refreshCellViews()`
  - internals: `__str__()`, `__repr__()`
- `viewItem(QStandardItem)`
  - `type()`
  - `delete()`
  - `viewType()`
  - `clone()`
  - internals: `__str__()`, `__repr__()`

## Functions

- `textViewFilePath()` — Resolve the file a text-based view refers to.
- `createLibrary()` — Create a library item with the given parameters and add it to the model.
- `createNewLibraryItem()`
- `createCell()`
- `createNewCellItem()`
- `createCellView()` — Create a cell view with the given view name and cell item.
- `createCellviewItem()`
- `copyCell()` — Copy a cell to a new location with a new name.
- `renameCell()` — Function to rename a cell in the parentW with a new name.

## Depends on

- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]

## Used by

- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\fileio\extractedSchematic|revoedaEditor.fileio.extractedSchematic]]
- [[revoedaEditor\fileio\importGDS|revoedaEditor.fileio.importGDS]]
- [[revoedaEditor\fileio\importXschemSym|revoedaEditor.fileio.importXschemSym]]
- [[revoedaEditor\gui\configEditor|revoedaEditor.gui.configEditor]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\libraryBrowser|revoedaEditor.gui.libraryBrowser]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
- [[revoedaEditor\netlisting\spectreNetlist|revoedaEditor.netlisting.spectreNetlist]]
- [[revoedaEditor\netlisting\vacaskNetlist|revoedaEditor.netlisting.vacaskNetlist]]
- [[revoedaEditor\netlisting\xyceNetlist|revoedaEditor.netlisting.xyceNetlist]]
- [[revoedaEditor\tests\test_correspondence|revoedaEditor.tests.test_correspondence]]
- [[revoedaEditor\tests\test_import_gds|revoedaEditor.tests.test_import_gds]]
- [[revoedaEditor\tests\test_netlisting|revoedaEditor.tests.test_netlisting]]
- [[revoedaEditor\tests\test_platform_hardening|revoedaEditor.tests.test_platform_hardening]]
- [[revoedaEditor\tests\test_sdl_free_baseline|revoedaEditor.tests.test_sdl_free_baseline]]
