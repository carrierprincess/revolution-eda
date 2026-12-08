# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor

"""Shared pytest fixtures for revoedaEditor tests.

Provides a minimal ``qtbot`` shim so tests written against pytest-qt run
without the dependency. Only ``addWidget`` is supported; it keeps the widget
alive for the duration of the test and enforces offscreen Qt platform.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

# the suite measures the application itself, whatever simulators a build ships
import os as _os
_os.environ.setdefault("REVOEDA_SIMULATOR_PATH", "none")
# no test asks the network whether a newer release is out
_os.environ.setdefault("REVOEDA_DISABLE_UPDATE_CHECK", "1")


class _QtBot:
    """Minimal stand-in for pytest-qt's QtBot fixture."""

    def __init__(self):
        self._widgets = []

    def addWidget(self, widget):
        self._widgets.append(widget)
        return widget


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def qtbot(qapp):
    return _QtBot()
