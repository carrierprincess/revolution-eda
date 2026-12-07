# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Per-simulator model files declared by a PDK or a project."""

import json

import revoedaEditor.features.sim as sim


def _write(folder, simulators):
    (folder / "modelLibSettings.json").write_text(
        json.dumps({"version": "1.0", "simulators": simulators}), encoding="utf-8")


def test_project_section_lists_libraries_and_compiled_models(tmp_path):
    _write(tmp_path, {"Ngspice": {
        "modelLibraries": [
            {"select": True, "modelPath": "${PROJECT}/models/mos.lib", "modelSection": "mos_tt"},
            {"select": False, "modelPath": "${PROJECT}/models/skipped.lib", "modelSection": ""},
            {"select": True, "modelPath": "/abs/common.lib", "modelSection": ""},
        ],
        "osdi": ["${PROJECT}/osdi/psp103.osdi"],
    }})
    settings = sim.simulatorModelSettings("ngspice", tmp_path)
    assert settings["libraries"] == [
        (f"{tmp_path}/models/mos.lib", "mos_tt"), ("/abs/common.lib", "")]
    assert settings["osdi"] == [f"{tmp_path}/osdi/psp103.osdi"]


def test_simulator_without_a_section_has_no_models(tmp_path):
    _write(tmp_path, {"Ngspice": {"modelLibraries": []}})
    assert sim.simulatorModelSettings("Xyce", tmp_path) == {"libraries": [], "osdi": []}


def test_unreadable_settings_file_is_ignored(tmp_path):
    (tmp_path / "modelLibSettings.json").write_text("{not json", encoding="utf-8")
    assert sim.simulatorModelSettings("Ngspice", tmp_path) == {"libraries": [], "osdi": []}
