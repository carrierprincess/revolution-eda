# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The simulation bench must not reuse a waveform window the user closed."""

import shiboken6
from PySide6.QtWidgets import QApplication, QWidget

import revoedaEditor.features.sim as sim


class _Bench:
    plotWindow = None


def test_closed_plot_window_is_forgotten():
    app = QApplication.instance() or QApplication([])
    bench = _Bench()
    assert sim.SimMainWindow._livePlotWindow(bench) is None

    bench.plotWindow = QWidget()
    assert sim.SimMainWindow._livePlotWindow(bench) is bench.plotWindow

    shiboken6.delete(bench.plotWindow)
    assert sim.SimMainWindow._livePlotWindow(bench) is None
    assert bench.plotWindow is None
    assert app is not None
