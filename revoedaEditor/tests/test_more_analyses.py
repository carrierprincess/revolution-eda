# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Noise, harmonic balance and stability: where their results go, the
figures worked out from them, and the cards written for them."""

import math

import numpy as np
import pytest

import revoedaEditor.backend.bundledSimulators as bundled
import revoedaEditor.features.plot as plot
import revoedaEditor.features.sim as sim

# what a simulator writes for a noise analysis, a harmonic balance and a
# stability analysis, one after the other in a results file
RESULTS = """Title: bench
Date: today
Plotname: Noise Spectral Density Curves (noise)
Flags: real
No. Variables: 3
No. Points: 3
Variables:
\t0\tfrequency\tfrequency
\t1\tonoise_spectrum\tvoltage
\t2\tinoise_spectrum\tvoltage
Values:
 0\t1000
\t2e-08
\t2e-09
 1\t1000000
\t2e-08
\t2e-09
 2\t1000000000
\t2e-08
\t2e-09
Title: bench
Date: today
Plotname: Integrated Noise (noise)
Flags: real
No. Variables: 2
No. Points: 1
Variables:
\t0\tonoise_total\tvoltage
\t1\tinoise_total\tvoltage
Values:
 0\t0.000632
\t6.32e-05
Title: bench
Date: today
Plotname: Harmonic Balance (hb)
Flags: complex
No. Variables: 2
No. Points: 4
Variables:
\t0\tfrequency\tfrequency
\t1\tv(out)\tvoltage
Values:
 0\t0,0
\t0.9,0
 1\t1000000,0
\t0,-0.5
 2\t2000000,0
\t0.003,0
 3\t3000000,0
\t0,0.004
Title: bench
Date: today
Plotname: STB Analysis
Flags: complex
No. Variables: 2
No. Points: 3
Variables:
\t0\tfrequency\tfrequency
\t1\tloopgain\tnotype
Values:
 0\t1,0
\t1000,-1
 1\t1000,0
\t500,-500
 2\t1000000,0
\t0.5,-0.5
"""


def loaded(tmp_path):
    path = tmp_path / "bench.raw"
    path.write_text(RESULTS, encoding="utf-8")
    return plot.loadSimulationResults(path)


def loop(*poles, gain=1000.0):
    f = np.logspace(0, 9, 3601)
    response = gain * np.ones(len(f), dtype=complex)
    for pole in poles:
        response = response / (1 + 1j * f / pole)
    return f, response


def test_each_result_goes_to_the_tab_for_its_analysis(tmp_path):
    results = loaded(tmp_path)
    assert [plot.WaveformPlotWindow.kindOf(ds) for ds in results] == [
        "Noise", "Noise", "Spectrum", "Bode"]


def test_a_periodic_steady_state_spectrum_is_a_spectrum_and_ac_is_still_bode():
    f = np.array([0.0, 1e6, 2e6], dtype=complex)
    run = plot.SweepRun(indepName="frequency", indepUnit="Hz", plotName="PSS Spectrum (pss)",
                        vectors={"frequency": f, "v(out)": np.array([0.9, 0.5j, 0.01])})
    spectrum = plot.SimulationDataset(title="b", plotName="PSS Spectrum (pss)",
                                      isComplex=True, runs=[run])
    assert plot.WaveformPlotWindow.kindOf(spectrum) == "Spectrum"
    f, response = loop(1e3)
    ac = plot.SimulationDataset(title="b", plotName="AC Analysis", isComplex=True, runs=[
        plot.SweepRun(indepName="frequency", indepUnit="Hz",
                      vectors={"frequency": f.astype(complex), "V(out)": response})])
    assert plot.WaveformPlotWindow.kindOf(ac) == "Bode"


def test_the_noise_tab_and_its_figures(qtbot, tmp_path):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    assert "Noise" in window.fixedTabs and window.fixedTabs["Noise"].hint
    for ds in loaded(tmp_path)[:2]:
        window.setDataset(ds)
    tab = window.fixedTabs["Noise"]
    assert [name for name, _curve, _color in tab.curves] == [
        "v(onoise_spectrum)", "v(inoise_spectrum)"]
    rows = dict(window.summaryRows()["Noise"])
    # a flat 20 nV/rtHz over 1 kHz to 1 GHz is 20 nV times the root of the band
    assert rows["Integrated output noise, 1 kHz to 1 GHz"] == "632.5 uV rms"
    assert rows["Integrated input-referred noise, 1 kHz to 1 GHz"] == "63.25 uV rms"
    assert rows["Output noise density at 1 MHz"] == "20 nV/rtHz"
    assert rows["Input-referred noise density at 1 MHz"] == "2 nV/rtHz"
    assert window.opTable.rowCount() == 0  # the totals are not an operating point


def test_noise_that_falls_with_frequency_is_added_up_along_its_slope():
    f = np.logspace(0, 6, 7)  # one point a decade
    density = 1e-6 / np.sqrt(f)  # flicker noise: the power goes as 1/f
    assert plot.integratedNoise(f, density) == pytest.approx(
        1e-6 * math.sqrt(math.log(1e6)), rel=1e-9)


def test_harmonics_fill_the_spectrum_tab_and_give_the_distortion(qtbot, tmp_path):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    window.beginResults()
    window.setDataset(loaded(tmp_path)[2])
    assert window.fixedTabs["Spectrum"].curves
    rows = dict(window.summaryRows()["Harmonics"])
    assert rows["Fundamental of v(out)"] == "1 MHz"
    assert rows["Fundamental amplitude of v(out)"] == "500 mV"
    # 3 mV and 4 mV of harmonics on 500 mV: 1 %
    assert rows["Total harmonic distortion of v(out)"] == "1 % (-40.0 dBc)"
    assert "THD=1 %" in window.fixedTabs["Spectrum"].readout.text()


def test_a_transient_does_not_replace_harmonics_that_were_solved_for(qtbot, tmp_path):
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    window.beginResults()
    solved = loaded(tmp_path)[2]
    window.setDataset(solved)
    t = np.linspace(0.0, 4e-6, 2000)
    window.setDataset(plot.SimulationDataset(title="bench", runs=[plot.SweepRun(
        indepName="time", indepUnit="s",
        vectors={"time": t, "v(out)": np.sin(2 * math.pi * 1e6 * t)})]))
    assert window.fixedTabs["Spectrum"].dataset is solved
    assert window.fixedTabs["Waves"].curves


def test_the_margins_of_a_two_pole_loop():
    found = plot.stabilityMargins(*loop(1e3, 1e6))
    assert found["dcGain"] == pytest.approx(60.0, abs=0.01)
    assert found["unity"] == pytest.approx(786.2e3, rel=1e-3)
    assert found["phaseMargin"] == pytest.approx(51.9, abs=0.1)
    assert found["gainMargin"] is None and found["phaseCross"] is None
    rows = dict(plot.stabilityRows(*loop(1e3, 1e6)))
    assert rows["DC loop gain"] == "60.00 dB"
    assert rows["Unity-gain frequency"] == "786.2 kHz"
    assert rows["Phase margin"] == "51.9 deg"
    assert rows["Gain margin"] == "none in the swept range"


def test_the_margins_of_a_three_pole_loop():
    found = plot.stabilityMargins(*loop(1e3, 1e6, 1e7))
    assert found["phaseMargin"] == pytest.approx(47.5, abs=0.1)
    assert found["gainMargin"] == pytest.approx(20.8, abs=0.1)
    assert found["phaseCross"] == pytest.approx(3.164e6, rel=1e-3)
    assert dict(plot.stabilityRows(*loop(1e3, 1e6, 1e7)))["Gain margin"] == \
        "20.8 dB at 3.164 MHz"


def test_a_loop_that_never_reaches_unity_says_so():
    rows = dict(plot.stabilityRows(*loop(1e3, gain=0.5)))
    assert rows["Unity-gain frequency"] == "none in the swept range"
    assert rows["Phase margin"] == "none in the swept range"


def test_a_loop_gain_goes_to_the_bode_tab_with_its_margins(qtbot):
    f, response = loop(1e3, 1e6, 1e7)
    window = plot.WaveformPlotWindow()
    qtbot.addWidget(window)
    window.setDataset(plot.SimulationDataset(
        title="bench", plotName="STB Analysis", isComplex=True,
        runs=[plot.SweepRun(indepName="frequency", indepUnit="Hz", plotName="STB Analysis",
                            vectors={"frequency": f.astype(complex), "loopgain": response})]))
    assert [name for name, _c, _q in window.fixedTabs["Bode"].curves] == ["loopgain"] * 2
    rows = dict(window.summaryRows()["Stability"])
    assert rows["Phase margin"] == "47.5 deg"
    assert "Frequency response" not in window.summaryRows()


def bench(qtbot, *analyses):
    made = sim.SimMainWindow()
    qtbot.addWidget(made)
    made.benchState["analyses"] = list(analyses)
    made._refreshUiFromState()
    return made


def test_the_cards_written_for_noise_harmonic_balance_and_stability(qtbot):
    made = bench(
        qtbot,
        {"type": "noise", "enabled": True, "params": {
            "output": "vout", "source": "Vin", "sweepType": "DEC", "points": "10",
            "fstart": "10", "fstop": "100Meg"}},
        {"type": "hb", "enabled": True, "params": {"fund": "2Meg", "harmonics": "9"}},
        {"type": "stb", "enabled": True, "params": {
            "probe": "Vprobe", "sweepType": "DEC", "points": "30", "fstart": "1",
            "fstop": "1G"}})
    deck = made._appendSpiceControlCards("* t\nR1 a 0 50\n", "Ngspice", 27.0)
    assert ".NOISE V(vout) Vin DEC 10 10 100Meg" in deck
    assert ".HB 2Meg nharms=9" in deck
    assert ".STB Vprobe dec 30 1 1G" in deck


def test_the_dialog_keeps_the_settings_of_the_new_analyses(qtbot):
    for analysis in (
            {"type": "hb", "enabled": True, "params": {"fund": "2Meg", "harmonics": "9"}},
            {"type": "stb", "enabled": True, "params": {
                "probe": "Vloop", "sweepType": "DEC", "points": "30", "fstart": "10",
                "fstop": "1G"}},
            {"type": "noise", "enabled": True, "params": {
                "output": "vout", "source": "Vin", "fstart": "10", "fstop": "100Meg"}}):
        dialog = sim._AnalysisDialog(analysis)
        qtbot.addWidget(dialog)
        assert dialog.toAnalysisDict() == analysis


def test_stability_is_refused_in_one_line_by_a_simulator_that_does_not_list_it(
        qtbot, tmp_path, monkeypatch):
    made = bench(qtbot, {"type": "stb", "enabled": True, "params": {"probe": "Vprobe"}})
    deck = tmp_path / "loop.cir"
    deck.write_text("* loop\nR1 a 0 1k\n.END\n", encoding="utf-8")
    made.lastNetlistPath = deck
    made.simCombo.setCurrentText("Ngspice")
    made.runExistingNetlist()
    assert made.statusLine.text() == (
        "Stability analysis is not in Ngspice. Choose a simulator that runs it.")
    assert made.activeProcess is None and made.plotWindow is None
    # one that lists it is asked to run it
    able = bundled.BundledSimulator(name="Able", executable=tmp_path / "able",
                                    analyses=("tran", "ac", "stb"))
    monkeypatch.setattr(made, "_bundledSimulator", lambda: able)
    assert made.unlistedAnalysis() == ""
    unable = bundled.BundledSimulator(name="Unable", executable=tmp_path / "unable",
                                      analyses=("tran", "ac"))
    monkeypatch.setattr(made, "_bundledSimulator", lambda: unable)
    assert made.unlistedAnalysis() == "stb"


def test_a_bench_nobody_set_up_is_not_given_the_new_analyses():
    deck = ("V1 in 0 DC 0.9 AC 1 SIN(0.9 0.1 1Meg)\nVprobe out fb DC 0\n"
            "R1 in out 1k\nC1 out 0 1p\n")
    kinds = {analysis["type"] for analysis in sim.chosenAnalyses(deck)}
    assert not kinds & {"noise", "hb", "stb"}
    # asked for, they take their settings from the sources
    assert sim.suggestedAnalysis("hb", deck)["params"] == {"fund": "1Meg", "harmonics": "7"}
    assert sim.suggestedAnalysis("stb", deck)["params"]["probe"] == "Vprobe"
