# `revoedaEditor\tests\test_file_hardening.py`

**Module:** `revoedaEditor.tests.test_file_hardening`

## Purpose

Module in `revoedaEditor\tests`.

## Functions

- `test_safe_extract_zip_rejects_parent_member()`
- `test_safe_extract_zip_allows_members_inside_destination()`
- `test_atomic_write_preserves_original_on_failure()`
- `test_pdk_config_invalid_json_falls_back_without_secondary_error()`
- `test_pdk_import_reports_transitive_dependency()`
- `test_library_includes_resolve_relative_to_containing_file()`

## Depends on

- [[revoedaEditor\backend\__init__|revoedaEditor.backend.__init__]]
- [[revoedaEditor\backend\fileUtils|revoedaEditor.backend.fileUtils]]
- [[revoedaEditor\backend\pdkLoader|revoedaEditor.backend.pdkLoader]]
- [[revoedaEditor\backend\projectManager|revoedaEditor.backend.projectManager]]
