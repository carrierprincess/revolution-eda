# `revoedaEditor\common\fileCache.py`

**Module:** `revoedaEditor.common.fileCache`

## Purpose

File content caching with modification-time invalidation.

## Classes

- `FileCache` — Singleton file content cache with mtime-based invalidation.
  - `get_json()`
  - `invalidate()`
  - `clear()`
  - `size()`
  - internals: `__new__()`

## Used by

- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
