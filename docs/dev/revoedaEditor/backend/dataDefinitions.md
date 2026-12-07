# `revoedaEditor\backend\dataDefinitions.py`

**Module:** `revoedaEditor.backend.dataDefinitions`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `edLayer`
- `layLayer`
  - `filterByGDSLayer()`
- `editModes`
  - `setMode()`
  - `mode()`
- `symbolModes(editModes)`
- `schematicModes(editModes)`
- `layoutModes(editModes)`
- `selectModes`
  - `setMode()`
- `schematicSelectModes(selectModes)`
- `layoutSelectModes(selectModes)`
- `symbolSelectModes(selectModes)`
- `copyOptions` — Session-scoped options for clipboard copy/paste (F3 options form).
- `viewNameTuple(NamedTuple)`
- `cellTuple(NamedTuple)`
- `viewItemTuple(NamedTuple)`
  - `convertToViewNameTuple()`
- `layoutPinTuple(NamedTuple)`
- `layoutLabelTuple(NamedTuple)`
- `viaDefTuple(NamedTuple)`
- `singleViaTuple(NamedTuple)`
- `arrayViaTuple(NamedTuple)`
- `rectCoords(NamedTuple)`
- `layoutPathDefTuple(NamedTuple)`
- `layoutPathTuple(NamedTuple)`

## Depends on

- [[revoedaEditor\backend\__init__|revoedaEditor.backend.__init__]]

## Used by

- [[defaultPDK\layoutLayers|defaultPDK.layoutLayers]]
- [[defaultPDK\process|defaultPDK.process]]
- [[defaultPDK\schLayers|defaultPDK.schLayers]]
- [[defaultPDK\symLayers|defaultPDK.symLayers]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\backend\pluginsLoader|revoedaEditor.backend.pluginsLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\fileio\createSymbols|revoedaEditor.fileio.createSymbols]]
- [[revoedaEditor\fileio\extractedSchematic|revoedaEditor.fileio.extractedSchematic]]
- [[revoedaEditor\fileio\importGDS|revoedaEditor.fileio.importGDS]]
- [[revoedaEditor\fileio\importLayp|revoedaEditor.fileio.importLayp]]
- [[revoedaEditor\gui\configEditor|revoedaEditor.gui.configEditor]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\gui\libraryBrowser|revoedaEditor.gui.libraryBrowser]]
- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
- [[revoedaEditor\gui\textEditor|revoedaEditor.gui.textEditor]]
- [[revoedaEditor\netlisting\spectreNetlist|revoedaEditor.netlisting.spectreNetlist]]
- [[revoedaEditor\netlisting\vacaskNetlist|revoedaEditor.netlisting.vacaskNetlist]]
- [[revoedaEditor\netlisting\xyceNetlist|revoedaEditor.netlisting.xyceNetlist]]
- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_copy_array|revoedaEditor.tests.test_copy_array]]
- [[revoedaEditor\tests\test_correspondence|revoedaEditor.tests.test_correspondence]]
- [[revoedaEditor\tests\test_pitch_repro|revoedaEditor.tests.test_pitch_repro]]
- [[revoedaEditor\tests\test_platform_hardening|revoedaEditor.tests.test_platform_hardening]]
- [[revoedaEditor\tests\test_sdl_adapter|revoedaEditor.tests.test_sdl_adapter]]
- [[revoedaEditor\tests\test_sdl_free_baseline|revoedaEditor.tests.test_sdl_free_baseline]]
