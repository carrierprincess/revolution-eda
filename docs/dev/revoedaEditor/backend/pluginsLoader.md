# `revoedaEditor\backend\pluginsLoader.py`

**Module:** `revoedaEditor.backend.pluginsLoader`

## Purpose

Module in `revoedaEditor\backend`.

## Classes

- `pluginsLoader(QObject)`
  - `provides()`
  - `capabilityProvider()`
  - `pluginVersion()`
  - `checkForUpdates()`
  - `applyPluginMenus()`
  - `createCellView()`
  - `openCellView()`
  - internals: `_registerPluginMetadata()`, `_plugin_is_active()`, `_fetchRegistry()`, `_installedVersions()`, `_loadCachedUpdates()`, `_onRegistryFetched()`, `_onRegistryError()`, `__repr__()`, `_plugin_requires_license()`, `_wrap_callback_with_license()`, `_loadPluginMenus()`, `_check_license_or_prompt()`

## Depends on

- [[revoedaEditor\__init__|revoedaEditor.__init__]]
- [[revoedaEditor\backend\__init__|revoedaEditor.backend.__init__]]
- [[revoedaEditor\backend\dataDefinitions|revoedaEditor.backend.dataDefinitions]]
- [[revoedaEditor\backend\startThread|revoedaEditor.backend.startThread]]

## Used by

- [[revoeda|revoeda]]
- [[revoedaEditor\tests\test_plugin_api|revoedaEditor.tests.test_plugin_api]]
- [[revoedaEditor\tests\test_sdl_adapter|revoedaEditor.tests.test_sdl_adapter]]
