# `revoedaEditor\gui\editorFactory.py`

**Module:** `revoedaEditor.gui.editorFactory`

## Purpose

Editor factory for creating appropriate editor instances based on view type.

## Classes

- `EditorFactory` — Factory for creating editor instances based on view type.
  - `registerEditor()`
  - `createEditor()`
  - `getSupportedViewTypes()`

## Functions

- `registerEditors()` — Register all editor types. Called during module initialization.

## Depends on

- [[revoedaEditor\gui\editorTypes|revoedaEditor.gui.editorTypes]]

## Used by

- [[revoedaEditor\gui\__init__|revoedaEditor.gui.__init__]]
- [[revoedaEditor\gui\schematicEditor|revoedaEditor.gui.schematicEditor]]
