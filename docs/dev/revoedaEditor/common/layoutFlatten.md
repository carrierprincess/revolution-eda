# `revoedaEditor\common\layoutFlatten.py`

**Module:** `revoedaEditor.common.layoutFlatten`

## Purpose

Flatten selected layout instances into top-level shapes.

## Functions

- `_sceneAngle()` — CCW rotation (degrees) carried by the item's full scene transform.
- `_isMirrored()`
- `_pointsToItem()`
- `_flattenPin()`
- `_flattenLabel()`
- `_flattenViaArray()`
- `_flattenItem()`
- `flattenInstance()` — Leaf items covering `instance`'s full geometry in scene coordinates.

## Depends on

- [[revoedaEditor\common\layoutMerge|revoedaEditor.common.layoutMerge]]
- [[revoedaEditor\common\layoutShapes|revoedaEditor.common.layoutShapes]]

## Used by

- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\tests\test_layout_productivity|revoedaEditor.tests.test_layout_productivity]]
