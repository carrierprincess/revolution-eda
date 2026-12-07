# `revoedaEditor\backend\drcModelView.py`

**Module:** `revoedaEditor.backend.drcModelView`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `DRCTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getPolygons()`
  - `markVisited()`
- `DRCTableView(QTableView)`
  - `onRowChanged()`
  - internals: `_onContextMenuRequested()`, `_zoomToError()`

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]

## Used by

- [[revoedaEditor\gui\layoutDialogues|revoedaEditor.gui.layoutDialogues]]
