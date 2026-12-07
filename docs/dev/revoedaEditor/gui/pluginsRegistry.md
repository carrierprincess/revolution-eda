# `revoedaEditor\gui\pluginsRegistry.py`

**Module:** `revoedaEditor.gui.pluginsRegistry`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `DownloadThread(QThread)`
  - `run()`
- `PluginRegistryWindow(QMainWindow)`
  - `fetch_registry()`
  - internals: `_initUI()`, `_installedVersion()`, `_onSelect()`, `_on_item_activated()`, `_on_download()`, `_install_entry()`, `_on_download_complete()`, `_on_download_error()`, `_askRestartAfterInstall()`, `_showInstallSuccess()`, `_get_current_entry()`, `_track_download()` … (+9)

## Depends on

- [[revoedaEditor\backend\__init__|revoedaEditor.backend.__init__]]
- [[revoedaEditor\backend\fileUtils|revoedaEditor.backend.fileUtils]]

## Used by

- [[revoedaEditor\tests\test_plugin_discovery|revoedaEditor.tests.test_plugin_discovery]]
