# `revoedaEditor\backend\undoStack.py`

**Module:** `revoedaEditor.backend.undoStack`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `undoStack(QUndoStack)`
  - `removeLastCommand()`
- `addShapeUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `addDeleteShapesUndo(QUndoCommand)`
  - `disable()`
  - `undo()`
  - `redo()`
- `addShapesUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `deleteShapeUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `deleteShapesUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `addDeleteShapeUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `addDeleteNetUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `updateSymUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `moveShapeUndo(QUndoCommand)`
  - `undo()`
  - `redo()`
- `undoRotateShape(QUndoCommand)`
  - `undo()`
  - `redo()`
- `undoMoveByCommand(QUndoCommand)`
  - `redo()`
  - `undo()`
- `undoGroupShapes(QUndoCommand)` — Attach/detach members of a persistent `layoutGroup`.
  - `redo()`
  - `undo()`
  - internals: `_doAttach()`, `_doDetach()`
- `undoStretchShape(QUndoCommand)` — Undo command for stretching a shape in-place.
  - `undo()`
  - `redo()`
- `undoGroupMove(QUndoCommand)`
  - `redo()`
  - `undo()`
- `replaceDesignSnapshotUndo(QUndoCommand)` — Undo command that applies complete persisted-design snapshots.
  - `undo()`
  - `redo()`
  - internals: `_apply()`

## Depends on

- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]
- [[revoedaEditor\common\shapes|revoedaEditor.common.shapes]]

## Used by

- [[revoedaEditor\scenes\editorScene|revoedaEditor.scenes.editorScene]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_ai_snapshot_undo|revoedaEditor.tests.test_ai_snapshot_undo]]
- [[revoedaEditor\tests\test_layout_merge|revoedaEditor.tests.test_layout_merge]]
- [[revoedaEditor\tests\test_layout_stretch|revoedaEditor.tests.test_layout_stretch]]
