# `revoedaEditor\gui\lvsResults.py`

**Module:** `revoedaEditor.gui.lvsResults`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `lvsResultsDialogue(QDialog)`
  - `done()`
  - `closeEvent()`
  - `onLayoutHierarchyCellSelected()`
  - `onSchematicHierarchyCellSelected()`
  - `onNetDataSelected()`
  - `onNetSelected()`
  - `onDeviceSelected()`
  - `onCellSelected()`
  - `onCrossrefSelected()`
  - `onMismatchParamRowSelected()`
  - `onMismatchTerminalRowSelected()`
  - `onMismatchNetRowSelected()`
  - `onMissingInLayoutRowSelected()`
  - `onMissingInSchemRowSelected()`
  - `register_schematic_view()`
  - `eventFilter()`
  - `apply_pending_highlights()`
  - `onSchemNetSelected()`
  - `onSchemDeviceSelected()`
  - internals: `_cleanup_highlights()`, `_build_summary_tab()`, `_build_nets_tab()`, `_build_devices_tab()`, `_build_extracted_netlist_tab()`, `_extract_nets_from_schematic()`, `_extract_devices_from_schematic()`, `_build_cells_tab()`, `_build_mismatches_tab()`, `_build_layout_hierarchy_tab()`, `_build_schematic_hierarchy_tab()`, `_populate_layout_hierarchy_tree()` … (+49)

## Depends on

- [[revoedaEditor\backend\LVSModelView|revoedaEditor.backend.LVSModelView]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\__init__|revoedaEditor.fileio.__init__]]
- [[revoedaEditor\fileio\importlvsdb|revoedaEditor.fileio.importlvsdb]]
