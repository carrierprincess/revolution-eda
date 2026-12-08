"""The waveform window: fixed tabs by kind of analysis, readouts, the
calculator strip, and the log and netlist as tabs."""

import math

import numpy as np
import pytest

import revoedaEditor.features.plot as plot


def transient():
    t = np.linspace(0.0, 20e-9, 4000)
    return plot.SimulationDataset(
        title="bench", plotName="Transient Analysis",
        runs=[plot.SweepRun(indepName="time", indepUnit="s", vectors={
            "time": t,
            "V(in)": 0.2 * np.sin(2 * math.pi * 1e9 * t),
            "V(out)": 0.9 + 0.6 * np.sin(2 * math.pi * 1e9 * t)
            + 0.06 * np.sin(2 * math.pi * 3e9 * t)})],
        dcOpVoltages={"out": 0.9, "vdd": 1.8}, dcOpCurrents={"vdd#branch": -1.25e-4})


def twoPole():
    f = np.logspace(1, 9, 400)
    response = 1000 / ((1 + 1j * f / 1e4) * (1 + 1j * f / 3e7))
    return plot.SimulationDataset(
        title="bench", plotName="AC Analysis", isComplex=True,
        runs=[plot.SweepRun(indepName="frequency", indepUnit="Hz",
                            vectors={"frequency": f.astype(complex), "V(out)": response})])


def transfer():
    vin = np.linspace(0, 1.8, 181)
    return plot.SimulationDataset(
        title="bench", plotName="DC Transfer Characteristic",
        runs=[plot.SweepRun(indepName="v-sweep", indepUnit="V", vectors={
            "v-sweep": vin, "V(out)": 1.8 / (1 + np.exp((vin - 0.9) * 25))})])


def titles(window):
    return [window.tabs.tabText(index) for index in range(window.tabs.count())]


def test_the_window_opens_with_its_tabs_and_says_how_to_fill_them(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    assert titles(window) == ["Waves", "Spectrum", "DC", "Bode", "Op Point"]
    assert "transient" in window.fixedTabs["Waves"].readout.text()
    assert "AC analysis" in window.fixedTabs["Bode"].readout.text()


def test_each_result_goes_to_the_tab_for_its_analysis_and_the_others_stay(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    for dataset in (transfer(), twoPole(), transient()):
        window.setDataset(dataset)
    assert titles(window) == ["Waves", "Spectrum", "DC", "Bode", "Op Point"]
    assert window.currentPlotTab() is window.fixedTabs["Waves"]
    assert len(window.fixedTabs["Waves"].curves) == 2
    assert len(window.fixedTabs["DC"].curves) == 1
    assert len(window.fixedTabs["Bode"].curves) == 2  # gain over phase
    assert window.opTable.rowCount() == 3
    assert window.opTable.item(1, 1).text() == "1.8 V"


def test_a_new_run_replaces_its_own_tab_and_adds_none(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    window.setDataset(transient())
    window.setDataset(transient(), initialExpressions=["V(out)"])
    assert titles(window) == ["Waves", "Spectrum", "DC", "Bode", "Op Point"]
    assert len(window.fixedTabs["Waves"].curves) == 1


def test_the_fixed_tabs_do_not_close(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    window._closeTab(0)
    window._closeTab(4)
    assert titles(window) == ["Waves", "Spectrum", "DC", "Bode", "Op Point"]
    window.plotExpressionsInTab(["V(in)"], title="mine", newTab=True)
    window._closeTab(5)
    assert titles(window)[-1] == "Op Point"


def test_bode_readout_gives_gain_bandwidth_and_phase_margin():
    f = np.logspace(1, 9, 2000)
    response = 1000 / ((1 + 1j * f / 1e4) * (1 + 1j * f / 3e7))
    text = plot.measureBode(f, response)
    values = dict(part.split("=") for part in text.split("  "))
    assert values["gain"] == "60.00 dB"
    assert values["-3dB"].endswith("kHz") and float(values["-3dB"].split()[0]) == pytest.approx(10, rel=0.02)
    assert float(values["UGF"].split()[0]) == pytest.approx(9.52, rel=0.02)
    # 180 - 90 (first pole) - atan(9.52 MHz / 30 MHz)
    assert float(values["PM"].split()[0]) == pytest.approx(72.4, abs=0.5)


def test_a_response_that_never_reaches_unity_has_no_margin():
    f = np.logspace(1, 6, 200)
    assert "PM" not in plot.measureBode(f, 0.5 / (1 + 1j * f / 1e3))


def test_spectrum_reads_the_tone_its_amplitude_and_its_distortion():
    t = np.linspace(0.0, 20e-9, 4001)[:-1]  # twenty whole cycles
    y = 0.6 * np.sin(2 * math.pi * 1e9 * t) + 0.06 * np.sin(2 * math.pi * 3e9 * t)
    f, amplitude = plot.spectrumOf(t, y)
    peak = int(np.argmax(amplitude))
    assert f[peak] == pytest.approx(1e9, rel=1e-3)
    assert amplitude[peak] == pytest.approx(0.6, rel=0.01)
    text = plot.measureSpectrum(f, amplitude)
    assert "fundamental=1 GHz" in text
    assert "THD=10%" in text and "(-20.0 dB)" in text


def test_wave_readout_gives_swing_mean_and_frequency():
    t = np.linspace(0.0, 20e-9, 4000)
    text = plot.measureWave(t, 0.9 + 0.6 * np.sin(2 * math.pi * 1e9 * t))
    assert "pk-pk=1.2 V" in text and "avg=900 mV" in text and "f=1 GHz" in text


def test_the_calculator_strip_gives_a_value_and_plots(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    window.calcEdit.setText("pk2pk(v('in'))")
    assert window.evaluateCalc() == "=> 0.4"
    assert window.calcResult.text() == "=> 0.4"
    window.calcEdit.setText("nothing_like_this(1)")
    assert window.evaluateCalc().startswith("error")
    window.calcEdit.setText("deriv(v('out'))")
    window.plotCalc()
    assert len(window.fixedTabs["Waves"].curves) == 3


def test_a_quick_button_wraps_the_chosen_signal(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    window.signalList.setCurrentRow(1)
    window._wrapCalc("ymax")
    assert window.calcEdit.text() == "ymax(V(out))"
    # 0.9 + 0.6 at the crest, less the third harmonic, which is at its trough there
    assert window.calcResult.text() == "=> 1.44"


def test_log_and_netlist_are_tabs_that_are_reused(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    window.showText("Log", "first")
    window.showText("Netlist", "* deck")
    window.showText("Log", "second")
    assert titles(window)[-2:] == ["Log", "Netlist"]
    assert window.tabs.currentWidget().toPlainText() == "second"
    assert window.currentPlotTab() is None  # a text tab is not a plot


def test_the_calculator_action_goes_to_the_strip_and_opens_nothing(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    window.show()
    before = len(window.findChildren(plot.SignalCalculatorDialog))
    window.openCalculatorDialog()
    assert len(window.findChildren(plot.SignalCalculatorDialog)) == before
    assert window.focusWidget() is window.calcEdit
