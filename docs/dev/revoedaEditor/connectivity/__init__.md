# `revoedaEditor\connectivity\__init__.py`

**Module:** `revoedaEditor.connectivity.__init__`

## Purpose

Unified connectivity engine — one implementation for GUI scenes, decoded
JSON records (aiTerminal ops, importers, batch tooling), and tests.

## Functions

- `analyzeItems()` — Resolve connectivity for live (duck-typed) scene items.
- `analyzeRecords()` — Resolve connectivity for a decoded schematic JSON design array.
- `analyzeLayoutItems()` — Group live layout items into named nets.

## Used by

- [[revoedaEditor\backend\correspondence|revoedaEditor.backend.correspondence]]
- [[revoedaEditor\netlisting\exprSupport|revoedaEditor.netlisting.exprSupport]]
- [[revoedaEditor\scenes\layoutScene|revoedaEditor.scenes.layoutScene]]
- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]
- [[revoedaEditor\scenes\symbolScene|revoedaEditor.scenes.symbolScene]]
- [[revoedaEditor\tests\test_connectivity|revoedaEditor.tests.test_connectivity]]
- [[revoedaEditor\tests\test_diagnostics|revoedaEditor.tests.test_diagnostics]]
- [[revoedaEditor\tests\test_layout_connectivity|revoedaEditor.tests.test_layout_connectivity]]
- [[revoedaEditor\tests\test_layout_groups|revoedaEditor.tests.test_layout_groups]]
- [[revoedaEditor\tests\test_netexpr|revoedaEditor.tests.test_netexpr]]
