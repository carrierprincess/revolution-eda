# `revoedaEditor\gui\helpBrowser.py`

**Module:** `revoedaEditor.gui.helpBrowser`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `MarkdownViewer(QTextBrowser)`
  - `loadMarkdownFile()`
  - `processImages()`
  - `handleLinkClick()`
  - `addStyling()`
- `helpBrowser(QMainWindow)`
  - `addToHistory()`
  - `updateNavigationButtons()`
  - `goHome()`
  - `goBack()`
  - `goForward()`
  - `handleNavigation()`
  - `printDocument()`
- `aboutDialog(QDialog)`
- `licenseDialog(QDialog)`
  - internals: `_loadLicenseText()`

## Functions

- `_resolve_docs_path()` — Return the absolute path to the docs directory.

## Used by

- [[revoedaEditor\gui\editorWindow|revoedaEditor.gui.editorWindow]]
- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
