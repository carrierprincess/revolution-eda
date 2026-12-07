# `revoedaEditor\fileio\extractedSchematic.py`

**Module:** `revoedaEditor.fileio.extractedSchematic`

## Purpose

Module in `revoedaEditor\fileio`.

## Classes

- `klayoutSchematicGenerator` — Generates a temporary schematic from LVS extracted data.
  - `infer_hierarchical_extraction()`
  - `buildPositionMapping()`
  - `createTempSchematicEditor()`
  - `addDeviceToSchematic()`
  - `createPinNet()`
  - `addDeviceNets()`
  - `addExtractedPins()`
  - `generateSchematic()`
  - internals: `_make_hashable()`, `_parse_source_netlist()`, `_build_hierarchy_node()`, `_findCellItem()`, `_initializeTempSchematicFile()`, `_resolveSymbolView()`, `_getScene()`, `_getMappedLayoutPosition()`, `_getAggregateLayoutPosition()`, `_toScenePlacement()`, `_defaultLabelUnit()`, `_formatExtractedParamValue()` … (+2)

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\__init__|revoedaEditor.fileio.__init__]]
