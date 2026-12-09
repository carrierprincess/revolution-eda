# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2026 carrierprincess

"""First-run starter project bootstrap for RevoEDA.

When the IHP SG13G2 kit is bundled with the application, the first launch
seeds ``ihp_inverter_demo``: an inverter drawn from the kit's own transistor
cells (`ihp_demo/inv` schematic, symbol and layout) with a testbench
(`ihp_demo/tb_inv`) that simulates in ngspice with the foundry models.

Without the kit it seeds ``cmos_inverter_demo``: a generic inverter on the
default PDK that simulates with Built-in SPICE and needs nothing installed.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

STARTER_PROJECT_NAME = "cmos_inverter_demo"
IHP_STARTER_PROJECT_NAME = "ihp_inverter_demo"
IHP_KIT_DIR = "ihp_pdk"
_IHP_STARTER_FILES = (
    Path(__file__).resolve().parent.parent
    / "resources" / "starterProjects" / IHP_STARTER_PROJECT_NAME
)


def bundledIhpKit(base_path: Path | None) -> Path | None:
    """The IHP kit folder shipped beside the application, if it is there."""
    if base_path is None:
        return None
    kit = Path(base_path) / IHP_KIT_DIR
    if (kit / "sg13g2_pr").is_dir() and (_IHP_STARTER_FILES / "ihp_demo").is_dir():
        return kit.resolve()
    return None


def starterProjectName(base_path: Path | None) -> str:
    """Folder name of the project a first launch creates."""
    return IHP_STARTER_PROJECT_NAME if bundledIhpKit(base_path) else STARTER_PROJECT_NAME


def _line(x1: int, y1: int, x2: int, y2: int) -> dict:
    return {"type": "line", "st": [x1, y1], "end": [x2, y2], "loc": [0, 0], "ang": 0, "fl": [1, 1]}


def _rect(x1: int, y1: int, x2: int, y2: int) -> dict:
    return {"type": "rect", "rect": [x1, y1, x2, y2], "loc": [0, 0], "ang": 0, "fl": [1, 1]}


def _circle(cx: int, cy: int, ex: int, ey: int) -> dict:
    return {"type": "circle", "cen": [cx, cy], "end": [ex, ey], "loc": [0, 0], "ang": 0, "fl": [1, 1]}


def _pin(name: str, x: int, y: int, pd: str = "Inout", pt: str = "Signal", nx: str = "") -> dict:
    rec = {
        "type": "pin",
        "st": [x, y],
        "nam": name,
        "pd": pd,
        "pt": pt,
        "loc": [0, 0],
        "ang": 0,
        "fl": [1, 1],
    }
    if nx:
        rec["nx"] = nx
    return rec


def _attr(name: str, val: str) -> dict:
    return {"type": "attr", "nam": name, "def": val}


def _nlp_label(
    name: str,
    defn: str,
    default_val: str,
    display_txt: str,
    x: int,
    y: int,
    vis: bool = True,
    ht: int = 10,
    align: str = "Left",
) -> dict:
    return {
        "type": "label",
        "st": [x, y],
        "nam": name,
        "def": defn,
        "txt": display_txt,
        "val": default_val,
        "vis": vis,
        "lt": "NLPLabel",
        "ht": ht,
        "al": align,
        "or": "R0",
        "use": "Instance",
        "loc": [0, 0],
        "fl": [1, 1],
    }


def _sym_header() -> list[dict]:
    return [
        {"viewType": "symbol", "schemaVersion": "1.0"},
        {"snapGrid": [10, 10]},
    ]


def _nmos_symbol() -> list[dict]:
    """4-terminal NMOS symbol: G@(-40,0), D@(20,-40), S@(20,40), B@(20,0)."""
    return [
        *_sym_header(),
        # Gate lead & vertical plate
        _line(-40, 0, -14, 0),
        _line(-14, -22, -14, 22),
        # Channel vertical bar
        _line(-6, -26, -6, 26),
        # Drain & Source leads
        _line(-6, -20, 20, -20),
        _line(20, -20, 20, -40),
        _line(-6, 20, 20, 20),
        _line(20, 20, 20, 40),
        # Source outward arrow chevron
        _line(8, 20, 2, 15),
        _line(8, 20, 2, 25),
        # Body tap
        _line(-6, 0, 20, 0),
        # Pins
        _pin("D", 20, -40, "Inout", "Signal"),
        _pin("G", -40, 0, "Input", "Signal"),
        _pin("S", 20, 40, "Inout", "Signal"),
        _pin("B", 20, 0, "Inout", "Signal"),
        # Netlist attributes
        _attr("pinOrder", "D,G,S,B"),
        _attr("SpiceNetlistLine", "@instName %pinOrder nmos W=@W L=@L"),
        _attr("lvsNetlistLine", "@instName %pinOrder nmos W=@W L=@L"),
        _attr("VacaskNetlistLine", "@instName ( %pinOrder ) nmos w=@W l=@L"),
        _attr(
            "paramDefs",
            json.dumps(
                [
                    {"name": "W", "type": "string", "default": "2u"},
                    {"name": "L", "type": "string", "default": "180n"},
                ]
            ),
        ),
        _nlp_label("@instName", "[@instName]", "MN1", "MN1", 62, -26, True, 9),
        _nlp_label("@W", "[@W:W=%:W=2u]", "2u", "W=2u", 62, -8, True, 8),
        _nlp_label("@L", "[@L:L=%:L=180n]", "180n", "L=180n", 62, 8, True, 8),
    ]


def _pmos_symbol() -> list[dict]:
    """4-terminal PMOS symbol: G@(-40,0), S@(20,-40), D@(20,40), B@(20,0)."""
    return [
        *_sym_header(),
        # Gate lead + inversion bubble + gate plate
        _line(-40, 0, -24, 0),
        _circle(-19, 0, -14, 0),
        _line(-14, -22, -14, 22),
        # Channel vertical bar
        _line(-6, -26, -6, 26),
        # Source (top) & Drain (bottom) leads
        _line(-6, -20, 20, -20),
        _line(20, -20, 20, -40),
        _line(-6, 20, 20, 20),
        _line(20, 20, 20, 40),
        # Source inward arrow chevron at top
        _line(-4, -20, 4, -25),
        _line(-4, -20, 4, -15),
        # Body tap
        _line(-6, 0, 20, 0),
        # Pins (SPICE M-element order: D, G, S, B)
        _pin("D", 20, 40, "Inout", "Signal"),
        _pin("G", -40, 0, "Input", "Signal"),
        _pin("S", 20, -40, "Inout", "Signal"),
        _pin("B", 20, 0, "Inout", "Signal"),
        _attr("pinOrder", "D,G,S,B"),
        _attr("SpiceNetlistLine", "@instName %pinOrder pmos W=@W L=@L"),
        _attr("lvsNetlistLine", "@instName %pinOrder pmos W=@W L=@L"),
        _attr("VacaskNetlistLine", "@instName ( %pinOrder ) pmos w=@W l=@L"),
        _attr(
            "paramDefs",
            json.dumps(
                [
                    {"name": "W", "type": "string", "default": "4u"},
                    {"name": "L", "type": "string", "default": "180n"},
                ]
            ),
        ),
        _nlp_label("@instName", "[@instName]", "MP1", "MP1", 62, -26, True, 9),
        _nlp_label("@W", "[@W:W=%:W=4u]", "4u", "W=4u", 62, -8, True, 8),
        _nlp_label("@L", "[@L:L=%:L=180n]", "180n", "L=180n", 62, 8, True, 8),
    ]


def _cap_symbol() -> list[dict]:
    """2-terminal capacitor symbol: PLUS@(0,-30), MINUS@(0,30)."""
    return [
        *_sym_header(),
        _line(0, -30, 0, -6),
        _line(-18, -6, 18, -6),
        _line(-18, 6, 18, 6),
        _line(0, 6, 0, 30),
        _pin("PLUS", 0, -30, "Inout", "Signal"),
        _pin("MINUS", 0, 30, "Inout", "Signal"),
        _attr("pinOrder", "PLUS,MINUS"),
        _attr("SpiceNetlistLine", "@instName %pinOrder @C"),
        _attr("lvsNetlistLine", "@instName %pinOrder @C"),
        _attr("VacaskNetlistLine", "@instName ( %pinOrder ) cap c=@C"),
        _attr(
            "paramDefs",
            json.dumps([{"name": "C", "type": "string", "default": "20f"}]),
        ),
        _nlp_label("@instName", "[@instName]", "CL", "CL", 22, -16, True, 10),
        _nlp_label("@C", "[@C:C=%:C=20f]", "20f", "C=20f", 22, 2, True, 9),
    ]


def _res_symbol() -> list[dict]:
    """2-terminal resistor symbol: PLUS@(0,-40), MINUS@(0,40)."""
    return [
        *_sym_header(),
        _line(0, -40, 0, -24),
        _line(0, -24, 10, -18),
        _line(10, -18, -10, -6),
        _line(-10, -6, 10, 6),
        _line(10, 6, -10, 18),
        _line(-10, 18, 0, 24),
        _line(0, 24, 0, 40),
        _pin("PLUS", 0, -40, "Inout", "Signal"),
        _pin("MINUS", 0, 40, "Inout", "Signal"),
        _attr("pinOrder", "PLUS,MINUS"),
        _attr("SpiceNetlistLine", "@instName %pinOrder @R"),
        _attr("lvsNetlistLine", "@instName %pinOrder @R"),
        _attr("VacaskNetlistLine", "@instName ( %pinOrder ) res r=@R"),
        _attr(
            "paramDefs",
            json.dumps([{"name": "R", "type": "string", "default": "1k"}]),
        ),
        _nlp_label("@instName", "[@instName]", "R1", "R1", 16, -16, True, 10),
        _nlp_label("@R", "[@R:R=%:R=1k]", "1k", "R=1k", 16, 2, True, 9),
    ]


def _vdc_symbol() -> list[dict]:
    """DC voltage source symbol: PLUS@(0,-40), MINUS@(0,40)."""
    return [
        *_sym_header(),
        _line(0, -40, 0, -20),
        _circle(0, 0, 20, 0),
        _line(-5, -10, 5, -10),
        _line(0, -15, 0, -5),
        _line(-5, 10, 5, 10),
        _line(0, 20, 0, 40),
        _pin("PLUS", 0, -40, "Inout", "Power"),
        _pin("MINUS", 0, 40, "Inout", "Ground"),
        _attr("pinOrder", "PLUS,MINUS"),
        _attr("SpiceNetlistLine", "@instName %pinOrder DC @VDC"),
        _attr("VacaskNetlistLine", "@instName ( %pinOrder ) vsource dc=@VDC"),
        _attr(
            "paramDefs",
            json.dumps([{"name": "VDC", "type": "string", "default": "1.8"}]),
        ),
        _nlp_label("@instName", "[@instName]", "VDD", "VDD", 24, -14, True, 10),
        _nlp_label("@VDC", "[@VDC:VDC=%:VDC=1.8]", "1.8", "VDC=1.8", 24, 4, True, 9),
    ]


def _port_symbol() -> list[dict]:
    """RF port for S-parameter analysis: a source with its own reference
    impedance. PLUS@(0,-40), MINUS@(0,40)."""
    return [
        *_sym_header(),
        _line(0, -40, 0, -20),
        _circle(0, 0, 20, 0),
        # a resistor zigzag inside the circle: the port's impedance
        _line(0, -20, 0, -12),
        _line(0, -12, -6, -8),
        _line(-6, -8, 6, -2),
        _line(6, -2, -6, 4),
        _line(-6, 4, 6, 10),
        _line(6, 10, 0, 13),
        _line(0, 13, 0, 20),
        _line(0, 20, 0, 40),
        _pin("PLUS", 0, -40, "Inout", "Signal"),
        _pin("MINUS", 0, 40, "Inout", "Ground"),
        _attr("pinOrder", "PLUS,MINUS"),
        _attr("SpiceNetlistLine",
              "@instName %pinOrder DC @VDC AC @ACMAG @TRAN portnum @NUM z0 @Z0"),
        _attr(
            "paramDefs",
            json.dumps(
                [
                    {"name": "NUM", "type": "string", "default": "1"},
                    {"name": "Z0", "type": "string", "default": "50"},
                    {"name": "VDC", "type": "string", "default": "0"},
                    {"name": "ACMAG", "type": "string", "default": "1"},
                    # what it does against time, e.g. SIN(0 10m 100Meg); empty holds its DC value
                    {"name": "TRAN", "type": "string", "default": ""},
                ]
            ),
        ),
        _nlp_label("@instName", "[@instName]", "VP1", "VP1", 24, -14, True, 10),
        _nlp_label("@NUM", "[@NUM:port %:port 1]", "1", "port 1", 24, 4, True, 9),
        _nlp_label("@Z0", "[@Z0:Z0=%:Z0=50]", "50", "Z0=50", 24, 18, True, 9),
        _nlp_label("@VDC", "[@VDC]", "0", "0", 24, 32, False, 8),
        _nlp_label("@ACMAG", "[@ACMAG]", "1", "1", 24, 42, False, 8),
        _nlp_label("@TRAN", "[@TRAN]", "", "", 24, 52, False, 8),
    ]


def _vpulse_symbol() -> list[dict]:
    """Pulse voltage source symbol: PLUS@(0,-40), MINUS@(0,40)."""
    return [
        *_sym_header(),
        _line(0, -40, 0, -20),
        _circle(0, 0, 20, 0),
        # Square-wave glyph inside source circle
        _line(-10, 6, -5, 6),
        _line(-5, 6, -5, -6),
        _line(-5, -6, 5, -6),
        _line(5, -6, 5, 6),
        _line(5, 6, 10, 6),
        _line(0, 20, 0, 40),
        _pin("PLUS", 0, -40, "Inout", "Signal"),
        _pin("MINUS", 0, 40, "Inout", "Ground"),
        _attr("pinOrder", "PLUS,MINUS"),
        _attr(
            "SpiceNetlistLine",
            "@instName %pinOrder PULSE(@V1 @V2 @TD @TR @TF @PW @PER)",
        ),
        _attr(
            "paramDefs",
            json.dumps(
                [
                    {"name": "V1", "type": "string", "default": "0"},
                    {"name": "V2", "type": "string", "default": "1.8"},
                    {"name": "TD", "type": "string", "default": "1n"},
                    {"name": "TR", "type": "string", "default": "100p"},
                    {"name": "TF", "type": "string", "default": "100p"},
                    {"name": "PW", "type": "string", "default": "4n"},
                    {"name": "PER", "type": "string", "default": "10n"},
                ]
            ),
        ),
        _nlp_label("@instName", "[@instName]", "VIN", "VIN", 24, -14, True, 10),
        _nlp_label("@PER", "[@PER:PER=%:PER=10n]", "10n", "PER=10n", 24, 4, True, 9),
        _nlp_label("@V1", "[@V1]", "0", "0", 24, 18, False, 8),
        _nlp_label("@V2", "[@V2]", "1.8", "1.8", 24, 28, False, 8),
        _nlp_label("@TD", "[@TD]", "1n", "1n", 24, 38, False, 8),
        _nlp_label("@TR", "[@TR]", "100p", "100p", 24, 48, False, 8),
        _nlp_label("@TF", "[@TF]", "100p", "100p", 24, 58, False, 8),
        _nlp_label("@PW", "[@PW]", "4n", "4n", 24, 68, False, 8),
    ]


def _gnd_symbol() -> list[dict]:
    """Global ground tie symbol: gnd!@(0,0)."""
    return [
        *_sym_header(),
        _line(0, 0, 0, 14),
        _line(-16, 14, 16, 14),
        _line(-10, 20, 10, 20),
        _line(-4, 26, 4, 26),
        _pin("gnd!", 0, 0, "Inout", "Ground"),
        _attr("NetlistIgnore", "1"),
        _attr("lvsIgnore", "1"),
    ]


def _cmos_inverter_symbol() -> list[dict]:
    """Classic IEEE logic inverter triangle + bubble symbol:
    A@(-60,0), Y@(60,0), VDD@(0,-50), VSS@(0,50).
    """
    return [
        *_sym_header(),
        # Input & output leads
        _line(-60, 0, -30, 0),
        _line(32, 0, 60, 0),
        # Triangle body (-30,-32) -> (-30,32) -> (20,0)
        _line(-30, -32, -30, 32),
        _line(-30, -32, 20, 0),
        _line(-30, 32, 20, 0),
        # Inversion bubble centered at (26, 0) radius 6
        _circle(26, 0, 32, 0),
        # Supply stubs
        _line(0, -50, 0, -13),
        _line(0, 13, 0, 50),
        # Pins
        _pin("A", -60, 0, "Input", "Signal"),
        _pin("Y", 60, 0, "Output", "Signal"),
        _pin("VDD", 0, -50, "Inout", "Power"),
        _pin("VSS", 0, 50, "Inout", "Ground"),
        _attr("pinOrder", "A,Y,VDD,VSS"),
        _attr("SpiceNetlistLine", "@instName %pinOrder cmos_inverter"),
        _attr("lvsNetlistLine", "@instName %pinOrder cmos_inverter"),
        _nlp_label("@instName", "[@instName]", "X1", "X1", -24, -52, True, 9),
        _nlp_label("@cellName", "[@cellName]", "cmos_inverter", "cmos_inverter", -24, 38, True, 8),
    ]


def _net(x1: int, y1: int, x2: int, y2: int, name: str = "", strength: int = 0) -> dict:
    return {"type": "scn", "st": [x1, y1], "end": [x2, y2], "nam": name, "ns": strength}


def _sch_pin(name: str, x: int, y: int, pd: str, pt: str = "Signal") -> dict:
    return {"type": "scp", "st": [x, y], "pn": name, "pd": pd, "pt": pt, "ang": 0, "fl": [1, 1]}


def _sch_text(text: str, x: int, y: int, height: int = 12) -> dict:
    return {
        "type": "txt",
        "st": [x, y],
        "tc": text,
        "ff": "Arial",
        "fs": "Regular",
        "th": height,
        "ta": "Left",
        "to": "R0",
        "ang": 0,
        "fl": [1, 1],
    }


def _cmos_inverter_schematic() -> list[dict]:
    """Clean, symmetric CMOS Inverter schematic (`cmos_demo/cmos_inverter/schematic`).

    Coordinates:
      - MP1 (pmos) @ (200, -70):
          G @ (160, -70), S @ (220, -110), B @ (220, -70), D @ (220, -30)
      - MN1 (nmos) @ (200, 70):
          G @ (160, 70),  D @ (220, 30),   B @ (220, 70),  S @ (220, 110)
      - Input pin `A` @ (60, 0) -> common gate vertical rail @ x=120
      - Output pin `Y` @ (340, 0) <- drain junction @ (220, 0)
      - Supply pin `VDD` @ (220, -150) -> MP1 S & B tie @ x=250
      - Supply pin `VSS` @ (220, 150)  -> MN1 S & B tie @ x=250
    """
    return [
        {"viewType": "schematic", "schemaVersion": "1.0"},
        {"snapGrid": [10, 10]},
        # Title banner annotation
        _sch_text("CMOS Inverter — 180nm (Press F7 to Simulate)", 50, -230, 11),
        # PMOS pull-up transistor @ (200, -80): G@(160,-80), S@(220,-120), B@(220,-80), D@(220,-40)
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "pmos",
            "view": "symbol",
            "nam": "MP1",
            "ic": 1,
            "ld": {
                "@instName": ["MP1", True],
                "@W": ["4u", True],
                "@L": ["180n", True],
            },
            "loc": [200, -80],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # NMOS pull-down transistor @ (200, 80): G@(160,80), D@(220,40), B@(220,80), S@(220,120)
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "nmos",
            "view": "symbol",
            "nam": "MN1",
            "ic": 2,
            "ld": {
                "@instName": ["MN1", True],
                "@W": ["2u", True],
                "@L": ["180n", True],
            },
            "loc": [200, 80],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # Input net A: sheet pin A @ (50,0) names the entire connected group automatically
        _net(50, 0, 110, 0),
        _net(110, -80, 110, 80),
        _net(110, -80, 160, -80),
        _net(110, 80, 160, 80),
        # Output net Y: MP1.D (220,-40) -> (220,0) <- MN1.D (220,40), out to pin Y @ (380,0)
        _net(220, -40, 220, 0),
        _net(220, 0, 220, 40),
        _net(220, 0, 380, 0),
        # VDD rail & PMOS body tie (cleanly tucked at x=245, labels sit at x=262)
        _net(220, -170, 220, -120),
        _net(220, -135, 245, -135),
        _net(245, -135, 245, -80),
        _net(220, -80, 245, -80),
        # VSS rail & NMOS body tie
        _net(220, 120, 220, 170),
        _net(220, 135, 245, 135),
        _net(245, 80, 245, 135),
        _net(220, 80, 245, 80),
        # Schematic I/O & Supply Pins
        _sch_pin("A", 50, 0, "Input", "Signal"),
        _sch_pin("Y", 380, 0, "Output", "Signal"),
        _sch_pin("VDD", 220, -170, "Inout", "Power"),
        _sch_pin("VSS", 220, 170, "Inout", "Ground"),
    ]


def _cmos_inverter_layout() -> list[dict]:
    """Illustrative standard-cell CMOS inverter stick layout in `defaultPDK` layers.

    Layer indices in ``defaultPDK/layoutLayers.py`` ``pdkAllLayers``:
      0: od/drw (diffusion), 1: po/drw (polysilicon gate), 3: contact/drw,
      4: m1/drw (Metal 1), 11: m1/pin, 17: m1/txt.
    """
    return [
        {"viewType": "layout", "schemaVersion": "1.0"},
        {"snapGrid": [50, 50]},
        # VDD Metal-1 top rail & VSS Metal-1 bottom rail
        {"type": "Rect", "tl": [-600, -2400], "br": [2600, -2000], "ln": 4},
        {"type": "Rect", "tl": [-600, 2000], "br": [2600, 2400], "ln": 4},
        # PMOS active diffusion (top) & NMOS active diffusion (bottom)
        {"type": "Rect", "tl": [200, -1600], "br": [1800, -500], "ln": 0},
        {"type": "Rect", "tl": [200, 500], "br": [1800, 1600], "ln": 0},
        # Shared Polysilicon gate finger + input poly landing pad
        {"type": "Rect", "tl": [900, -1850], "br": [1100, 1850], "ln": 1},
        {"type": "Rect", "tl": [300, -200], "br": [950, 200], "ln": 1},
        # Source Metal-1 straps to VDD / VSS
        {"type": "Rect", "tl": [350, -2100], "br": [650, -550], "ln": 4},
        {"type": "Rect", "tl": [350, 550], "br": [650, 2100], "ln": 4},
        # Drain Metal-1 output strap connecting PMOS drain & NMOS drain
        {"type": "Rect", "tl": [1350, -1550], "br": [1650, 1550], "ln": 4},
        {"type": "Rect", "tl": [1650, -200], "br": [2300, 200], "ln": 4},
        # Input Metal-1 pad & poly contact
        {"type": "Rect", "tl": [-200, -200], "br": [550, 200], "ln": 4},
        {"type": "Rect", "tl": [380, -80], "br": [520, 80], "ln": 3},
        # Diffusion contacts
        {"type": "Rect", "tl": [430, -1200], "br": [570, -900], "ln": 3},
        {"type": "Rect", "tl": [1430, -1200], "br": [1570, -900], "ln": 3},
        {"type": "Rect", "tl": [430, 900], "br": [570, 1200], "ln": 3},
        {"type": "Rect", "tl": [1430, 900], "br": [1570, 1200], "ln": 3},
        # Layout pins on m1/pin (index 11)
        {"type": "Pin", "tl": [-200, -200], "br": [200, 200], "pn": "A", "pd": "Input", "pt": "Signal", "ln": 11},
        {"type": "Pin", "tl": [1900, -200], "br": [2300, 200], "pn": "Y", "pd": "Output", "pt": "Signal", "ln": 11},
        {"type": "Pin", "tl": [-400, -2400], "br": [100, -2000], "pn": "VDD", "pd": "Inout", "pt": "Power", "ln": 11},
        {"type": "Pin", "tl": [-400, 2000], "br": [100, 2400], "pn": "VSS", "pd": "Inout", "pt": "Ground", "ln": 11},
    ]


def _tb_cmos_inverter_schematic() -> list[dict]:
    """Ready-to-simulate CMOS inverter testbench (`cmos_demo/tb_cmos_inverter/schematic`).

    Instances & pins:
      - V_SUP (vdc=1.8V) @ (-220, 0): PLUS@(-220,-40) -> vdd, MINUS@(-220,40) -> gnd!
      - V_IN (vpulse 0..1.8V, PER=10n) @ (-80, 0): PLUS@(-80,-40) -> vin, MINUS@(-80,40) -> gnd!
      - X1 (cmos_inverter) @ (100, 0): A@(40,0)<-vin, Y@(160,0)->vout, VDD@(100,-50)<-vdd, VSS@(100,50)->gnd!
      - CL (cap=20f) @ (260, 30): PLUS@(260,0)<-vout, MINUS@(260,60)->gnd!
    """
    return [
        {"viewType": "schematic", "schemaVersion": "1.0"},
        {"snapGrid": [10, 10]},
        _sch_text("CMOS Inverter Transient & DC Sweep Testbench (Press F7 to Run)", -240, -140, 12),
        # VDD supply 1.8V
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "vdc",
            "view": "symbol",
            "nam": "VSUP",
            "ic": 1,
            "ld": {"@instName": ["VSUP", True], "@VDC": ["1.8", True]},
            "loc": [-240, 0],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # Input pulse source
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "vpulse",
            "view": "symbol",
            "nam": "VIN",
            "ic": 2,
            "ld": {
                "@instName": ["VIN", True],
                "@V1": ["0", False],
                "@V2": ["1.8", False],
                "@TD": ["1n", False],
                "@TR": ["200p", False],
                "@TF": ["200p", False],
                "@PW": ["4.8n", False],
                "@PER": ["10n", True],
            },
            "loc": [-90, 0],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # DUT: CMOS Inverter
        {
            "type": "sys",
            "lib": "cmos_demo",
            "cell": "cmos_inverter",
            "view": "symbol",
            "nam": "X1",
            "ic": 3,
            "ld": {"@instName": ["X1", True], "@cellName": ["cmos_inverter", False]},
            "loc": [100, 0],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # Load capacitor 20fF
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "cap",
            "view": "symbol",
            "nam": "CL",
            "ic": 4,
            "ld": {"@instName": ["CL", True], "@C": ["20f", True]},
            "loc": [260, 30],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # Ground symbols (NetlistIgnore="1" on symbol attr excludes them without red X overlay)
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "gnd",
            "view": "symbol",
            "nam": "GND1",
            "ic": 5,
            "ld": {},
            "loc": [-240, 80],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        {
            "type": "sys",
            "lib": "analogLib",
            "cell": "gnd",
            "view": "symbol",
            "nam": "GND2",
            "ic": 6,
            "ld": {},
            "loc": [100, 80],
            "ang": 0,
            "ign": 0,
            "fl": [1, 1],
        },
        # VDD supply rail
        _net(-240, -40, -240, -90),
        _net(-240, -90, 100, -90, "vdd", 3),
        _net(100, -90, 100, -50),
        # Input signal net `vin`
        _net(-90, -40, -90, -60),
        _net(-90, -60, 0, -60),
        _net(0, -60, 0, 0),
        _net(0, 0, 40, 0, "vin", 3),
        # Output signal net `vout`
        _net(160, 0, 260, 0, "vout", 3),
        _net(260, 0, 340, 0),
        _sch_pin("vout", 340, 0, "Output", "Signal"),
        # Ground rail `gnd!` (single ground tie, zero duplicate labels)
        _net(-240, 40, -240, 80),
        _net(-240, 80, -90, 80),
        _net(-90, 40, -90, 80),
        _net(-90, 80, 100, 80),
        _net(100, 50, 100, 80),
        _net(100, 80, 260, 80),
        _net(260, 60, 260, 80),
    ]


def _tb_cmos_inverter_revbench() -> list[dict]:
    """Pre-configured transient simulation setup for `tb_cmos_inverter`."""
    return [
        {"viewType": "revbench", "version": "2.0"},
        {
            "design": {"lib": "cmos_demo", "cell": "tb_cmos_inverter", "view": "schematic"},
            "simulator": "Built-in SPICE",
            "simulatorBin": "",
            "temperature": 27.0,
            "tempUnit": "C",
            "includePaths": [],
            "modelLibraries": [],
            "icSet": {},
            "nodeset": {},
            "options": {"reltol": "1e-4", "abstol": "1e-12", "vntol": "1e-6"},
            "pvt": {"corners": ["TT"], "temps": [27.0]},
            "variables": [],
            "sweeps": [],
            "analyses": [
                {
                    "type": "tran",
                    "enabled": True,
                    "params": {"tstep": "100p", "tstop": "25n", "tstart": "0", "uic": False},
                }
            ],
            "outputs": [
                {"name": "VIN", "expr": "V(vin)", "plot": True, "save": True},
                {"name": "VOUT", "expr": "V(vout)", "plot": True, "save": True},
            ],
        },
    ]


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _write_analog_lib(project_dir: Path) -> None:
    """Sources, passives and generic transistors used by either starter."""
    analog_dir = project_dir / "libraries" / "analogLib"
    analog_dir.mkdir(parents=True, exist_ok=True)
    (analog_dir / "revoeda.lib").write_text("", encoding="utf-8")
    _write_json(analog_dir / "nmos" / "symbol.json", _nmos_symbol())
    _write_json(analog_dir / "pmos" / "symbol.json", _pmos_symbol())
    _write_json(analog_dir / "cap" / "symbol.json", _cap_symbol())
    _write_json(analog_dir / "res" / "symbol.json", _res_symbol())
    _write_json(analog_dir / "vdc" / "symbol.json", _vdc_symbol())
    _write_json(analog_dir / "vpulse" / "symbol.json", _vpulse_symbol())
    _write_json(analog_dir / "port" / "symbol.json", _port_symbol())
    _write_json(analog_dir / "gnd" / "symbol.json", _gnd_symbol())


def _write_ihp_starter(project_dir: Path, kit: Path, lib_json: Path,
                       conf_json: Path, logger) -> Path:
    """IHP SG13G2 inverter: schematic, symbol, layout and testbench."""
    demo_dir = project_dir / "libraries" / "ihp_demo"
    shutil.copytree(_IHP_STARTER_FILES / "ihp_demo", demo_dir, dirs_exist_ok=True)
    (demo_dir / "revoeda.lib").write_text("", encoding="utf-8")
    _write_json(
        lib_json,
        {
            "libdefs": {
                "sg13g2_pr": str(kit / "sg13g2_pr"),
                "analogLib": "libraries/analogLib",
                "ihp_demo": "libraries/ihp_demo",
            }
        },
    )
    (project_dir / ".env").write_text(
        f"REVOEDA_PDK_PATH={kit}\nREVOEDA_PLUGIN_PATH=plugins\n", encoding="utf-8")
    _write_json(
        conf_json,
        {
            "runPath": str(project_dir),
            "pdkPath": str(kit),
            "outputPrefixPath": str(project_dir / "testbenches"),
            "switchViewList": ["schematic", "veriloga", "spice", "spectre", "vacask", "symbol"],
            "stopViewList": ["symbol"],
            "windowGeometry": [40, 40, 1720, 980],
            "autosaveEnabled": True,
            "autosaveIntervalSec": 300,
            "openCellviews": [
                {"library": "ihp_demo", "cell": "inv", "view": "schematic"},
                {"library": "ihp_demo", "cell": "inv", "view": "layout"},
            ],
        },
    )
    logger.info(f"Initialized IHP SG13G2 inverter starter project at {project_dir}")
    return project_dir


def addNewStarterCells(project_dir: Path) -> list[str]:
    """Copy example cells added since the IHP starter project was written.

    Only whole cells that are missing are added; a cell that is already in the
    project is never touched, whatever it holds.
    """
    demo_dir = project_dir / "libraries" / "ihp_demo"
    if project_dir.name != IHP_STARTER_PROJECT_NAME or not demo_dir.is_dir():
        return []
    added = []
    for cell in sorted((_IHP_STARTER_FILES / "ihp_demo").iterdir()):
        if cell.is_dir() and not (demo_dir / cell.name).exists():
            shutil.copytree(cell, demo_dir / cell.name)
            added.append(cell.name)
    # symbols the analog library has gained since the project was written
    analog_dir = project_dir / "libraries" / "analogLib"
    if analog_dir.is_dir() and not (analog_dir / "port").exists():
        _write_json(analog_dir / "port" / "symbol.json", _port_symbol())
        added.append("port")
    if added:
        logging.getLogger("revoeda").info(
            f"Added new example cells to {project_dir.name}: {', '.join(added)}")
    return added


def ensureStarterProject(project_dir: Path, base_path: Path | None = None) -> Path:
    """Populate ``project_dir`` with the CMOS Inverter starter project if empty/uninitialized.

    Idempotent: if ``library.json`` or ``revoeda.conf`` already exists inside
    ``project_dir``, nothing is overwritten.
    """
    logger = logging.getLogger("revoeda")
    project_dir = project_dir.resolve()
    project_dir.mkdir(parents=True, exist_ok=True)

    lib_json = project_dir / "library.json"
    conf_json = project_dir / "revoeda.conf"
    if lib_json.exists() or conf_json.exists():
        addNewStarterCells(project_dir)
        return project_dir

    # 1. Primitive library: analogLib
    _write_analog_lib(project_dir)

    kit = bundledIhpKit(base_path)
    if kit is not None and project_dir.name == IHP_STARTER_PROJECT_NAME:
        return _write_ihp_starter(project_dir, kit, lib_json, conf_json, logger)

    # 2. Starter design library: cmos_demo
    demo_dir = project_dir / "libraries" / "cmos_demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    (demo_dir / "revoeda.lib").write_text("", encoding="utf-8")
    _write_json(demo_dir / "cmos_inverter" / "symbol.json", _cmos_inverter_symbol())
    _write_json(demo_dir / "cmos_inverter" / "schematic.json", _cmos_inverter_schematic())
    _write_json(demo_dir / "cmos_inverter" / "layout.json", _cmos_inverter_layout())
    _write_json(demo_dir / "tb_cmos_inverter" / "schematic.json", _tb_cmos_inverter_schematic())
    _write_json(demo_dir / "tb_cmos_inverter" / "revbench.json", _tb_cmos_inverter_revbench())

    # 3. Project library map
    _write_json(
        lib_json,
        {
            "libdefs": {
                "analogLib": "libraries/analogLib",
                "cmos_demo": "libraries/cmos_demo",
            }
        },
    )

    # 4. Initial session configuration opening Schematic & Layout side-by-side in the unified MDI cockpit
    pdk_str = str((base_path / "defaultPDK").resolve()) if base_path else "defaultPDK"
    _write_json(
        conf_json,
        {
            "runPath": str(project_dir),
            "pdkPath": pdk_str,
            "outputPrefixPath": str(project_dir / "testbenches"),
            "switchViewList": ["schematic", "veriloga", "spice", "spectre", "vacask", "symbol"],
            "stopViewList": ["symbol"],
            "windowGeometry": [40, 40, 1720, 980],
            "autosaveEnabled": True,
            "autosaveIntervalSec": 300,
            "openCellviews": [
                {
                    "library": "cmos_demo",
                    "cell": "cmos_inverter",
                    "view": "schematic",
                    "viewRect": [-40.0, -260.0, 520.0, 500.0],
                },
                {
                    "library": "cmos_demo",
                    "cell": "cmos_inverter",
                    "view": "layout",
                    "viewRect": [-800.0, -2700.0, 3600.0, 5400.0],
                },
            ],
        },
    )

    logger.info(f"Initialized CMOS Inverter starter project at {project_dir}")
    return project_dir
