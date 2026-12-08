"""Design rule and layout-against-netlist checks run from the command line."""

import os
import io
import json
import subprocess
import sys
from pathlib import Path

import gdstk
import pytest

import revoedaEditor.checks.commandLine as commandLine

SOURCE = Path(__file__).resolve().parents[2]
KIT = SOURCE / "ihp_pdk"
# an inverter in the kit's layers: rectangles in nanometers by GDS layer/datatype
RECTANGLES = json.loads(
    (Path(__file__).parent / "inverter_sg13_rectangles.json").read_text(encoding="utf-8"))
NETLIST = """.subckt inv in out vdd vss
M1 out in vss vss sg13_lv_nmos w=2u l=0.13u
M2 out in vdd vdd sg13_lv_pmos w={width} l=0.13u
.ends
"""


def layout(folder: Path, name: str = "inv.gds", extra=(), cells=("inv",)) -> Path:
    lib = gdstk.Library(unit=1e-9, precision=1e-9)
    for cellName in cells:
        cell = lib.new_cell(cellName)
        for key, rectangles in RECTANGLES.items():
            layer, datatype = (int(part) for part in key.split("/"))
            for x0, y0, x1, y1 in rectangles:
                cell.add(gdstk.rectangle((x0, y0), (x1, y1), layer=layer, datatype=datatype))
        for layer, datatype, (x0, y0, x1, y1) in extra:
            cell.add(gdstk.rectangle((x0, y0), (x1, y1), layer=layer, datatype=datatype))
    path = folder / name
    lib.write_gds(str(path))
    return path


def run(arguments, monkeypatch):
    monkeypatch.setenv("REVOEDA_PDK_PATH", str(KIT))  # put back when the test ends
    out = io.StringIO()
    status = commandLine.main([str(a) for a in arguments], out=out)
    return status, out.getvalue()


def test_a_clean_layout_passes_design_rules_with_status_zero(tmp_path, monkeypatch):
    status, text = run(["drc", layout(tmp_path), "--pdk", KIT], monkeypatch)
    assert status == 0
    assert text.startswith("DRC inv: clean (") and "rules checked" in text


# a strip of first metal 130 nm wide, 10 nm from the input wire
NARROW = [(8, 0, (-130, -900, 0, -500))]


def test_violations_are_listed_by_rule_with_places_and_status_one(tmp_path, monkeypatch):
    report = tmp_path / "drc.json"
    status, text = run(["drc", layout(tmp_path, extra=NARROW), "--pdk", KIT,
                        "--report", report], monkeypatch)
    assert status == 1
    assert "M1.a: 1  Min. Metal1 width" in text
    assert "(-0.130, -0.900) to (0.000, -0.500) um  found 0.130, needs 0.16" in text
    assert text.rstrip().splitlines()[-1].startswith("DRC inv: 3 violations of 3 rules")
    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["clean"] is False and saved["cell"] == "inv"
    assert sorted(v["rule"] for v in saved["violations"]) == ["M1.a", "M1.b", "M1.d"]
    assert saved["violations"][0]["box_nm"]


def test_one_rule_can_be_run_alone_and_quiet_prints_the_verdict_only(tmp_path, monkeypatch):
    status, text = run(["drc", layout(tmp_path, extra=NARROW), "--pdk", KIT,
                        "--rule", "M1.a", "--quiet"], monkeypatch)
    assert status == 1
    assert text.splitlines() == [text.strip()]
    assert text.startswith("DRC inv: 1 violation of 1 rule (1 rules checked")


def test_what_cannot_be_run_says_why_with_status_two(tmp_path, monkeypatch, capsys):
    good = layout(tmp_path)
    cases = [
        (["drc", tmp_path / "missing.gds", "--pdk", KIT], "There is no layout file"),
        (["drc", good, "--pdk", tmp_path / "nokit"], "There is no kit folder"),
        (["drc", good, "--pdk", KIT, "--rule", "No.such"], "no rule named No.such"),
        (["drc", good, "--pdk", KIT, "--top", "other"], "no cell named other"),
        (["drc", layout(tmp_path, "two.gds", cells=("a", "b")), "--pdk", KIT],
         "has 2 top cells (a, b). Choose one with --top."),
        (["lvs", good, tmp_path / "missing.spice", "--pdk", KIT], "There is no netlist"),
    ]
    for arguments, reason in cases:
        status, text = run(arguments, monkeypatch)
        assert status == 2 and text == ""
        assert reason in capsys.readouterr().err


def test_a_layout_that_matches_its_netlist_passes(tmp_path, monkeypatch):
    netlist = tmp_path / "inv.spice"
    netlist.write_text(NETLIST.format(width="4u"), encoding="utf-8")
    status, text = run(["lvs", layout(tmp_path), netlist, "--pdk", KIT], monkeypatch)
    assert status == 0
    assert text.startswith("LVS inv: layout and netlist match. ")
    assert "2 device(s), 4 net(s)" in text


def test_a_wrong_device_size_is_named_with_status_one(tmp_path, monkeypatch):
    netlist = tmp_path / "inv.spice"
    netlist.write_text(NETLIST.format(width="3u"), encoding="utf-8")
    report = tmp_path / "lvs.json"
    status, text = run(["lvs", layout(tmp_path), netlist, "--pdk", KIT, "--report", report],
                       monkeypatch)
    assert status == 1
    assert "M2 (sg13_lv_pmos): layout is W=4.000 L=0.130, schematic is W=3.000 L=0.130." in text
    assert "do not match" in text
    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["matched"] is False and len(saved["problems"]) == 1


def test_a_netlist_that_includes_the_cell_is_followed(tmp_path, monkeypatch):
    (tmp_path / "cells.spice").write_text(NETLIST.format(width="4u"), encoding="utf-8")
    top = tmp_path / "top.spice"
    top.write_text('.include "cells.spice"\n', encoding="utf-8")
    status, _text = run(["lvs", layout(tmp_path), top, "--pdk", KIT], monkeypatch)
    assert status == 0
    status, _text = run(["lvs", layout(tmp_path), top, "--pdk", KIT, "--subckt", "nand"],
                        monkeypatch)
    assert status == 2


def bareEnvironment(home) -> dict:
    """Only what a process needs to start, with its home in a scratch folder."""
    if os.name == "posix":
        return {"PATH": "/usr/bin:/bin", "HOME": str(home)}
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "COMSPEC", "PATHEXT")
    return {**{k: os.environ[k] for k in keep if k in os.environ},
            "USERPROFILE": str(home), "HOME": str(home)}


def test_the_launcher_runs_a_check_without_a_window_and_exits_with_the_verdict(tmp_path):
    bad = layout(tmp_path, extra=NARROW)
    done = subprocess.run(
        [sys.executable, str(SOURCE / "revoeda.py"), "drc", str(bad), "--pdk", str(KIT), "--quiet"],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env=bareEnvironment(tmp_path))  # no display, no project
    assert done.returncode == 1, done.stderr
    assert done.stdout.startswith("DRC inv: 3 violations of 3 rules")
