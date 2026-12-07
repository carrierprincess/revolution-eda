# `revoedaEditor\tests\sceneTestUtils.py`

**Module:** `revoedaEditor.tests.sceneTestUtils`

## Purpose

Helpers for building an offscreen schematicScene in tests without
pytest-qt: a QObject container with a stubbed editor window.

## Classes

- `_Container(QObject)`

## Functions

- `makeSchematicScene()`
- `makeLayoutScene()` — Build an offscreen layoutScene with a stubbed editor window.

## Depends on

- [[revoedaEditor\scenes\schematicScene|revoedaEditor.scenes.schematicScene]]

## Used by

- [[revoedaEditor\tests\test_connectivity|revoedaEditor.tests.test_connectivity]]
- [[revoedaEditor\tests\test_copy_array|revoedaEditor.tests.test_copy_array]]
- [[revoedaEditor\tests\test_correspondence|revoedaEditor.tests.test_correspondence]]
- [[revoedaEditor\tests\test_fit_bounds|revoedaEditor.tests.test_fit_bounds]]
- [[revoedaEditor\tests\test_layout_connectivity|revoedaEditor.tests.test_layout_connectivity]]
- [[revoedaEditor\tests\test_layout_groups|revoedaEditor.tests.test_layout_groups]]
- [[revoedaEditor\tests\test_layout_productivity|revoedaEditor.tests.test_layout_productivity]]
- [[revoedaEditor\tests\test_netexpr|revoedaEditor.tests.test_netexpr]]
- [[revoedaEditor\tests\test_netlisting|revoedaEditor.tests.test_netlisting]]
- [[revoedaEditor\tests\test_pitch_repro|revoedaEditor.tests.test_pitch_repro]]
- [[revoedaEditor\tests\test_schematic_checks|revoedaEditor.tests.test_schematic_checks]]
- [[revoedaEditor\tests\test_schematic_ux|revoedaEditor.tests.test_schematic_ux]]
- [[revoedaEditor\tests\test_sdl_adapter|revoedaEditor.tests.test_sdl_adapter]]
- [[revoedaEditor\tests\test_sdl_free_baseline|revoedaEditor.tests.test_sdl_free_baseline]]
- [[revoedaEditor\tests\test_sdl_persistence|revoedaEditor.tests.test_sdl_persistence]]
- [[revoedaEditor\tests\test_wire_editing|revoedaEditor.tests.test_wire_editing]]
