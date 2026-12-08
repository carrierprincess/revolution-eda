"""The waveform window: fixed tabs by kind of analysis, readouts, the
calculator strip, and the log and netlist as tabs."""

import math

import numpy as np
import pytest

import revoedaEditor.features.plot as plot
import revoedaEditor.features.sim as sim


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


FIXED = ["Summary", "Corners", "Monte Carlo", "Waves", "Spectrum", "DC", "Bode", "Noise",
         "S-Params", "Smith", "Op Point"]


def titles(window):
    return [window.tabs.tabText(index) for index in range(window.tabs.count())]


def test_the_window_opens_with_its_tabs_and_says_how_to_fill_them(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    assert titles(window) == FIXED
    assert "transient" in window.fixedTabs["Waves"].readout.text()
    assert "AC analysis" in window.fixedTabs["Bode"].readout.text()


def test_each_result_goes_to_the_tab_for_its_analysis_and_the_others_stay(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    for dataset in (transfer(), twoPole(), transient()):
        window.setDataset(dataset)
    assert titles(window) == FIXED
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
    assert titles(window) == FIXED
    assert len(window.fixedTabs["Waves"].curves) == 1


def test_the_fixed_tabs_do_not_close(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    window._closeTab(0)
    window._closeTab(len(FIXED) - 1)
    assert titles(window) == FIXED
    window.plotExpressionsInTab(["V(in)"], title="mine", newTab=True)
    window._closeTab(len(FIXED))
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


def severalInOneFile():
    """A loaded file the way a simulator writes four analyses: one after another."""
    f = np.logspace(3, 9, 121)
    t = np.linspace(0.0, 10e-6, 2001)
    vin = np.linspace(0.0, 1.8, 37)
    return plot.SimulationDataset(title="rc", plotName="AC Analysis", isComplex=True, runs=[
        plot.SweepRun(indepName="frequency", indepUnit="Hz", plotName="AC Analysis", vectors={
            "frequency": f.astype(complex), "v(out)": 1 / (1 + 1j * f / 1e6)}),
        plot.SweepRun(label="Step 2", indepName="v-sweep", indepUnit="V",
                      plotName="DC transfer characteristic",
                      vectors={"v-sweep": vin, "v(out)": vin.copy()}),
        plot.SweepRun(label="Step 3", indepName="v(in)", indepUnit="V", plotName="Operating Point",
                      vectors={"v(in)": np.array([1.0]), "v(out)": np.array([0.25]),
                               "i(v1)": np.array([-2e-3])}),
        plot.SweepRun(label="Step 4", indepName="time", indepUnit="s", plotName="Transient Analysis",
                      vectors={"time": t, "v(out)": np.sin(2 * math.pi * 1e6 * t)}),
    ])


def test_a_file_with_several_analyses_is_a_result_for_each():
    results = plot.byAnalysis(severalInOneFile())
    assert [ds.plotName for ds in results] == [
        "AC Analysis", "DC transfer characteristic", "Operating Point", "Transient Analysis"]
    assert [plot.WaveformPlotWindow.kindOf(ds) for ds in results] == [
        "Bode", "DC", "Op Point", "Waves"]
    assert [ds.isComplex for ds in results] == [True, False, False, False]
    assert all(ds.runs[0].label == "" for ds in results)
    # every value of the operating point, the first one in the file included
    assert results[2].dcOpVoltages == {"in": 1.0, "out": 0.25}
    assert results[2].dcOpCurrents == {"i(v1)": -2e-3}


def test_steps_of_one_analysis_stay_one_result():
    t = np.linspace(0.0, 1e-6, 50)
    stepped = plot.SimulationDataset(runs=[
        plot.SweepRun(label=label, plotName="Transient Analysis",
                      vectors={"time": t, "v(out)": t * k})
        for k, label in enumerate(("", "Step 2", "Step 3"))])
    assert plot.byAnalysis(stepped) == [stepped]
    assert len(stepped.runs) == 3


def test_every_analysis_of_a_run_fills_its_tab_and_the_solved_op_point_wins(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    window.beginResults()
    for dataset in plot.byAnalysis(severalInOneFile()):
        window.setDataset(dataset)
    assert len(window.fixedTabs["Bode"].curves) == 2
    assert len(window.fixedTabs["DC"].curves) == 1
    assert len(window.fixedTabs["Waves"].curves) == 1
    # the pole is at 1 MHz; read between points twenty to the decade
    edge = window.fixedTabs["Bode"].readout.text().split("-3dB=")[1]
    assert edge.endswith("kHz") and float(edge.split()[0]) == pytest.approx(1000, rel=0.005)
    # the transient came last, and its first sample did not replace the solved point
    rows = {window.opTable.item(r, 0).text(): window.opTable.item(r, 1).text()
            for r in range(window.opTable.rowCount())}
    assert rows == {"in": "1 V", "out": "250 mV", "i(v1)": "-2 mA"}


def test_the_signals_and_the_calculator_follow_the_tab_in_front(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    ac, _dc, _op, tran = plot.byAnalysis(severalInOneFile())
    window.setDataset(ac)
    window.setDataset(tran)
    window.calcEdit.setText("pk2pk(v('out'))")
    assert window.evaluateCalc() == "=> 2"
    window.tabs.setCurrentWidget(window.fixedTabs["Bode"])
    assert window.dataset is ac
    window.calcEdit.setText("ymax(db20(v('out')))")
    assert float(window.evaluateCalc().split()[1]) == pytest.approx(0.0, abs=1e-3)
    window.tabs.setCurrentWidget(window.fixedTabs["Spectrum"])
    assert window.dataset is tran  # the spectrum is of the transient


def test_each_trace_has_its_own_readout_line(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    lines = window.fixedTabs["Waves"].readout.text().splitlines()
    assert [line.split(":")[0] for line in lines] == ["V(in)", "V(out)"]


RC_DECK = """* rc
V1 in 0 DC 1 AC 1 SIN(0 1 1e6)
R1 in out 1k
C1 out 0 159.155p
.END
"""


def test_the_built_in_engine_runs_every_enabled_analysis_into_one_window(qtbot, tmp_path):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.benchState["analyses"] = [
        {"type": "ac", "enabled": True,
         "params": {"sweepType": "DEC", "points": "20", "fstart": "1k", "fstop": "1G"}},
        {"type": "tran", "enabled": True, "params": {"tstep": "5n", "tstop": "5u"}},
        {"type": "dc", "enabled": False,
         "params": {"source": "V1", "start": "0", "stop": "1.8", "step": "0.1"}},
        {"type": "op", "enabled": True, "params": {}},
    ]
    bench._refreshUiFromState()
    deck = tmp_path / "rc.cir"
    deck.write_text(RC_DECK, encoding="utf-8")
    first = bench._runWithBuiltinEngine(deck)
    window = bench.plotWindow
    qtbot.addWidget(window)
    assert first is bench.lastDataset and first.plotName == "AC Analysis"
    assert window.currentPlotTab() is window.fixedTabs["Bode"]  # the bench lists AC first
    assert window.fixedTabs["Bode"].curves and window.fixedTabs["Waves"].curves
    assert not window.fixedTabs["DC"].curves  # switched off in the bench
    assert window.opTable.rowCount() >= 2
    assert bench.lastLogText.count("completed") == 3
    assert "AC Analysis" in bench.statusLine.text() and "Transient" in bench.statusLine.text()


def twoPort(gain=4.0, reverse=0.05):
    """A matched amplifier whose input match worsens with frequency."""
    f = np.logspace(7, 10, 31)
    s11 = 0.5 * (f / 1e10) * np.exp(1j * 0.4)
    s22 = np.full(len(f), 0.1 + 0.0j)
    return plot.SimulationDataset(title="lna", plotName="SP Analysis", isComplex=True, runs=[
        plot.SweepRun(indepName="frequency", indepUnit="Hz", plotName="SP Analysis", vectors={
            "frequency": f.astype(complex), "v(p1)": np.ones(len(f), dtype=complex),
            "S_1_1": s11, "S_1_2": np.full(len(f), reverse + 0j),
            "S_2_1": gain / (1 + 1j * f / 1e9), "S_2_2": s22,
            "NF": (1.5 + f / 1e10).astype(complex), "NFmin": (1.2 + f / 1e10).astype(complex),
            "SOpt": np.full(len(f), 0.2 + 0.1j)})])


def test_s_parameters_go_to_their_tab_and_the_smith_chart(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    window.setDataset(twoPort())
    assert window.currentPlotTab() is window.fixedTabs["S-Params"]
    # four S-parameters in the top panel, NF and NFmin under them
    assert len(window.fixedTabs["S-Params"].curves) == 6
    # the reflections and the best noise match, not the gains
    assert [name for name, _c, _q in window.fixedTabs["Smith"].curves] == ["S_1_1", "S_2_2", "SOpt"]
    assert not window.fixedTabs["Bode"].curves


def test_s_parameter_readout_gives_gain_match_noise_and_stability():
    lines = plot.measureSParams(twoPort().runs[0])
    assert "S21 max=12.04 dB at 10 MHz" in lines[0]
    assert "S22 min=-20.00 dB" in lines[0]
    assert "NF min=1.50 dB at 10 MHz" in lines[1] and "NFmin min=1.20 dB" in lines[1]
    assert "unconditionally stable" in lines[1]


def test_a_two_port_with_strong_feedback_is_called_out():
    lines = plot.measureSParams(twoPort(gain=10.0, reverse=0.5).runs[0])
    assert "can oscillate" in lines[1]
    k = plot.stabilityFactor(plot.sParameters(twoPort(gain=10.0, reverse=0.5).runs[0]))
    assert float(np.min(k)) < 1.0


def test_stability_factor_of_a_known_two_port():
    s = {(1, 1): np.array([0.3 + 0j]), (2, 2): np.array([0.4 + 0j]),
         (2, 1): np.array([2.0 + 0j]), (1, 2): np.array([0.1 + 0j])}
    # delta = 0.12 - 0.2 = -0.08; K = (1 - 0.09 - 0.16 + 0.0064) / 0.4
    assert plot.stabilityFactor(s)[0] == pytest.approx(1.891)
    assert plot.stabilityFactor({(1, 1): s[(1, 1)]}) is None


def test_reflections_read_as_impedances():
    assert plot.impedanceText(0j) == "50 + j0 ohm"
    assert plot.impedanceText(1 / 3 + 0j) == "100 + j0 ohm"
    assert plot.impedanceText(1j) == "0 + j50 ohm"
    assert plot.impedanceText(-1j) == "0 - j50 ohm"
    assert plot.impedanceText(1 + 0j) == "open"


def test_the_smith_grid_stays_inside_the_rim():
    for x, y in plot.smithGrid():
        keep = ~np.isnan(x)
        assert np.all(x[keep] ** 2 + y[keep] ** 2 <= 1.0 + 1e-6)
    # the r = 1 circle passes through the center of the chart
    x, y = plot.smithGrid()[2 + plot.SMITH_VALUES.index(1.0)]
    assert np.min(np.hypot(x, y)) == pytest.approx(0.0, abs=1e-9)


def test_the_bench_writes_an_s_parameter_card(qtbot):
    dialog = sim._AnalysisDialog({"type": "sp", "enabled": True, "params": {
        "sweepType": "DEC", "points": "10", "fstart": "10Meg", "fstop": "10G", "noise": True}})
    qtbot.addWidget(dialog)
    made = dialog.toAnalysisDict()
    assert made["type"] == "sp" and made["params"]["noise"] is True
    assert made["params"]["fstart"] == "10Meg"
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.benchState["analyses"] = [made]
    bench._refreshUiFromState()
    deck = bench._appendSpiceControlCards("* t\nR1 a 0 50\n", "Ngspice", 27.0)
    assert ".SP DEC 10 10Meg 10G 1" in deck


def test_the_built_in_engine_says_what_it_cannot_run_instead_of_running_something_else(
        qtbot, tmp_path):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.benchState["analyses"] = [{"type": "sp", "enabled": True, "params": {}}]
    bench._refreshUiFromState()
    deck = tmp_path / "rc.cir"
    deck.write_text(RC_DECK, encoding="utf-8")
    assert bench._runWithBuiltinEngine(deck) is None
    assert "S-parameter analysis is not in the built-in engine" in bench.statusLine.text()
    assert bench.plotWindow is None


def test_two_close_tones_read_out_their_third_order_products():
    t = np.linspace(0.0, 1e-6, 20001)[:-1]  # whole cycles of every tone below
    # tones at 100 and 110 MHz, products 60 dB under them at 90 and 120 MHz
    y = sum(a * np.sin(2 * math.pi * fr * t) for a, fr in (
        (0.1, 100e6), (0.1, 110e6), (1e-4, 90e6), (1e-4, 120e6)))
    text = plot.measureSpectrum(*plot.spectrumOf(t, y))
    assert "tones=100 MHz and 110 MHz" in text
    assert "each=-20.00 dBV" in text
    assert "IM3=-60.0 dBc at 90 MHz and 120 MHz" in text
    assert "output IP3=10.00 dBV" in text  # -20 dBV plus half of 60 dB


def test_a_tone_and_its_harmonic_are_not_taken_for_a_two_tone_test():
    t = np.linspace(0.0, 20e-9, 4001)[:-1]
    y = 0.6 * np.sin(2 * math.pi * 1e9 * t) + 0.5 * np.sin(2 * math.pi * 2e9 * t)
    text = plot.measureSpectrum(*plot.spectrumOf(t, y))
    assert text.startswith("fundamental=1 GHz") and "IM3" not in text


def benchWithResults(qtbot, tmp_path):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.benchState["analyses"] = [
        {"type": "tran", "enabled": True, "params": {"tstep": "5n", "tstop": "5u"}},
        {"type": "ac", "enabled": True,
         "params": {"sweepType": "DEC", "points": "20", "fstart": "1k", "fstop": "1G"}},
    ]
    bench._refreshUiFromState()
    deck = tmp_path / "rc.cir"
    deck.write_text(RC_DECK, encoding="utf-8")
    bench._runWithBuiltinEngine(deck)
    return bench


def test_plot_shows_the_window_as_it_was_left_without_running_again(qtbot, tmp_path, monkeypatch):
    bench = benchWithResults(qtbot, tmp_path)
    window = bench.plotWindow
    qtbot.addWidget(window)
    window.tabs.setCurrentWidget(window.fixedTabs["Bode"])
    monkeypatch.setattr(bench, "_runWithBuiltinEngine",
                        lambda *a, **k: pytest.fail("Plot must not run the simulation"))
    assert bench.plotLastResults() is window
    assert window.currentPlotTab() is window.fixedTabs["Bode"]  # left where it was


def test_plot_puts_every_analysis_back_after_the_window_was_closed(qtbot, tmp_path, monkeypatch):
    import shiboken6
    bench = benchWithResults(qtbot, tmp_path)
    shiboken6.delete(bench.plotWindow)
    monkeypatch.setattr(bench, "_runWithBuiltinEngine",
                        lambda *a, **k: pytest.fail("Plot must not run the simulation"))
    window = bench.plotLastResults()
    qtbot.addWidget(window)
    assert window is bench.plotWindow and shiboken6.isValid(window)
    assert window.fixedTabs["Waves"].curves and window.fixedTabs["Bode"].curves
    assert window.currentPlotTab() is window.fixedTabs["Waves"]  # the bench lists it first


def test_plot_on_a_bench_that_has_not_run_says_so_and_opens_nothing(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    assert bench.plotLastResults() is None
    assert bench.plotWindow is None
    assert "run a simulation first" in bench.statusLine.text()


class _Workspace:
    """As much of the main window as the Plot button looks at."""

    def __init__(self, benches=(), front=None):
        self._simWindows = list(benches)
        self.shown = []
        self.message = ""
        outer = self

        class _Sub:
            def widget(self):
                return front

        class _Area:
            def activeSubWindow(self):
                return _Sub() if front is not None else None

        class _Central:
            mdiArea = _Area()

        class _Bar:
            def showMessage(self, text, _ms=0):
                outer.message = text

        self.centralW = _Central()
        self._bar = _Bar()

    def statusBar(self):
        return self._bar


def test_the_plot_button_asks_the_bench_that_has_results(qtbot, tmp_path):
    import revoedaEditor.gui.revoedaMain as revoedaMain
    idle = sim.SimMainWindow()
    qtbot.addWidget(idle)
    ran = benchWithResults(qtbot, tmp_path)
    qtbot.addWidget(ran.plotWindow)
    asked = []
    ran.plotLastResults = lambda: asked.append("ran")
    idle.plotLastResults = lambda: asked.append("idle")
    revoedaMain.MainWindow._launchQuickPlot(_Workspace([idle, ran]))
    assert asked == ["ran"]


def test_the_plot_button_with_no_results_opens_one_viewer_and_says_why(qtbot):
    import revoedaEditor.gui.revoedaMain as revoedaMain
    workspace = _Workspace()
    revoedaMain.MainWindow._launchQuickPlot(workspace)
    (first,) = workspace._plotWindows
    qtbot.addWidget(first)
    revoedaMain.MainWindow._launchQuickPlot(workspace)
    assert workspace._plotWindows == [first]  # the same one, not a second
    assert "No results yet" in workspace.message



def test_traces_are_drawn_smooth_and_thick_enough_to_read(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainter

    bench = benchWithResults(qtbot, tmp_path)
    window = bench.plotWindow
    qtbot.addWidget(window)
    tab = window.fixedTabs["Waves"]
    assert tab.graphicsWidget.renderHints() & QPainter.RenderHint.Antialiasing
    for _name, curve, _color in tab.curves:
        assert curve.opts["antialias"] is True
        pen = curve.opts["pen"]
        assert pen.widthF() >= 2.4 and pen.joinStyle() == Qt.PenJoinStyle.RoundJoin


def test_the_axes_fit_the_traces_when_they_are_first_drawn(qtbot, tmp_path):
    bench = benchWithResults(qtbot, tmp_path)
    window = bench.plotWindow
    qtbot.addWidget(window)
    window.fixedTabs["Waves"].primaryPlot.getViewBox().updateAutoRange()
    (low, high), _y = window.fixedTabs["Waves"].primaryPlot.viewRange()
    assert high < 1e-4  # a 5 us run, not the empty plot's 0 to 1


def test_every_tab_is_there_from_the_start_and_the_empty_ones_say_how_to_fill_them(qtbot, tmp_path):
    empty = plot.WaveformPlotWindow(parent=None)
    qtbot.addWidget(empty)
    shown = lambda w: [w.tabs.tabText(i) for i in range(w.tabs.count()) if w.tabs.isTabVisible(i)]
    lit = lambda w: [w.tabs.tabText(i) for i in range(w.tabs.count())
                     if not w.tabs.tabBar().tabToolTip(i)]
    assert shown(empty) == FIXED and lit(empty) == []
    assert "S-parameter" in empty.tabs.tabBar().tabToolTip(FIXED.index("Smith"))
    assert "Monte Carlo" in empty.monteCarloTable.emptyHint.text()
    bench = benchWithResults(qtbot, tmp_path)  # a transient and an AC sweep
    qtbot.addWidget(bench.plotWindow)
    assert shown(bench.plotWindow)[:len(FIXED)] == FIXED
    assert lit(bench.plotWindow)[:4] == ["Summary", "Waves", "Spectrum", "Bode"]
    assert "Smith" not in lit(bench.plotWindow) and "DC" not in lit(bench.plotWindow)


def test_the_title_has_no_empty_brackets(qtbot, tmp_path):
    bench = benchWithResults(qtbot, tmp_path)
    qtbot.addWidget(bench.plotWindow)
    assert "()" not in bench.plotWindow.windowTitle()


def test_a_transient_is_summed_up_in_figures():
    t = np.linspace(0.0, 20e-9, 4001)
    vin = np.clip((t - 1e-9) / 0.2e-9, 0.0, 1.0) * 1.2                 # rises at 1.1 ns
    vout = 1.2 - np.clip((t - 1.3e-9) / 0.4e-9, 0.0, 1.0) * 1.2        # falls, centered at 1.5 ns
    rows = dict(plot.waveRows(t, [("V(vin)", vin), ("V(vout)", vout)]))
    assert rows["Swing of V(vout)"] == "0 V to 1.2 V"
    assert rows["Delay, V(vin) to V(vout)"] == "400 ps"
    assert rows["Fall time of V(vout) (10% to 90%)"] == "320 ps"
    assert not any(name.startswith("Rise time") for name in rows)  # it never rose: not guessed


def test_a_dc_sweep_gives_the_switching_threshold():
    vin = np.linspace(0.0, 1.2, 241)
    vout = 1.2 / (1.0 + np.exp((vin - 0.55) * 40.0))
    rows = dict(plot.transferRows(vin, [("V(vout)", vout)], "v-sweep"))
    threshold = rows["Switching threshold (V(vout) equals v-sweep)"]
    assert threshold.endswith("mV") and 540 < float(threshold.split()[0]) < 560
    assert rows["Peak gain of V(vout)"].startswith("-12 V/V")


def test_supply_power_comes_from_the_netlist_and_the_run():
    run = plot.SweepRun(indepName="time", vectors={
        "time": np.linspace(0, 1e-9, 5), "v(vdd)": np.full(5, 1.2),
        "i(vsup)": np.full(5, -2e-3), "v(vin)": np.zeros(5), "i(vin)": np.zeros(5)})
    deck = "VSUP vdd 0 DC 1.2\nVIN vin 0 PULSE(0 1.2 1n 200p 200p 4.8n 10n)\n"
    assert plot.supplyRows(deck, run) == [("Current from VSUP", "2 mA"), ("Power from VSUP", "2.4 mW")]


def test_the_summary_tab_appears_with_what_ran(qtbot, tmp_path):
    bench = benchWithResults(qtbot, tmp_path)  # a transient and an AC sweep
    window = bench.plotWindow
    qtbot.addWidget(window)
    summary = window.summaryRows()
    assert "Frequency response" in summary
    labels = [label for label, _value in summary["Frequency response"]]
    assert any(label.startswith("-3 dB bandwidth of ") for label in labels)
    assert window.summaryTable.emptyHint.isHidden()
    empty = plot.WaveformPlotWindow(parent=None)
    qtbot.addWidget(empty)
    assert not empty.summaryTable.emptyHint.isHidden()


def test_the_window_fits_a_narrow_workspace_and_has_no_idle_buttons(qtbot):
    from PySide6.QtWidgets import QToolBar
    window = plot.WaveformPlotWindow(parent=None)
    qtbot.addWidget(window)
    assert window.minimumSizeHint().width() < 900  # the calculator strip stays in view
    shown = [action.text() for bar in window.findChildren(QToolBar) for action in bar.actions()]
    assert "Signal Calculator" not in shown  # it only moved the cursor to the strip
    labels = [a.text() for a in window.measureButton.menu().actions()]
    assert labels[:3] == ["dB20", "Phase", "Mag"]


def test_the_signals_shown_by_default_are_the_designs_own_that_move():
    t = np.linspace(0.0, 1e-9, 11)
    ds = plot.SimulationDataset(runs=[plot.SweepRun(indepName="time", vectors={
        "time": t, "v(vout)": 1.2 - t * 1e9, "v(vdd)": np.full(11, 1.2),
        "v(n.x1.xmp1.nsg13_lv_pmos#NOI)": np.zeros(11), "v(vin)": t * 1e9, "i(vsup)": -t})])
    assert plot.defaultSignals(ds) == ["v(vin)", "v(vout)"]  # input first, no supply, no internals


def test_corner_results_sit_side_by_side_with_their_spread(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    assert not window.cornerTable.emptyHint.isHidden()
    window.setCornerResults([
        ("TT 27 °C", {"Transient": [("Delay", "69.5 ps"), ("Frequency", "100 MHz")]}),
        ("FF 27 °C", {"Transient": [("Delay", "58.4 ps"), ("Frequency", "100 MHz")]}),
        ("SS 27 °C", {"Transient": [("Delay", "1.2 ns"), ("Frequency", "100 MHz")],
                      "Supplies": [("Power", "5 uW")]}),
    ])
    assert window.cornerTable.emptyHint.isHidden()
    assert window.tabs.currentWidget() is window.cornerTable
    rows = {row[0]: row[1:] for row in window.cornerRows()}
    # the prefix counts: 1.2 ns is the slowest, not the smallest number
    assert rows["Delay"] == ["58.4 ps (FF 27 °C) to 1.2 ns (SS 27 °C)",
                             "69.5 ps", "58.4 ps", "1.2 ns"]
    assert rows["Frequency"][0] == "the same everywhere"
    assert rows["Power"] == ["", "", "", "5 uW"]  # one corner only: no spread to give
    window.beginResults()
    assert window.cornerRows() == []


def test_a_shown_figure_is_read_back_with_its_prefix():
    assert plot.leadingValue("69.5 ps") == pytest.approx(69.5e-12)
    assert plot.leadingValue("-17 V/V at 612 mV") == pytest.approx(-17.0)
    assert plot.leadingValue("3.869 uA") == pytest.approx(3.869e-6)
    assert plot.leadingValue("100 MHz") == pytest.approx(1e8)
    assert plot.leadingValue("no edge") is None


def test_monte_carlo_shows_how_far_each_figure_moves(qtbot):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    assert not window.monteCarloTable.emptyHint.isHidden()
    designed = {"Transient": [("Delay", "70 ps"), ("Shape", "no edge")]}
    samples = [{"Transient": [("Delay", text)]} for text in ("68 ps", "70 ps", "72 ps")]
    window.setMonteCarloResults(designed, samples + [{"Transient": []}])
    assert window.tabs.currentWidget() is window.monteCarloTable
    # a figure that is not a number has no statistics; a sample without it is not counted
    assert window.monteCarloRows() == [["Delay", "70 ps", "70 ps", "2 ps", "68 ps", "72 ps", "3"]]
    assert plot.figureUnit("610.9 mV") == "V" and plot.figureUnit("-17 V/V at 612 mV") == "V/V"
    window.beginResults()
    assert window.monteCarloRows() == []


def test_stacking_the_plots_is_one_button_not_a_list_of_two(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    assert window.modeCombo.isHidden() and not window.stackButton.isChecked()
    window.stackButton.setChecked(True)
    assert window.modeCombo.currentIndex() == 1 and window.fixedTabs["Waves"].stackedMode
    window.stackButton.setChecked(False)
    assert not window.fixedTabs["Waves"].stackedMode


def test_stacked_plots_still_measure_every_signal(qtbot):
    window = plot.WaveformPlotWindow(transient())
    qtbot.addWidget(window)
    tab = window.fixedTabs["Waves"]
    names = list(tab._activeExpressions)
    window.stackButton.setChecked(True)
    lines = tab.readout.text().splitlines()
    assert len(names) > 1 and [line.split(":")[0] for line in lines] == names[:4]
    assert "'Cursors'" not in tab.cursorReadout.text()  # there is no button of that name


def test_noise_circles_pass_through_the_sources_that_cost_that_much():
    gammaOpt, nfMin, rn = 0.2 + 0.1j, 1.5, 12.0
    fMin = 10 ** (nfMin / 10)
    for step, center, radius in plot.noiseCircles(gammaOpt, nfMin, rn):
        for angle in (0.0, 1.0, 2.5, 4.0):
            source = center + radius * np.exp(1j * angle)
            figure = fMin + 4 * (rn / 50) * abs(source - gammaOpt) ** 2 / (
                (1 - abs(source) ** 2) * abs(1 + gammaOpt) ** 2)
            assert 10 * np.log10(figure) == pytest.approx(nfMin + step, abs=1e-9)
    assert plot.noiseCircles(gammaOpt, nfMin, 0.0) == []


def test_the_smith_chart_draws_the_noise_circles_of_an_amplifier(qtbot):
    window = plot.WaveformPlotWindow(twoPort())
    qtbot.addWidget(window)
    smith = window.fixedTabs["Smith"]
    assert [step for step, _c, _r in smith.noiseCircles] == [0.5, 1.0, 2.0]
    assert "NFmin=" in smith.readout.text() and "Rn/50=" in smith.readout.text()


def test_bare_node_names_in_a_results_file_read_as_voltages(tmp_path):
    text = ("Title: t\nDate: d\nPlotname: Transient Analysis\nFlags: real\n"
            "No. Variables: 5\nNo. Points: 2\nVariables:\n"
            "\t0\ttime\ttime\n\t1\tvout\tvoltage\n\t2\tv(vin)\tvoltage\n"
            "\t3\tvsup#branch\tcurrent\n\t4\tX1.M1:GP\tvoltage\n"
            "Values:\n0\t0\n\t1\n\t2\n\t3\n\t4\n1\t1e-9\n\t1\n\t2\n\t3\n\t4\n")
    path = tmp_path / "bare.raw"
    path.write_text(text)
    names = list(plot.loadSimulationFile(path).runs[0].vectors)
    assert names == ["time", "v(vout)", "v(vin)", "vsup#branch", "v(X1.M1:GP)"]


def test_measurements_are_laid_out_as_colored_tables():
    page = plot.readoutHtml(["v(out):  pk-pk=1.2 V  avg=600 mV", "v(in):  pk-pk=1 V  avg=500 mV",
                             "A note about the plot."], {"v(out)": "#38bdf8"})
    assert page.count("<table") == 1 and page.count("<tr>") == 3  # a heading and two rows
    assert "#38bdf8" in page and "pk-pk" in page and "A note about the plot." in page


def test_a_swept_reflection_is_drawn_as_a_curve_through_its_points():
    f = np.logspace(7, 10, 31)
    gamma = 0.5 * np.exp(1j * np.linspace(0.0, 3.0, 31))
    drawn = plot.smoothed(gamma, f)
    assert len(drawn) == 30 * 12 + 1 and np.allclose(drawn[::12], gamma)
    assert np.max(np.abs(np.abs(drawn) - 0.5)) < 2e-3  # stays on the arc between them
