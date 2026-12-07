# `revoedaEditor\gui\revoedaMain.py`

**Module:** `revoedaEditor.gui.revoedaMain`

## Purpose

Module in `revoedaEditor\gui`.

## Classes

- `EventLoopMonitor(QObject)`
  - `check_event_loop()`
- `pluginDiscoveryBanner(QFrame)`
- `mainwContainer(QWidget)` — Definition for the main app window layout.
  - `init_UI()`
- `MainWindow(QMainWindow)`
  - `readLibDefFile()`
  - `openProjectClick()`
  - `libraryBrowserClick()`
  - `optionsClick()`
  - `importVerilogaClick()`
  - `importSpiceClick()`
  - `importSpectreClick()`
  - `importVacaskClick()`
  - `importLaypClick()`
  - `importXschSymClick()`
  - `importGDSClick()`
  - `createNewLibrary()`
  - `createStippleClick()`
  - `dismissPluginDiscovery()`
  - `browsePluginsFromBanner()`
  - `setupPluginsClick()`
  - `restartApplication()`
  - `setupPDKsClick()`
  - `setupLibrariesClick()`
  - `helpClick()`
  - `aboutClick()`
  - `licenseClick()`
  - `loadAppState()`
  - `saveAppState()`
  - `closeEvent()`
  - `exitApp()`
  - `selectionChangedScene()`
  - `viewKeyPressed()`
  - internals: `_init_window()`, `_initDataStructures()`, `_initPaths()`, `_initAppComponents()`, `_setupThreadPool()`, `_handleInitError()`, `_loggerDef()`, `_createMenuBar()`, `_createActions()`, `_createTriggers()`, `_updateRecentProjectsMenu()`, `_openRecentProject()` … (+6)

## Depends on

- [[revoedaEditor\backend\bindkeys|revoedaEditor.backend.bindkeys]]
- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\libraryMethods|revoedaEditor.backend.libraryMethods]]
- [[revoedaEditor\backend\projectManager|revoedaEditor.backend.projectManager]]
- [[revoedaEditor\fileio\importGDS|revoedaEditor.fileio.importGDS]]
- [[revoedaEditor\fileio\importLayp|revoedaEditor.fileio.importLayp]]
- [[revoedaEditor\fileio\importSpectre|revoedaEditor.fileio.importSpectre]]
- [[revoedaEditor\fileio\importSpice|revoedaEditor.fileio.importSpice]]
- [[revoedaEditor\fileio\importVacask|revoedaEditor.fileio.importVacask]]
- [[revoedaEditor\fileio\importVeriloga|revoedaEditor.fileio.importVeriloga]]
- [[revoedaEditor\fileio\importXschemSym|revoedaEditor.fileio.importXschemSym]]
- [[revoedaEditor\gui\fileDialogues|revoedaEditor.gui.fileDialogues]]
- [[revoedaEditor\gui\helpBrowser|revoedaEditor.gui.helpBrowser]]
- [[revoedaEditor\gui\libraryBrowser|revoedaEditor.gui.libraryBrowser]]
- [[revoedaEditor\gui\pythonConsole|revoedaEditor.gui.pythonConsole]]
- [[revoedaEditor\gui\revinit|revoedaEditor.gui.revinit]]
- [[revoedaEditor\gui\stippleEditor|revoedaEditor.gui.stippleEditor]]

## Used by

- [[revoeda|revoeda]]
- [[revoedaEditor\tests\test_platform_hardening|revoedaEditor.tests.test_platform_hardening]]
- [[revoedaEditor\tests\test_plugin_discovery|revoedaEditor.tests.test_plugin_discovery]]
