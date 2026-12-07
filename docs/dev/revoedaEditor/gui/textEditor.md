# `revoedaEditor\gui\textEditor.py`

**Module:** `revoedaEditor.gui.textEditor`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `BaseHighlighter(QSyntaxHighlighter)`
  - `highlightBlock()`
  - `highlightComments()`
- `JsonHighlighter(BaseHighlighter)`
- `VerilogAHighlighter(BaseHighlighter)`
  - `highlightComments()`
  - `highlightSingleLineComments()`
  - `highlightMultiLineComments()`
- `XyceHighlighter(BaseHighlighter)`
  - `highlightComments()`
  - `highlightSingleLineComments()`
- `textEditor(QMainWindow)`
  - `initEditor()`
  - `createActions()`
  - `createMenus()`
  - `createToolbar()`
  - `openFile()`
  - `saveFile()`
  - `saveAsFile()`
  - `reloadFile()`
  - `changeFont()`
  - `findText()`
  - `replaceText()`
  - `updateStatus()`
  - `closeEvent()`
- `jsonEditor(textEditor)`
  - `initEditor()`
- `verilogaEditor(textEditor)`
  - `initEditor()`
  - `openFile()`
  - `saveAsFile()`
- `spiceEditor(textEditor)`
  - `initEditor()`
  - `openFile()`
  - `saveAsFile()`
- `SpectreHighlighter(BaseHighlighter)` — Syntax highlighter for Spectre netlist files.
  - `highlightComments()`
  - `highlightSingleLineComments()`
  - `highlightMultiLineComments()`
- `VacaskHighlighter(BaseHighlighter)` — Syntax highlighter for VACASK netlist files.
  - `highlightComments()`
  - `highlightSingleLineComments()`
  - `highlightMultiLineComments()`
- `spectreEditor(textEditor)`
  - `initEditor()`
  - `openFile()`
  - `saveAsFile()`
- `vacaskEditor(textEditor)`
  - `initEditor()`
  - `openFile()`
  - `saveAsFile()`
- `spefEditor(textEditor)`
  - `openFile()`
  - `saveAsFile()`

## Functions

- `main()`

## Depends on

- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]

## Used by

- [[revoedaEditor\backend\libraryModelView|revoedaEditor.backend.libraryModelView]]
