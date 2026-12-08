# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

import revoedaEditor.checks.schematic as schk
import revoedaEditor.common.net as snet
import revoedaEditor.common.shapes as shp
from revoedaEditor.gui import propertyDialogues as pdlg
from revoedaEditor.tests.sceneTestUtils import makeSchematicScene


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def scene(qapp):
    return makeSchematicScene()


def _runViolations(scene, ruleIds=None):
    scene.checkErrors(ruleIds)
    return scene.lastCheckViolations


def _violationsOf(violations, ruleId):
    return [v for v in violations if v.ruleId == ruleId]


def _addNet(scene, x1, y1, x2, y2):
    netItem = snet.schematicNet(QPoint(x1, y1), QPoint(x2, y2))
    scene.addItem(netItem)
    return netItem


def _addPin(scene, point, name, direction, pinType="Signal"):
    pinItem = shp.schematicPin(point, name, direction, pinType)
    scene.addItem(pinItem)
    return pinItem


def _addSymbol(scene, name, pos=None, width=40, height=20):
    rect = shp.symbolRectangle(QPoint(0, 0), QPoint(width, height))
    symbolItem = shp.schematicSymbol([rect], {})
    symbolItem.instanceName = name
    scene.addItem(symbolItem)
    symbolItem.setPos(pos if pos is not None else QPoint(0, 0))
    return symbolItem


def test_empty_scene_is_clean(scene):
    assert _runViolations(scene) == []


def test_dangling_wire_end(scene):
    _addNet(scene, 0, 0, 200, 0)
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "danglingWireEnd")) == 2
    # Both ends free: two markers. Attach a pin at one end -> one dangling.
    _addPin(scene, QPoint(0, 0), "inp", "Input")
    violations = _runViolations(scene)
    dangling = _violationsOf(violations, "danglingWireEnd")
    assert len(dangling) == 1


def test_rule_selection_skips_disabled_rules(scene):
    _addNet(scene, 0, 0, 200, 0)
    violations = _runViolations(scene, {"symbolOverlap"})
    assert violations == []
    violations = _runViolations(scene, {"danglingWireEnd"})
    assert len(violations) == 2


def test_floating_input_pin(scene):
    _addPin(scene, QPoint(300, 300), "in1", "Input")
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "floatingInputPin")) == 1
    assert _violationsOf(violations, "floatingPin") == []


def test_floating_output_pin(scene):
    _addPin(scene, QPoint(300, 300), "out1", "Output")
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "floatingPin")) == 1


def test_connected_pin_not_flagged(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addPin(scene, QPoint(0, 0), "in1", "Input")
    violations = _runViolations(scene)
    assert _violationsOf(violations, "floatingPin") == []
    assert _violationsOf(violations, "floatingInputPin") == []


def test_pin_on_wire_body_is_connected(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addPin(scene, QPoint(100, 0), "mid", "Output")
    violations = _runViolations(scene)
    assert _violationsOf(violations, "floatingPin") == []


def test_shorted_outputs(scene):
    _addNet(scene, 0, 0, 200, 0)
    # two of the cell's own input pins both drive the net
    _addPin(scene, QPoint(0, 0), "i1", "Input")
    _addPin(scene, QPoint(200, 0), "i2", "Input")
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "shortedOutputs")) == 1


def test_output_and_input_not_shorted(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addPin(scene, QPoint(0, 0), "o1", "Output")
    _addPin(scene, QPoint(200, 0), "i1", "Input")
    violations = _runViolations(scene)
    assert _violationsOf(violations, "shortedOutputs") == []


def test_net_name_conflict(scene):
    netA = _addNet(scene, 0, 0, 100, 0)
    netA.name = "alpha"
    netA.nameStrength = snet.netNameStrengthEnum.SET
    netB = _addNet(scene, 100, 0, 200, 0)
    netB.name = "beta"
    netB.nameStrength = snet.netNameStrengthEnum.SET
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "netNameConflict")) == 1


def test_matching_net_names_no_conflict(scene):
    netA = _addNet(scene, 0, 0, 100, 0)
    netA.name = "alpha"
    netA.nameStrength = snet.netNameStrengthEnum.SET
    netB = _addNet(scene, 100, 0, 200, 0)
    netB.name = "alpha"
    netB.nameStrength = snet.netNameStrengthEnum.SET
    violations = _runViolations(scene)
    assert _violationsOf(violations, "netNameConflict") == []


def test_crossover_without_junction(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addNet(scene, 100, -50, 100, 50)
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "crossoverNoJunction")) == 1


def test_t_junction_not_a_crossover(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addNet(scene, 100, 0, 100, 100)  # endpoint on body = junction
    violations = _runViolations(scene)
    assert _violationsOf(violations, "crossoverNoJunction") == []


def test_overlapping_wires_flagged(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addNet(scene, 50, 0, 150, 0)  # duplicate-drawn segment, fully collinear
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "overlappingNets")) == 1


def test_parallel_offset_wires_not_flagged(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addNet(scene, 0, 30, 200, 30)  # parallel but clearly separate
    violations = _runViolations(scene)
    assert _violationsOf(violations, "overlappingNets") == []


def test_duplicate_instance_names(scene):
    _addSymbol(scene, "I0", QPoint(0, 0))
    _addSymbol(scene, "I0", QPoint(300, 300))
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "duplicateInstName")) == 2


def test_symbol_overlap(scene):
    _addSymbol(scene, "I0", QPoint(0, 0))
    _addSymbol(scene, "I1", QPoint(10, 10))
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "symbolOverlap")) == 1


def test_off_grid_net_endpoint(scene):
    _addNet(scene, 3, 0, 200, 0)
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "offGridItems")) == 1


def test_bus_width_mismatch(scene):
    netItem = _addNet(scene, 0, 0, 100, 0)
    netItem.name = "a<0:7>"
    netItem.nameStrength = snet.netNameStrengthEnum.SET
    _addPin(scene, QPoint(0, 0), "a<0:3>", "Output")
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "busWidthMismatch")) == 1


def test_matching_bus_width_no_violation(scene):
    netItem = _addNet(scene, 0, 0, 100, 0)
    netItem.name = "a<0:3>"
    netItem.nameStrength = snet.netNameStrengthEnum.SET
    _addPin(scene, QPoint(0, 0), "a<0:3>", "Output")
    violations = _runViolations(scene)
    assert _violationsOf(violations, "busWidthMismatch") == []


def test_delete_errors_survives_scene_clear(scene):
    # scene.clear() deletes marker items' C++ objects; deleteErrors must
    # skip the stale references instead of crashing (regression test).
    netItem = _addNet(scene, 0, 0, 100, 0)
    netItem.name = "conflictNet"
    netItem.nameStrength = snet.netNameStrengthEnum.SET
    _addNet(scene, 0, 0, 100, 0)
    scene.checkErrors()
    assert scene.overlapRectSet
    scene.clear()
    scene.checkErrors()  # must not raise
    scene.deleteErrors()


def test_check_rules_dialogue_defaults_and_selection(qapp):
    allIds = {rule.ruleId for rule in schk.SCHEMATIC_RULES}
    dlg = pdlg.schematicCheckRulesDialogue(None, schk.SCHEMATIC_RULES, allIds)
    assert len(dlg.ruleCheckBoxes) == len(schk.SCHEMATIC_RULES)
    assert all(cb.isChecked() for cb in dlg.ruleCheckBoxes.values())
    assert dlg.selectedRuleIds() == allIds
    dlg.ruleCheckBoxes["danglingWireEnd"].setChecked(False)
    assert dlg.selectedRuleIds() == allIds - {"danglingWireEnd"}
    dlg._setAllChecked(False)
    assert dlg.selectedRuleIds() == set()
    dlg.close()


if __name__ == "__main__":
    pytest.main()


# --- pins left open on purpose ---------------------------------------------

def _addPinnedSymbol(scene, name, pos=None):
    rect = shp.symbolRectangle(QPoint(0, 0), QPoint(40, 20))
    pins = [shp.symbolPin(QPoint(0, 10), "A", "Input", "Signal"),
            shp.symbolPin(QPoint(40, 10), "Y", "Output", "Signal")]
    symbolItem = shp.schematicSymbol([rect, *pins], {})
    symbolItem.instanceName = name
    scene.addItem(symbolItem)
    symbolItem.setPos(pos if pos is not None else QPoint(0, 0))
    return symbolItem


def test_a_pin_marked_as_left_open_is_not_reported(scene):
    symbolItem = _addPinnedSymbol(scene, "I1", QPoint(300, 300))
    violations = _runViolations(scene)
    assert len(_violationsOf(violations, "floatingPin")) == 1
    assert len(_violationsOf(violations, "floatingInputPin")) == 1
    symbolItem.noConnect = {"Y"}
    violations = _runViolations(scene)
    assert _violationsOf(violations, "floatingPin") == []
    assert len(_violationsOf(violations, "floatingInputPin")) == 1
    assert _violationsOf(violations, "noConnectWired") == []


def test_a_wired_pin_marked_as_left_open_is_reported(scene):
    symbolItem = _addPinnedSymbol(scene, "I1", QPoint(300, 300))
    _addNet(scene, 340, 310, 500, 310)
    symbolItem.noConnect = {"Y", "A"}
    found = _violationsOf(_runViolations(scene), "noConnectWired")
    assert len(found) == 1 and "I1/Y" in found[0].message


def test_clicking_a_pin_marks_it_and_undo_clears_it(scene):
    import json
    import revoedaEditor.fileio.schematicEncoder as schenc

    symbolItem = _addPinnedSymbol(scene, "I1", QPoint(300, 300))
    assert scene.pinNear(QPoint(338, 312))[1].pinName == "Y"
    assert scene.pinNear(QPoint(900, 900)) is None
    scene._handleNoConnect(QPoint(338, 312))
    assert symbolItem.noConnect == {"Y"}
    record = json.loads(json.dumps(symbolItem, cls=schenc.schematicEncoder))
    assert record["nc"] == ["Y"]
    scene.undoStack.undo()
    assert symbolItem.noConnect == set()
    assert "nc" not in json.loads(json.dumps(symbolItem, cls=schenc.schematicEncoder))
    scene.undoStack.redo()
    scene._handleNoConnect(QPoint(338, 312))  # a second click clears it
    assert symbolItem.noConnect == set()


def test_load_time_warnings_skip_pins_marked_as_left_open():
    import revoedaEditor.connectivity.diagnostics as diag

    record = {"type": "sys", "nam": "I1", "lib": "l", "cell": "c", "view": "symbol",
              "loc": [0, 0], "ang": 0, "fl": [1, 1]}
    locate = lambda lib, cell, view: {"A": (0, 10), "Y": (40, 10)}
    _result, before = diag.checkRecords([dict(record)], pinLocator=locate)
    _result, after = diag.checkRecords([dict(record, nc=["Y"])], pinLocator=locate)
    floating = lambda found: sorted(d.message for d in found if d.kind == "floatingPin")
    assert len(floating(before)) == 2
    assert len(floating(after)) == 1 and "'A'" in floating(after)[0]


# --- symbol against schematic ------------------------------------------------

def test_symbol_and_schematic_pins_are_compared_by_name_and_direction():
    import revoedaEditor.checks.schematic as schk

    same = {"A": "Input", "Y": "Output"}
    assert schk.symbolPinMismatches(same, dict(same)) == []
    found = schk.symbolPinMismatches({"A": "Input", "Y": "Output", "EN": "Input"},
                                     {"A": "Inout", "Y": "Output", "VDD": "Inout"})
    assert [name for name, _ in found] == ["EN", "VDD", "A"]
    assert "not on the symbol" in found[0][1] and "not on the schematic" in found[1][1]
    assert "Input on the schematic but Inout on the symbol" in found[2][1]


def test_a_stale_symbol_is_reported_when_the_schematic_is_checked(scene, tmp_path):
    import json
    from types import SimpleNamespace

    _addNet(scene, 0, 0, 200, 0)
    _addPin(scene, QPoint(0, 0), "A", "Input")
    _addPin(scene, QPoint(200, 0), "Y", "Output")
    assert _violationsOf(_runViolations(scene), "symbolPinMismatch") == []  # no symbol
    (tmp_path / "symbol.json").write_text(json.dumps([
        {"viewType": "symbol"},
        {"type": "pin", "st": [0, 0], "nam": "A", "pd": "Input", "pt": "Signal"},
        {"type": "pin", "st": [40, 0], "nam": "Z", "pd": "Output", "pt": "Signal"}]))
    scene.editorWindow = SimpleNamespace(file=tmp_path / "schematic.json")
    found = _violationsOf(_runViolations(scene), "symbolPinMismatch")
    assert sorted(v.message for v in found) == [
        "Pin Y is on the schematic but not on the symbol.",
        "Pin Z is on the symbol but not on the schematic."]
    assert [len(v.markers) for v in sorted(found, key=lambda v: v.message)] == [1, 0]


# --- findings that are not faults ---------------------------------------------

def test_a_cell_output_pin_on_an_instance_output_is_not_a_short(scene):
    first = _addPinnedSymbol(scene, "I1", QPoint(300, 300))  # held: the scene keeps no Python reference
    _addNet(scene, 340, 310, 400, 310)
    _addNet(scene, 400, 310, 500, 310)
    _addPin(scene, QPoint(500, 310), "OUT", "Output")
    assert _violationsOf(_runViolations(scene), "shortedOutputs") == []
    second = _addPinnedSymbol(scene, "I2", QPoint(300, 400))
    _addNet(scene, 340, 410, 400, 410)
    _addNet(scene, 400, 410, 400, 310)
    found = _violationsOf(_runViolations(scene), "shortedOutputs")
    assert len(found) == 1 and "I1/Y" in found[0].message and "I2/Y" in found[0].message
    assert first.scene() is second.scene() is scene


def test_a_wire_end_resting_on_another_wire_is_not_dangling(scene):
    _addNet(scene, 0, 0, 200, 0)
    _addNet(scene, 100, 0, 100, 80)
    _addPin(scene, QPoint(0, 0), "a", "Input")
    _addPin(scene, QPoint(200, 0), "b", "Output")
    found = _violationsOf(_runViolations(scene), "danglingWireEnd")
    assert [v.markers[0].center().toTuple() for v in found] == [(100.0, 80.0)]


def test_plain_crossings_are_not_checked_unless_asked_for():
    import revoedaEditor.checks.schematic as schk

    assert "crossoverNoJunction" not in schk.defaultRuleIds()
    assert "crossoverNoJunction" in {rule.ruleId for rule in schk.SCHEMATIC_RULES}
    assert len(schk.defaultRuleIds()) == len(schk.SCHEMATIC_RULES) - 1


def test_no_kit_symbol_pin_is_off_the_grid():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    files = [p for p in root.glob("**/symbol.json")
             if not {"build", "dist", ".git"} & set(p.relative_to(root).parts)
             and any(kit in p.parts for kit in ("sky130_pdk", "pdk_stubs"))]
    assert len(files) > 20
    for path in files:
        for item in json.loads(path.read_text()):
            if isinstance(item, dict) and item.get("type") == "pin":
                assert all(value % 10 == 0 for value in item["st"]), (path.parent.name, item["nam"])


# --- a file is never saved over by a scene that holds less than it -------------

def test_an_instance_of_a_missing_symbol_loads_as_a_placeholder_without_a_saved_outline(scene):
    import revoedaEditor.fileio.loadJSON as lj

    record = {"type": "sys", "lib": "nowhere", "cell": "gone", "view": "symbol", "nam": "I1",
              "ic": 1, "ld": {}, "loc": [0, 0], "ang": 0, "ign": 0, "fl": [1, 1]}
    placeholder = shp.schematicSymbol([], {})
    lj.schematicItems(scene).createDraftSymbol(record, placeholder)
    assert placeholder.draft is True
    assert placeholder.boundingRect().width() >= 80


def test_a_record_that_cannot_be_rebuilt_is_counted(scene):
    import json
    import revoedaEditor.fileio.schematicEncoder as schenc

    wire = _addNet(scene, 0, 0, 100, 0)
    good = json.loads(json.dumps(wire, cls=schenc.schematicEncoder))
    scene.removeItem(wire)
    scene.droppedRecords = 0
    scene.createSchematicItems([good, {"type": "scn"}])  # the second has no ends
    assert scene.droppedRecords == 1
    assert len(scene.findSceneNetsSet()) == 1


def test_saved_check_markers_are_not_counted_as_lost_records(scene):
    # markers are saved beside the items and restored on their own; a sheet
    # saved with markers showing must still count as fully loaded
    scene.droppedRecords = 0
    scene.createSchematicItems([
        {"type": "mrk", "rule": "floatingPin", "sev": "warning", "msg": "x",
         "rects": [[0, 0, 8, 8]]},
        {"type": "scn", "st": [0, 0], "end": [100, 0], "nam": "", "ns": 0}])
    assert scene.droppedRecords == 0
    assert len(scene.findSceneNetsSet()) == 1


def test_pins_on_the_same_point_are_joined_without_a_wire():
    from revoedaEditor.connectivity.primitives import Port, Seg
    from revoedaEditor.connectivity.resolve import resolve

    def port(index, name, x, y, kind="symbolPin"):
        return Port(id=index, name=name, direction="Inout", point=(x, y), kind=kind,
                    owner=f"I{index}")

    # two pins touching with no wire: one net of their own
    result = resolve([], [port(0, "A", 100, 0), port(1, "B", 100, 0), port(2, "C", 300, 0)])
    assert result.portGroup[0] is not None and result.portGroup[0] == result.portGroup[1]
    assert result.portGroup[2] is None
    assert result.groups[result.portGroup[0]].name
    # a pin resting on a wired pin joins that pin's net
    wire = Seg(id=0, p1=(0, 0), p2=(100, 0), name="n1", strength=3)
    result = resolve([wire], [port(0, "A", 100, 0), port(1, "B", 100, 0)])
    assert result.portGroup[0] == result.portGroup[1] == result.segGroup[0]
    assert result.groups[result.portGroup[1]].name == "n1"
    # a sheet pin on an instance pin names their net
    result = resolve([], [port(0, "A", 100, 0), port(1, "OUT", 100, 0, kind="schemPin")])
    assert result.groups[result.portGroup[0]].name == "OUT"


def test_a_named_wire_end_is_a_label_when_its_other_end_is_connected(scene):
    stub = _addNet(scene, 0, 0, 100, 0)
    stub.name = "VDD"
    stub.nameStrength = snet.netNameStrengthEnum.SET
    _addNet(scene, 0, 0, 0, 100)
    _addNet(scene, 0, 100, 60, 100)
    violations = schk.runChecks(schk.buildCheckContext(scene), {"danglingWireEnd"})
    points = {v.message for v in violations}
    # the named stub's free end is a label; the unnamed wire's free end is loose
    assert not any("(100, 0)" in message for message in points)
    assert any("(60, 100)" in message for message in points)


def test_editors_do_not_save_on_close_after_a_failed_load():
    import inspect
    import revoedaEditor.gui.layoutEditor as led
    import revoedaEditor.gui.schematicEditor as sed
    import revoedaEditor.gui.symbolEditor as syed

    for module, name in ((sed, "schematicEditor"), (syed, "symbolEditor"), (led, "layoutEditor")):
        editor = getattr(module, name)
        close = inspect.getsource(editor.closeEvent)
        assert "_loadFailed" in close and "saveIfChanged" in close, name
