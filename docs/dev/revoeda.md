# `revoeda.py`

**Module:** `revoeda`

## Purpose

Application entrypoint: builds `revoedaApp` (a QApplication subclass), resolves the project directory, loads `.env`, configures `revoeda.log`, discovers the PDK/plugins, opens :class:`MainWindow`, and drives the project-switch restart loop.

## Classes

- `resilientFileHandler(logging.FileHandler)` — FileHandler that silently retries on transient I/O errors (e.g. OneDrive sync).
  - `emit()`
- `revoedaApp(QApplication)` — RevoEDA application with plugin support and path management.
  - `reloadLicenseModule()`
  - `updatePDKPath()`
  - `updatePluginsPath()`
  - `update_env_file()`
  - internals: `_resolveDefaultProjectDir()`, `_userProjectsDir()`, `_confirmOrPickProjectDir()`, `_ensureEnvFile()`, `_getCentralDirectory()`, `_ensureCentralDirectory()`, `_setupLicensePath()`, `_setupPluginPath()`, `_setupLogger()`, `_setupPaths()`

## Functions

- `_early_load_env()` — Parse --project arg and load the correct .env before revoedaEditor imports.
- `_create_splash()` — Create a splash screen shown during project switching.
- `main()`

## Depends on

- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\backend\pluginsLoader|revoedaEditor.backend.pluginsLoader]]
- [[revoedaEditor\gui\pythonConsole|revoedaEditor.gui.pythonConsole]]
- [[revoedaEditor\gui\revoedaMain|revoedaEditor.gui.revoedaMain]]
