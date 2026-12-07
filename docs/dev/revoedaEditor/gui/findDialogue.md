# `revoedaEditor\gui\findDialogue.py`

**Module:** `revoedaEditor.gui.findDialogue`

## Purpose

Find/replace dialog for schematic editors.

## Classes

- `findDialogue(QDialog)` — Non-modal find/replace panel for one schematic scene.
  - `runFind()`
  - internals: `_kind()`, `_selectedHit()`, `_zoomToSelected()`, `_replaceSelected()`, `_replaceAll()`, `_applyReplace()`
- `markerBrowserDialogue(QDialog)` — Non-modal browser for check violations (`scene.lastCheckViolations`).
  - `refresh()`
  - internals: `_zoomToSelected()`

## Depends on

- [[revoedaEditor\gui\editFunctions|revoedaEditor.gui.editFunctions]]

## Used by

- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
