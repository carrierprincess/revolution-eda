# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""End-to-end verification tests for RevoEDA's 4 built-in native features:
1. Native SDL (sync, flylines, bidirectional cross-probing, capability wiring)
2. Native Waveform Viewer, SPICE/Xyce file readers, Signal Calculator, DC Back-Annotation
3. Native Simulation Environment (SimMainWindow, revbench views, Built-in SPICE MNA DC/AC/Tran)
4. Native Docked AI Terminal (encrypted key vault, ops:, symnew, undo, menu attachment)
"""

from __future__ import annotations

import logging
import math
import struct
import types

import numpy as np
import orjson
import pytest
from PySide6.QtWidgets import QMainWindow

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.backend.libBackEnd as libb
from revoedaEditor.backend.pluginsLoader import pluginsLoader
from revoedaEditor.features import ai_terminal, plot, sdl, sim
from revoedaEditor.fileio import schemaValidation as sv


def test_builtin_features_load_without_external_plugins_dir(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(qapp, "logger", logging.getLogger("revoeda"), raising=False)
    missing_dir = tmp_path / "nonexistent_plugins"
    loader = pluginsLoader(missing_dir, includeBuiltins=True)

    assert set(loader.plugins.keys()) >= {"sdl", "plot", "sim", "ai_terminal"}
    assert loader.provides("sdl")
    assert loader.provides("plot")
    assert loader.provides("sim")
    assert loader.provides("aiTerminal")


def test_spice_binary_raw_and_xyce_prn_readers_and_calculator(tmp_path):
    # 1. Binary SPICE .raw (real transient waveform)
    raw_file = tmp_path / "rc_step.raw"
    t = np.linspace(0.0, 1e-6, 101)
    v_in = np.ones_like(t) * 1.8
    v_out = 1.8 * (1.0 - np.exp(-t / 0.2e-6))
    header = (
        "Title: RC Step\n"
        "Date: Sun Dec 06 2026\n"
        "Plotname: Transient Analysis\n"
        "Flags: real\n"
        "No. Variables: 3\n"
        "No. Points: 101\n"
        "Variables:\n"
        "\t0\ttime\ttime\n"
        "\t1\tv(in)\tvoltage\n"
        "\t2\tv(out)\tvoltage\n"
        "Binary:\n"
    ).encode("utf-8")
    interleaved = np.column_stack([t, v_in, v_out]).astype("<f8").tobytes()
    raw_file.write_bytes(header + interleaved)

    ds = plot.loadSimulationFile(raw_file)
    assert len(ds.runs) == 1
    assert ds.signalNames() == ["v(in)", "v(out)"]
    calc = plot.SignalCalculator(ds.primaryRun)
    assert math.isclose(calc.evaluate("ymax(v(out))"), float(v_out[-1]), rel_tol=1e-4)
    assert math.isclose(calc.evaluate("value(v(out), 0.2e-6)"), 1.8 * (1 - math.exp(-1)), rel_tol=2e-2)
    tau_cross = calc.evaluate("cross(v(out), 0.9, 1)")
    assert 0.12e-6 < tau_cross < 0.16e-6

    # 2. Multi-step Xyce .prn table
    prn_file = tmp_path / "sweep.prn"
    prn_file.write_text(
        "Index TIME V(out)\n"
        "0 0.0 0.0\n"
        "1 1e-9 0.6\n"
        "0 0.0 0.0\n"
        "1 1e-9 1.2\n"
        "End of Xyce(TM) Simulation\n",
        encoding="utf-8",
    )
    prn_ds = plot.loadSimulationFile(prn_file)
    assert len(prn_ds.runs) == 2
    assert prn_ds.runs[1].toPolars().shape == (2, 2)


def test_waveform_plot_window_cursors_and_legend_highlight(qtbot):
    t = np.linspace(0.0, 2e-9, 200)
    vecs = {
        "time": t,
        "V(in)": np.sin(2.0 * math.pi * 1e9 * t),
        "V(out)": 0.5 * np.sin(2.0 * math.pi * 1e9 * t - 0.4),
    }
    ds = plot.SimulationDataset(
        title="Sine Test",
        plotName="Transient",
        runs=[plot.SweepRun(indepName="time", indepUnit="s", vectors=vecs)],
    )
    win = plot.WaveformPlotWindow(ds)
    qtbot.addWidget(win)

    tab = win.currentPlotTab()
    assert tab is not None
    assert len(tab.curves) == 2

    tab.toggleHighlightCurve(0)
    assert tab.highlightedIndex == 0
    tab.setCursorsVisible(True)
    assert "ΔX=" in tab.cursorReadout.text()


def test_builtin_spice_engine_dc_ac_and_transient():
    # RC low-pass filter (R=1k, C=1p -> fc ~ 159.15 MHz) + CMOS inverter DC point
    rc_deck = (
        "* RC Filter\n"
        ".PARAM rval=1k cval=1p\n"
        "V1 in 0 DC 0 AC 1 PULSE(0 1.2 0 10p 10p 5n 10n)\n"
        "R1 in out {rval}\n"
        "C1 out 0 {cval}\n"
        ".END\n"
    )
    eng = sim.BuiltinSpiceEngine(rc_deck)

    ac_ds = eng.runAc("DEC", 20, 1e6, 1e10)
    ac_calc = plot.SignalCalculator(ac_ds.primaryRun)
    gain_3db = ac_calc.evaluate("value(db20(v(out)), 159.155e6)")
    assert -3.3 < gain_3db < -2.7

    tran_ds = eng.runTransient(25e-12, 5e-9)
    tran_calc = plot.SignalCalculator(tran_ds.primaryRun)
    assert tran_calc.evaluate("ymax(v(out))") > 1.15

    # CMOS Inverter DC VTC sweep
    inv_deck = (
        "* CMOS Inv\n"
        "VDD vdd 0 DC 1.8\n"
        "VIN in 0 DC 0.9\n"
        "MP out in vdd vdd pmos W=4u L=0.18u\n"
        "MN out in 0 0 nmos W=2u L=0.18u\n"
        ".END\n"
    )
    inv_eng = sim.BuiltinSpiceEngine(inv_deck)
    dc_ds = inv_eng.runDcSweep("VIN", 0.0, 1.8, 0.1)
    dc_calc = plot.SignalCalculator(dc_ds.primaryRun)
    assert dc_calc.evaluate("value(v(out), 0.0)") > 1.7
    assert dc_calc.evaluate("value(v(out), 1.8)") < 0.1


def test_sim_main_window_revbench_roundtrip_and_run(qtbot, tmp_path):
    lib_dir = tmp_path / "mylib"
    cell_dir = lib_dir / "rc_tb"
    cell_dir.mkdir(parents=True)
    bench_path = cell_dir / "revbench.json"

    vt = ddef.viewItemTuple(
        libb.libraryItem(lib_dir),
        libb.cellItem(cell_dir),
        libb.viewItem(bench_path),
    )
    win = sim.createCellView(vt)
    qtbot.addWidget(win)
    try:
        assert bench_path.is_file()
        win.addOutputRow("vout_pk", "ymax(v(out))")
        win.saveBench()

        deck_path = tmp_path / "manual_rc.cir"
        deck_path.write_text(
            "* RC\nV1 in 0 PULSE(0 1.0 0 10p 10p 50n 100n)\nR1 in out 1k\nC1 out 0 1p\n.END\n",
            encoding="utf-8",
        )
        win.lastNetlistPath = deck_path
        win.simCombo.setCurrentText("Built-in SPICE")
        win.runExistingNetlist()

        assert win.lastDataset is not None
        val_txt = win.outputsTable.item(0, 4).text()
        assert float(val_txt) > 0.95
    finally:
        if win.plotWindow is not None:
            win.plotWindow.close()
        win.close()


def test_ai_terminal_key_vault_ops_symnew_and_undo(qtbot, tmp_path):
    vault = ai_terminal.EncryptedKeyStore(tmp_path / "vault")
    vault.setKey("openai", "sk-test-secret-12345")
    assert vault.getKey("openai") == "sk-test-secret-12345"
    raw_enc = (tmp_path / "vault" / "ai_keys.enc").read_bytes()
    assert b"sk-test-secret-12345" not in raw_enc

    cell_dir = tmp_path / "libA" / "amp"
    cell_dir.mkdir(parents=True)
    sch_path = cell_dir / "schematic.json"
    initial_sch = [
        sv.make_view_header("schematic"),
        {"snapGrid": [10, 10]},
        {"type": "scp", "pn": "vin", "pd": "Input", "pt": "Signal", "st": [0, 0]},
        {"type": "scp", "pn": "vout", "pd": "Output", "pt": "Signal", "st": [100, 0]},
    ]
    sch_path.write_bytes(orjson.dumps(initial_sch))

    host = QMainWindow()
    host.__class__.__name__  # keep QMainWindow host minimal
    host.viewItem = types.SimpleNamespace(viewPath=sch_path, viewName="schematic")
    host.libName = "libA"
    host.cellName = "amp"
    host.libraryDict = {"libA": tmp_path / "libA"}
    qtbot.addWidget(host)

    dock = ai_terminal.AITerminalDock(host, keyStore=vault)
    host.addDockWidget(ai_terminal.Qt.DockWidgetArea.BottomDockWidgetArea, dock)

    # Test targeted ops + schema validation + undo
    mutated = ai_terminal.applyTargetedOps(
        initial_sch,
        [{"op": "move", "match": {"pn": "vout"}, "dx": 20, "dy": 0}],
    )
    ok, msg = dock.applyValidatedDesign(mutated)
    assert ok, msg
    reloaded = orjson.loads(sch_path.read_bytes())
    assert reloaded[3]["st"] == [120, 0]

    assert dock.undoLastAiChange() is True
    restored = orjson.loads(sch_path.read_bytes())
    assert restored[3]["st"] == [100, 0]

    # Test deterministic symnew generation
    dock.executeCommand("symnew")
    sym_path = cell_dir / "symbol.json"
    assert sym_path.is_file()
    sym_data = orjson.loads(sym_path.read_bytes())
    valid_sym, sym_errs = sv.validate_design_file(sym_data, "symbol", strict=True)
    assert valid_sym, sym_errs


def test_starter_cmos_inverter_project_bootstrap_and_simulation(tmp_path, monkeypatch):
    """First-run CMOS inverter starter project validates cleanly and simulates end-to-end."""
    from revoedaEditor.backend.starterProject import ensureStarterProject
    from revoedaEditor import connectivity
    from revoedaEditor.fileio import loadJSON
    from revoedaEditor.netlisting.xyceNetlist import xyceNetlist
    from revoedaEditor.tests.sceneTestUtils import makeSchematicScene
    import revoedaEditor.backend.libraryModelView as lmview
    import revoedaEditor.gui.schematicEditor as sched

    proj_dir = ensureStarterProject(tmp_path / "cmos_inverter_demo")
    assert (proj_dir / "library.json").is_file()
    assert (proj_dir / "revoeda.conf").is_file()

    # Validate every generated symbol, schematic, and layout against strict JSON schemas
    for sym_file in (proj_dir / "libraries").rglob("symbol.json"):
        ok, errs = sv.validate_design_file(orjson.loads(sym_file.read_bytes()), "symbol", strict=True)
        assert ok, f"{sym_file}: {errs}"
    for sch_file in (proj_dir / "libraries").rglob("schematic.json"):
        ok, errs = sv.validate_design_file(orjson.loads(sch_file.read_bytes()), "schematic", strict=True)
        assert ok, f"{sch_file}: {errs}"
    for lay_file in (proj_dir / "libraries").rglob("layout.json"):
        ok, errs = sv.validate_design_file(orjson.loads(lay_file.read_bytes()), "layout", strict=True)
        assert ok, f"{lay_file}: {errs}"

    lib_dict = {
        "analogLib": proj_dir / "libraries" / "analogLib",
        "cmos_demo": proj_dir / "libraries" / "cmos_demo",
    }
    locator = loadJSON.makeSymbolPinLocator(lib_dict)

    # Check connectivity on both cmos_inverter and tb_cmos_inverter
    for cell_name in ("cmos_inverter", "tb_cmos_inverter"):
        records = orjson.loads((lib_dict["cmos_demo"] / cell_name / "schematic.json").read_bytes())
        result, violations = connectivity.checkRecords(records, pinLocator=locator)
        errors = [v for v in violations if v.severity == "error"]
        assert not errors, f"{cell_name} connectivity errors: {errors}"

    # Netlist tb_cmos_inverter hierarchically with xyceNetlist and simulate with BuiltinSpiceEngine
    model = lmview.designLibrariesModel(lib_dict)
    lib_view = types.SimpleNamespace(libraryModel=model, libraryDict=lib_dict, openViews={})

    class _MiniEd:
        def __init__(self, viewItem, libraryDict, libraryView):
            self.viewItem = viewItem
            self.libraryDict = libraryDict
            self.libraryView = libraryView
            self.libName = viewItem.parent().parent().libraryName
            self.cellName = viewItem.parent().cellName
            self.viewName = viewItem.viewName
            self.file = viewItem.viewPath
            self.centralW = types.SimpleNamespace(scene=None)
            self.switchViewList = ["schematic", "symbol"]
            self.stopViewList = ["symbol"]

        def loadSchematic(self, register: bool = True):
            sc = makeSchematicScene()
            sc.editorWindow.configureGridSettings = lambda *a: None
            sc.libraryDict = self.libraryDict
            sc.loadDesign(self.file)
            self.centralW.scene = sc

    monkeypatch.setattr(sched, "schematicEditor", _MiniEd)

    top_scene = makeSchematicScene()
    top_scene.editorWindow.configureGridSettings = lambda *a: None
    top_scene.libraryDict = lib_dict
    top_scene.loadDesign(lib_dict["cmos_demo"] / "tb_cmos_inverter" / "schematic.json")
    tb_editor = types.SimpleNamespace(
        centralW=types.SimpleNamespace(scene=top_scene),
        libraryDict=lib_dict,
        libraryView=lib_view,
        libName="cmos_demo",
        cellName="tb_cmos_inverter",
        viewName="schematic",
        switchViewList=["schematic", "symbol"],
        stopViewList=["symbol"],
    )

    cir_path = tmp_path / "tb_cmos_inverter.cir"
    nl = xyceNetlist(tb_editor, cir_path)
    nl.writeNetlist()
    deck = cir_path.read_text(encoding="utf-8")
    assert ".SUBCKT cmos_inverter" in deck

    engine = sim.BuiltinSpiceEngine(deck)
    ds = engine.runTransient(tstep=2e-10, tstop=12e-9)
    vin = ds.runs[0].vectors["V(vin)"]
    vout = ds.runs[0].vectors["V(vout)"]
    # When vin is low (~0V at t=0), vout is high (~1.8V); when vin pulses high (~1.8V), vout pulls low (<0.2V)
    assert float(vout[0]) > 1.5
    assert float(np.min(vout)) < 0.2
    assert float(np.max(vin)) > 1.7


def test_unified_single_window_mdi_cockpit_hosts_editors_and_tools(tmp_path):
    """MainWindow embeds Library Manager dock, bottom CIW console, and MDI subwindows inside one window."""
    from PySide6.QtWidgets import QDockWidget, QMdiArea, QWidget
    from revoedaEditor.gui.revoedaMain import MainWindow

    mw = MainWindow()
    assert isinstance(mw.centralW.mdiArea, QMdiArea)
    assert isinstance(mw.libraryDock, QDockWidget)
    assert mw.centralW.console is not None

    dummy_sch = QWidget()
    dummy_sch.setWindowTitle("Schematic Editor - cmos_inverter - schematic")
    dummy_lay = QWidget()
    dummy_lay.setWindowTitle("Layout Editor - cmos_inverter - layout")

    sub1 = mw.registerWorkspaceWindow(dummy_sch)
    sub2 = mw.registerWorkspaceWindow(dummy_lay)
    assert sub1 in mw.centralW.mdiArea.subWindowList()
    assert sub2 in mw.centralW.mdiArea.subWindowList()
    assert len(mw.centralW.mdiArea.subWindowList()) == 2
    mw.tileWorkspaceWindows()
    mw._restartingForProjectSwitch = True
    mw.close()

