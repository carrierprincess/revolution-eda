# `revoedaEditor\gui\layoutDialogues.py`

**Module:** `revoedaEditor.gui.layoutDialogues`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `layoutInstanceDialogue(QDialog)`
  - `arraySpec()`
- `layoutInstancePropertiesDialogue(layoutInstanceDialogue)`
- `pcellLinkDialogue(QDialog)`
- `createPathDialogue(QDialog)`
- `rulerOptionsDialogue(QDialog)` — F3 options form for ruler draw mode (K): angle constraint and
- `layoutPathPropertiesDialog(createPathDialogue)`
- `createLayoutPinDialog(QDialog)`
  - `familyFontStyles()`
  - `styleFontSizes()`
- `layoutPinProperties(QDialog)`
- `createLayoutLabelDialog(QDialog)`
  - `familyFontStyles()`
  - `styleFontSizes()`
- `layoutLabelProperties(createLayoutLabelDialog)`
- `createLayoutViaDialog(QDialog)`
  - `singleViaClicked()`
  - `arrayViaClicked()`
  - `singleViaNameChanged()`
  - `arrayViaNameChanged()`
  - `enclosureChanged()`
  - `singleViaWidthChanged()`
  - `singleViaHeightChanged()`
  - `arrayViaWidthChanged()`
  - `arrayViaHeightChanged()`
  - `arrayViaSpacingChanged()`
  - `validateValue()`
- `layoutViaProperties(createLayoutViaDialog)`
- `layoutRectProperties(QDialog)`
- `pointsTableWidget(QTableWidget)`
- `layoutPolygonProperties(QDialog)`
  - `populateTable()`
  - `addRow()`
  - `addEmptyRow()`
  - `handleCellChange()`
  - `deleteRow()`
- `formDictionary` — This code defines a utility class formDictionary that extracts data
  - `extractDictFormLayout()`
- `createMultipartDialogue(QDialog)` — Pick a multipart kind and its parameters before the two-click draw.
  - `setInitialSpec()`
  - `selectedSpec()`
  - internals: `_clearFields()`, `_rebuildFields()`
- `makeCellDialogue(QDialog)` — Ask for the library and cell name used by Edit > Make Cell.
  - `libName()`
  - `cellName()`
- `multipartPropertiesDialogue(QDialog)` — Generic key->value editor for a multipart item's `params` dict.
  - `parsedParams()`
- `layerOpDialogue(QDialog)` — Pick a boolean/size operation for the selected shapes.
  - `selectedOp()`
  - `selectedAmount()`
- `drcErrorsDialogue(QDialog)`
  - `closeEvent()`
  - internals: `_clearDRCPolygons()`

## Depends on

- [[revoedaEditor\backend\drcModelView|revoedaEditor.backend.drcModelView]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\gui\editFunctions|revoedaEditor.gui.editFunctions]]

## Used by

- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
