# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Upstream PDKs and plugins import the editor as ``revedaEditor``."""

import importlib

import revoedaEditor
import revoedaEditor.backend.dataDefinitions as ddef


def test_old_package_name_is_the_same_package():
    assert importlib.import_module("revedaEditor") is revoedaEditor


def test_old_submodule_name_is_the_same_module():
    import revedaEditor.backend.dataDefinitions as legacy
    from revedaEditor.backend.dataDefinitions import layLayer

    assert legacy is ddef
    assert layLayer is ddef.layLayer
    assert ddef.__name__ == "revoedaEditor.backend.dataDefinitions"
    assert ddef.__spec__.name == "revoedaEditor.backend.dataDefinitions"


def test_unknown_old_submodule_still_fails():
    try:
        importlib.import_module("revedaEditor.noSuchModule")
    except ModuleNotFoundError:
        return
    raise AssertionError("expected ModuleNotFoundError")
