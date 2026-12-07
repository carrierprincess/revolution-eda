# `revoedaEditor\common\layoutMerge.py`

**Module:** `revoedaEditor.common.layoutMerge`

## Purpose

Geometry engine behind the layout editor's Merge operation.

## Classes

- `_PathGeom(NamedTuple)` — Scene-space line geometry for one layoutPath.
- `_UnionFind`
  - `find()`
  - `union()`
  - `groups()`

## Functions

- `_layerKey()`
- `_pathGeometry()`
- `_pathsMergeable()`
- `_mergePathGroup()`
- `_mergePaths()`
- `_scenePolygon()`
- `_scenePath()`
- `_isAxisAlignedRect()`
- `_mergeShapeGroup()`
- `_mergeShapes()`
- `mergeLayoutItems()` — Merge selected layout items.

## Depends on

- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]

## Used by

- [[revoedaEditor\common\layoutBoolean|revoedaEditor.common.layoutBoolean]]
- [[revoedaEditor\common\layoutFlatten|revoedaEditor.common.layoutFlatten]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\tests\test_layout_merge|revoedaEditor.tests.test_layout_merge]]
- [[revoedaEditor\tests\test_layout_productivity|revoedaEditor.tests.test_layout_productivity]]
