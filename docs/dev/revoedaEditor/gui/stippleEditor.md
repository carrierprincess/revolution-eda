# `revoedaEditor\gui\stippleEditor.py`

**Module:** `revoedaEditor.gui.stippleEditor`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `stippleView(QGraphicsView)`
  - `drawGrid()`
  - `drawDot()`
  - `clearDot()`
  - `mousePressEvent()`
  - `size()`
  - `size()`
  - `gridStep()`
- `stippleScene(QGraphicsScene)`
- `stippleEditor(QMainWindow)`
  - `clearPattern()`
  - `exportPatternAsImage()`
  - `imageExportToFile()`
  - `exportPatternAsText()`
  - `loadPatternFromText()`
  - `loadPatternFromFile()`
  - `matrixSizeChanged()`
  - internals: `_createActions()`, `_createMenuBar()`, `_createToolBar()`

## Used by

- [[revoedaEditor\fileio\importLayp|revoedaEditor.fileio.importLayp]]
- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
