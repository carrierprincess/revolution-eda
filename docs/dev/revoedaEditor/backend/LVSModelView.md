# `revoedaEditor\backend\LVSModelView.py`

**Module:** `revoedaEditor.backend.LVSModelView`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `LVSNetsTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getShapes()`
  - `getNet()`
  - `markVisited()`
  - `updateData()`
- `LVSNetsTableView(QTableView)`
  - `onRowChanged()`
- `LVSDevicesTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getDevice()`
  - `markVisited()`
  - `updateData()`
- `LVSDevicesTableView(QTableView)`
  - `onRowChanged()`
- `LVSCellsTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getCell()`
  - `markVisited()`
  - `updateData()`
- `LVSCellsTableView(QTableView)`
  - `onCellClicked()`
- `LVSCrossrefsTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getCrossref()`
  - `markVisited()`
  - `updateData()`
- `LVSCrossrefsTableView(QTableView)`
  - `onCellClicked()`
- `LVSDeviceParamMismatchTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getRow()`
  - `updateData()`
- `LVSDeviceParamMismatchTableView(QTableView)`
  - `onCellClicked()`
- `LVSTerminalMismatchTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getRow()`
  - `updateData()`
- `LVSTerminalMismatchTableView(QTableView)`
  - `onCellClicked()`
- `LVSNetMismatchTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getRow()`
  - `updateData()`
- `LVSNetMismatchTableView(QTableView)`
  - `onCellClicked()`
- `LVSMissingItemTableModel(QAbstractTableModel)`
  - `rowCount()`
  - `columnCount()`
  - `data()`
  - `headerData()`
  - `getRow()`
  - `updateData()`
- `LVSMissingItemTableView(QTableView)`
  - `onCellClicked()`

## Used by

- [[revoedaEditor\gui\lvsResults|revoedaEditor.gui.lvsResults]]
- [[revoedaEditor\tests\test_lvs_mismatch_view|revoedaEditor.tests.test_lvs_mismatch_view]]
