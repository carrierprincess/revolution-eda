# `revoedaEditor\backend\bindkeys.py`

**Module:** `revoedaEditor.backend.bindkeys`

## Purpose

Bindkey configuration: key sequence -> QAction name.

## Functions

- `_readBindkeySection()` — Validate one parsed JSON file; return {section: {keyseq: actionName}}.
- `loadBindkeyMap()` — Load shipped defaults merged with the project-level override.
- `applyBindkeys()` — Apply configured shortcuts to a window's QAction attributes.

## Used by

- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
- [[revoedaEditor\tests\test_platform_hardening|revoedaEditor.tests.test_platform_hardening]]
