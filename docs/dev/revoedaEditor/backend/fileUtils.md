# `revoedaEditor\backend\fileUtils.py`

**Module:** `revoedaEditor.backend.fileUtils`

## Purpose

Shared file-system helpers for application boundaries.

## Functions

- `safeExtractZip()` — Extract an archive only when every member stays under destination.
- `atomicWriteText()` — Write text to a temporary sibling and replace path atomically.

## Used by

- [[revoedaEditor\gui\libraryRegistry|revoedaEditor.gui.libraryRegistry]]
- [[revoedaEditor\gui\pdkRegistry|revoedaEditor.gui.pdkRegistry]]
- [[revoedaEditor\gui\pluginsRegistry|revoedaEditor.gui.pluginsRegistry]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_file_hardening|revoedaEditor.tests.test_file_hardening]]
