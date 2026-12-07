# `revoedaEditor\gui\layoutEditor.py`

**Module:** `revoedaEditor.gui.layoutEditor`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `layoutEditor(edw.editorWindow)`
  - `init_UI()`
  - `highlightNetClick()`
  - `clearNetHighlightsClick()`
  - `cutClick()`
  - `mergeClick()`
  - `layerOpsClick()`
  - `flattenClick()`
  - `makeCellClick()`
  - `createRectClick()`
  - `createRulerClick()`
  - `delSelectedRulerClick()`
  - `delRulerClick()`
  - `createPathClick()`
  - `editActivePlacementOptions()`
  - `createPinClick()`
  - `createLabelClick()`
  - `createViaClick()`
  - `createMultipartClick()`
  - `createPolygonClick()`
  - `objPropClick()`
  - `goDownClick()`
  - `checkSaveCell()`
  - `saveCell()`
  - `loadLayout()`
  - `createInstClick()`
  - `exportGDSClick()`
  - `exportOASClick()`
  - `handlePolygonSelection()`
  - `clearDRCPolygons()`
  - `handleLVSRectSelection()`
  - `renumberInstanceClick()`
  - `sdlLoadClick()`
  - `setDisplayLevel()`
  - `dispConfigEdit()`
  - `closeEvent()`
  - `lvsRectangles()`
  - `drcPolygons()`
  - internals: `_createMenuBar()`, `_createActions()`, `_addActions()`, `_layoutContextMenu()`, `_createToolBars()`, `_createTriggers()`, `_createShortcuts()`, `_configureRulerOptions()`, `_configureLayoutInstanceOptions()`, `_configureLayoutPinPlacement()`, `_configureLayoutLabelPlacement()`, `_configureViaPlacement()` … (+4)
- `layoutContainer(edw.editorContainer)`
  - `init_UI()`
  - `findSelectedLayer()`
  - `selectLayer()`
  - `layerSelectableChange()`
  - `layerVisibleChange()`
  - `objectVisibleChange()`
  - `objectSelectableChange()`
- `LayerFilterProxyModel(QSortFilterProxyModel)` — Proxy model that matches the search string against layer name OR purpose,
  - `setUsedLayersOnly()`
  - `setUsedLayerRows()`
  - `filterAcceptsRow()`
- `lswWindow(QWidget)`
  - internals: `_updateFilteredLayers()`, `_allLayersVisible()`, `_noLayersVisible()`, `_allLayersSelectable()`, `_noLayersSelectable()`, `_toggleUsedLayers()`, `_getUsedLayerRows()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libBackEnd|revoedaEditor.backend.libBackEnd]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\gui\editorViews|revoedaEditor.gui.editorViews]]
- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]
- [[revoedaEditor\gui\layoutDialogues|revoedaEditor.gui.layoutDialogues]]
- [[revoedaEditor\gui\lsw|revoedaEditor.gui.lsw]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]

## Used by

- [[revoedaEditor\tests\test_sdl_adapter|revoedaEditor.tests.test_sdl_adapter]]
- [[revoedaEditor\tests\test_sdl_free_baseline|revoedaEditor.tests.test_sdl_free_baseline]]
