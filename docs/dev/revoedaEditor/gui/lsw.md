# `revoedaEditor\gui\lsw.py`

**Module:** `revoedaEditor.gui.lsw`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `layerDataModel(QStandardItemModel)`
  - `createData()`
  - `readFileContent()`
  - `createImage()`
- `TextureDelegate(QStyledItemDelegate)`
  - `paint()`
- `layerViewTable(QTableView)`
  - `setupUi()`
  - `connectSignals()`
  - `getLayerInfo()`
  - `onDataChanged()`
  - `onClicked()`
  - `onSelectionChanged()`
  - `updateAllLayers()`
  - `noLayersVisible()`
  - `allLayersVisible()`
  - `noLayersSelectable()`
  - `allLayersSelectable()`
- `objectsFilterModel(QStandardItemModel)` — Model backing the objects filter table: one row per object category
- `objectsFilterTable(QTableView)`
  - `setupUi()`
  - `onDataChanged()`

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]

## Used by

- [[revoedaEditor\gui\layoutEditor|revoedaEditor.gui.layoutEditor]]
