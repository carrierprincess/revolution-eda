"""Running a simulation needs no setup, and the setup reads in words."""

import revoedaEditor.features.sim as sim

INVERTER = """* inverter bench
VSUP vdd 0 DC 1.2
VIN vin 0 PULSE(0 1.2 1n 200p 200p 4.8n 10n)
X1 vin vout vdd 0 inv
CL vout 0 20f
"""
ATTENUATOR = """* pad between two ports
VP1 in 0 DC 0 AC 1 portnum 1 z0 50
R2 in out 17.6
VP2 out 0 DC 0 AC 1 portnum 2 z0 50
"""
AMPLIFIER = """* small-signal stage
VDD vdd 0 DC 1.8
VIN in 0 DC 0.7 AC 1
"""


def kinds(deck):
    return [a["type"] for a in sim.chosenAnalyses(deck)]


def test_a_pulse_gets_a_transient_a_dc_sweep_and_the_operating_point():
    assert kinds(INVERTER) == ["tran", "dc", "op"]
    tran, dc, _op = sim.chosenAnalyses(INVERTER)
    assert sim.parseSpiceValue(tran["params"]["tstop"]) == 20e-9  # two periods of the pulse
    assert dc["params"]["source"] == "VIN"                       # the input, not the supply
    assert (dc["params"]["start"], dc["params"]["stop"]) == ("0", "1.2")


def test_ports_get_s_parameters_and_an_ac_source_gets_a_frequency_sweep():
    assert kinds(ATTENUATOR) == ["sp", "op"]
    assert kinds(AMPLIFIER) == ["dc", "ac", "op"]
    assert kinds("* nothing drawn yet\n") == ["op"]


def test_settings_read_as_a_sentence():
    words = sim.analysisInWords
    assert words({"type": "tran", "params": {"tstep": "10p", "tstop": "12n", "tstart": "0"}}) \
        == "Run for 12 ns, a point every 10 ps"
    assert words({"type": "dc", "params": {"source": "VIN", "start": "0", "stop": "1.2",
                                           "step": "0.01"}}) \
        == "Sweep VIN from 0 V to 1.2 V in steps of 10 mV"
    assert words({"type": "sp", "params": {"sweepType": "DEC", "points": "20",
                                           "fstart": "10Meg", "fstop": "10G", "noise": True}}) \
        == "10 MHz to 10 GHz, 20 points per decade, with noise figure"


def test_values_carry_their_unit():
    assert sim.valueInWords(1.2, "V(vin)") == "1.2 V"
    assert sim.valueInWords(3.617e-8, "v(vout)") == "36.17 nV"
    assert sim.valueInWords(2.5e-6, "I(VSUP)") == "2.5 uA"


def test_the_window_leads_with_add_run_and_show(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    assert list(bench.quickButtons) == list(sim.QUICK_ANALYSES)
    # Run is the one button with a word on it; the rest are icons that say
    # what they do, and their key, in a tooltip
    assert bench.runButton.text().strip() == "Run" and "F7" in bench.runButton.toolTip()
    for button in (bench.stopButton, bench.addButton, bench.plotButton, bench.setupToggle):
        assert not button.text() and not button.icon().isNull() and button.toolTip()
    assert "F8" in bench.plotButton.toolTip()
    assert bench.advancedPanes.isHidden()  # variables and sweeps wait until asked for
    bench._refreshUiFromState()
    rows = bench.analysesTable.rowCount()
    bench.quickButtons["dc"].trigger()
    assert bench.analysesTable.rowCount() == rows + 1
    assert bench.analysesTable.item(rows, 1).text() == "DC Sweep"
    bench.quickButtons["dc"].trigger()  # already there: not added twice
    assert bench.analysesTable.rowCount() == rows + 1


def test_a_new_bench_chooses_its_analyses_until_the_user_does(qtbot, monkeypatch):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    monkeypatch.setattr(bench, "_resolveSchematicEditor", lambda openIfNeeded=True: object())
    monkeypatch.setattr(bench, "_generateCoreNetlistBody", lambda flavor: INVERTER)
    assert bench.chooseAnalyses() is True
    assert [a["type"] for a in bench.benchState["analyses"]] == ["tran", "dc", "op"]
    bench.quickButtons["ac"].trigger()  # the user's list from here on
    assert bench.chooseAnalyses() is False
    assert [a["type"] for a in bench.benchState["analyses"]] == ["tran", "dc", "op", "ac"]


def test_a_saved_bench_keeps_the_analyses_it_was_saved_with(qtbot, monkeypatch):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    saved = sim.defaultRevbenchData("lib", "cell")
    del saved[1]["autoAnalyses"]  # as benches written before this were
    bench.applyRevbenchJson(saved)
    monkeypatch.setattr(bench, "_generateCoreNetlistBody", lambda flavor: INVERTER)
    assert bench.chooseAnalyses() is False
    assert [a["type"] for a in bench.benchState["analyses"]] == ["tran"]


def test_conditions_are_a_form_with_a_field_for_each_variable(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.benchState["variables"] = [{"name": "vdd", "value": "1.2"},
                                     {"name": "vbias", "value": "0.68"}]
    bench.benchState["pvt"] = {"corners": ["SS", "FF"], "temps": [27.0]}
    bench._refreshUiFromState()
    assert bench.cornerCombo.currentText() == "SS"
    assert list(bench.variableFields) == ["vdd", "vbias"]
    bench.variableFields["vdd"].setText("1.32")  # typed, focus not yet moved on
    bench.cornerCombo.setCurrentText("FF")
    state = bench._syncStateFromUi()
    assert {"name": "vdd", "value": "1.32"} in state["variables"]
    assert state["pvt"]["corners"] == ["FF", "SS"]  # the chosen one leads


def test_the_corner_list_comes_from_the_kit(tmp_path):
    import json
    (tmp_path / "modelLibSettings.json").write_text(json.dumps({"simulators": {"ngspice": {
        "modelLibraries": [{"modelPath": "m.lib", "cornerSections": {"ss": "s", "tt": "t", "ff": "f"}}]}}}))
    corners = sim.kitCorners(tmp_path)
    assert corners[0] == "TT" and {"SS", "FF"} <= set(corners)


def test_a_run_can_be_repeated_at_every_corner_and_other_temperatures(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    assert bench.cornerPoints() == []  # nothing asked for: one run
    bench.cornerCombo.setCurrentText("TT")
    bench.allCornersCheck.setChecked(True)
    bench.extraTempsEdit.setText("-40, 125, 27")
    bench._syncStateFromUi()
    points = bench.cornerPoints()
    others = [c for c in sim.kitCorners(bench._projectDir()) if c != "TT"]
    # the point already run is left out, and a temperature named twice counts once
    assert ("TT", 27.0) not in points and points[:2] == [("TT", -40.0), ("TT", 125.0)]
    assert len(points) == 3 * (len(others) + 1) - 1
    assert bench._pointLabel("FF", -40.0) == "FF -40 °C"
    saved = bench.toRevbenchJson()[1]
    assert saved["allCorners"] is True and saved["extraTemps"] == [-40.0, 125.0, 27.0]


def test_a_corner_point_is_netlisted_with_its_own_models_and_temperature(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.simCombo.setCurrentText("Ngspice")
    nominal = bench.buildCompleteNetlistText(coreBodyText="R1 a 0 1k\n")
    bench._conditions = ("FF", 125.0, None)
    point = bench.buildCompleteNetlistText(coreBodyText="R1 a 0 1k\n")
    bench._conditions = None
    assert ".TEMP 27" in nominal and ".TEMP 125" in point
    sections = {"FF": sim.simulatorModelSettings("Ngspice", bench._projectDir(), "FF"),
                "TT": sim.simulatorModelSettings("Ngspice", bench._projectDir(), "TT")}
    if sections["FF"]["libraries"] != sections["TT"]["libraries"]:  # the kit has corners
        fast = sections["FF"]["libraries"][0][1]
        assert fast and f" {fast}" in point and f" {fast}" not in nominal


def test_a_monte_carlo_sample_is_netlisted_with_a_seed_and_the_statistical_models(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    bench.simCombo.setCurrentText("Ngspice")
    bench.monteCarloSpin.setValue(25)
    assert bench.toRevbenchJson()[1]["monteCarlo"] == 25
    plain = bench.buildCompleteNetlistText(coreBodyText="R1 a 0 1k\n")
    bench._conditions = ("TT", 27.0, 7)
    sample = bench.buildCompleteNetlistText(coreBodyText="R1 a 0 1k\n")
    bench._conditions = None
    assert ".OPTION SEED=7" in sample and "SEED" not in plain
    drawn = sim.simulatorModelSettings("Ngspice", bench._projectDir(), "TT", statistical=True)
    if drawn["statistical"]:  # the kit names statistical sections
        section = next(sec for (_path, sec), (_p, usual) in zip(
            drawn["libraries"],
            sim.simulatorModelSettings("Ngspice", bench._projectDir(), "TT")["libraries"])
            if sec != usual)
        assert f" {section}" in sample and f" {section}\n" not in plain


def test_the_results_open_inside_the_setup_window_not_in_one_of_their_own(qtbot):
    bench = sim.SimMainWindow()
    qtbot.addWidget(bench)
    window = bench._wavePlotWindow()
    assert window.parentWidget() is bench.mainSplitter and not window.isWindow()
    assert bench.mainSplitter.indexOf(window) == 1  # to the right of the setup
    assert window.menuBar().isHidden()  # no second menu bar inside the window
    bench.setupToggle.setChecked(False)  # the results can have the whole window
    assert bench.setupPane.isHidden()
    bench.setupToggle.setChecked(True)
    assert not bench.setupPane.isHidden()
