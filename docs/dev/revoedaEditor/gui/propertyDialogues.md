# `revoedaEditor\gui\propertyDialogues.py`

**Module:** `revoedaEditor.gui.propertyDialogues`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `placeInstanceDialog(QDialog)` — Label-driven schematic placement options form.
  - `refreshPreview()`
  - `arraySpec()`
  - `paramValues()`
  - internals: `_connectValueChanged()`, `_scheduleValuesChanged()`, `_emitValuesChanged()`, `_validateAndAccept()`
- `rectPropertyDialog(QDialog)` — Property dialog for symbol rectangles.
- `circlePropertyDialog(QDialog)`
- `arcPropertyDialog(QDialog)`
- `linePropertyDialog(QDialog)`
- `pointsTableWidget(QTableWidget)`
- `symbolPolygonProperties(QDialog)`
  - `populateTable()`
  - `addRow()`
  - `addEmptyRow()`
  - `handleCellChange()`
  - `deleteRow()`
- `createPinDialog(QDialog)`
- `pinPropertyDialog(createPinDialog)`
- `createSymbolLabelDialog(QDialog)`
- `labelPropertyDialog(createSymbolLabelDialog)`
- `symbolLabelsDialogue(QDialog)` — Tabbed "Cellview Properties" dialog (Definition / Symbol Attributes / Parameters), one QTableWidget per tab. Symbol properties... menu item.
  - `labelValues()`
  - `symbolAttributes()`
  - `paramDefs()`
  - internals: `_buildLabelsTable()`, `_buildAttrsTable()`, `_attrCellChanged()`, `_buildParamsTable()`, `_populateParamsTable()`, `_setParamRow()`, `_paramCellChanged()`
- `instanceProperties(QDialog)`
  - `initUI()`
- `schematicCheckRulesDialogue(QDialog)` — Checkbox dialogue selecting which schematic check rules are applied.
  - `selectedRuleIds()`
  - internals: `_setAllChecked()`
- `netNameDialog(QDialog)`
- `netProperties(QDialog)`
  - `initUI()`
- `createSchematicPinDialog(createPinDialog)`
- `schematicPinPropertiesDialog(createPinDialog)`
- `symbolNameDialog(QDialog)`
  - `initUI()`
- `symbolCreateDialog(QDialog)`
- `noteTextEdit(QDialog)` — Set text properties.
  - `familyFontStyles()`
  - `styleFontSizes()`
- `displayConfigDialog(QDialog)`
- `layoutDisplayConfigDialog(QDialog)` — Layout display options; the Hierarchy group's `hierLevelSpin` sets `scene.displayLevel` (0 = top-level instances as boxes; 20 = show all).
- `selectConfigDialogue(QDialog)`
- `moveByDialogue(QDialog)`
- `copyOptionsDialogue(QDialog)` — Modeless copy-options form (Virtuoso F3 convention): place the
  - internals: `_unitScale()`, `_displayPitch()`, `_applyOptions()`

## Functions

- `paramValueWidget()` — Build the editor widget for a typed parameter.

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\params|revoedaEditor.common.params]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\gui\editFunctions|revoedaEditor.gui.editFunctions]]

## Used by

- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\gui\symbolEditor|revoedaEditor.gui.symbolEditor]]
- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
