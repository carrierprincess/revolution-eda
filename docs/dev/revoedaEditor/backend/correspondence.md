# `revoedaEditor\backend\correspondence.py`

**Module:** `revoedaEditor.backend.correspondence`

## Purpose

Schematic<->layout correspondence engine (XL-lite).

## Classes

- `SyncPlan` — Result of :func:`correspondenceDiff`.

## Functions

- `makeSdlSource()` — Canonical `_sdlSource`/`sdl` record shape.
- `sdlInstName()` — Schematic instance name, tolerant of the legacy key shape.
- `sdlSourceKey()` — (lib, cell, view) of the source schematic, or None when absent.
- `sdlLabels()`
- `_labelValue()` — `ld` entries are [value, visible]; live values may be plain.
- `schematicInstances()` — {instName: sys-record} from a decoded schematic design array.
- `_labelsChanged()` — True when the stored sdl labels differ from the record's `ld`.
- `correspondenceDiff()` — Diff schematic instances against layout instance descriptors.
- `pcellParamsFor()` — Map schematic labels to pcell call parameters.
- `flylineEndpoints()` — Resolve `{netName: [(instName, pinName), ...]}` from schematic records.

## Depends on

- [[revoedaEditor\connectivity\__init__|revoedaEditor.connectivity.__init__]]

## Used by

- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\tests\test_correspondence|revoedaEditor.tests.test_correspondence]]
