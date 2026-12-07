# `revoedaEditor\backend\pdkLoader.py`

**Module:** `revoedaEditor.backend.pdkLoader`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `_LazyPDKModule` — Proxy that defers PDK module loading until first attribute access.
  - internals: `_resolve()`, `__getattr__()`, `__setattr__()`, `__bool__()`, `__repr__()`
- `pdkConfig`
  - `applyPDKMenus()`
  - internals: `_loadPDKConfig()`

## Functions

- `_get_pdk_path()` — Get and cache PDK path
- `importPDKModule()` — Import a PDK submodule dynamically.
- `lazyPDKModule()` — Return a lazy proxy for a PDK submodule, safe for module-level binding.
- `clearPDKModuleCache()` — Clear the PDK module cache and remove stale PDK modules from sys.modules.
- `getPDKPath()` — Get the resolved PDK path

## Used by

- [[defaultPDK\pcells|defaultPDK.pcells]]
- [[defaultPDK\process|defaultPDK.process]]
- [[revoeda|revoeda]]
- [[revoedaEditor\backend\drcModelView|revoedaEditor.backend.drcModelView]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\exportGDS|revoedaEditor.fileio.exportGDS]]
- [[revoedaEditor\fileio\importGDS|revoedaEditor.fileio.importGDS]]
- [[revoedaEditor\fileio\importlyrdb|revoedaEditor.fileio.importlyrdb]]
- [[revoedaEditor\fileio\importXschemSym|revoedaEditor.fileio.importXschemSym]]
- [[revoedaEditor\fileio\layoutEncoder|revoedaEditor.fileio.layoutEncoder]]
- [[revoedaEditor\fileio\loadJSON|revoedaEditor.fileio.loadJSON]]
- [[revoedaEditor\gui\alignItems|revoedaEditor.gui.alignItems]]
- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\layoutDialogues|revoedaEditor.gui.layoutDialogues]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\lsw|revoedaEditor.gui.lsw]]
- [[revoedaEditor\gui\lvsResults|revoedaEditor.gui.lvsResults]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_file_hardening|revoedaEditor.tests.test_file_hardening]]
