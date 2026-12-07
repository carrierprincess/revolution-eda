# `revoedaEditor\common\net.py`

**Module:** `revoedaEditor.common.net`

## Purpose

Module in `revoedaEditor\common`.

## Classes

- `NetMode(IntEnum)`
- `netNameStrengthEnum(IntEnum)`
- `schematicNet(QGraphicsItem)`
  - `createEmptyNameItem()`
  - `draftLine()`
  - `draftLine()`
  - `shape()`
  - `boundingRect()`
  - `paint()`
  - `sceneEvent()`
  - `contextMenuEvent()`
  - `itemChange()`
  - `mousePressEvent()`
  - `mouseReleaseEvent()`
  - `generateEndPointNetDict()`
  - `initializeSnapLines()`
  - `updateSnapLines()`
  - `parseArrayNotation()`
  - `hoverEnterEvent()`
  - `hoverLeaveEvent()`
  - `isParallel()`
  - `isOrthogonal()`
  - `notParallel()`
  - `findOverlapNets()`
  - `inheritNetName()`
  - `mergeNetName()`
  - `clearName()`
  - `inherit()`
  - `name()`
  - `name()`
  - `nameStrength()`
  - `nameStrength()`
  - `netExpr()`
  - `netExpr()`
  - `nameConflict()`
  - `nameConflict()`
  - `endPoints()`
  - `otherEnd()`
  - `sceneOtherEnd()`
  - `sceneEndPoints()`
  - `sceneEndPoints()`
  - `offset()`
  - `offset()`
  - `width()`
  - `width()`
  - `highlight()`
  - `unhighlight()`
  - `highlighted()`
  - `highlighted()`
  - `probe()`
  - `unprobe()`
  - `probed()`
  - `probed()`
  - `sceneShapeRect()`
  - `angle()`
  - `angle()`
  - `mode()`
  - `nameItem()`
  - `nameItem()`
  - `annotationItem()`
  - `annotationItem()`
  - `clearAnnotation()`
  - internals: `_snapEndPoint()`, `_extractRect()`, `_clickMargin()`, `_getPen()`, `__repr__()`, `_finishSnapLines()`, `_namesMatch()`, `_clearFlightLines()`, `_unhighlightConnectedNets()`, `__hash__()`, `__eq__()`
- `netAnnotation(QGraphicsSimpleTextItem)`
  - `parent()`
  - `value()`
  - `value()`
- `netName(QGraphicsSimpleTextItem)`
  - `paint()`
  - `nameConflict()`
  - `nameConflict()`
  - `nameStrength()`
  - `nameStrength()`
  - `updateVisibility()`
  - `name()`
  - `name()`
  - `parent()`
  - `parent()`
  - `mouseReleaseEvent()`
- `netFlightLine(QGraphicsPathItem)`
  - `wireHighlightPen()`
  - `paint()`
  - internals: `__repr__()`, `_createPath()`
- `guideLine(QGraphicsLineItem)`
  - `draftLine()`
  - `draftLine()`
  - `sceneEndPoints()`
  - `name()`
  - `name()`
  - `nameStrength()`
  - `nameStrength()`
  - `netExpr()`
  - `netExpr()`
  - `inherit()`
  - `width()`
  - `horizontalFirst()`
  - internals: `__repr__()`, `_finishSnapLines()`

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]

## Used by

- [[revoedaEditor\checks\schematic|revoedaEditor.checks.schematic]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\fileio\extractedSchematic|revoedaEditor.fileio.extractedSchematic]]
- [[revoedaEditor\fileio\loadJSON|revoedaEditor.fileio.loadJSON]]
- [[revoedaEditor\fileio\schematicEncoder|revoedaEditor.fileio.schematicEncoder]]
- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\lvsResults|revoedaEditor.gui.lvsResults]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\tests\test_connectivity|revoedaEditor.tests.test_connectivity]]
- [[revoedaEditor\tests\test_copy_array|revoedaEditor.tests.test_copy_array]]
- [[revoedaEditor\tests\test_net|revoedaEditor.tests.test_net]]
- [[revoedaEditor\tests\test_netexpr|revoedaEditor.tests.test_netexpr]]
- [[revoedaEditor\tests\test_netlisting|revoedaEditor.tests.test_netlisting]]
- [[revoedaEditor\tests\test_schematic_checks|revoedaEditor.tests.test_schematic_checks]]
- [[revoedaEditor\tests\test_schematic_ux|revoedaEditor.tests.test_schematic_ux]]
- [[revoedaEditor\tests\test_wire_editing|revoedaEditor.tests.test_wire_editing]]
