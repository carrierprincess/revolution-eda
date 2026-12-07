# `revoedaEditor\scenes\schematicScene.py`

**Module:** `revoedaEditor.scenes.schematicScene`

## Purpose

Module in `revoedaEditor\scenes`.

## Classes

- `findHit` — One find/replace result.
- `schematicScene(editorScene)`
  - `defineSnapRect()`
  - `drawMode()`
  - `mousePressEvent()`
  - `mouseMoveEvent()`
  - `mouseReleaseEvent()`
  - `ungroupSelectedItems()`
  - `instanceLabelRows()`
  - `popWireVertex()`
  - `cycleWireDrawMode()`
  - `toggleWireAutoRoute()`
  - `flipRouteOrientation()`
  - `updateStretchNet()`
  - `mergeSplitNets()`
  - `cleanUpNets()`
  - `mergeNets()`
  - `splitInputNet()`
  - `findSnapPoint()`
  - `findSnapTarget()`
  - `findConnectPoints()`
  - `orderPoints()`
  - `findFurthestPoints()`
  - `generatePinNetMap()`
  - `findSceneSymbolSet()`
  - `findSceneNetsSet()`
  - `findRectSymbolPin()`
  - `findRectSchemPins()`
  - `findSceneSchemPinsSet()`
  - `addStretchWires()`
  - `addPin()`
  - `addNote()`
  - `drawInstance()`
  - `instSymbol()`
  - `saveSchematic()`
  - `findEditorTypeString()`
  - `loadDesign()`
  - `createSchematicItems()`
  - `viewObjProperties()`
  - `setInstanceProperties()`
  - `setNetProperties()`
  - `setTextProperties()`
  - `setSchematicPinProperties()`
  - `hilightNets()`
  - `probeNets()`
  - `removeProbeMode()`
  - `clearProbe()`
  - `reapplyProbesAfterReload()`
  - `addProbe()`
  - `removeProbe()`
  - `applyProbe()`
  - `goDownHier()`
  - `descendInPlace()`
  - `setEipEditable()`
  - `saveInPlaceEdits()`
  - `ascendInPlace()`
  - `ignoreSymbol()`
  - `renumberInstances()`
  - `genSymbolPinNetMap()`
  - `markConnectivityDirty()`
  - `addItem()`
  - `removeItem()`
  - `rebuildConnectivity()`
  - `connectivity()`
  - `collectNetExprNames()`
  - `nameSceneNets()`
  - `toggleResolvedNames()`
  - `findItems()`
  - `replaceHitName()`
  - `netEndpointsForItem()`
  - `selectProbeTargets()`
  - `probeTargets()`
  - `probeLayout()`
  - `checkErrors()`
  - `deleteErrors()`
  - `isValidNetName()`
  - `createBusRanges()`
  - `parseBusNotation()`
  - internals: `_initializeFont()`, `_ensureSnapPointRect()`, `_handleMouseRelease()`, `_cursorRawLoc()`, `_releaseRawLoc()`, `_handleAddInstance()`, `_applyPendingInstanceParams()`, `_resolveInstanceLabels()`, `_handleDrawPin()`, `_handleDrawWire()`, `_handleDrawNet()`, `_createNet()` … (+58)

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\editFunctions|revoedaEditor.backend.editFunctions]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\backend\undoStack|revoedaEditor.backend.undoStack]]
- [[revoedaEditor\checks\schematic|revoedaEditor.checks.schematic]]
- [[revoedaEditor\common\fileCache|revoedaEditor.common.fileCache]]
- [[revoedaEditor\common\labels|revoedaEditor.common.labels]]
- [[revoedaEditor\common\net|revoedaEditor.common.net]]
- [[revoedaEditor\common\params|revoedaEditor.common.params]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]
- [[revoedaEditor\connectivity\__init__|revoedaEditor.connectivity.__init__]]
- [[revoedaEditor\fileio\loadJSON|revoedaEditor.fileio.loadJSON]]
- [[revoedaEditor\fileio\schematicEncoder|revoedaEditor.fileio.schematicEncoder]]
- [[revoedaEditor\fileio\schemaValidation|revoedaEditor.fileio.schemaValidation]]
- [[revoedaEditor\gui\alignItems|revoedaEditor.gui.alignItems]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]
- [[revoedaEditor\gui\propertyDialogues|revoedaEditor.gui.propertyDialogues]]
- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]

## Used by

- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
- [[revoedaEditor\netlisting\spectreNetlist|revoedaEditor.netlisting.spectreNetlist]]
- [[revoedaEditor\netlisting\vacaskNetlist|revoedaEditor.netlisting.vacaskNetlist]]
- [[revoedaEditor\netlisting\xyceNetlist|revoedaEditor.netlisting.xyceNetlist]]
- [[revoedaEditor\tests\sceneTestUtils|revoedaEditor.tests.sceneTestUtils]]
