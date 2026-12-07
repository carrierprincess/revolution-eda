# RevoEDA — Development Docs

This folder is an **Obsidian vault**: open `developmentDocs/` as a vault and the
`[[wikilinks]]` between module notes resolve into a navigable graph.

The per-file notes under each package folder are **generated** by
`scripts/generate_devdocs.py` — re-run it after structural changes instead of
editing generated notes by hand. The hand-written notes are this file,
[[Architecture]], and [[DataFormats]].

## Start here

- [[Architecture]] — layering, the "one semantic model, many input channels"
  principle, editor/scene/item responsibilities, and the Phase 1–7 feature map.
- [[DataFormats]] — the on-disk JSON contracts: cellview files, lock/autosave
  sidecars, `revoeda.conf`, `bindkeys.json`.

## Package map

- [[revoeda|revoeda.py]] — application entrypoint
- [[revoedaEditor/index|revoedaEditor]] — the application package
  - [[revoedaEditor/backend/index|backend]] — non-GUI layer: library model, undo
    commands, loaders, lock/autosave state, correspondence, project management
  - [[revoedaEditor/checks/index|checks]] — schematic check rules
  - [[revoedaEditor/common/index|common]] — shared graphics items and
    geometry/parameter helpers
  - [[revoedaEditor/connectivity/index|connectivity]] — the unified connectivity
    engine
  - [[revoedaEditor/fileio/index|fileio]] — JSON encoders/loaders, GDS stream
    in/out, importers, schema validation
  - [[revoedaEditor/gui/index|gui]] — windows, dialogs, editor chrome
  - [[revoedaEditor/netlisting/index|netlisting]] — netlist writers
  - [[revoedaEditor/rcextraction/index|rcextraction]] — RC extraction pipeline
  - [[revoedaEditor/resources/index|resources]] — compiled Qt resources +
    shipped `bindkeys.json`
  - [[revoedaEditor/scenes/index|scenes]] — QGraphicsScene subclasses per editor
  - [[revoedaEditor/tests/index|tests]] — the pytest suite
- [[defaultPDK/index|defaultPDK]] — bundled minimal PDK
- [[scripts/index|scripts]] — build/licensing tooling

## Key entry points for common tasks

| Task | Start at |
|---|---|
| Add an editor action/shortcut | [[revoedaEditor/gui/editorWindow\|editorWindow]] + `resources/bindkeys.json` |
| Change what a cellview saves | [[revoedaEditor/fileio/layoutEncoder\|layoutEncoder]] / [[revoedaEditor/fileio/schematicEncoder\|schematicEncoder]] / [[revoedaEditor/fileio/symbolEncoder\|symbolEncoder]] |
| Change how a cellview loads | [[revoedaEditor/fileio/loadJSON\|loadJSON]] |
| Connectivity / net names | [[revoedaEditor/connectivity/index\|connectivity]] package |
| Schematic↔layout sync | [[revoedaEditor/backend/correspondence\|correspondence]] + [[revoedaEditor/scenes/layoutScene\|layoutScene]] |
| Locks / autosave / session | [[revoedaEditor/backend/cellviewState\|cellviewState]] + [[revoedaEditor/backend/projectManager\|projectManager]] |
| Undoable edits | [[revoedaEditor/backend/undoStack\|undoStack]] command classes |
| PDK-provided behavior | [[defaultPDK/index|defaultPDK]] modules |
