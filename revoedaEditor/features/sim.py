# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Clean-room native Simulation & Analysis Environment (SAE) for RevoEDA.

Implements:
- ``revbench`` cellview persistence, creation, and opening (``viewTypes = ['revbench']``).
- ``SimMainWindow``: 2×2 interactive control center (Analyses, Outputs,
  Simulation Variables, Parametric Sweeps & PVT Corners) with ``.IC``/``.NODESET``
  convergence sets, temperature control, and hierarchical netlisting via
  ``xyceNetlist``, ``vacaskNetlist``, and ``spectreNetlist``.
- External simulator runner (Xyce, Ngspice, VACASK via ``QProcess``) PLUS a
  built-in pure-NumPy Modified Nodal Analysis (MNA) SPICE solver (DC OP, DC
  Sweep, AC Small-Signal, Transient with R/C/L/V/I/E/G/D/MOSFET + subcircuits)
  so portable standalone builds can simulate circuits immediately out of the box.
"""

from __future__ import annotations

import copy
import json
import os
import math
import re
import shutil
import time
import sys

import shiboken6
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMdiSubWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from quantiphy import Quantity

import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.common.shapes as shp
import revoedaEditor.backend.libBackEnd as libb
import revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.backend.bundledSimulators as bundled
from revoedaEditor.gui import iconButtons
from revoedaEditor.features import plot as revplot
from revoedaEditor.netlisting.spectreNetlist import spectreNetlist
from revoedaEditor.netlisting.vacaskNetlist import vacaskNetlist
from revoedaEditor.netlisting.xyceNetlist import xyceNetlist

viewTypes = ["revbench"]

FEATURE_NAME = "sim"
FEATURE_CONFIG: dict = {
    "plugin_name": "NativeSim",
    "plugin_version": "2.0.0",
    "plugin_api": 2,
    "min_app_version": "2.0.0",
    "license": "MPL-2.0",
    "license_required": False,
    "provides": ["sim"],
    "menu_items": [
        {
            "location": "menuBar",
            "menu": "Simulation",
            "action": "SimulationEnvironment",
            "text": "Simulation Environment...",
            "callback": "startRevoedasim",
            "shortcut": "Ctrl+Shift+R",
            "read_only_safe": True,
            "apply": ["schematicEditor"],
        },
    ],
}


# ---------------------------------------------------------------------------
# Engineering Number Parser & Revbench Persistence Schema
# ---------------------------------------------------------------------------

_SI_SUFFIX: dict[str, float] = {
    "t": 1e12,
    "g": 1e9,
    "meg": 1e6,
    "x": 1e6,
    "k": 1e3,
    "m": 1e-3,
    "u": 1e-6,
    "n": 1e-9,
    "p": 1e-12,
    "f": 1e-15,
    "a": 1e-18,
}


def parseSpiceValue(raw: Any, params: dict[str, float] | None = None) -> float:
    """Evaluate a SPICE numeric token, SI suffix, or ``{param}`` expression."""
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip().strip("{}")
    if not text:
        return 0.0
    env = dict(params or {})
    if text in env:
        return float(env[text])
    if text.lower() in env:
        return float(env[text.lower()])

    try:
        return float(Quantity(text))
    except Exception:
        pass

    m = re.match(r"^([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)([A-Za-z]*)$", text)
    if m:
        base = float(m.group(1))
        suf = m.group(2).lower()
        if not suf:
            return base
        if suf.startswith("meg"):
            return base * 1e6
        if suf[0] in _SI_SUFFIX:
            return base * _SI_SUFFIX[suf[0]]
        return base

    # Safe arithmetic expression with parameter substitution
    def _subId(match: re.Match) -> str:
        tok = match.group(0)
        if tok in env:
            return repr(float(env[tok]))
        if tok.lower() in env:
            return repr(float(env[tok.lower()]))
        return tok

    expr = re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*\b", _subId, text)
    return float(
        eval(  # noqa: S307
            expr,
            {"__builtins__": {}, "sin": math.sin, "cos": math.cos,
             "sqrt": math.sqrt, "exp": math.exp, "pi": math.pi},
            {},
        )
    )


def parseSweepSpec(spec: str, params: dict[str, float] | None = None) -> list[float]:
    """Expand ``start:stop:step`` or comma-separated sweep values."""
    text = spec.strip()
    if not text:
        return []
    if ":" in text:
        parts = [p.strip() for p in text.split(":")]
        if len(parts) >= 3:
            start = parseSpiceValue(parts[0], params)
            stop = parseSpiceValue(parts[1], params)
            step = parseSpiceValue(parts[2], params)
            if abs(step) < 1e-30:
                return [start]
            count = max(1, int(round(abs(stop - start) / abs(step))) + 1)
            signedStep = abs(step) if stop >= start else -abs(step)
            return [start + k * signedStep for k in range(count)]
    return [parseSpiceValue(tok, params) for tok in re.split(r"[,\s]+", text) if tok]


def defaultRevbenchData(libName: str = "", cellName: str = "",
                        viewName: str = "schematic") -> list[dict]:
    """Canonical JSON array format for a ``revbench`` cellview."""
    return [
        {"viewType": "revbench", "version": "2.0"},
        {
            "design": {"lib": libName, "cell": cellName, "view": viewName},
            "simulator": "Auto",
            "simulatorBin": "",
            "temperature": 27.0,
            "tempUnit": "C",
            "includePaths": [],
            "modelLibraries": [],
            "icSet": {},
            "nodeset": {},
            "options": {"reltol": "1e-4", "abstol": "1e-12", "vntol": "1e-6"},
            "pvt": {"corners": ["TT"], "temps": [27.0]},
            # the analyses are chosen from the schematic's sources at each
            # run, until the user chooses their own
            "autoAnalyses": True,
            "variables": [],
            "sweeps": [],
            "analyses": [
                {
                    "type": "tran",
                    "enabled": True,
                    "params": {"tstep": "1n", "tstop": "100n", "tstart": "0", "uic": False},
                }
            ],
            "outputs": [],
        },
    ]


# ---------------------------------------------------------------------------
# Built-In Pure-NumPy Modified Nodal Analysis (MNA) SPICE Engine
# ---------------------------------------------------------------------------


LIVE_DELAY_MS = 500  # after the last edit, before the operating point is solved again
_ANALYSIS_CARDS = (".TRAN", ".AC", ".DC", ".OP", ".SP", ".NOISE", ".HB", ".PRINT", ".PZ", ".TF")


def operatingPointOnly(deck: str) -> str:
    """``deck`` with its analyses taken out and the operating point asked for."""
    kept = []
    for line in deck.splitlines():
        word = line.strip().split(None, 1)[0].upper() if line.strip() else ""
        if word in _ANALYSIS_CARDS or word == ".END":
            continue
        kept.append(line)
    return "\n".join(kept + [".OP", ".END"]) + "\n"


def deckPath(path) -> str:
    """A file path as a simulation deck carries it: forward slashes on every system.

    SPICE readers take a backslash as the start of an escape or a line
    continuation, so a Windows path written as it stands names no file.
    """
    return str(path).replace("\\", "/")


_DECK_FILE = re.compile(
    r'''^\s*(?:\.lib|\.include|\.inc|pre_osdi)\s+(?:"([^"]+)"|'([^']+)'|(\S+))''',
    re.IGNORECASE | re.MULTILINE)


def missingDeckFiles(deck: str) -> list[str]:
    """The files a deck names by full path that are not on this machine."""
    missing = []
    for found in _DECK_FILE.finditer(deck):
        name = next(group for group in found.groups() if group)
        if Path(name).is_absolute() and not Path(name).is_file() and name not in missing:
            missing.append(name)
    return missing


@dataclass
class _SpiceElem:
    kind: str
    name: str
    nodes: list[str]
    value: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)


class BuiltinSpiceEngine:
    """Self-contained MNA circuit solver for portable out-of-the-box simulation.

    Supports R, C, L, V (DC / AC / PULSE / SIN), I, E (VCVS), G (VCCS),
    D (Shockley diode), M (Level-1 NMOS/PMOS), ``.PARAM``, and ``.SUBCKT``
    expansion across DC OP, DC Sweep, AC Small-Signal, and Transient analyses.
    """

    def __init__(self, netlistText: str, extraParams: dict[str, float] | None = None):
        self.params: dict[str, float] = {
            k.lower(): float(v) for k, v in (extraParams or {}).items()
        }
        self.models: dict[str, tuple[str, dict[str, float]]] = {}
        self.icMap: dict[str, float] = {}
        self.elements = self._parseNetlist(netlistText)

    def _parseNetlist(self, text: str) -> list[_SpiceElem]:
        # Join '+' continuation lines
        logicalLines: list[str] = []
        for raw in text.splitlines():
            s = raw.strip()
            if not s or s.startswith("*") or s.startswith("//"):
                continue
            if ";" in s:
                s = s.split(";", 1)[0].strip()
            if s.startswith("+") and logicalLines:
                logicalLines[-1] += " " + s[1:].strip()
            else:
                logicalLines.append(s)

        subckts: dict[str, tuple[list[str], list[str]]] = {}
        topLines: list[str] = []
        curSub: tuple[str, list[str], list[str]] | None = None

        for ln in logicalLines:
            low = ln.lower()
            if low.startswith(".subckt "):
                toks = ln.split()
                sname = toks[1].lower()
                ports = [t for t in toks[2:] if "=" not in t]
                curSub = (sname, ports, [])
                continue
            if low.startswith(".ends"):
                if curSub is not None:
                    subckts[curSub[0]] = (curSub[1], curSub[2])
                    curSub = None
                continue
            if curSub is not None:
                curSub[2].append(ln)
            else:
                topLines.append(ln)

        # First pass: .param, .model, .ic, .nodeset
        bodyLines: list[str] = []
        for ln in topLines:
            low = ln.lower()
            if low.startswith(".param"):
                for m in re.finditer(r"(\w+)\s*=\s*([^\s]+)", ln[6:]):
                    self.params[m.group(1).lower()] = parseSpiceValue(
                        m.group(2), self.params
                    )
            elif low.startswith(".model"):
                m = re.match(r"^\.model\s+(\S+)\s+(\w+)\s*\(?(.*?)\)?$", ln, re.I)
                if m:
                    mname = m.group(1).lower()
                    mtype = m.group(2).lower()
                    mparams: dict[str, float] = {}
                    for pm in re.finditer(r"(\w+)\s*=\s*([^\s,)]+)", m.group(3)):
                        mparams[pm.group(1).lower()] = parseSpiceValue(
                            pm.group(2), self.params
                        )
                    self.models[mname] = (mtype, mparams)
            elif low.startswith((".ic", ".nodeset")):
                for m in re.finditer(r"v\(\s*([^)]+)\s*\)\s*=\s*([^\s]+)", ln, re.I):
                    self.icMap[m.group(1).strip()] = parseSpiceValue(
                        m.group(2), self.params
                    )
            elif low.startswith("."):
                continue
            else:
                bodyLines.append(ln)

        return self._expandElements(bodyLines, subckts, prefix="", nodeMap={}, depth=0)

    def _expandElements(self, lines: list[str], subckts: dict, prefix: str,
                        nodeMap: dict[str, str], depth: int) -> list[_SpiceElem]:
        if depth > 8:
            return []
        out: list[_SpiceElem] = []

        def mapNode(n: str) -> str:
            if n in ("0", "gnd", "gnd!", "GND"):
                return "0"
            if n in nodeMap:
                return nodeMap[n]
            if n.endswith("!"):
                return n
            return f"{prefix}{n}" if prefix else n

        for ln in lines:
            toks = ln.split()
            if len(toks) < 3:
                continue
            head = toks[0]
            lead = head[0].upper()
            ename = f"{prefix}{head}"

            if lead == "X" and subckts:
                # Find subckt name (last non-kv token)
                nonKv = [t for t in toks[1:] if "=" not in t]
                if len(nonKv) >= 2:
                    subName = nonKv[-1].lower()
                    extNodes = [mapNode(t) for t in nonKv[:-1]]
                    if subName in subckts:
                        ports, subBody = subckts[subName]
                        subMap = {
                            ports[i]: extNodes[i]
                            for i in range(min(len(ports), len(extNodes)))
                        }
                        out.extend(
                            self._expandElements(
                                subBody, subckts, f"{ename}.", subMap, depth + 1
                            )
                        )
                        continue

            if lead in ("R", "C", "L"):
                n1, n2 = mapNode(toks[1]), mapNode(toks[2])
                valTok = next(
                    (t.split("=", 1)[1] for t in toks[3:] if t.lower().startswith((lead.lower() + "=", "val="))),
                    toks[3] if len(toks) > 3 and "=" not in toks[3] else "1k",
                )
                val = parseSpiceValue(valTok, self.params)
                out.append(_SpiceElem(lead, ename, [n1, n2], val))
            elif lead in ("V", "I"):
                n1, n2 = mapNode(toks[1]), mapNode(toks[2])
                rest = " ".join(toks[3:])
                extra = self._parseSourceSpec(rest)
                out.append(_SpiceElem(lead, ename, [n1, n2], extra["dc"], extra))
            elif lead in ("E", "G") and len(toks) >= 6:
                nodes = [mapNode(toks[k]) for k in range(1, 5)]
                gain = parseSpiceValue(toks[5], self.params)
                out.append(_SpiceElem(lead, ename, nodes, gain))
            elif lead == "D" and len(toks) >= 4:
                n1, n2 = mapNode(toks[1]), mapNode(toks[2])
                mname = toks[3].lower()
                _, mp = self.models.get(mname, ("d", {}))
                out.append(_SpiceElem("D", ename, [n1, n2], 1.0, dict(mp)))
            elif lead == "M" and len(toks) >= 6:
                nodes = [mapNode(toks[k]) for k in range(1, 5)]
                mname = toks[5].lower()
                mtype, mp = self.models.get(
                    mname,
                    ("pmos" if "p" in mname else "nmos", {}),
                )
                kv: dict[str, Any] = dict(mp)
                kv["type"] = "pmos" if mtype.startswith("p") else "nmos"
                for tok in toks[6:]:
                    if "=" in tok:
                        k, v = tok.split("=", 1)
                        kv[k.lower()] = parseSpiceValue(v, self.params)
                out.append(_SpiceElem("M", ename, nodes, 0.0, kv))
        return out

    def _parseSourceSpec(self, spec: str) -> dict[str, Any]:
        info: dict[str, Any] = {"dc": 0.0, "ac_mag": 0.0, "ac_phase": 0.0, "wave": None}
        mAc = re.search(
            r"\bac\s+([+-]?\S+)(?:\s+([+-]?\S+))?", spec, flags=re.IGNORECASE
        )
        if mAc:
            info["ac_mag"] = parseSpiceValue(mAc.group(1), self.params)
            if mAc.group(2) and not mAc.group(2).lower().startswith(("sin", "pulse", "dc")):
                try:
                    info["ac_phase"] = parseSpiceValue(mAc.group(2), self.params)
                except Exception:
                    pass

        mPulse = re.search(r"pulse\s*\(([^)]+)\)", spec, flags=re.IGNORECASE)
        mSin = re.search(r"sin\s*\(([^)]+)\)", spec, flags=re.IGNORECASE)
        if mPulse:
            vals = [
                parseSpiceValue(x, self.params)
                for x in re.split(r"[,\s]+", mPulse.group(1).strip())
                if x
            ]
            while len(vals) < 7:
                vals.append(0.0)
            info["wave"] = ("pulse", vals[:7])
            info["dc"] = vals[0]
        elif mSin:
            vals = [
                parseSpiceValue(x, self.params)
                for x in re.split(r"[,\s]+", mSin.group(1).strip())
                if x
            ]
            while len(vals) < 3:
                vals.append(0.0)
            info["wave"] = ("sin", vals)
            info["dc"] = vals[0]

        mDc = re.search(r"\bdc\s+([+-]?[0-9.eE+-]+[A-Za-z]*)", spec, flags=re.IGNORECASE)
        if mDc:
            info["dc"] = parseSpiceValue(mDc.group(1), self.params)
        elif info["wave"] is None:
            stripped = re.sub(r"\bac\b.*", "", spec, flags=re.IGNORECASE).strip()
            if stripped:
                firstTok = stripped.split()[0]
                try:
                    info["dc"] = parseSpiceValue(firstTok, self.params)
                except Exception:
                    pass
        return info

    @staticmethod
    def _evalWave(elem: _SpiceElem, t: float, overrideDc: float | None = None) -> float:
        if overrideDc is not None:
            return overrideDc
        wv = elem.extra.get("wave")
        if wv is None:
            return elem.value
        kind, vals = wv
        if kind == "sin":
            vo, va, freq = vals[0], vals[1], vals[2]
            td = vals[3] if len(vals) > 3 else 0.0
            if t <= td:
                return vo
            return vo + va * math.sin(2.0 * math.pi * freq * (t - td))
        if kind == "pulse":
            v1, v2, td, tr, tf, pw, per = vals
            if t < td:
                return v1
            tau = t - td
            if per > 0:
                tau = math.fmod(tau, per)
            tr = max(tr, 1e-15)
            tf = max(tf, 1e-15)
            if tau < tr:
                return v1 + (v2 - v1) * (tau / tr)
            if tau < tr + pw:
                return v2
            if tau < tr + pw + tf:
                return v2 + (v1 - v2) * ((tau - tr - pw) / tf)
            return v1
        return elem.value

    def _topology(self) -> tuple[list[str], dict[str, int], list[_SpiceElem]]:
        nodeSet: set[str] = set()
        vbranches: list[_SpiceElem] = []
        for el in self.elements:
            for nd in el.nodes:
                if nd != "0":
                    nodeSet.add(nd)
            if el.kind in ("V", "E", "L"):
                vbranches.append(el)
        nodes = sorted(nodeSet)
        nodeIdx = {n: i for i, n in enumerate(nodes)}
        return nodes, nodeIdx, vbranches

    def _stampNonlinear(self, G: np.ndarray, rhs: np.ndarray, xVec: np.ndarray,
                        nodeIdx: dict[str, int], tempK: float = 300.15) -> None:
        vt = 8.617333262e-5 * max(tempK, 1.0)

        def vAt(nd: str) -> float:
            return 0.0 if nd == "0" else float(xVec[nodeIdx[nd]])

        def addG(nA: str, nB: str, g: float) -> None:
            if nA != "0":
                iA = nodeIdx[nA]
                G[iA, iA] += g
                if nB != "0":
                    G[iA, nodeIdx[nB]] -= g
            if nB != "0":
                iB = nodeIdx[nB]
                G[iB, iB] += g
                if nA != "0":
                    G[iB, nodeIdx[nA]] -= g

        def addI(nPos: str, nNeg: str, cur: float) -> None:
            # Current flowing from nPos -> nNeg
            if nPos != "0":
                rhs[nodeIdx[nPos]] -= cur
            if nNeg != "0":
                rhs[nodeIdx[nNeg]] += cur

        for el in self.elements:
            if el.kind == "D":
                nA, nK = el.nodes
                vd = max(-5.0, min(0.95, vAt(nA) - vAt(nK)))
                isSat = float(el.extra.get("is", 1e-14))
                nIdeality = max(0.5, float(el.extra.get("n", 1.0)))
                nvt = nIdeality * vt
                expTerm = math.exp(vd / nvt)
                idCur = isSat * (expTerm - 1.0)
                gd = max(1e-12, isSat * expTerm / nvt)
                ieq = idCur - gd * vd
                addG(nA, nK, gd)
                addI(nA, nK, ieq)
            elif el.kind == "M":
                nD, nG, nS, _nB = el.nodes
                isPmos = el.extra.get("type") == "pmos"
                w = float(el.extra.get("w", 2e-6))
                length = max(1e-9, float(el.extra.get("l", 180e-9)))
                mMult = float(el.extra.get("m", el.extra.get("nf", 1.0)))
                kp = float(el.extra.get("kp", 90e-6 if isPmos else 220e-6))
                vtoDefault = -0.42 if isPmos else 0.42
                vto = float(el.extra.get("vto", el.extra.get("vth0", vtoDefault)))
                lam = float(el.extra.get("lambda", 0.05))
                beta = kp * (w / length) * max(1.0, mMult)

                vd = vAt(nD)
                vg = vAt(nG)
                vs = vAt(nS)
                if not isPmos:
                    swapped = vd < vs
                    dNode, sNode = (nS, nD) if swapped else (nD, nS)
                    vgs = vg - (vd if swapped else vs)
                    vds = abs(vd - vs)
                    vov = vgs - abs(vto)
                    if vov <= 0.0:
                        idCur, gm, gds = 0.0, 0.0, 1e-12
                    elif vds < vov:
                        idCur = beta * (vov * vds - 0.5 * vds * vds) * (1.0 + lam * vds)
                        gm = beta * vds * (1.0 + lam * vds)
                        gds = max(1e-12, beta * (vov - vds) + beta * lam * (vov * vds - 0.5 * vds * vds))
                    else:
                        idCur = 0.5 * beta * vov * vov * (1.0 + lam * vds)
                        gm = beta * vov * (1.0 + lam * vds)
                        gds = max(1e-12, 0.5 * beta * vov * vov * lam)
                    ieq = idCur - gm * vgs - gds * vds
                    addG(dNode, sNode, gds)
                    # VCCS gm * (V(nG) - V(sNode)) from dNode -> sNode
                    if dNode != "0":
                        if nG != "0":
                            G[nodeIdx[dNode], nodeIdx[nG]] += gm
                        if sNode != "0":
                            G[nodeIdx[dNode], nodeIdx[sNode]] -= gm
                    if sNode != "0":
                        if nG != "0":
                            G[nodeIdx[sNode], nodeIdx[nG]] -= gm
                        if sNode != "0":
                            G[nodeIdx[sNode], nodeIdx[sNode]] += gm
                    addI(dNode, sNode, ieq)
                else:
                    swapped = vs < vd
                    sNode, dNode = (nD, nS) if swapped else (nS, nD)
                    vsg = (vd if swapped else vs) - vg
                    vsd = abs(vs - vd)
                    vov = vsg - abs(vto)
                    if vov <= 0.0:
                        idCur, gm, gds = 0.0, 0.0, 1e-12
                    elif vsd < vov:
                        idCur = beta * (vov * vsd - 0.5 * vsd * vsd) * (1.0 + lam * vsd)
                        gm = beta * vsd * (1.0 + lam * vsd)
                        gds = max(1e-12, beta * (vov - vsd))
                    else:
                        idCur = 0.5 * beta * vov * vov * (1.0 + lam * vsd)
                        gm = beta * vov * (1.0 + lam * vsd)
                        gds = max(1e-12, 0.5 * beta * vov * vov * lam)
                    ieq = idCur - gm * vsg - gds * vsd
                    addG(sNode, dNode, gds)
                    if sNode != "0":
                        G[nodeIdx[sNode], nodeIdx[sNode]] += gm
                        if nG != "0":
                            G[nodeIdx[sNode], nodeIdx[nG]] -= gm
                    if dNode != "0":
                        G[nodeIdx[dNode], nodeIdx[sNode]] -= gm
                        if nG != "0":
                            G[nodeIdx[dNode], nodeIdx[nG]] += gm
                    addI(sNode, dNode, ieq)

    def solveDcPoint(self, t: float = 0.0,
                     sourceOverrides: dict[str, float] | None = None,
                     tempC: float = 27.0) -> tuple[list[str], list[_SpiceElem], np.ndarray]:
        nodes, nodeIdx, vbranches = self._topology()
        nN = len(nodes)
        nB = len(vbranches)
        dim = nN + nB
        if dim == 0:
            return nodes, vbranches, np.zeros(0)

        xVec = np.zeros(dim, dtype=float)
        for nd, icVal in self.icMap.items():
            if nd in nodeIdx:
                xVec[nodeIdx[nd]] = icVal

        overrides = {k.lower(): v for k, v in (sourceOverrides or {}).items()}
        tempK = tempC + 273.15

        for _it in range(60):
            G = np.zeros((dim, dim), dtype=float)
            rhs = np.zeros(dim, dtype=float)
            for i in range(nN):
                G[i, i] += 1e-12  # Gmin stabilization

            for el in self.elements:
                if el.kind == "R":
                    g = 1.0 / max(1e-6, abs(el.value))
                    n1, n2 = el.nodes
                    if n1 != "0":
                        G[nodeIdx[n1], nodeIdx[n1]] += g
                        if n2 != "0":
                            G[nodeIdx[n1], nodeIdx[n2]] -= g
                    if n2 != "0":
                        G[nodeIdx[n2], nodeIdx[n2]] += g
                        if n1 != "0":
                            G[nodeIdx[n2], nodeIdx[n1]] -= g
                elif el.kind == "I":
                    ov = overrides.get(el.name.lower())
                    cur = self._evalWave(el, t, ov)
                    n1, n2 = el.nodes
                    if n1 != "0":
                        rhs[nodeIdx[n1]] -= cur
                    if n2 != "0":
                        rhs[nodeIdx[n2]] += cur
                elif el.kind == "G":
                    npOut, nmOut, npCtrl, nmCtrl = el.nodes
                    gm = el.value
                    if npOut != "0":
                        if npCtrl != "0":
                            G[nodeIdx[npOut], nodeIdx[npCtrl]] += gm
                        if nmCtrl != "0":
                            G[nodeIdx[npOut], nodeIdx[nmCtrl]] -= gm
                    if nmOut != "0":
                        if npCtrl != "0":
                            G[nodeIdx[nmOut], nodeIdx[npCtrl]] -= gm
                        if nmCtrl != "0":
                            G[nodeIdx[nmOut], nodeIdx[nmCtrl]] += gm

            for bIdx, br in enumerate(vbranches):
                row = nN + bIdx
                n1, n2 = br.nodes[0], br.nodes[1]
                if n1 != "0":
                    G[nodeIdx[n1], row] += 1.0
                    G[row, nodeIdx[n1]] += 1.0
                if n2 != "0":
                    G[nodeIdx[n2], row] -= 1.0
                    G[row, nodeIdx[n2]] -= 1.0
                if br.kind == "V":
                    ov = overrides.get(br.name.lower())
                    rhs[row] = self._evalWave(br, t, ov)
                elif br.kind == "L":
                    # DC inductor is a low-resistance short
                    G[row, row] -= 1e-6
                elif br.kind == "E":
                    npCtrl, nmCtrl = br.nodes[2], br.nodes[3]
                    if npCtrl != "0":
                        G[row, nodeIdx[npCtrl]] -= br.value
                    if nmCtrl != "0":
                        G[row, nodeIdx[nmCtrl]] += br.value

            self._stampNonlinear(G, rhs, xVec, nodeIdx, tempK=tempK)
            try:
                xNext = np.linalg.solve(G, rhs)
            except np.linalg.LinAlgError:
                xNext, *_ = np.linalg.lstsq(G, rhs, rcond=None)
            if np.max(np.abs(xNext - xVec)) < 1e-8:
                xVec = xNext
                break
            xVec = 0.35 * xVec + 0.65 * xNext

        return nodes, vbranches, xVec

    def runTransient(self, tstep: float, tstop: float,
                     tempC: float = 27.0, uic: bool = False) -> revplot.SimulationDataset:
        nodes, vbranches, x0 = self.solveDcPoint(t=0.0, tempC=tempC)
        nodeIdx = {n: i for i, n in enumerate(nodes)}
        nN = len(nodes)
        nB = len(vbranches)
        dim = nN + nB
        if uic:
            x0 = np.zeros(dim, dtype=float)
            for nd, icVal in self.icMap.items():
                if nd in nodeIdx:
                    x0[nodeIdx[nd]] = icVal

        dt = max(min(tstep, tstop / 40.0), tstop / 4000.0)
        times = np.arange(0.0, tstop + 0.5 * dt, dt)
        hist = np.zeros((len(times), dim), dtype=float)
        if dim > 0:
            hist[0] = x0

        xPrev = x0.copy()
        tempK = tempC + 273.15
        brMap = {id(br): (nN + idx) for idx, br in enumerate(vbranches)}

        for stepIdx in range(1, len(times)):
            tNow = float(times[stepIdx])
            xGuess = xPrev.copy()
            for _it in range(25):
                G = np.zeros((dim, dim), dtype=float)
                rhs = np.zeros(dim, dtype=float)
                for i in range(nN):
                    G[i, i] += 1e-12

                for el in self.elements:
                    if el.kind == "R":
                        g = 1.0 / max(1e-6, abs(el.value))
                        n1, n2 = el.nodes
                        if n1 != "0":
                            G[nodeIdx[n1], nodeIdx[n1]] += g
                            if n2 != "0":
                                G[nodeIdx[n1], nodeIdx[n2]] -= g
                        if n2 != "0":
                            G[nodeIdx[n2], nodeIdx[n2]] += g
                            if n1 != "0":
                                G[nodeIdx[n2], nodeIdx[n1]] -= g
                    elif el.kind == "C":
                        gc = max(0.0, el.value) / dt
                        n1, n2 = el.nodes
                        v1Prev = 0.0 if n1 == "0" else xPrev[nodeIdx[n1]]
                        v2Prev = 0.0 if n2 == "0" else xPrev[nodeIdx[n2]]
                        ieq = gc * (v1Prev - v2Prev)
                        if n1 != "0":
                            G[nodeIdx[n1], nodeIdx[n1]] += gc
                            rhs[nodeIdx[n1]] += ieq
                            if n2 != "0":
                                G[nodeIdx[n1], nodeIdx[n2]] -= gc
                        if n2 != "0":
                            G[nodeIdx[n2], nodeIdx[n2]] += gc
                            rhs[nodeIdx[n2]] -= ieq
                            if n1 != "0":
                                G[nodeIdx[n2], nodeIdx[n1]] -= gc
                    elif el.kind == "I":
                        cur = self._evalWave(el, tNow)
                        n1, n2 = el.nodes
                        if n1 != "0":
                            rhs[nodeIdx[n1]] -= cur
                        if n2 != "0":
                            rhs[nodeIdx[n2]] += cur
                    elif el.kind == "G":
                        npOut, nmOut, npCtrl, nmCtrl = el.nodes
                        gm = el.value
                        if npOut != "0":
                            if npCtrl != "0":
                                G[nodeIdx[npOut], nodeIdx[npCtrl]] += gm
                            if nmCtrl != "0":
                                G[nodeIdx[npOut], nodeIdx[nmCtrl]] -= gm
                        if nmOut != "0":
                            if npCtrl != "0":
                                G[nodeIdx[nmOut], nodeIdx[npCtrl]] -= gm
                            if nmCtrl != "0":
                                G[nodeIdx[nmOut], nodeIdx[nmCtrl]] += gm

                for br in vbranches:
                    row = brMap[id(br)]
                    n1, n2 = br.nodes[0], br.nodes[1]
                    if n1 != "0":
                        G[nodeIdx[n1], row] += 1.0
                        G[row, nodeIdx[n1]] += 1.0
                    if n2 != "0":
                        G[nodeIdx[n2], row] -= 1.0
                        G[row, nodeIdx[n2]] -= 1.0
                    if br.kind == "V":
                        rhs[row] = self._evalWave(br, tNow)
                    elif br.kind == "L":
                        rEq = max(1e-15, br.value) / dt
                        G[row, row] -= rEq
                        rhs[row] -= rEq * xPrev[row]
                    elif br.kind == "E":
                        npCtrl, nmCtrl = br.nodes[2], br.nodes[3]
                        if npCtrl != "0":
                            G[row, nodeIdx[npCtrl]] -= br.value
                        if nmCtrl != "0":
                            G[row, nodeIdx[nmCtrl]] += br.value

                self._stampNonlinear(G, rhs, xGuess, nodeIdx, tempK=tempK)
                try:
                    xNext = np.linalg.solve(G, rhs)
                except np.linalg.LinAlgError:
                    xNext, *_ = np.linalg.lstsq(G, rhs, rcond=None)
                if np.max(np.abs(xNext - xGuess)) < 1e-7:
                    xGuess = xNext
                    break
                xGuess = xNext

            hist[stepIdx] = xGuess
            xPrev = xGuess

        vectors: dict[str, np.ndarray] = {"time": times}
        dcVoltages: dict[str, float] = {}
        dcCurrents: dict[str, float] = {}
        for idx, nd in enumerate(nodes):
            vectors[f"V({nd})"] = hist[:, idx]
            dcVoltages[nd] = float(x0[idx])
        for bIdx, br in enumerate(vbranches):
            vectors[f"I({br.name})"] = hist[:, nN + bIdx]
            dcCurrents[f"I({br.name})"] = float(x0[nN + bIdx])

        return revplot.SimulationDataset(
            title="Transient Simulation",
            plotName="Transient Analysis",
            isComplex=False,
            runs=[revplot.SweepRun(indepName="time", indepUnit="s", vectors=vectors)],
            dcOpVoltages=dcVoltages,
            dcOpCurrents=dcCurrents,
        )

    def runAc(self, sweepType: str, pts: int, fstart: float,
              fstop: float, tempC: float = 27.0) -> revplot.SimulationDataset:
        nodes, vbranches, xDc = self.solveDcPoint(t=0.0, tempC=tempC)
        nodeIdx = {n: i for i, n in enumerate(nodes)}
        nN = len(nodes)
        nB = len(vbranches)
        dim = nN + nB

        st = sweepType.lower()
        if st.startswith("dec"):
            decades = max(0.1, math.log10(max(fstop, fstart * 1.01) / max(fstart, 1e-3)))
            totalPts = max(8, int(round(pts * decades)) + 1)
            freqs = np.logspace(math.log10(max(fstart, 1e-3)), math.log10(max(fstop, 1.0)), totalPts)
        elif st.startswith("oct"):
            octaves = max(0.1, math.log2(max(fstop, fstart * 1.01) / max(fstart, 1e-3)))
            totalPts = max(8, int(round(pts * octaves)) + 1)
            freqs = np.logspace(math.log10(max(fstart, 1e-3)), math.log10(max(fstop, 1.0)), totalPts)
        else:
            freqs = np.linspace(fstart, fstop, max(4, int(pts)))

        # Build DC linearized Jacobian G0
        G0 = np.zeros((dim, dim), dtype=float)
        dummyRhs = np.zeros(dim, dtype=float)
        for i in range(nN):
            G0[i, i] += 1e-12
        for el in self.elements:
            if el.kind == "R":
                g = 1.0 / max(1e-6, abs(el.value))
                n1, n2 = el.nodes
                if n1 != "0":
                    G0[nodeIdx[n1], nodeIdx[n1]] += g
                    if n2 != "0":
                        G0[nodeIdx[n1], nodeIdx[n2]] -= g
                if n2 != "0":
                    G0[nodeIdx[n2], nodeIdx[n2]] += g
                    if n1 != "0":
                        G0[nodeIdx[n2], nodeIdx[n1]] -= g
            elif el.kind == "G":
                npOut, nmOut, npCtrl, nmCtrl = el.nodes
                gm = el.value
                if npOut != "0":
                    if npCtrl != "0":
                        G0[nodeIdx[npOut], nodeIdx[npCtrl]] += gm
                    if nmCtrl != "0":
                        G0[nodeIdx[npOut], nodeIdx[nmCtrl]] -= gm
                if nmOut != "0":
                    if npCtrl != "0":
                        G0[nodeIdx[nmOut], nodeIdx[npCtrl]] -= gm
                    if nmCtrl != "0":
                        G0[nodeIdx[nmOut], nodeIdx[nmCtrl]] += gm
        if dim > 0:
            self._stampNonlinear(G0, dummyRhs, xDc, nodeIdx, tempK=tempC + 273.15)

        acRhs = np.zeros(dim, dtype=complex)
        for el in self.elements:
            if el.kind == "I" and el.extra.get("ac_mag", 0.0) != 0.0:
                ph = math.radians(float(el.extra.get("ac_phase", 0.0)))
                cur = float(el.extra["ac_mag"]) * np.exp(1j * ph)
                n1, n2 = el.nodes
                if n1 != "0":
                    acRhs[nodeIdx[n1]] -= cur
                if n2 != "0":
                    acRhs[nodeIdx[n2]] += cur

        for bIdx, br in enumerate(vbranches):
            row = nN + bIdx
            n1, n2 = br.nodes[0], br.nodes[1]
            if n1 != "0":
                G0[nodeIdx[n1], row] += 1.0
                G0[row, nodeIdx[n1]] += 1.0
            if n2 != "0":
                G0[nodeIdx[n2], row] -= 1.0
                G0[row, nodeIdx[n2]] -= 1.0
            if br.kind == "V":
                ph = math.radians(float(br.extra.get("ac_phase", 0.0)))
                acRhs[row] = float(br.extra.get("ac_mag", 0.0)) * np.exp(1j * ph)
            elif br.kind == "E":
                npCtrl, nmCtrl = br.nodes[2], br.nodes[3]
                if npCtrl != "0":
                    G0[row, nodeIdx[npCtrl]] -= br.value
                if nmCtrl != "0":
                    G0[row, nodeIdx[nmCtrl]] += br.value

        Cmat = np.zeros((dim, dim), dtype=float)
        for el in self.elements:
            if el.kind == "C":
                cVal = max(0.0, el.value)
                n1, n2 = el.nodes
                if n1 != "0":
                    Cmat[nodeIdx[n1], nodeIdx[n1]] += cVal
                    if n2 != "0":
                        Cmat[nodeIdx[n1], nodeIdx[n2]] -= cVal
                if n2 != "0":
                    Cmat[nodeIdx[n2], nodeIdx[n2]] += cVal
                    if n1 != "0":
                        Cmat[nodeIdx[n2], nodeIdx[n1]] -= cVal
        for bIdx, br in enumerate(vbranches):
            if br.kind == "L":
                Cmat[nN + bIdx, nN + bIdx] -= max(0.0, br.value)

        resp = np.zeros((len(freqs), dim), dtype=complex)
        if dim > 0:
            for fIdx, fHz in enumerate(freqs):
                Y = G0.astype(complex) + (1j * 2.0 * math.pi * float(fHz)) * Cmat
                try:
                    resp[fIdx] = np.linalg.solve(Y, acRhs)
                except np.linalg.LinAlgError:
                    resp[fIdx], *_ = np.linalg.lstsq(Y, acRhs, rcond=None)

        vectors: dict[str, np.ndarray] = {"frequency": freqs}
        dcVoltages = {nd: float(xDc[i]) for i, nd in enumerate(nodes)}
        for idx, nd in enumerate(nodes):
            vectors[f"V({nd})"] = resp[:, idx]
        for bIdx, br in enumerate(vbranches):
            vectors[f"I({br.name})"] = resp[:, nN + bIdx]

        return revplot.SimulationDataset(
            title="AC Frequency Response",
            plotName="AC Analysis",
            isComplex=True,
            runs=[revplot.SweepRun(indepName="frequency", indepUnit="Hz", vectors=vectors)],
            dcOpVoltages=dcVoltages,
        )

    def runDcSweep(self, srcName: str, start: float, stop: float,
                   step: float, tempC: float = 27.0) -> revplot.SimulationDataset:
        pts = parseSweepSpec(f"{start}:{stop}:{step}", self.params)
        if not pts:
            pts = [0.0]
        nodes, vbranches, xOp = self.solveDcPoint(t=0.0, tempC=tempC)
        nN = len(nodes)
        dim = len(xOp)
        hist = np.zeros((len(pts), dim), dtype=float)
        for idx, val in enumerate(pts):
            if srcName.lower() in self.params:
                self.params[srcName.lower()] = val
            _, _, xSol = self.solveDcPoint(
                t=0.0, sourceOverrides={srcName: val}, tempC=tempC
            )
            if len(xSol) == dim:
                hist[idx] = xSol

        indep = srcName or "sweep"
        vectors: dict[str, np.ndarray] = {indep: np.asarray(pts, dtype=float)}
        dcVoltages = {nd: float(xOp[i]) for i, nd in enumerate(nodes)}
        for i, nd in enumerate(nodes):
            vectors[f"V({nd})"] = hist[:, i]
        for bIdx, br in enumerate(vbranches):
            vectors[f"I({br.name})"] = hist[:, nN + bIdx]

        return revplot.SimulationDataset(
            title=f"DC Sweep ({indep})",
            plotName="DC Transfer Characteristic",
            isComplex=False,
            runs=[revplot.SweepRun(indepName=indep, indepUnit="V", vectors=vectors)],
            dcOpVoltages=dcVoltages,
        )


# ---------------------------------------------------------------------------
# Analysis Configuration Dialog
# ---------------------------------------------------------------------------


class _AnalysisDialog(QDialog):
    """Dialog for adding or editing a DC, AC, Transient, Noise, or HB analysis."""

    def __init__(self, initial: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Analysis — RevoEDA")
        self.resize(420, 290)
        data = initial or {
            "type": "tran",
            "enabled": True,
            "params": {"tstep": "1n", "tstop": "100n", "tstart": "0", "uic": False},
        }

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.typeCombo = QComboBox()
        self.typeCombo.addItems(["tran", "ac", "dc", "op", "sp", "noise", "hb", "stb"])
        self.typeCombo.setCurrentText(str(data.get("type", "tran")))
        form.addRow("Analysis Type:", self.typeCombo)

        self.enabledCheck = QCheckBox("Enabled")
        self.enabledCheck.setChecked(bool(data.get("enabled", True)))
        form.addRow("", self.enabledCheck)

        p = data.get("params", {}) or {}
        self.field1 = QLineEdit(str(p.get("tstep", p.get("sweepType", p.get("source", "1n")))))
        self.field2 = QLineEdit(str(p.get("tstop", p.get("points", p.get("start", "100n")))))
        self.field3 = QLineEdit(str(p.get("tstart", p.get("fstart", p.get("stop", "0")))))
        self.field4 = QLineEdit(str(p.get("fstop", p.get("step", p.get("harmonics", "1G")))))
        self.uicCheck = QCheckBox("Use Initial Conditions (UIC)")
        self.uicCheck.setChecked(bool(p.get("uic", False)))
        self.noiseCheck = QCheckBox("Noise figure as well")
        self.noiseCheck.setChecked(bool(p.get("noise", True)))

        self.lbl1 = QLabel()
        self.lbl2 = QLabel()
        self.lbl3 = QLabel()
        self.lbl4 = QLabel()
        form.addRow(self.lbl1, self.field1)
        form.addRow(self.lbl2, self.field2)
        form.addRow(self.lbl3, self.field3)
        form.addRow(self.lbl4, self.field4)
        form.addRow("", self.uicCheck)
        form.addRow("", self.noiseCheck)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.typeCombo.currentTextChanged.connect(self._syncFieldLabels)
        self._syncFieldLabels(self.typeCombo.currentText(), initParams=p)

    def _syncFieldLabels(self, kind: str, initParams: dict | None = None) -> None:
        p = initParams or {}
        self.field1.setVisible(kind != "op")
        self.field2.setVisible(kind not in ("op",))
        self.field3.setVisible(kind in ("tran", "ac", "dc", "noise", "sp", "stb"))
        self.field4.setVisible(kind in ("ac", "dc", "noise", "sp", "stb"))
        self.uicCheck.setVisible(kind == "tran")
        self.noiseCheck.setVisible(kind == "sp")
        self.lbl1.setVisible(self.field1.isVisible())
        self.lbl2.setVisible(self.field2.isVisible())
        self.lbl3.setVisible(self.field3.isVisible())
        self.lbl4.setVisible(self.field4.isVisible())

        if kind == "tran":
            self.lbl1.setText("Step (tstep):")
            self.lbl2.setText("Stop Time (tstop):")
            self.lbl3.setText("Start Save (tstart):")
            if initParams is None:
                self.field1.setText("1n")
                self.field2.setText("100n")
                self.field3.setText("0")
        elif kind == "sp":
            # the ports are the sources that carry "portnum" in the schematic
            self.lbl1.setText("Sweep Type (DEC/LIN/OCT):")
            self.lbl2.setText("Points per Decade/Sweep:")
            self.lbl3.setText("Start Freq (Hz):")
            self.lbl4.setText("Stop Freq (Hz):")
            self.field1.setText(str(p.get("sweepType", "DEC")))
            self.field2.setText(str(p.get("points", "20")))
            self.field3.setText(str(p.get("fstart", "10Meg")))
            self.field4.setText(str(p.get("fstop", "10G")))
        elif kind == "ac":
            self.lbl1.setText("Sweep Type (DEC/LIN/OCT):")
            self.lbl2.setText("Points per Decade/Sweep:")
            self.lbl3.setText("Start Freq (Hz):")
            self.lbl4.setText("Stop Freq (Hz):")
            if initParams is None:
                self.field1.setText("DEC")
                self.field2.setText("20")
                self.field3.setText("1k")
                self.field4.setText("1G")
            else:
                self.field1.setText(str(p.get("sweepType", "DEC")))
                self.field2.setText(str(p.get("points", "20")))
                self.field3.setText(str(p.get("fstart", "1k")))
                self.field4.setText(str(p.get("fstop", "1G")))
        elif kind == "dc":
            self.lbl1.setText("Source / Parameter:")
            self.lbl2.setText("Start:")
            self.lbl3.setText("Stop:")
            self.lbl4.setText("Step:")
            if initParams is None:
                self.field1.setText("V1")
                self.field2.setText("0")
                self.field3.setText("1.8")
                self.field4.setText("0.05")
            else:
                self.field1.setText(str(p.get("source", "V1")))
                self.field2.setText(str(p.get("start", "0")))
                self.field3.setText(str(p.get("stop", "1.8")))
                self.field4.setText(str(p.get("step", "0.05")))
        elif kind == "noise":
            self.lbl1.setText("Output Node:")
            self.lbl2.setText("Input Source:")
            self.lbl3.setText("Start Freq (Hz):")
            self.lbl4.setText("Stop Freq (Hz):")
            self.field1.setText(str(p.get("output", "out")))
            self.field2.setText(str(p.get("source", "V1")))
            self.field3.setText(str(p.get("fstart", "1k")))
            self.field4.setText(str(p.get("fstop", "1G")))
        elif kind == "hb":
            self.lbl1.setText("Fundamental Freq (Hz):")
            self.lbl2.setText("Number of Harmonics:")
            self.field1.setText(str(p.get("fund", "1G")))
            self.field2.setText(str(p.get("harmonics", "7")))
        elif kind == "stb":
            # the probe is a zero-volt source in series with the loop, its
            # + node on the driving side
            self.lbl1.setText("Probe Source (0 V, in the loop):")
            self.lbl2.setText("Points per Decade:")
            self.lbl3.setText("Start Freq (Hz):")
            self.lbl4.setText("Stop Freq (Hz):")
            self.field1.setText(str(p.get("probe", "Vprobe")))
            self.field2.setText(str(p.get("points", "20")))
            self.field3.setText(str(p.get("fstart", "1")))
            self.field4.setText(str(p.get("fstop", "10G")))

    def toAnalysisDict(self) -> dict:
        kind = self.typeCombo.currentText()
        if kind == "tran":
            params = {
                "tstep": self.field1.text().strip() or "1n",
                "tstop": self.field2.text().strip() or "100n",
                "tstart": self.field3.text().strip() or "0",
                "uic": self.uicCheck.isChecked(),
            }
        elif kind == "ac":
            params = {
                "sweepType": self.field1.text().strip().upper() or "DEC",
                "points": self.field2.text().strip() or "20",
                "fstart": self.field3.text().strip() or "1k",
                "fstop": self.field4.text().strip() or "1G",
            }
        elif kind == "sp":
            params = {
                "sweepType": self.field1.text().strip().upper() or "DEC",
                "points": self.field2.text().strip() or "20",
                "fstart": self.field3.text().strip() or "10Meg",
                "fstop": self.field4.text().strip() or "10G",
                "noise": self.noiseCheck.isChecked(),
            }
        elif kind == "dc":
            params = {
                "source": self.field1.text().strip() or "V1",
                "start": self.field2.text().strip() or "0",
                "stop": self.field3.text().strip() or "1.8",
                "step": self.field4.text().strip() or "0.05",
            }
        elif kind == "noise":
            params = {
                "output": self.field1.text().strip() or "out",
                "source": self.field2.text().strip() or "V1",
                "fstart": self.field3.text().strip() or "1k",
                "fstop": self.field4.text().strip() or "1G",
            }
        elif kind == "hb":
            params = {
                "fund": self.field1.text().strip() or "1G",
                "harmonics": self.field2.text().strip() or "7",
            }
        elif kind == "stb":
            params = {
                "probe": self.field1.text().strip() or "Vprobe",
                "sweepType": "DEC",
                "points": self.field2.text().strip() or "20",
                "fstart": self.field3.text().strip() or "1",
                "fstop": self.field4.text().strip() or "10G",
            }
        else:
            params = {}
        return {"type": kind, "enabled": self.enabledCheck.isChecked(), "params": params}


# ---------------------------------------------------------------------------
# SimMainWindow — 2x2 Simulation & Analysis Environment
# ---------------------------------------------------------------------------


ANALYSIS_NAMES = {
    "tran": "Transient", "dc": "DC Sweep", "ac": "AC", "sp": "S-Parameters",
    "op": "Operating Point", "noise": "Noise", "hb": "Harmonic Balance",
    "stb": "Stability",
}
# analyses only a simulator whose description lists them can run
LISTED_ONLY = ("stb",)
# the analyses one press adds, in the order they are offered
QUICK_ANALYSES = ("tran", "dc", "ac", "sp", "op", "noise", "hb", "stb")


def _quantity(text, unit: str) -> str:
    """A setting as it is read aloud: ``12n`` seconds -> ``12 ns``."""
    try:
        return revplot._eng(parseSpiceValue(text), unit)
    except Exception:
        return f"{text} {unit}".strip()


def analysisInWords(analysis: dict) -> str:
    """What an analysis will do, in a sentence instead of a list of settings."""
    kind = str(analysis.get("type", "tran")).lower()
    p = analysis.get("params", {}) or {}
    sweeps = {"DEC": "per decade", "OCT": "per octave", "LIN": "in all"}
    if kind == "tran":
        text = f"Run for {_quantity(p.get('tstop', '10n'), 's')}"
        step = str(p.get("tstep", "")).strip()
        if step:
            text += f", a point every {_quantity(step, 's')}"
        start = str(p.get("tstart", "0")).strip()
        if start not in ("", "0"):
            text += f", kept from {_quantity(start, 's')}"
        return text + (", from the initial conditions" if p.get("uic") else "")
    if kind == "dc":
        return (f"Sweep {p.get('source', 'V1')} from {_quantity(p.get('start', '0'), 'V')} "
                f"to {_quantity(p.get('stop', '1.8'), 'V')} "
                f"in steps of {_quantity(p.get('step', '0.05'), 'V')}")
    if kind in ("ac", "sp"):
        text = (f"{_quantity(p.get('fstart', '1'), 'Hz')} to "
                f"{_quantity(p.get('fstop', '1G'), 'Hz')}, {p.get('points', '20')} points "
                f"{sweeps.get(str(p.get('sweepType', 'DEC')).upper(), '')}").strip()
        if kind == "sp":
            text += ", with noise figure" if p.get("noise", True) else ""
        return text
    if kind == "op":
        return "The DC voltages and currents with nothing moving"
    if kind == "noise":
        return (f"Noise at {p.get('output', 'out')} from source {p.get('source', 'V1')}, "
                f"{_quantity(p.get('fstart', '1'), 'Hz')} to {_quantity(p.get('fstop', '1G'), 'Hz')}")
    if kind == "hb":
        return (f"The steady state at {_quantity(p.get('fund', '1G'), 'Hz')} and "
                f"{p.get('harmonics', '7')} harmonics")
    if kind == "stb":
        return (f"Loop gain around {p.get('probe', 'Vprobe')}, "
                f"{_quantity(p.get('fstart', '1'), 'Hz')} to "
                f"{_quantity(p.get('fstop', '10G'), 'Hz')}, {p.get('points', '20')} points "
                f"{sweeps.get(str(p.get('sweepType', 'DEC')).upper(), '')}").strip()
    return ", ".join(f"{k}={v}" for k, v in p.items())


def suggestedAnalysis(kind: str, deck: str = "") -> dict:
    """An analysis ready to run, its settings taken from the sources in the
    netlist where it has any: a transient long enough for two periods of the
    pulse, a DC sweep of the input over its swing."""
    pulse = dc = first = tone = probe = None
    for line in deck.splitlines():
        words = line.split()
        if len(words) < 4 or not words[0].upper().startswith("V"):
            continue
        rest = " ".join(words[3:])
        first = first or words[0]
        sine = re.search(r"SIN\s*\(([^)]*)\)", rest, re.IGNORECASE)
        if sine and tone is None and len(sine.group(1).replace(",", " ").split()) >= 3:
            tone = sine.group(1).replace(",", " ").split()[2]
        if probe is None and re.search(r"pr(o)?be?|stb|loop", words[0], re.IGNORECASE):
            probe = words[0]
        found = re.search(r"PULSE\s*\(([^)]*)\)", rest, re.IGNORECASE)
        if found and pulse is None:
            values = found.group(1).replace(",", " ").split()
            if len(values) >= 7:
                pulse = (words[0], values)
        elif dc is None:
            level = re.search(r"\bDC\s+(\S+)", rest, re.IGNORECASE)
            if level:
                dc = (words[0], level.group(1))
    if kind == "tran":
        params = {"tstep": "10p", "tstop": "10n", "tstart": "0", "uic": False}
        if pulse:
            try:
                period = parseSpiceValue(pulse[1][6])
                params["tstop"] = f"{2 * period:g}"
                params["tstep"] = f"{period / 1000:g}"
            except Exception:
                pass
    elif kind == "dc":
        params = {"source": (pulse or dc or (first or "V1",))[0], "start": "0",
                  "stop": "1.8", "step": "0.01"}
        try:
            if pulse:
                low, high = sorted(parseSpiceValue(v) for v in pulse[1][:2])
                params.update(start=f"{low:g}", stop=f"{high:g}", step=f"{(high - low) / 200:g}")
            elif dc:
                high = parseSpiceValue(dc[1])
                params.update(stop=f"{high:g}", step=f"{high / 200:g}")
        except Exception:
            pass
    elif kind == "ac":
        params = {"sweepType": "DEC", "points": "20", "fstart": "1", "fstop": "10G"}
    elif kind == "sp":
        params = {"sweepType": "DEC", "points": "20", "fstart": "10Meg", "fstop": "10G",
                  "noise": True}
    elif kind == "noise":
        params = {"output": "out", "source": (pulse or dc or (first or "V1",))[0],
                  "sweepType": "DEC", "points": "20", "fstart": "1", "fstop": "1G"}
    elif kind == "hb":
        params = {"fund": tone or "1Meg", "harmonics": "7"}
    elif kind == "stb":
        params = {"probe": probe or "Vprobe", "sweepType": "DEC", "points": "20",
                  "fstart": "1", "fstop": "10G"}
    else:
        params = {}
    return {"type": kind, "enabled": True, "params": params}


FIRST_RUN_SAMPLES = 12  # Monte Carlo samples of a bench nobody has set up
FIRST_RUN_SPREAD = True  # a first run also covers the corners and a short Monte Carlo


def chosenAnalyses(deck: str) -> list[dict]:
    """The analyses a netlist is plainly drawn for, so a first run needs no
    setup: S-parameters between ports, a transient for a source that moves,
    a DC sweep of the input, a frequency sweep for an AC source, and the
    operating point always."""
    sources = [" ".join(line.split()[3:]).upper() for line in deck.splitlines()
               if line[:1].upper() == "V" and len(line.split()) >= 4]
    moving = any(re.search(r"\b(PULSE|SIN|PWL|EXP|SFFM)\b", text) for text in sources)
    ports = any("PORTNUM" in text for text in sources)
    small = any(re.search(r"\bAC\s+[^0\s]", text) for text in sources)
    kinds = []
    if ports:
        kinds.append("sp")
    if moving:
        kinds.append("tran")
    if sources and not ports:
        kinds.append("dc")
    if small and not ports:
        kinds.append("ac")
    kinds.append("op")
    return [suggestedAnalysis(kind, deck) for kind in kinds]


def valueInWords(value: float, expression: str) -> str:
    """A result with its unit: a voltage for ``V(...)``, a current for ``I(...)``."""
    head = expression.strip().lower()
    unit = "V" if head.startswith("v(") else "A" if head.startswith("i(") else ""
    return revplot._eng(float(value), unit)


class SimMainWindow(QMainWindow):
    """Main window for ``revbench`` simulation setup, netlisting, and runs."""

    def __init__(self, viewItemTuple: ddef.viewItemTuple | None = None,
                 schematicWindow=None, parent=None):
        super().__init__(parent)
        self.viewItemTuple = viewItemTuple
        self.schematicWindow = schematicWindow
        self.app = QApplication.instance()
        self.appMainW = getattr(self.app, "appMainW", None)
        self.benchPath: Path | None = (
            viewItemTuple.viewItem.viewPath if viewItemTuple is not None else None
        )
        self.benchState: dict = defaultRevbenchData()[1]
        self.lastNetlistPath: Path | None = None
        self.lastLogText: str = ""
        self.lastDataset: revplot.SimulationDataset | None = None
        self.activeProcess: QProcess | None = None
        # the quick solve that keeps the operating point on the drawing
        self._opProcess: QProcess | None = None
        self._opAgain = False
        self.lastOperatingPoint = None
        self._liveTimer = QTimer(self)
        self._liveTimer.setSingleShot(True)
        self._liveTimer.timeout.connect(self.runOperatingPoint)
        # (corner, temperature in C, seed or None) of a repeated point being netlisted
        self._conditions = None
        self._lastCoreBody = None
        self._cornerProcesses = []
        self._dock = None  # the setup's dock when this bench lives in a schematic's window
        self._resultsDock = None
        self._resultsShown = False
        self._editor = None
        self.plotWindow: revplot.WaveformPlotWindow | None = None
        self._pluginActions: list[QAction] = []

        self.resize(1040, 700)
        self._createMenusAndToolbars()
        self._buildCentralGrid()

        if self.benchPath and self.benchPath.is_file():
            self.loadBenchFromFile(self.benchPath)
        elif schematicWindow is not None:
            self.benchState["design"] = {
                "lib": schematicWindow.libName,
                "cell": schematicWindow.cellName,
                "view": schematicWindow.viewItem.viewName,
            }
            self._refreshUiFromState()

        pluginsObj = getattr(self.app, "pluginsObj", None)
        if pluginsObj is not None and hasattr(pluginsObj, "applyPluginMenus"):
            pluginsObj.applyPluginMenus(self)

        self._updateTitle()

    def _updateTitle(self) -> None:
        des = self.benchState.get("design", {})
        dut = f"{des.get('lib', '')}/{des.get('cell', '')}/{des.get('view', '')}".strip("/")
        benchLabel = self.benchPath.stem if self.benchPath else "unsaved"
        self.setWindowTitle(
            f"RevoEDA — Testbench [{benchLabel} -> {dut or 'no DUT'}]"
        )

    def _createMenusAndToolbars(self) -> None:
        mb = self.menuBar()
        mb.setNativeMenuBar(False)

        # Session
        sessionMenu = mb.addMenu("&Session")
        designWinAct = QAction("Design Window", self)
        designWinAct.setShortcut("Ctrl+D")
        designWinAct.triggered.connect(self.raiseDesignWindow)
        sessionMenu.addAction(designWinAct)

        saveAct = QAction("Save Revbench", self)
        saveAct.setShortcut("Ctrl+S")
        saveAct.triggered.connect(self.saveBench)
        sessionMenu.addAction(saveAct)

        saveAsAct = QAction("Save Revbench As...", self)
        saveAsAct.triggered.connect(self.saveBenchAs)
        sessionMenu.addAction(saveAsAct)

        loadAct = QAction("Load Revbench...", self)
        loadAct.triggered.connect(self.loadBenchDialog)
        sessionMenu.addAction(loadAct)
        sessionMenu.addSeparator()
        exitAct = QAction("Exit", self)
        exitAct.setShortcut("Ctrl+Q")
        exitAct.triggered.connect(self.close)
        sessionMenu.addAction(exitAct)

        # Setup
        setupMenu = mb.addMenu("S&etup")
        dutAct = QAction("Design...", self)
        dutAct.triggered.connect(self.configureDesignDialog)
        setupMenu.addAction(dutAct)

        simSetupAct = QAction("Simulation Setup...", self)
        simSetupAct.triggered.connect(self.configureSimulatorDialog)
        setupMenu.addAction(simSetupAct)

        incAct = QAction("Model & Include Paths...", self)
        incAct.triggered.connect(self.configureIncludesDialog)
        setupMenu.addAction(incAct)

        # Analysis
        analysisMenu = mb.addMenu("&Analysis")
        addAnAct = QAction("Analyses...", self)
        addAnAct.triggered.connect(self.addOrEditAnalysisDialog)
        analysisMenu.addAction(addAnAct)

        # Parameters
        paramMenu = mb.addMenu("&Parameters")
        addVarAct = QAction("Add Design Variable", self)
        addVarAct.triggered.connect(self.addVariableRow)
        paramMenu.addAction(addVarAct)

        addSwpAct = QAction("Add Parametric Sweep", self)
        addSwpAct.triggered.connect(self.addSweepRow)
        paramMenu.addAction(addSwpAct)

        pvtAct = QAction("PVT Corner Setup...", self)
        pvtAct.triggered.connect(self.configurePvtDialog)
        paramMenu.addAction(pvtAct)

        # Outputs
        outputsMenu = mb.addMenu("&Outputs")
        addOutAct = QAction("Add Output Expression", self)
        addOutAct.triggered.connect(self.addOutputRow)
        outputsMenu.addAction(addOutAct)

        # Simulation
        simMenu = mb.addMenu("S&imulation")
        netRunAct = QAction("Netlist and Run", self)
        netRunAct.setShortcut("F5")
        netRunAct.triggered.connect(self.netlistAndRun)
        simMenu.addAction(netRunAct)

        runOnlyAct = QAction("Run Existing Netlist", self)
        runOnlyAct.triggered.connect(self.runExistingNetlist)
        simMenu.addAction(runOnlyAct)

        stopAct = QAction("Stop", self)
        stopAct.triggered.connect(self.stopSimulation)
        simMenu.addAction(stopAct)
        simMenu.addSeparator()

        convAct = QAction("Initial Conditions (.IC / .NODESET)...", self)
        convAct.triggered.connect(self.configureConvergenceDialog)
        simMenu.addAction(convAct)

        createNetAct = QAction("Create Netlist", self)
        createNetAct.triggered.connect(lambda: self.generateNetlistFile(showEditor=False))
        simMenu.addAction(createNetAct)

        dispNetAct = QAction("Display Netlist...", self)
        dispNetAct.triggered.connect(lambda: self.generateNetlistFile(showEditor=True))
        simMenu.addAction(dispNetAct)

        logAct = QAction("Show Simulation Log...", self)
        logAct.triggered.connect(self.showSimulationLog)
        simMenu.addAction(logAct)

        # Results (populated by plot feature + direct fallback)
        mb.addMenu("&Results")

        # Tools (Signal Calculator + AI Terminal attaches here!)
        toolsMenu = mb.addMenu("&Tools")
        calcAct = QAction("Signal Calculator...", self)
        calcAct.triggered.connect(self.openSignalCalculator)
        toolsMenu.addAction(calcAct)

        # Main Toolbar
        # the actions above stay in the menus; the window itself leads with
        # the three steps of a run (see _buildFlowStrip)

        # The conditions of a run; laid out as a form by _buildConditions
        self.simCombo = QComboBox()
        self.simCombo.addItems(["Auto", "Xyce", "VACASK", "Ngspice", "Built-in SPICE"]
                               + [s.name for s in bundled.available()])
        self.simCombo.currentTextChanged.connect(self._onSimulatorChanged)
        self.cornerCombo = QComboBox()
        self.cornerCombo.setEditable(True)  # a kit may name corners this list lacks
        self.cornerCombo.addItems(kitCorners(self._projectDir()))
        self.allCornersCheck = QCheckBox("and every other corner")
        self.allCornersCheck.setToolTip(
            "After the run, repeat it at each of the kit's other corners and lay the\n"
            "results side by side in the Corners tab")
        self.monteCarloSpin = QSpinBox()
        self.monteCarloSpin.setRange(0, 2000)
        self.monteCarloSpin.setSpecialValueText("off")
        self.monteCarloSpin.setSuffix(" samples")
        self.monteCarloSpin.setToolTip(
            "After the run, repeat it this many times with the kit's process\n"
            "variation drawn at random, and show how far each result moves")
        self.extraTempsEdit = QLineEdit()
        self.extraTempsEdit.setPlaceholderText("and also at, e.g. -40, 125")
        self.extraTempsEdit.setToolTip(
            "Further temperatures to repeat the run at, in the unit beside it")
        self.tempEdit = QLineEdit("27.0")
        self.tempEdit.setFixedWidth(64)
        self.tempUnitCombo = QComboBox()
        self.tempUnitCombo.addItems(["C", "K"])
        self.postLayoutCheck = QCheckBox("With the layout's parasitics")
        self.postLayoutCheck.setToolTip(
            "Simulate cells that have an extracted view (Check ▸ Extract Parasitics in\n"
            "the layout editor) with their extracted netlist instead of the schematic")

        self.statusLine = QLabel("Ready")
        self.statusLine.setStyleSheet("padding-left: 8px; font-weight: bold;")
        self.statusLine.setWordWrap(True)

    def _buildCentralGrid(self) -> None:
        # Outer splitter allows AI Terminal to dock cleanly on the right/bottom
        # One window: the steps across the top, the setup in a column on the
        # left, and the results of the run filling the rest once there are any.
        central = QWidget(self)
        whole = QVBoxLayout(central)
        whole.setContentsMargins(4, 4, 4, 4)
        self.flowStrip = self._buildFlowStrip()
        whole.addWidget(self.flowStrip)
        self.mainSplitter = QSplitter(Qt.Orientation.Horizontal, central)
        whole.addWidget(self.mainSplitter, 1)
        self.setCentralWidget(central)

        gridContainer = QWidget()
        self.setupPane = gridContainer
        outerVSplit = QSplitter(Qt.Orientation.Vertical, gridContainer)
        topHSplit = QSplitter(Qt.Orientation.Vertical)
        botHSplit = QSplitter(Qt.Orientation.Horizontal)

        topHSplit.addWidget(self._buildConditions())

        # 1. Top-Left: Analyses
        anGroup = QGroupBox("What to run")
        anLay = QVBoxLayout(anGroup)
        self.analysesTable = QTableWidget(0, 3)
        self.analysesTable.setHorizontalHeaderLabels(["Run", "Analysis", "What it does"])
        self.analysesTable.verticalHeader().setVisible(False)
        self.analysesTable.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.analysesTable.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.analysesTable.setColumnWidth(0, 44)
        self.analysesTable.setColumnWidth(1, 130)
        self.analysesTable.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.analysesTable.itemDoubleClicked.connect(lambda _: self.editSelectedAnalysis())
        anLay.addWidget(self.analysesTable, 1)
        anBtnRow = QHBoxLayout()
        anBtnRow.addStretch()
        anBtnRow.addWidget(iconButtons.iconButton(
            "pencil", "Change the selected analysis", self.editSelectedAnalysis, size=26))
        anBtnRow.addWidget(iconButtons.iconButton(
            "trash-2", "Remove the selected analysis", self.deleteSelectedAnalysis, size=26))
        anLay.addLayout(anBtnRow)
        topHSplit.addWidget(anGroup)

        # 2. Top-Right: Outputs
        outGroup = QGroupBox("What to plot (empty plots every signal)")
        outLay = QVBoxLayout(outGroup)
        self.outputsTable = QTableWidget(0, 5)
        self.outputsTable.setHorizontalHeaderLabels(
            ["Name", "Expression", "Plot", "Save", "Last value"]
        )
        self.outputsTable.verticalHeader().setVisible(False)
        for column, width in ((2, 46), (3, 46), (4, 150)):
            self.outputsTable.setColumnWidth(column, width)
        self.outputsTable.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        outLay.addWidget(self.outputsTable, 1)
        outBtnRow = QHBoxLayout()
        outBtnRow.addStretch()
        outBtnRow.addWidget(iconButtons.iconButton(
            "plus", "Add a signal or expression to plot", self.addOutputRow, size=26))
        outBtnRow.addWidget(iconButtons.iconButton(
            "trash-2", "Remove the selected output",
            lambda: self._deleteSelectedRow(self.outputsTable), size=26))
        outLay.addLayout(outBtnRow)
        topHSplit.addWidget(outGroup)

        # 3. Bottom-Left: Simulation Variables
        varGroup = QGroupBox("Variables")
        varLay = QVBoxLayout(varGroup)
        self.varsTable = QTableWidget(0, 2)
        self.varsTable.setHorizontalHeaderLabels(["Variable", "Value"])
        self.varsTable.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        varLay.addWidget(self.varsTable, 1)
        varBtnRow = QHBoxLayout()
        for label, fn in (
            ("+ Add", self.addVariableRow),
            ("Delete", lambda: self._deleteSelectedRow(self.varsTable)),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            varBtnRow.addWidget(btn)
        varBtnRow.addStretch()
        varLay.addLayout(varBtnRow)
        botHSplit.addWidget(varGroup)

        # 4. Bottom-Right: Parametric Sweeps
        swpGroup = QGroupBox("Sweeps (outer to inner)")
        swpLay = QVBoxLayout(swpGroup)
        self.sweepsTable = QTableWidget(0, 3)
        self.sweepsTable.setHorizontalHeaderLabels(["On", "Parameter", "Start:Stop:Step / List"])
        self.sweepsTable.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        swpLay.addWidget(self.sweepsTable, 1)
        swpBtnRow = QHBoxLayout()
        for label, fn in (
            ("+ Add Sweep", self.addSweepRow),
            ("Delete", lambda: self._deleteSelectedRow(self.sweepsTable)),
            ("PVT Corners...", self.configurePvtDialog),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            swpBtnRow.addWidget(btn)
        swpBtnRow.addStretch()
        swpLay.addLayout(swpBtnRow)
        botHSplit.addWidget(swpGroup)

        for index, share in enumerate((2, 5, 5)):  # conditions, what to run, what to plot
            topHSplit.setStretchFactor(index, share)
        topHSplit.setSizes([300, 220, 220])
        outerVSplit.addWidget(topHSplit)
        outerVSplit.addWidget(botHSplit)
        # variables and sweeps are for later runs: out of the way until asked for
        self.advancedPanes = botHSplit
        botHSplit.setVisible(False)
        lay = QVBoxLayout(gridContainer)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(outerVSplit, 1)
        self.mainSplitter.addWidget(gridContainer)

    def _buildConditions(self) -> QWidget:
        """Corner, temperature and the design's variables, each a labelled
        field, so the conditions of a run are read at a glance."""
        group = QGroupBox("Conditions")
        column = QVBoxLayout(group)
        self.conditionsForm = QFormLayout()
        corner = QHBoxLayout()
        corner.addWidget(self.cornerCombo)
        corner.addWidget(self.allCornersCheck)
        corner.addStretch()
        self.conditionsForm.addRow("Corner:", corner)
        temperature = QHBoxLayout()
        temperature.addWidget(self.tempEdit)
        temperature.addWidget(self.tempUnitCombo)
        temperature.addWidget(self.extraTempsEdit, 1)
        self.conditionsForm.addRow("Temperature:", temperature)
        self.conditionsForm.addRow("Monte Carlo:", self.monteCarloSpin)
        self.conditionsForm.addRow("Simulator:", self.simCombo)
        self.conditionsForm.addRow("", self.postLayoutCheck)
        column.addLayout(self.conditionsForm)
        self.variablesForm = QFormLayout()  # one field for each design variable
        column.addLayout(self.variablesForm)
        add = iconButtons.iconButton(
            "plus", "Add a design variable: a name the schematic's values may use, "
            "such as vdd in a source's voltage", self.addVariableField, size=26)
        row = QHBoxLayout()
        row.addWidget(QLabel("Design variables"))
        row.addStretch()
        row.addWidget(add)
        column.addLayout(row)
        column.addStretch(1)
        group.setMinimumWidth(250)
        return group

    def _rebuildVariableFields(self) -> None:
        """The variables as labelled fields. The table under Variables,
        Sweeps And Corners holds the same values; a field writes to its row."""
        while self.variablesForm.rowCount():
            self.variablesForm.removeRow(0)
        self.variableFields = {}
        for r in range(self.varsTable.rowCount()):
            nameItem, valueItem = self.varsTable.item(r, 0), self.varsTable.item(r, 1)
            name = nameItem.text().strip() if nameItem else ""
            if not name:
                continue
            field = QLineEdit(valueItem.text() if valueItem else "")
            field.editingFinished.connect(
                lambda row=r, f=field: self.varsTable.setItem(row, 1, QTableWidgetItem(f.text())))
            self.variableFields[name] = field
            self.variablesForm.addRow(f"{name}:", field)

    def addVariableField(self) -> None:
        name, ok = QInputDialog.getText(self, "Add Variable", "Name of the variable:")
        name = name.strip()
        if not ok or not name:
            return
        self._syncStateFromUi()
        variables = self.benchState.setdefault("variables", [])
        if not any(v.get("name") == name for v in variables):
            variables.append({"name": name, "value": "0"})
        self._refreshUiFromState()
        self.variableFields[name].setFocus()
        self.variableFields[name].selectAll()

    def _buildFlowStrip(self) -> QWidget:
        """The three steps of a run, left to right: choose analyses, run, look."""
        strip = QFrame()
        strip.setObjectName("flowStrip")
        strip.setStyleSheet(
            "#flowStrip { border: 1px solid palette(mid); border-radius: 6px; }"
            "QLabel[step='true'] { font-weight: bold; }")
        strip.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        column = QVBoxLayout(strip)
        column.setContentsMargins(10, 8, 10, 8)
        column.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(6)
        column.addLayout(row)

        def step(text: str) -> QLabel:
            label = QLabel(text)
            label.setProperty("step", True)
            return label

        self.runButton = QPushButton("  Run")
        self.runButton.setIcon(iconButtons.icon("play", "#ffffff"))
        self.runButton.setMinimumHeight(34)
        self.runButton.setMinimumWidth(96)
        self.runButton.setToolTip("Run the simulation (F7). The analyses are chosen from the "
                                  "schematic unless you have picked your own.")
        self.runButton.setStyleSheet(
            "QPushButton { background: #2e9e5b; color: white; font-weight: bold;"
            " border-radius: 5px; padding: 4px 14px; }"
            "QPushButton:hover { background: #37b468; }")
        self.runButton.clicked.connect(self.netlistAndRun)
        row.addWidget(self.runButton)
        self.stopButton = iconButtons.iconButton("square", "Stop the run", self.stopSimulation)
        row.addWidget(self.stopButton)
        menu = QMenu(self)
        self.quickButtons = {}
        for kind in QUICK_ANALYSES:
            action = menu.addAction(ANALYSIS_NAMES[kind])
            action.triggered.connect(lambda _=False, k=kind: self.addQuickAnalysis(k))
            self.quickButtons[kind] = action
        self.addButton = iconButtons.iconButton(
            "plus", "Add an analysis to the ones chosen from the schematic", menu=menu)
        row.addWidget(self.addButton)
        self.plotButton = iconButtons.iconButton(
            "chart-line", "Show the results of the last run again (F8)", self.plotLastResults)
        row.addWidget(self.plotButton)
        self.liveToggle = iconButtons.iconButton(
            "activity", "Live DC: solve the operating point again after each edit and "
            "keep the voltages on the drawing up to date", self.setLiveOperatingPoint,
            checkable=True)
        row.addWidget(self.liveToggle)
        row.addStretch(1)
        self.statusLine.setStyleSheet("font-weight: bold;")
        column.addWidget(self.statusLine)  # what happened, under the buttons
        self.advancedToggle = iconButtons.iconButton(
            "sliders-horizontal", "Variables, sweeps and corners as tables",
            lambda shown: self.advancedPanes.setVisible(shown), checkable=True)
        row.addWidget(self.advancedToggle)
        more = QMenu(self)
        for action in self.menuBar().actions():
            if action.menu() is not None:
                more.addMenu(action.menu())
        self.moreButton = iconButtons.iconButton(
            "settings", "Everything else: netlist, log, saved setups, sweeps, annotation",
            menu=more)
        row.addWidget(self.moreButton)
        self.setupToggle = iconButtons.iconButton(
            "panel-left", "Show or fold away the setup",
            lambda shown: self.showSetup(shown), checkable=True)
        self.setupToggle.setChecked(True)
        row.addWidget(self.setupToggle)
        return strip

    def addQuickAnalysis(self, kind: str) -> None:
        """Add an analysis with one press, or switch it back on if it is
        already in the list."""
        self._syncStateFromUi()
        self.benchState["autoAnalyses"] = False
        analyses = self.benchState.setdefault("analyses", [])
        for analysis in analyses:
            if str(analysis.get("type", "")).lower() == kind:
                analysis["enabled"] = True
                self._refreshUiFromState()
                self.statusLine.setText(f"{ANALYSIS_NAMES[kind]} is in the list. Press Run.")
                return
        deck = ""
        try:
            if self._resolveSchematicEditor(openIfNeeded=False) is not None:
                deck = self._generateCoreNetlistBody("Ngspice")
        except Exception:
            deck = ""  # the defaults will do
        analyses.append(suggestedAnalysis(kind, deck))
        self._refreshUiFromState()
        self.statusLine.setText(f"Added {ANALYSIS_NAMES[kind]}. Press Run.")

    @staticmethod
    def _deleteSelectedRow(table: QTableWidget) -> None:
        row = table.currentRow()
        if row >= 0:
            table.removeRow(row)

    def _onSimulatorChanged(self, text: str) -> None:
        self.benchState["simulator"] = text

    def _syncStateFromUi(self) -> dict:
        try:
            self.benchState["temperature"] = float(self.tempEdit.text().strip())
        except ValueError:
            self.benchState["temperature"] = 27.0
        self.benchState["tempUnit"] = self.tempUnitCombo.currentText()
        self.benchState["simulator"] = self.simCombo.currentText()
        self.benchState["postLayout"] = self.postLayoutCheck.isChecked()
        self.benchState["allCorners"] = self.allCornersCheck.isChecked()
        self.benchState["monteCarlo"] = self.monteCarloSpin.value()
        extra = []
        for part in re.split(r"[,;\s]+", self.extraTempsEdit.text().strip()):
            try:
                extra.append(float(part))
            except ValueError:
                pass
        self.benchState["extraTemps"] = extra
        corner = self.cornerCombo.currentText().strip()
        if corner:  # the first corner is the one a plain run uses
            others = [c for c in (self.benchState.get("pvt") or {}).get("corners", [])
                      if c != corner]
            self.benchState.setdefault("pvt", {})["corners"] = [corner] + others
        for name, field in getattr(self, "variableFields", {}).items():
            for r in range(self.varsTable.rowCount()):  # a field still being typed in
                item = self.varsTable.item(r, 0)
                if item is not None and item.text().strip() == name:
                    self.varsTable.setItem(r, 1, QTableWidgetItem(field.text()))

        varsOut: list[dict] = []
        for r in range(self.varsTable.rowCount()):
            nIt = self.varsTable.item(r, 0)
            vIt = self.varsTable.item(r, 1)
            name = nIt.text().strip() if nIt else ""
            val = vIt.text().strip() if vIt else ""
            if name:
                varsOut.append({"name": name, "value": val})
        self.benchState["variables"] = varsOut

        sweepsOut: list[dict] = []
        for r in range(self.sweepsTable.rowCount()):
            cIt = self.sweepsTable.item(r, 0)
            pIt = self.sweepsTable.item(r, 1)
            sIt = self.sweepsTable.item(r, 2)
            pname = pIt.text().strip() if pIt else ""
            spec = sIt.text().strip() if sIt else ""
            if pname and spec:
                sweepsOut.append({
                    "enabled": cIt.checkState() == Qt.CheckState.Checked if cIt else True,
                    "param": pname,
                    "values": spec,
                })
        self.benchState["sweeps"] = sweepsOut

        outputsOut: list[dict] = []
        for r in range(self.outputsTable.rowCount()):
            nIt = self.outputsTable.item(r, 0)
            eIt = self.outputsTable.item(r, 1)
            pIt = self.outputsTable.item(r, 2)
            sIt = self.outputsTable.item(r, 3)
            expr = eIt.text().strip() if eIt else ""
            name = nIt.text().strip() if nIt else expr
            if expr:
                outputsOut.append({
                    "name": name,
                    "expr": expr,
                    "plot": pIt.checkState() == Qt.CheckState.Checked if pIt else True,
                    "save": sIt.checkState() == Qt.CheckState.Checked if sIt else True,
                })
        self.benchState["outputs"] = outputsOut

        for r, an in enumerate(self.benchState.get("analyses", [])):
            if r < self.analysesTable.rowCount():
                cIt = self.analysesTable.item(r, 0)
                if cIt is not None:
                    on = cIt.checkState() == Qt.CheckState.Checked
                    if on != bool(an.get("enabled", True)):
                        self.benchState["autoAnalyses"] = False  # the user's choice now
                    an["enabled"] = on
        return self.benchState

    def _refreshUiFromState(self) -> None:
        st = self.benchState
        self.simCombo.setCurrentText(str(st.get("simulator", "Auto")))
        self.tempEdit.setText(str(st.get("temperature", 27.0)))
        self.tempUnitCombo.setCurrentText(str(st.get("tempUnit", "C")))
        self.postLayoutCheck.setChecked(bool(st.get("postLayout", False)))
        self.allCornersCheck.setChecked(bool(st.get("allCorners", False)))
        self.monteCarloSpin.setValue(int(st.get("monteCarlo", 0) or 0))
        self.extraTempsEdit.setText(", ".join(f"{t:g}" for t in st.get("extraTemps", [])))
        corners = (st.get("pvt") or {}).get("corners") or ["TT"]
        self.cornerCombo.setCurrentText(str(corners[0]))

        # Analyses
        analyses = st.get("analyses", [])
        self.analysesTable.setRowCount(len(analyses))
        for r, an in enumerate(analyses):
            chk = QTableWidgetItem()
            chk.setCheckState(
                Qt.CheckState.Checked if an.get("enabled", True) else Qt.CheckState.Unchecked
            )
            self.analysesTable.setItem(r, 0, chk)
            kind = str(an.get("type", "tran")).lower()
            self.analysesTable.setItem(r, 1, QTableWidgetItem(ANALYSIS_NAMES.get(kind, kind)))
            self.analysesTable.setItem(r, 2, QTableWidgetItem(analysisInWords(an)))

        # Outputs
        outputs = st.get("outputs", [])
        self.outputsTable.setRowCount(len(outputs))
        for r, out in enumerate(outputs):
            self.outputsTable.setItem(r, 0, QTableWidgetItem(str(out.get("name", ""))))
            self.outputsTable.setItem(r, 1, QTableWidgetItem(str(out.get("expr", ""))))
            pChk = QTableWidgetItem()
            pChk.setCheckState(
                Qt.CheckState.Checked if out.get("plot", True) else Qt.CheckState.Unchecked
            )
            sChk = QTableWidgetItem()
            sChk.setCheckState(
                Qt.CheckState.Checked if out.get("save", True) else Qt.CheckState.Unchecked
            )
            self.outputsTable.setItem(r, 2, pChk)
            self.outputsTable.setItem(r, 3, sChk)
            self.outputsTable.setItem(r, 4, QTableWidgetItem(""))

        if hasattr(self, "advancedToggle"):  # show them when the bench uses them
            self.advancedToggle.setChecked(
                self.advancedToggle.isChecked() or bool(st.get("variables") or st.get("sweeps")))

        # Variables
        variables = st.get("variables", [])
        self.varsTable.setRowCount(len(variables))
        for r, var in enumerate(variables):
            self.varsTable.setItem(r, 0, QTableWidgetItem(str(var.get("name", ""))))
            self.varsTable.setItem(r, 1, QTableWidgetItem(str(var.get("value", ""))))
        self._rebuildVariableFields()

        # Sweeps
        sweeps = st.get("sweeps", [])
        self.sweepsTable.setRowCount(len(sweeps))
        for r, swp in enumerate(sweeps):
            chk = QTableWidgetItem()
            chk.setCheckState(
                Qt.CheckState.Checked if swp.get("enabled", True) else Qt.CheckState.Unchecked
            )
            self.sweepsTable.setItem(r, 0, chk)
            self.sweepsTable.setItem(r, 1, QTableWidgetItem(str(swp.get("param", ""))))
            self.sweepsTable.setItem(r, 2, QTableWidgetItem(str(swp.get("values", ""))))

        self._updateTitle()

    # ------------------------------------------------------------------
    # Table Row Helpers & Dialogs
    # ------------------------------------------------------------------

    def addOrEditAnalysisDialog(self) -> None:
        dlg = _AnalysisDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._syncStateFromUi()
            self.benchState.setdefault("analyses", []).append(dlg.toAnalysisDict())
            self.benchState["autoAnalyses"] = False
            self._refreshUiFromState()

    def editSelectedAnalysis(self) -> None:
        row = self.analysesTable.currentRow()
        analyses = self.benchState.get("analyses", [])
        if row < 0 or row >= len(analyses):
            self.addOrEditAnalysisDialog()
            return
        dlg = _AnalysisDialog(initial=analyses[row], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._syncStateFromUi()
            self.benchState["analyses"][row] = dlg.toAnalysisDict()
            self.benchState["autoAnalyses"] = False
            self._refreshUiFromState()

    def deleteSelectedAnalysis(self) -> None:
        row = self.analysesTable.currentRow()
        analyses = self.benchState.get("analyses", [])
        if 0 <= row < len(analyses):
            self._syncStateFromUi()
            analyses.pop(row)
            self.benchState["autoAnalyses"] = False
            self._refreshUiFromState()

    def addOutputRow(self, name: str = "", expr: str = "") -> None:
        r = self.outputsTable.rowCount()
        self.outputsTable.insertRow(r)
        self.outputsTable.setItem(r, 0, QTableWidgetItem(name or f"out{r + 1}"))
        self.outputsTable.setItem(r, 1, QTableWidgetItem(expr or "v('out')"))
        for col in (2, 3):
            chk = QTableWidgetItem()
            chk.setCheckState(Qt.CheckState.Checked)
            self.outputsTable.setItem(r, col, chk)
        self.outputsTable.setItem(r, 4, QTableWidgetItem(""))

    def addVariableRow(self, name: str = "", val: str = "") -> None:
        r = self.varsTable.rowCount()
        self.varsTable.insertRow(r)
        self.varsTable.setItem(r, 0, QTableWidgetItem(name or f"vdd"))
        self.varsTable.setItem(r, 1, QTableWidgetItem(val or "1.8"))

    def addSweepRow(self, param: str = "", spec: str = "") -> None:
        r = self.sweepsTable.rowCount()
        self.sweepsTable.insertRow(r)
        chk = QTableWidgetItem()
        chk.setCheckState(Qt.CheckState.Checked)
        self.sweepsTable.setItem(r, 0, chk)
        self.sweepsTable.setItem(r, 1, QTableWidgetItem(param or "vdd"))
        self.sweepsTable.setItem(r, 2, QTableWidgetItem(spec or "1.2:1.8:0.3"))

    def configureDesignDialog(self) -> None:
        des = self.benchState.get("design", {})
        dlg = QDialog(self)
        dlg.setWindowTitle("Design Under Test (DUT)")
        form = QFormLayout(dlg)
        libEd = QLineEdit(str(des.get("lib", "")))
        cellEd = QLineEdit(str(des.get("cell", "")))
        viewEd = QLineEdit(str(des.get("view", "schematic")))
        form.addRow("Library:", libEd)
        form.addRow("Cell:", cellEd)
        form.addRow("View (schematic/config):", viewEd)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.benchState["design"] = {
                "lib": libEd.text().strip(),
                "cell": cellEd.text().strip(),
                "view": viewEd.text().strip() or "schematic",
            }
            self._updateTitle()

    def configureSimulatorDialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Simulation Setup")
        form = QFormLayout(dlg)
        binEd = QLineEdit(str(self.benchState.get("simulatorBin", "")))
        binEd.setPlaceholderText("Leave empty to auto-detect Xyce / vacask / ngspice on PATH")
        reltolEd = QLineEdit(str(self.benchState.get("options", {}).get("reltol", "1e-4")))
        form.addRow("Custom Simulator Binary:", binEd)
        form.addRow("Relative Tolerance (reltol):", reltolEd)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.benchState["simulatorBin"] = binEd.text().strip()
            self.benchState.setdefault("options", {})["reltol"] = reltolEd.text().strip()

    def configureIncludesDialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Model Libraries & Include Paths (one path per line)")
        dlg.resize(520, 320)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Model Library Files (.lib / .scs / .va):"))
        modEd = QPlainTextEdit("\n".join(self.benchState.get("modelLibraries", [])))
        lay.addWidget(modEd)
        lay.addWidget(QLabel("Include Files / Directories:"))
        incEd = QPlainTextEdit("\n".join(self.benchState.get("includePaths", [])))
        lay.addWidget(incEd)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.benchState["modelLibraries"] = [
                ln.strip() for ln in modEd.toPlainText().splitlines() if ln.strip()
            ]
            self.benchState["includePaths"] = [
                ln.strip() for ln in incEd.toPlainText().splitlines() if ln.strip()
            ]

    def configureConvergenceDialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Convergence Aids (.IC & .NODESET — net=voltage per line)")
        dlg.resize(420, 280)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(".IC Initial Conditions (e.g. out=0.9):"))
        icText = "\n".join(f"{k}={v}" for k, v in self.benchState.get("icSet", {}).items())
        icEd = QPlainTextEdit(icText)
        lay.addWidget(icEd)
        lay.addWidget(QLabel(".NODESET Hints:"))
        nsText = "\n".join(f"{k}={v}" for k, v in self.benchState.get("nodeset", {}).items())
        nsEd = QPlainTextEdit(nsText)
        lay.addWidget(nsEd)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            for key, ed in (("icSet", icEd), ("nodeset", nsEd)):
                parsed: dict[str, str] = {}
                for ln in ed.toPlainText().splitlines():
                    if "=" in ln:
                        n, v = ln.split("=", 1)
                        parsed[n.strip()] = v.strip()
                self.benchState[key] = parsed

    def configurePvtDialog(self) -> None:
        pvt = self.benchState.get("pvt", {})
        cornersStr, ok = QInputDialog.getText(
            self,
            "PVT Corner Setup",
            "Process Corners (comma-separated, e.g. TT, FF, SS):",
            text=", ".join(pvt.get("corners", ["TT"])),
        )
        if ok:
            self.benchState.setdefault("pvt", {})["corners"] = [
                c.strip() for c in cornersStr.split(",") if c.strip()
            ]

    # ------------------------------------------------------------------
    # Persistence (revbench JSON)
    # ------------------------------------------------------------------

    def toRevbenchJson(self) -> list[dict]:
        self._syncStateFromUi()
        return [
            {"viewType": "revbench", "version": "2.0"},
            copy.deepcopy(self.benchState),
        ]

    def applyRevbenchJson(self, payload: list[dict]) -> None:
        if isinstance(payload, list) and len(payload) >= 2 and isinstance(payload[1], dict):
            merged = defaultRevbenchData()[1]
            merged.update(copy.deepcopy(payload[1]))
            # a saved bench keeps the analyses it was saved with
            merged["autoAnalyses"] = bool(payload[1].get("autoAnalyses", False))
            self.benchState = merged
            self._refreshUiFromState()

    def loadBenchFromFile(self, path: Path) -> bool:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            QMessageBox.critical(self, "Load Revbench", f"Failed to read {path}:\n{exc}")
            return False
        self.benchPath = path
        self.applyRevbenchJson(raw)
        self.statusLine.setText(f"Loaded revbench: {path.name}")
        return True

    def saveBench(self) -> bool:
        if self.benchPath is None:
            return self.saveBenchAs()
        self.benchPath.parent.mkdir(parents=True, exist_ok=True)
        payload = self.toRevbenchJson()
        self.benchPath.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.statusLine.setText(f"Saved revbench -> {self.benchPath.name}")
        self._updateTitle()
        return True

    def saveBenchAs(self) -> bool:
        startDir = str(self.benchPath.parent if self.benchPath else Path.cwd())
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Revbench As", f"{startDir}/revbench.json", "Revbench JSON (*.json)"
        )
        if not path:
            return False
        self.benchPath = Path(path)
        return self.saveBench()

    def loadBenchDialog(self) -> None:
        startDir = str(self.benchPath.parent if self.benchPath else Path.cwd())
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Revbench", startDir, "Revbench JSON (*.json)"
        )
        if path:
            self.loadBenchFromFile(Path(path))

    # ------------------------------------------------------------------
    # Linked Schematic Resolution & Netlisting
    # ------------------------------------------------------------------

    def _resolveSchematicEditor(self, openIfNeeded: bool = True):
        if self.schematicWindow is not None:
            try:
                if self.schematicWindow.centralW is not None:
                    return self.schematicWindow
            except RuntimeError:
                self.schematicWindow = None

        des = self.benchState.get("design", {})
        libName = des.get("lib", "")
        cellName = des.get("cell", "")
        viewName = des.get("view", "schematic") or "schematic"
        if not (self.appMainW and libName and cellName):
            return None

        key = ddef.viewNameTuple(libName, cellName, "schematic")
        existing = getattr(self.appMainW, "openViews", {}).get(key)
        if existing is not None:
            self.schematicWindow = existing
            return existing

        if openIfNeeded and hasattr(self.appMainW, "libraryDict"):
            libDir = self.appMainW.libraryDict.get(libName)
            schFile = (
                libDir / cellName / "schematic.json" if libDir is not None else None
            )
            if schFile and schFile.is_file():
                libBrowser = getattr(self.appMainW, "libraryBrowser", None)
                libView = getattr(libBrowser, "designView", None)
                model = getattr(libView, "libraryModel", None)
                viewItem = None
                if model is not None:
                    root = model.invisibleRootItem()
                    for libRow in range(root.rowCount()):
                        libItem = root.child(libRow)
                        if libItem.text() != libName:
                            continue
                        for cellRow in range(libItem.rowCount()):
                            cell = libItem.child(cellRow)
                            if cell.text() != cellName:
                                continue
                            for viewRow in range(cell.rowCount()):
                                if cell.child(viewRow).text() == "schematic":
                                    viewItem = cell.child(viewRow)
                if viewItem is not None and hasattr(libView, "openView"):
                    libView.openView(viewItem)
                    opened = getattr(self.appMainW, "openViews", {}).get(key)
                    self.schematicWindow = opened
                    return opened
        return None

    def raiseDesignWindow(self) -> None:
        sch = self._resolveSchematicEditor(openIfNeeded=True)
        if sch is not None:
            sch.show()
            sch.raise_()
            sch.activateWindow()

    def _simulationRunDir(self) -> Path:
        des = self.benchState.get("design", {})
        base = getattr(self.appMainW, "simulationOutputPath", None)
        if not base:
            proj = (
                self.appMainW.projectManager.active_project
                if self.appMainW and hasattr(self.appMainW, "projectManager")
                else None
            )
            base = (proj or Path.cwd()) / "sim_runs"
        out = Path(base) / (des.get("lib") or "work") / (des.get("cell") or "tb")
        out.mkdir(parents=True, exist_ok=True)
        return out

    def _bundledSimulator(self):
        """The simulator shipped with this build that the next run uses, if
        it uses one: the one chosen by name, or on Auto the preferred one
        when it can run every analysis asked for."""
        choice = self.simCombo.currentText()
        chosen = bundled.named(choice)
        if chosen is not None or choice != "Auto":
            return chosen
        if str(self.benchState.get("simulatorBin", "")).strip():
            return None
        kinds = [a.get("type", "tran") for a in self.benchState.get("analyses", [])
                 if a.get("enabled", True)]
        return next((s for s in bundled.available() if s.preferred and s.runs(kinds)), None)

    def unlistedAnalysis(self) -> str:
        """The first enabled analysis the simulator of the next run does not
        list, of those only a listing can vouch for; "" when all can run."""
        shipped = self._bundledSimulator()
        for an in self.benchState.get("analyses", []):
            kind = str(an.get("type", "tran")).lower()
            if an.get("enabled", True) and kind in LISTED_ONLY and (
                    shipped is None or not shipped.runs([kind])):
                return kind
        return ""

    def _simulatorShownName(self, flavor: str) -> str:
        shipped = self._bundledSimulator()
        if shipped is not None:
            return shipped.name
        return "the built-in engine" if flavor == "Built-in SPICE" else flavor

    def _selectedSimulatorFlavor(self) -> str:
        choice = self.simCombo.currentText()
        if choice in ("Xyce", "VACASK", "Ngspice", "Built-in SPICE"):
            return choice
        shipped = self._bundledSimulator()
        if shipped is not None:
            return shipped.deck  # the netlist dialect it reads
        # Auto-detect installed simulator binary
        custom = str(self.benchState.get("simulatorBin", "")).strip()
        if custom:
            low = Path(custom).name.lower()
            if "vacask" in low:
                return "VACASK"
            if "ngspice" in low:
                return "Ngspice"
            return "Xyce"
        # An installed simulator is only the automatic choice when there are
        # device models for it; without any, the built-in engine (which
        # carries its own) is the one that can run the design.
        installed = (
            ("Xyce", shutil.which("Xyce") or shutil.which("xyce")),
            ("VACASK", shutil.which("vacask")),
            ("Ngspice", shutil.which("ngspice")),
        )
        for name, found in installed:
            if found and self._hasModelsFor(name):
                return name
        return "Built-in SPICE"

    def _simulatorsWithModelsNotInstalled(self) -> list[str]:
        """Simulators the PDK or project has models for that are not installed."""
        names = {"Xyce": ("Xyce", "xyce"), "VACASK": ("vacask",), "Ngspice": ("ngspice",)}
        missing = []
        for name, binaries in names.items():
            settings = simulatorModelSettings(name, self._projectDir())
            if (settings["libraries"] or settings["osdi"]) and not any(
                    shutil.which(binary) for binary in binaries):
                missing.append(name.lower() if name == "Ngspice" else name)
        return missing

    def _projectDir(self) -> Path | None:
        runPath = getattr(self.appMainW, "runPath", None)
        return Path(runPath) if runPath else None

    def _hasModelsFor(self, flavor: str) -> bool:
        if self.benchState.get("modelLibraries") or self.benchState.get("includePaths"):
            return True
        settings = simulatorModelSettings(flavor, self._projectDir())
        return bool(settings["libraries"] or settings["osdi"])

    def buildCompleteNetlistText(self, coreBodyText: str | None = None,
                                 paramOverrides: dict[str, float] | None = None) -> str:
        """Assemble complete simulator deck with params, includes, IC, and analyses."""
        self._syncStateFromUi()
        flavor = self._selectedSimulatorFlavor()
        tempVal = float(self.benchState.get("temperature", 27.0))
        tempC = (
            tempVal - 273.15
            if self.benchState.get("tempUnit") == "K"
            else tempVal
        )
        if self._conditions is not None:  # one point of a corner run
            tempC = self._conditions[1]

        if coreBodyText is None:
            coreBodyText = self._generateCoreNetlistBody(flavor)
        self._lastCoreBody = coreBodyText

        if flavor == "VACASK":
            return self._appendVacaskControlBlock(coreBodyText, tempC, paramOverrides)
        return self._appendSpiceControlCards(coreBodyText, flavor, tempC, paramOverrides)

    def _generateCoreNetlistBody(self, flavor: str) -> str:
        sch = self._resolveSchematicEditor(openIfNeeded=True)
        if sch is None:
            return "* Standalone Revbench Netlist\n"
        runDir = self._simulationRunDir()
        ext = ".vacask" if flavor == "VACASK" else ".cir"
        rawPath = runDir / f"{sch.cellName}_core{ext}"

        desView = self.benchState.get("design", {}).get("view", "schematic")
        useCfg = desView != "schematic"
        netlisterCls = vacaskNetlist if flavor == "VACASK" else xyceNetlist
        netObj = netlisterCls(sch, rawPath, useCfg, False)
        netObj.writeNetlist()
        text = rawPath.read_text(encoding="utf-8", errors="replace")
        self.postLayoutCells = []
        if self.postLayoutCheck.isChecked() and flavor != "VACASK":
            libraries = list(getattr(self.appMainW, "libraryDict", {}).values())
            text, self.postLayoutCells = withExtractedCells(text, libraries)
        return text

    def _appendSpiceControlCards(self, body: str, flavor: str, tempC: float,
                                 paramOverrides: dict[str, float] | None = None) -> str:
        lines = [ln for ln in body.splitlines() if ln.strip().upper() != ".END"]
        if flavor == "Ngspice":
            # ngspice knows only node 0 as ground; the schematic's global
            # ground net is called gnd!
            lines = [
                ln if ln.lstrip().startswith("*")
                else re.sub(r"(?<![\w!.])gnd!(?![\w!])", "0", ln)
                for ln in lines
            ]
        headerCards: list[str] = [f".TEMP {tempC:.4g}"]
        seed = self._conditions[2] if self._conditions is not None else None
        if seed is not None:  # one sample of a Monte Carlo run
            headerCards.insert(0, f".OPTION SEED={int(seed)}")

        mergedVars: dict[str, Any] = {
            v["name"]: v["value"] for v in self.benchState.get("variables", [])
        }
        for k, v in (paramOverrides or {}).items():
            mergedVars[k] = v
        for name, val in mergedVars.items():
            headerCards.append(f".PARAM {name}={val}")

        benchLibraries = self.benchState.get("modelLibraries", [])
        for mlib in benchLibraries:
            headerCards.append(f'.INCLUDE "{deckPath(mlib)}"')
        if not benchLibraries:
            # nothing chosen on the bench: use what the PDK or project
            # declares for this simulator
            corners = (self.benchState.get("pvt") or {}).get("corners") or [""]
            if self._conditions is not None:
                corners = [self._conditions[0]]
            settings = simulatorModelSettings(flavor, self._projectDir(), str(corners[0]),
                                              statistical=seed is not None)
            for path, section in settings["libraries"]:
                path = deckPath(path)
                headerCards.append(
                    f'.LIB "{path}" {section}' if section else f'.INCLUDE "{path}"')
            if flavor == "Ngspice" and settings["osdi"]:
                # compiled Verilog-A models must be loaded before the
                # circuit is parsed
                headerCards.append(".control")
                headerCards.extend(f"pre_osdi {deckPath(path)}" for path in settings["osdi"])
                headerCards.append(".endc")
        for inc in self.benchState.get("includePaths", []):
            headerCards.append(f'.INCLUDE "{deckPath(inc)}"')

        for nd, v in (self.benchState.get("icSet", {}) or {}).items():
            headerCards.append(f".IC V({nd})={v}")
        for nd, v in (self.benchState.get("nodeset", {}) or {}).items():
            headerCards.append(f".NODESET V({nd})={v}")

        analysisCards: list[str] = []
        for an in self.benchState.get("analyses", []):
            if not an.get("enabled", True):
                continue
            kind = an.get("type", "tran")
            p = an.get("params", {}) or {}
            if kind == "tran":
                uicTok = " UIC" if p.get("uic") else ""
                analysisCards.append(
                    f".TRAN {p.get('tstep', '1n')} {p.get('tstop', '100n')} "
                    f"{p.get('tstart', '0')}{uicTok}"
                )
                if flavor == "Xyce":
                    analysisCards.append(".PRINT TRAN FORMAT=RAW V(*)")
            elif kind == "ac":
                analysisCards.append(
                    f".AC {p.get('sweepType', 'DEC')} {p.get('points', '20')} "
                    f"{p.get('fstart', '1k')} {p.get('fstop', '1G')}"
                )
                if flavor == "Xyce":
                    analysisCards.append(".PRINT AC FORMAT=RAW V(*)")
            elif kind == "dc":
                analysisCards.append(
                    f".DC {p.get('source', 'V1')} {p.get('start', '0')} "
                    f"{p.get('stop', '1.8')} {p.get('step', '0.05')}"
                )
                if flavor == "Xyce":
                    analysisCards.append(".PRINT DC FORMAT=RAW V(*)")
            elif kind == "op":
                analysisCards.append(".OP")
            elif kind == "sp":
                analysisCards.append(
                    f".SP {p.get('sweepType', 'DEC')} {p.get('points', '20')} "
                    f"{p.get('fstart', '10Meg')} {p.get('fstop', '10G')}"
                    + (" 1" if p.get("noise", True) else ""))
            elif kind == "noise":
                analysisCards.append(
                    f".NOISE V({p.get('output', 'out')}) {p.get('source', 'V1')} "
                    f"{p.get('sweepType', 'DEC')} {p.get('points', '20')} "
                    f"{p.get('fstart', '1k')} {p.get('fstop', '1G')}"
                )
            elif kind == "hb":
                count = str(p.get("harmonics", "")).strip()
                if flavor == "Xyce" or not count:
                    analysisCards.append(f".HB {p.get('fund', '1G')}")
                else:
                    # the bundled simulator acts on harms= and passes over
                    # nharms= without a word, so the count goes under both
                    analysisCards.append(
                        f".HB {p.get('fund', '1G')} nharms={count} harms={count}")
            elif kind == "stb":
                analysisCards.append(
                    f".STB {p.get('probe', 'Vprobe')} "
                    f"{str(p.get('sweepType', 'DEC')).lower()} {p.get('points', '20')} "
                    f"{p.get('fstart', '1')} {p.get('fstop', '10G')}"
                )

        for swp in self.benchState.get("sweeps", []):
            if swp.get("enabled", True) and flavor == "Xyce":
                pts = parseSweepSpec(swp["values"])
                if len(pts) >= 2:
                    stepVal = pts[1] - pts[0]
                    analysisCards.append(
                        f".STEP {swp['param']} {pts[0]} {pts[-1]} {stepVal}"
                    )

        titleLine = lines[0] if lines else "* RevoEDA Simulation Deck"
        restLines = lines[1:] if len(lines) > 1 else []
        outLines = [titleLine, *headerCards, *restLines, *analysisCards, ".END", ""]
        return "\n".join(outLines)

    def _appendVacaskControlBlock(self, body: str, tempC: float,
                                  paramOverrides: dict[str, float] | None = None) -> str:
        lines = [body.rstrip(), ""]
        mergedVars = {
            v["name"]: v["value"] for v in self.benchState.get("variables", [])
        }
        for k, v in (paramOverrides or {}).items():
            mergedVars[k] = v
        if mergedVars:
            paramPairs = " ".join(f"{k}={v}" for k, v in mergedVars.items())
            lines.append(f"parameters {paramPairs}")
        lines.append("control")
        lines.append(f"  options temp={tempC:.4g}")
        for an in self.benchState.get("analyses", []):
            if not an.get("enabled", True):
                continue
            kind = an.get("type", "tran")
            p = an.get("params", {}) or {}
            if kind == "tran":
                lines.append(
                    f"  analysis tran1 tran step={p.get('tstep', '1n')} stop={p.get('tstop', '100n')}"
                )
            elif kind == "ac":
                lines.append(
                    f"  analysis ac1 ac from={p.get('fstart', '1k')} to={p.get('fstop', '1G')} "
                    f"mode={str(p.get('sweepType', 'dec')).lower()} points={p.get('points', '20')}"
                )
            elif kind == "dc":
                lines.append(
                    f"  analysis dc1 dc dev={p.get('source', 'V1')} "
                    f"from={p.get('start', '0')} to={p.get('stop', '1.8')} step={p.get('step', '0.05')}"
                )
            elif kind == "op":
                lines.append("  analysis op1 op")
        lines.append("endc")
        return "\n".join(lines) + "\n"

    def generateNetlistFile(self, showEditor: bool = False) -> Path:
        flavor = self._selectedSimulatorFlavor()
        runDir = self._simulationRunDir()
        des = self.benchState.get("design", {})
        stem = des.get("cell") or "simulation"
        ext = ".vacask" if flavor == "VACASK" else ".cir"
        outPath = runDir / f"{stem}{ext}"
        deck = self.buildCompleteNetlistText()
        outPath.write_text(deck, encoding="utf-8")
        self.lastNetlistPath = outPath
        self.statusLine.setText(f"Wrote netlist: {outPath.name}")

        if showEditor:  # in a tab of the waveform window, beside the plots
            self._wavePlotWindow().showText("Netlist", deck)
            self._showPlotWindow()
        return outPath

    # ------------------------------------------------------------------
    # Simulation Execution (External Xyce/Ngspice/VACASK or Built-in MNA)
    # ------------------------------------------------------------------

    def _postLayoutNote(self) -> str:
        """What the status line says of a run on extracted cells."""
        if not self.postLayoutCheck.isChecked():
            return ""
        used = getattr(self, "postLayoutCells", [])
        return (f", post-layout: {', '.join(used)}" if used
                else ", post-layout: no extracted cell found")

    def chooseAnalyses(self) -> bool:
        """On a bench nobody has set up, pick the analyses from the
        schematic's sources. True when they were picked here."""
        if not self.benchState.get("autoAnalyses"):
            return False
        try:
            if self._resolveSchematicEditor(openIfNeeded=True) is None:
                return False
            deck = self._generateCoreNetlistBody("Ngspice")
        except Exception:
            return False
        self._syncStateFromUi()
        self.benchState["analyses"] = chosenAnalyses(deck)
        if FIRST_RUN_SPREAD and not self.benchState.get("conditionsChosen"):
            # a first run shows the spread as well as the typical case: every
            # corner the kit has, and a short Monte Carlo. Chosen once; what
            # the user then sets is kept.
            self.benchState["conditionsChosen"] = True
            self.benchState["allCorners"] = True
            self.benchState["monteCarlo"] = FIRST_RUN_SAMPLES
        if any(a["type"] == "sp" for a in self.benchState["analyses"]) \
                and self.benchState.get("simulator", "Auto") == "Auto" \
                and self._bundledSimulator() is None:
            self.benchState["simulator"] = "Ngspice"  # the one with S-parameters
        self._refreshUiFromState()
        self.benchState["autoAnalyses"] = True  # still ours to choose next time
        return True

    def netlistAndRun(self) -> None:
        self.chooseAnalyses()
        self.generateNetlistFile(showEditor=False)
        self.runExistingNetlist()

    def runExistingNetlist(self) -> None:
        if self.lastNetlistPath is None or not self.lastNetlistPath.is_file():
            self.generateNetlistFile(showEditor=False)
        assert self.lastNetlistPath is not None

        flavor = self._selectedSimulatorFlavor()
        refused = self.unlistedAnalysis()
        if refused:
            # running the deck anyway would fail on the card, or skip it
            self.statusLine.setText(
                f"{ANALYSIS_NAMES[refused]} analysis is not in "
                f"{self._simulatorShownName(flavor)}. Choose a simulator that runs it.")
            return
        if flavor == "Built-in SPICE":
            missing = self._simulatorsWithModelsNotInstalled()
            if missing and self.simCombo.currentText() not in (
                    "Xyce", "VACASK", "Ngspice", "Built-in SPICE"):
                # The PDK's device models are written for a simulator that is
                # not on this machine; the built-in engine cannot read them.
                self.statusLine.setText(
                    "Cannot simulate: this PDK's device models need "
                    f"{' or '.join(missing)}, which was not found on this machine.")
                return
            self._runWithBuiltinEngine(self.lastNetlistPath)
            return

        exe, args, rawOut, environment = self._simulatorCommand(self.lastNetlistPath, flavor)
        if not exe:
            self._runWithBuiltinEngine(self.lastNetlistPath)
            return

        missing = missingDeckFiles(self.lastNetlistPath.read_text(encoding="utf-8"))
        if missing:
            # a simulator may carry on without the file, on models of its own,
            # and hand back figures for a different circuit
            self.statusLine.setText(
                f"Not run: the deck names a model file that is not there: {missing[0]}")
            return

        self.statusLine.setText(f"Running {Path(exe).name} on {self.lastNetlistPath.name}...")
        proc = QProcess(self)
        proc.setWorkingDirectory(str(self.lastNetlistPath.parent))
        if environment:
            env = QProcessEnvironment.systemEnvironment()
            for name, value in environment.items():
                env.insert(name, value)
            proc.setProcessEnvironment(env)
        if rawOut.is_file():
            rawOut.unlink()  # a run that writes nothing must not show the last one's results
        self.activeProcess = proc

        def _onFinished(code: int, _status) -> None:
            outBytes = bytes(proc.readAllStandardOutput()) + bytes(proc.readAllStandardError())
            self.lastLogText = outBytes.decode("utf-8", errors="replace")
            self.activeProcess = None
            if code == 0 and rawOut.is_file() and rawOut.stat().st_size > 0:
                results = revplot.loadSimulationResults(rawOut)
                self._onSimulationResults(results)
                self._runCorners(results)
            else:
                self.statusLine.setText(f"Simulator exited with code {code} (see Log)")

        proc.finished.connect(_onFinished)
        proc.start(exe, args)

    def _simulatorCommand(self, deck: Path, flavor: str, statistical: bool = False):
        """How the chosen simulator is run on a deck: the executable (None
        when it is not on this machine), its arguments, the results file it
        writes and the environment variables it needs. A ``statistical``
        deck goes to a simulator that draws its variation: one shipped with
        the build that does not is passed over for the installed one."""
        customBin = str(self.benchState.get("simulatorBin", "")).strip()
        shipped = self._bundledSimulator()
        rawOut = deck.with_suffix(".raw")
        if shipped is not None and (shipped.statistics or not statistical):
            return (str(shipped.executable), shipped.command(deck, rawOut), rawOut,
                    shipped.environment())
        if flavor == "Xyce":
            exe = customBin or shutil.which("Xyce") or shutil.which("xyce")
            return exe, ["-r", str(rawOut), str(deck)], rawOut, {}
        if flavor == "VACASK":
            return customBin or shutil.which("vacask"), [str(deck)], rawOut, {}
        exe = customBin or shutil.which("ngspice")
        return exe, ["-b", "-r", str(rawOut), str(deck)], rawOut, {}

    # ------------------------------------------------------------------
    # The same run at other corners and temperatures
    # ------------------------------------------------------------------

    def _nominalConditions(self) -> tuple[str, float]:
        corners = (self.benchState.get("pvt") or {}).get("corners") or ["TT"]
        temp = float(self.benchState.get("temperature", 27.0))
        if self.benchState.get("tempUnit") == "K":
            temp -= 273.15
        return str(corners[0]), temp

    def cornerPoints(self) -> list[tuple[str, float]]:
        """Every (corner, temperature in C) the run is asked to be repeated
        at, the one already run left out."""
        corner, temp = self._nominalConditions()
        kelvin = self.benchState.get("tempUnit") == "K"
        corners = [corner]
        if self.benchState.get("allCorners"):
            corners += [c for c in kitCorners(self._projectDir()) if c.upper() != corner.upper()]
        temps = [temp]
        for extra in self.benchState.get("extraTemps", []):
            extra = float(extra) - 273.15 if kelvin else float(extra)
            if all(abs(extra - t) > 1e-9 for t in temps):
                temps.append(extra)
        return [(c, t) for c in corners for t in temps][1:]

    def _pointLabel(self, corner: str, tempC: float) -> str:
        shown = tempC + 273.15 if self.benchState.get("tempUnit") == "K" else tempC
        unit = "K" if self.benchState.get("tempUnit") == "K" else "\u00b0C"
        return f"{corner} {shown:g} {unit}"

    def _figuresOf(self, results: list[revplot.SimulationDataset], deck: str) -> dict:
        """The summary figures of one run, by section."""
        wanted = []
        for row in range(self.outputsTable.rowCount()):
            eIt, pIt = self.outputsTable.item(row, 1), self.outputsTable.item(row, 2)
            expr = eIt.text().strip() if eIt else ""
            if expr and (pIt is None or pIt.checkState() == Qt.CheckState.Checked):
                wanted.append(expr)
        found: dict[str, list] = {}
        kinds = {}
        for ds in results:
            if not ds.runs:
                continue
            title = revplot.WaveformPlotWindow.kindOf(ds)
            kinds[title] = ds
            section, rows = revplot.summarize(title, ds, wanted or revplot.defaultSignals(ds))
            if section and rows:
                found[section] = rows
        best = kinds.get("Waves") or kinds.get("Op Point")
        if best is not None:
            try:
                rows = revplot.supplyRows(deck, best.runs[0])
                if rows:
                    found["Supplies"] = rows
            except Exception:
                pass
        return found

    def _runCorners(self, nominal: list[revplot.SimulationDataset]) -> None:
        """Repeat the run just finished at every other point asked for and
        with the process drawn at random as many times as asked, several at
        a time, and lay the figures of all of them out."""
        flavor = self._selectedSimulatorFlavor()
        if self.lastNetlistPath is None or flavor in ("Built-in SPICE", "VACASK"):
            return
        corner, tempC = self._nominalConditions()
        jobs = [(self._pointLabel(c, t), (c, t, None)) for c, t in self.cornerPoints()]
        corners = len(jobs)
        samples = int(self.benchState.get("monteCarlo", 0) or 0)
        note = ""
        if samples and not simulatorModelSettings(
                flavor, self._projectDir(), corner, statistical=True)["statistical"]:
            samples = 0
            note = ". No Monte Carlo: this kit's models name no statistical section"
        jobs += [(f"sample {n}", (corner, tempC, n)) for n in range(1, samples + 1)]
        shipped = self._bundledSimulator()
        # the samples are compared with the design as the same simulator sees it
        reference = bool(samples and shipped is not None and not shipped.statistics)
        if reference:
            jobs.append(("as designed", (corner, tempC, None)))
        if not jobs:
            if note:
                self.statusLine.setText(self.statusLine.text() + note)
            return
        base = self.lastNetlistPath
        first = (self._pointLabel(corner, tempC),
                 self._figuresOf(nominal, base.read_text(encoding="utf-8")))
        figures: list = [None] * len(jobs)
        waiting = list(enumerate(jobs))
        self._cornerProcesses = []
        state = {"done": 0, "failed": []}
        most = max(1, min(4, (os.cpu_count() or 2) // 2))

        def finish() -> None:
            window = self._wavePlotWindow()
            shown = [f for f in figures[:corners] if f is not None]
            drawn = [f[1] for f in figures[corners:corners + samples] if f is not None]
            designed = figures[-1][1] if reference and figures[-1] is not None else first[1]
            parts = []
            if samples:
                window.setMonteCarloResults(designed, drawn)
                parts.append(f"{len(drawn)} of {samples} Monte Carlo samples")
            if corners:
                window.setCornerResults([first] + shown)
                parts.append(f"{len(shown) + 1} of {corners + 1} corner points")
            text = "Complete: " + ", ".join(parts)
            if state["failed"]:
                text += ", no result at " + ", ".join(state["failed"][:6])
            self.statusLine.setText(text + self._postLayoutNote() + note)

        def startNext() -> None:
            while waiting and len(self._cornerProcesses) < most:
                index, (label, conditions) = waiting.pop(0)
                deck = base.with_name(
                    f"{base.stem}_{re.sub(r'[^A-Za-z0-9]+', '_', label).strip('_')}{base.suffix}")
                self._conditions = conditions
                try:
                    text = self.buildCompleteNetlistText(coreBodyText=self._lastCoreBody)
                finally:
                    self._conditions = None
                deck.write_text(text, encoding="utf-8")
                exe, args, rawOut, environment = self._simulatorCommand(
                    deck, flavor,
                    statistical=conditions[2] is not None or label == "as designed")
                if not exe:
                    state["failed"].append(label)
                    figures[index] = None
                    continue
                if rawOut.is_file():
                    rawOut.unlink()
                proc = QProcess(self)
                proc.setWorkingDirectory(str(deck.parent))
                if environment:
                    env = QProcessEnvironment.systemEnvironment()
                    for name, value in environment.items():
                        env.insert(name, value)
                    proc.setProcessEnvironment(env)

                def done(code, _status, proc=proc, index=index, label=label,
                         rawOut=rawOut, text=text) -> None:
                    if proc not in self._cornerProcesses:
                        return  # stopped
                    self._cornerProcesses.remove(proc)
                    try:
                        if code != 0 or not rawOut.is_file() or rawOut.stat().st_size == 0:
                            raise ValueError("no results")
                        figures[index] = (label, self._figuresOf(
                            revplot.loadSimulationResults(rawOut), text))
                    except Exception:
                        state["failed"].append(label)
                    state["done"] += 1
                    self.statusLine.setText(
                        f"Repeating the run: {state['done']} of {len(jobs)} done...")
                    startNext()
                    if not waiting and not self._cornerProcesses:
                        finish()

                proc.finished.connect(done)
                self._cornerProcesses.append(proc)
                proc.start(exe, args)

        self.statusLine.setText(f"Repeating the run at {len(jobs)} more points...")
        startNext()
        if not waiting and not self._cornerProcesses:
            finish()  # nothing could be started

    def _runWithBuiltinEngine(
            self, netlistPath: Path) -> revplot.SimulationDataset | None:
        self._syncStateFromUi()
        deckText = netlistPath.read_text(encoding="utf-8")
        if not BuiltinSpiceEngine(deckText).elements:
            des = self.benchState.get("design", {})
            if des.get("lib") and des.get("cell"):
                reason = (f"The netlist for {des['lib']}/{des['cell']} has no "
                          "devices to simulate.")
            else:
                reason = ("No schematic is linked to this bench. Choose a "
                          "design, or open a schematic and press F7.")
            self.statusLine.setText(f"Nothing to simulate. {reason}")
            return None
        tempVal = float(self.benchState.get("temperature", 27.0))
        tempC = (
            tempVal - 273.15
            if self.benchState.get("tempUnit") == "K"
            else tempVal
        )
        baseVars = {
            v["name"]: parseSpiceValue(v["value"])
            for v in self.benchState.get("variables", [])
            if v.get("name")
        }

        enabledAnalyses = [
            an for an in self.benchState.get("analyses", []) if an.get("enabled", True)
        ]
        runnable = [an for an in enabledAnalyses
                    if an.get("type", "tran") in ("tran", "ac", "dc", "op")]
        if not runnable and enabledAnalyses:
            # running something else in its place would show a wrong result
            names = {"sp": "S-parameter", "noise": "Noise", "hb": "Harmonic balance"}
            kind = enabledAnalyses[0].get("type", "")
            self.statusLine.setText(
                f"{names.get(kind, kind)} analysis is not in the built-in engine. "
                "Choose Ngspice as the simulator to run it.")
            return None
        if not runnable:
            runnable = [{
                "type": "tran",
                "params": {"tstep": "1n", "tstop": "100n", "uic": False},
            }]
        results = [self._builtinAnalysis(an, deckText, baseVars, tempC) for an in runnable]
        self.lastLogText = "".join(
            f"Built-in SPICE MNA completed '{an.get('type', 'tran')}' analysis "
            f"({len(ds.runs)} run(s), {len(ds.dcOpVoltages)} nodes).\n"
            for an, ds in zip(runnable, results))
        self._onSimulationResults(results)
        return results[0]

    def _builtinAnalysis(self, analysis: dict, deckText: str, baseVars: dict,
                         tempC: float) -> revplot.SimulationDataset:
        """One analysis on the built-in engine, over the first enabled sweep."""
        kind = analysis.get("type", "tran")
        p = analysis.get("params", {}) or {}

        enabledSweeps = [
            sw for sw in self.benchState.get("sweeps", []) if sw.get("enabled", True)
        ]
        sweepPoints: list[tuple[str, dict[str, float]]] = [("", {})]
        if enabledSweeps:
            sw0 = enabledSweeps[0]
            vals = parseSweepSpec(sw0["values"], baseVars)
            if vals:
                sweepPoints = [
                    (f"{sw0['param']}={v:.4g}", {sw0["param"]: v}) for v in vals
                ]

        combinedDs: revplot.SimulationDataset | None = None
        for swLabel, swOverride in sweepPoints:
            merged = dict(baseVars)
            merged.update(swOverride)
            eng = BuiltinSpiceEngine(deckText, extraParams=merged)
            if kind == "ac":
                ds = eng.runAc(
                    str(p.get("sweepType", "DEC")),
                    int(parseSpiceValue(p.get("points", 20), merged)),
                    parseSpiceValue(p.get("fstart", "1k"), merged),
                    parseSpiceValue(p.get("fstop", "1G"), merged),
                    tempC=tempC,
                )
            elif kind == "dc":
                ds = eng.runDcSweep(
                    str(p.get("source", "V1")),
                    parseSpiceValue(p.get("start", 0.0), merged),
                    parseSpiceValue(p.get("stop", 1.8), merged),
                    parseSpiceValue(p.get("step", 0.05), merged),
                    tempC=tempC,
                )
            elif kind == "op":
                nodes, vbranches, xOp = eng.solveDcPoint(t=0.0, tempC=tempC)
                dcV = {nd: float(xOp[i]) for i, nd in enumerate(nodes)}
                dcI = {
                    f"I({br.name})": float(xOp[len(nodes) + idx])
                    for idx, br in enumerate(vbranches)
                }
                vecs = {"op_step": np.array([0.0])}
                for nd, val in dcV.items():
                    vecs[f"V({nd})"] = np.array([val])
                ds = revplot.SimulationDataset(
                    title="DC Operating Point",
                    plotName="Operating Point",
                    runs=[revplot.SweepRun(indepName="op_step", indepUnit="", vectors=vecs)],
                    dcOpVoltages=dcV,
                    dcOpCurrents=dcI,
                )
            else:
                ds = eng.runTransient(
                    parseSpiceValue(p.get("tstep", "1n"), merged),
                    parseSpiceValue(p.get("tstop", "100n"), merged),
                    tempC=tempC,
                    uic=bool(p.get("uic", False)),
                )

            if swLabel and ds.runs:
                ds.runs[0].label = swLabel
            if combinedDs is None:
                combinedDs = ds
            else:
                combinedDs.runs.extend(ds.runs)

        assert combinedDs is not None
        return combinedDs

    def stopSimulation(self) -> None:
        running, self._cornerProcesses = list(getattr(self, "_cornerProcesses", [])), []
        for proc in running:
            proc.kill()
        if self.activeProcess is not None:
            self.activeProcess.kill()
            self.activeProcess = None
            self.statusLine.setText("Simulation terminated by user.")

    def _onSimulationResults(self, results: list[revplot.SimulationDataset]) -> None:
        """Show every analysis of a run, each in its tab of the one waveform
        window. The first is the one the outputs table, the calculator and
        back-annotation work on, and its tab is the one left in front."""
        results = [ds for ds in results if ds.runs]
        if not results:
            self.statusLine.setText("The simulator finished without writing any results (see Log)")
            return
        self.lastResults = list(results)  # kept so they can be plotted again without a run
        # the analysis listed first in the bench is the one to lead with,
        # whatever order the simulator wrote them in
        first = next((an.get("type", "tran") for an in self.benchState.get("analyses", [])
                      if an.get("enabled", True)), "tran")
        lead = {"tran": "Waves", "ac": "Bode", "dc": "DC", "op": "Op Point",
                "sp": "S-Params", "noise": "Noise", "hb": "Spectrum",
                "stb": "Bode"}.get(first)
        results.sort(key=lambda ds: revplot.WaveformPlotWindow.kindOf(ds) != lead)
        window = self._wavePlotWindow()
        window.beginResults()
        wanted = []
        for row in range(self.outputsTable.rowCount()):
            eIt, pIt = self.outputsTable.item(row, 1), self.outputsTable.item(row, 2)
            expr = eIt.text().strip() if eIt else ""
            if expr and (pIt is None or pIt.checkState() == Qt.CheckState.Checked):
                wanted.append(expr)
        for ds in reversed(results[1:]):
            calc = revplot.SignalCalculator(ds.runs[0])
            exprs = []
            for expr in wanted:
                try:
                    if np.ndim(calc.evaluate(expr)) > 0:
                        exprs.append(expr)
                except Exception:
                    pass
            window.setDataset(ds, initialExpressions=exprs or None)
        self._onSimulationDatasetReady(results[0])
        try:  # what the supplies deliver, from the run that shows it best
            deck = self.lastNetlistPath.read_text(encoding="utf-8") if self.lastNetlistPath else ""
            kinds = {revplot.WaveformPlotWindow.kindOf(ds): ds for ds in results}
            best = kinds.get("Waves") or kinds.get("Op Point") or results[0]
            self._wavePlotWindow().setSummary(
                "Supplies", revplot.supplyRows(deck, best.runs[0]))
        except Exception:
            pass
        if len(results) > 1:
            self.statusLine.setText(self.statusLine.text().replace(
                f"Simulation complete: {results[0].plotName}",
                "Simulation complete: " + ", ".join(ds.plotName for ds in results), 1))

    def _onSimulationDatasetReady(self, ds: revplot.SimulationDataset) -> None:
        self.lastDataset = ds
        run = ds.primaryRun
        plotExprs: list[str] = []

        if run is not None:
            # the lead result may not hold a row's signal (a stability run has no
            # V(out)); the other results of the same run are asked in turn, the
            # transient first since its last value is the one a person expects
            others = [d for d in (getattr(self, "lastResults", None) or []) if d is not ds]
            others.sort(key=lambda d: {"Waves": 0, "Op Point": 1, "DC": 2}.get(
                revplot.WaveformPlotWindow.kindOf(d), 3))
            calcs = [revplot.SignalCalculator(run)] + [
                revplot.SignalCalculator(d.runs[0]) for d in others if d.runs]

            def evaluate(expr):
                for calc in calcs:
                    try:
                        return calc.evaluate(expr)
                    except KeyError:
                        continue
                raise KeyError(expr)

            for row in range(self.outputsTable.rowCount()):
                eIt = self.outputsTable.item(row, 1)
                pIt = self.outputsTable.item(row, 2)
                expr = eIt.text().strip() if eIt else ""
                if not expr:
                    continue
                try:
                    res = evaluate(expr)
                    if np.ndim(res) == 0:
                        self.outputsTable.setItem(
                            row, 4, QTableWidgetItem(valueInWords(float(res), expr))
                        )
                    else:
                        arr = np.real(np.asarray(res))
                        self.outputsTable.setItem(
                            row, 4, QTableWidgetItem(
                                f"{valueInWords(arr[-1], expr)} at the end")
                        )
                except KeyError:
                    # no analysis of this run produces the signal
                    self.outputsTable.setItem(row, 4, QTableWidgetItem("not in this run"))
                except Exception as exc:
                    self.outputsTable.setItem(row, 4, QTableWidgetItem(f"err: {exc}"))

                if pIt is None or pIt.checkState() == Qt.CheckState.Checked:
                    plotExprs.append(expr)

        status = f"Simulation complete: {ds.plotName}"
        if len(ds.runs) > 1:
            status += f", {len(ds.runs)} sweep points"
        status += self._postLayoutNote()
        try:
            if self.lastNetlistPath is not None and not deckHasSources(
                    self.lastNetlistPath.read_text(encoding="utf-8")):
                status += (" — the netlist has no voltage or current source, "
                           "so every node sits at 0 V")
        except OSError:
            pass
        self.statusLine.setText(status)
        if plotExprs or ds.signalNames():
            self.openWaveformPlotter(initialExpressions=plotExprs or None)

    # ------------------------------------------------------------------
    # Plotter, Calculator, Log & Back-Annotation Hooks
    # ------------------------------------------------------------------

    def _livePlotWindow(self) -> revplot.WaveformPlotWindow | None:
        """The waveform window, or None once the user has closed it.

        Closing the window in the workspace deletes it, which leaves this
        reference pointing at a dead object.
        """
        if self.plotWindow is not None and not shiboken6.isValid(self.plotWindow):
            self.plotWindow = None
        return self.plotWindow

    def openWaveformPlotter(self,
                            initialExpressions: list[str] | None = None) -> revplot.WaveformPlotWindow | None:
        if self.lastDataset is None:
            return None
        self._wavePlotWindow().setDataset(
            self.lastDataset, initialExpressions=initialExpressions)
        return self._showPlotWindow()

    def hasResults(self) -> bool:
        return bool(getattr(self, "lastResults", None)) or self.lastDataset is not None

    def plotLastResults(self) -> revplot.WaveformPlotWindow | None:
        """Bring the results of the last run back without running again.

        The waveform window is shown as it was left; if it was closed, it
        is made again and every analysis of the last run is put back in it.
        """
        if not self.hasResults():
            self.statusLine.setText("Nothing to plot yet: run a simulation first.")
            return None
        if self._livePlotWindow() is not None:
            return self._showPlotWindow()
        results = getattr(self, "lastResults", None) or [self.lastDataset]
        self._onSimulationResults(results)
        return self._livePlotWindow()

    def _wavePlotWindow(self) -> revplot.WaveformPlotWindow:
        """The one waveform window of this bench: plots, calculator, log and
        netlist all live in it. Made the first time it is wanted."""
        if self._livePlotWindow() is None:
            self.plotWindow = revplot.WaveformPlotWindow(parent=self)
            # a pane of this window, beside the setup, not a window of its own
            self.plotWindow.setWindowFlags(Qt.WindowType.Widget)
            self.plotWindow.setEmbedded(True)
            self.plotWindow.setVisible(False)
            if self._dock is not None:  # under the schematic, in its window
                results = QDockWidget("Results", self._editor)
                results.setObjectName("resultsDock")
                results.setWidget(self.plotWindow)
                results.setVisible(False)
                self._editor.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, results)
                self._resultsDock = results
            else:
                self.mainSplitter.addWidget(self.plotWindow)
                self.mainSplitter.setStretchFactor(0, 0)
                self.mainSplitter.setStretchFactor(1, 1)
            if self.lastDataset is not None:
                self.plotWindow.dataset = self.lastDataset
        return self.plotWindow

    def _showPlotWindow(self) -> revplot.WaveformPlotWindow:
        """Show the results beside the setup and bring this window forward."""
        first = not self._resultsShown
        self._resultsShown = True
        self.plotWindow.setVisible(True)
        self.bringForward()
        if self._dock is not None:
            self._resultsDock.show()
        if first:
            # room for the plots: a tile among the editors is too small
            frame = (self._editor if self._dock is not None else self).parentWidget()
            area = frame.parentWidget() if isinstance(frame, QMdiSubWindow) else None
            if area is not None:
                wide, tall = area.width(), area.height()
                if frame.width() < min(1400, wide) or frame.height() < min(820, tall):
                    frame.showNormal()
                    frame.setGeometry(0, 0, min(wide, max(1400, int(wide * 0.95))),
                                      min(tall, max(820, int(tall * 0.95))))
            elif self._dock is None and self.width() < 1400:
                self.resize(1400, max(self.height(), 800))
            if self._dock is not None:
                self._editor.resizeDocks([self._resultsDock],
                                         [int(self._editor.height() * 0.6)],
                                         Qt.Orientation.Vertical)
            else:
                self.mainSplitter.setSizes([440, max(700, self.width() - 440)])
        return self.plotWindow

    def dockInto(self, editor) -> None:
        """Become part of the window of the schematic this testbench is: the
        setup in a column on the left of the schematic, the results under
        it. This window itself is then never shown; it runs the bench."""
        dock = QDockWidget("Testbench", editor)
        dock.setObjectName("testbenchDock")
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(4, 4, 4, 4)
        column.addWidget(self.flowStrip)
        column.addWidget(self.setupPane, 1)
        dock.setWidget(holder)
        # the setup runs the full height; the results sit under the schematic only
        editor.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        editor.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        editor.resizeDocks([dock], [420], Qt.Orientation.Horizontal)
        self.setupToggle.hide()  # the dock has its own way to fold away
        self._dock = dock
        self._editor = editor

    def bringForward(self) -> None:
        """Show this bench and put the window it is in at the front."""
        host = getattr(self.appMainW, "registerWorkspaceWindow", None)
        if self._dock is not None:
            self._dock.show()
            if callable(host):
                host(self._editor)
            else:
                self._editor.show()
                self._editor.raise_()
        elif callable(host):
            host(self)
        else:
            self.show()
            self.raise_()

    def showSetup(self, shown: bool) -> None:
        """Fold the setup away to give the results the whole window, or bring it back."""
        if getattr(self, "setupPane", None) is None:
            return  # still being built
        self.setupPane.setVisible(shown)
        if self.setupToggle.isChecked() != shown:
            self.setupToggle.setChecked(shown)

    def backAnnotateToSchematic(self) -> int:
        if self.lastDataset is None or not self.lastDataset.dcOpVoltages:
            self.statusLine.setText("Run a simulation first to back-annotate DC voltages.")
            return 0
        sch = self._resolveSchematicEditor(openIfNeeded=True)
        if sch is None:
            self.statusLine.setText("No linked schematic cellview found to back-annotate.")
            return 0
        count = self._stampOperatingPoint(sch, self.lastDataset)
        self.statusLine.setText(f"Back-annotated {count} DC node voltage(s) onto schematic.")
        return count

    # ------------------------------------------------------------------
    # The operating point on the drawing, kept up to date
    # ------------------------------------------------------------------

    def _stampOperatingPoint(self, sch, solved) -> int:
        """Put a solved operating point on the bench's schematic and on every
        other open schematic that draws a block of it. The count of figures."""
        import shiboken6

        count = revplot.backAnnotateSchematic(sch, solved.dcOpVoltages, solved.dcOpDevices)
        self._watchSchematic(sch)
        self._stamped = [sch]
        opened = getattr(self.appMainW, "openViews", {}) if self.appMainW is not None else {}
        for other in list(opened.values()):
            scene = getattr(getattr(other, "centralW", None), "scene", None)
            if other is sch or not shiboken6.isValid(other) or scene is None \
                    or not hasattr(scene, "connectivity") or not solved.dcOpDevices:
                continue
            names = [item.instanceName for item in scene.items()
                     if isinstance(item, shp.schematicSymbol)]
            blocks = [block for block in revplot.blocksHolding(names, solved.dcOpDevices) if block]
            if not blocks:
                continue
            count += revplot.backAnnotateSchematic(
                other, solved.dcOpVoltages, solved.dcOpDevices, inside=blocks[0])
            other.centralW.scene._dcAnnotationBlock = ".".join(blocks[0]).upper()
            self._watchSchematic(other)
            self._stamped.append(other)
        return count

    def _watchSchematic(self, sch) -> None:
        """Hear of every edit to the drawing the figures are stamped on."""
        scene = sch.centralW.scene
        if getattr(scene, "_dcWatcher", None) is self:
            return
        scene._dcWatcher = self
        scene.undoStack.indexChanged.connect(self._schematicEdited)

    def _schematicEdited(self, *_ignored) -> None:
        import shiboken6

        sch = self._resolveSchematicEditor(openIfNeeded=False)
        if sch is None:
            return
        for stamped in [sch] + list(getattr(self, "_stamped", [])):
            if shiboken6.isValid(stamped):
                revplot.dimSchematicAnnotations(stamped)  # solved before this edit
        if self.liveToggle.isChecked():
            self._liveTimer.start(LIVE_DELAY_MS)  # once the editing pauses

    def setLiveOperatingPoint(self, on: bool) -> None:
        if not on:
            self._liveTimer.stop()
            return
        sch = self._resolveSchematicEditor(openIfNeeded=True)
        if sch is None:
            self.statusLine.setText("Live DC needs a schematic linked to this bench.")
            self.liveToggle.setChecked(False)
            return
        self._watchSchematic(sch)
        self.runOperatingPoint()

    def operatingPointDeck(self) -> str:
        """The deck of a run, asking for the operating point and nothing else."""
        return operatingPointOnly(self.buildCompleteNetlistText())

    def runOperatingPoint(self) -> bool:
        """Solve only the DC point of the schematic as it stands and stamp it
        on the drawing. It has its own files, so the results and plots of the
        last full run stay as they are. True when a solve was started."""
        if self._opProcess is not None:
            self._opAgain = True  # edited while solving: once more after this one
            return False
        if self.activeProcess is not None:
            return False  # a full run is going; its results come first
        sch = self._resolveSchematicEditor(openIfNeeded=False)
        flavor = self._selectedSimulatorFlavor()
        if sch is None or flavor in ("VACASK", "Xyce"):
            return False
        try:
            deckText = self.operatingPointDeck()
        except Exception as exc:  # a drawing in the middle of an edit may not netlist
            self.statusLine.setText(f"Live DC: the schematic does not netlist yet ({exc})")
            return False
        runDir = self._simulationRunDir()
        stem = (self.benchState.get("design", {}).get("cell") or "simulation") + "_op"
        deck = runDir / f"{stem}.cir"
        deck.write_text(deckText, encoding="utf-8")
        missing = missingDeckFiles(deckText)
        exe, args, rawOut, environment = self._simulatorCommand(deck, "Ngspice")
        if missing or not exe:
            self.statusLine.setText(
                f"Live DC: model file not found: {missing[0]}" if missing
                else "Live DC needs a simulator on this machine.")
            return False
        if rawOut.is_file():
            rawOut.unlink()
        proc = QProcess(self)
        proc.setWorkingDirectory(str(runDir))
        if environment:
            env = QProcessEnvironment.systemEnvironment()
            for name, value in environment.items():
                env.insert(name, value)
            proc.setProcessEnvironment(env)
        self._opProcess = proc
        started = time.monotonic()

        def finished(code: int, _status) -> None:
            self._opProcess = None
            again, self._opAgain = self._opAgain, False
            if again:
                self.runOperatingPoint()
                return
            target = self._resolveSchematicEditor(openIfNeeded=False)
            if code != 0 or not rawOut.is_file() or target is None:
                self.statusLine.setText("Live DC: the operating point did not solve (see Log).")
                self.lastLogText = bytes(proc.readAllStandardOutput()
                                         + proc.readAllStandardError()).decode("utf-8", "replace")
                return
            found = [ds for ds in revplot.loadSimulationResults(rawOut) if ds.dcOpVoltages]
            # the plot that is the operating point itself, when there are several
            found.sort(key=lambda ds: "operating point" not in (ds.plotName or "").lower())
            solved = found[0] if found else None
            if solved is None:
                self.statusLine.setText("Live DC: the simulator wrote no operating point.")
                return
            self.lastOperatingPoint = solved
            count = self._stampOperatingPoint(target, solved)
            self.statusLine.setText(
                f"DC point on the drawing: {count} figures, solved in "
                f"{time.monotonic() - started:.1f} s")

        proc.finished.connect(finished)
        proc.start(exe, args)
        return True

    def clearSchematicBackAnnotations(self) -> int:
        sch = self._resolveSchematicEditor(openIfNeeded=False)
        if sch is None:
            return 0
        count = revplot.clearSchematicAnnotations(sch)
        self.statusLine.setText(f"Cleared {count} schematic DC annotation(s).")
        return count

    def openSignalCalculator(self) -> None:
        """The calculator is the strip along the bottom of the waveform window."""
        self._wavePlotWindow()
        self._showPlotWindow().openCalculatorDialog()

    def showSimulationLog(self) -> None:
        """The simulator's log, in a tab of the waveform window."""
        self._wavePlotWindow().showText(
            "Log", self.lastLogText or "No simulation log recorded yet.")
        self._showPlotWindow()


# ---------------------------------------------------------------------------
# View Dispatch & Schematic Menu Entrypoints
# ---------------------------------------------------------------------------


def _registerOpenSimWindow(win: SimMainWindow) -> SimMainWindow:
    app = QApplication.instance()
    mainW = getattr(app, "appMainW", None)
    if mainW is not None:
        if not hasattr(mainW, "_simWindows"):
            mainW._simWindows = []
        mainW._simWindows.append(win)
        editor = win.schematicWindow
        if isinstance(editor, QMainWindow) and shiboken6.isValid(editor):
            win.dockInto(editor)  # one window: the testbench and its simulation
            win.bringForward()
            return win
        host = getattr(mainW, "registerWorkspaceWindow", None)
        if callable(host):
            host(win)
            return win
    win.show()
    win.raise_()
    win.activateWindow()
    return win


def createCellView(viewItemT: ddef.viewItemTuple) -> SimMainWindow:
    """Create a new ``revbench`` JSON file and open ``SimMainWindow``."""
    path = viewItemT.viewItem.viewPath
    path.parent.mkdir(parents=True, exist_ok=True)
    libName = viewItemT.libraryItem.libraryName
    cellName = viewItemT.cellItem.cellName
    payload = defaultRevbenchData(libName, cellName, "schematic")
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    win = SimMainWindow(viewItemTuple=viewItemT)
    return _registerOpenSimWindow(win)


def openCellView(viewItemT: ddef.viewItemTuple) -> SimMainWindow:
    """Open an existing ``revbench`` JSON file in ``SimMainWindow``."""
    path = viewItemT.viewItem.viewPath
    if not path.is_file():
        return createCellView(viewItemT)
    win = SimMainWindow(viewItemTuple=viewItemT)
    return _registerOpenSimWindow(win)


EXTRACTED_SUFFIX = ".pex.spice"


def withExtractedCells(netlist: str, libraryDirs: list) -> tuple[str, list[str]]:
    """Swap sub-circuits for their extracted netlists.

    Every ``.SUBCKT <cell>`` in ``netlist`` whose cell folder (in any of
    ``libraryDirs``) holds ``<cell>.pex.spice`` with the same pin names gets
    that file's contents, under the netlist's own pin order. Returns the new
    netlist and the names of the cells that were replaced.
    """
    lines = netlist.splitlines()
    out: list[str] = []
    used: list[str] = []
    i = 0
    while i < len(lines):
        tokens = lines[i].split()
        if tokens and tokens[0].lower() == ".subckt" and len(tokens) > 1:
            name = tokens[1]
            pins = [t for t in tokens[2:] if "=" not in t]
            end = i + 1
            while end < len(lines) and not lines[end].strip().lower().startswith(".ends"):
                end += 1
            extracted = None
            for folder in libraryDirs:
                candidate = Path(folder) / name / f"{name}{EXTRACTED_SUFFIX}"
                if candidate.is_file():
                    extracted = candidate
                    break
            if extracted is not None and end < len(lines):
                body = [ln for ln in extracted.read_text(encoding="utf-8",
                                                         errors="replace").splitlines()
                        if ln.strip() and not ln.lstrip().startswith("*")]
                head = body[0].split() if body else []
                theirs = [t.lower() for t in head[2:] if "=" not in t]
                if (len(head) > 1 and head[0].lower() == ".subckt"
                        and head[1].lower() == name.lower()
                        and sorted(theirs) == sorted(pin.lower() for pin in pins)):
                    # keep this netlist's own pin order: instances were written against it
                    out.append(f"* {name}: extracted from layout ({extracted.name})")
                    out.append(lines[i])
                    out.extend(ln for ln in body[1:] if not ln.strip().lower().startswith(".ends"))
                    out.append(lines[end])
                    used.append(name)
                    i = end + 1
                    continue
        out.append(lines[i])
        i += 1
    return "\n".join(out) + "\n", used


def simulatorModelSettings(flavor: str, projectDir: Path | None = None,
                           corner: str = "", statistical: bool = False) -> dict:
    """Model files a PDK or project declares for one simulator.

    Reads ``modelLibSettings.json`` from the active PDK folder and, when
    given, from the project folder; a simulator section in the project file
    replaces the PDK's section for that simulator. Returns
    ``{"libraries": [(path, section), ...], "osdi": [path, ...]}`` with
    ``${PDK_ROOT}``, ``${PROJECT}``, ``${OSDI_PLATFORM}`` (``linux`` or
    ``windows``), environment variables and ``~`` expanded.
    Entries with ``"select": false`` are left out. A library entry may list
    ``"cornerSections": {"<corner>": "<section>"}``; when ``corner`` names one
    of them (letter case ignored) that section is used in place of
    ``modelSection``. With ``statistical`` an entry's ``"statisticalSection"``
    (the one whose parameters are drawn at random) is used where it has one,
    and ``"statistical"`` in the result says whether any had.
    """
    try:
        from revoedaEditor.backend.pdkLoader import _get_pdk_path
        pdkDir = _get_pdk_path()
    except Exception:
        pdkDir = None
    section = None
    for folder in (pdkDir, projectDir):
        if folder is None:
            continue
        try:
            data = json.loads(
                (Path(folder) / "modelLibSettings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        simulators = data.get("simulators", {}) if isinstance(data, dict) else {}
        for name, entry in simulators.items():
            if str(name).lower() == flavor.lower() and isinstance(entry, dict):
                section = entry
    result: dict = {"libraries": [], "osdi": [], "statistical": False}
    if section is None:
        return result

    def expand(text: str) -> str:
        text = str(text).replace("${PDK_ROOT}", str(pdkDir or ""))
        text = text.replace("${PROJECT}", str(projectDir or ""))
        text = text.replace("${OSDI_PLATFORM}",
                            "windows" if sys.platform.startswith("win") else "linux")
        return os.path.expanduser(os.path.expandvars(text))

    for entry in section.get("modelLibraries", []) or []:
        if isinstance(entry, dict) and entry.get("select", True) and entry.get("modelPath"):
            sections = {str(name).lower(): str(value) for name, value in
                        (entry.get("cornerSections") or {}).items()}
            chosen = sections.get(corner.strip().lower()) if corner else None
            if statistical and entry.get("statisticalSection"):
                chosen = str(entry["statisticalSection"])
                result["statistical"] = True
            result["libraries"].append(
                (expand(entry["modelPath"]), chosen or str(entry.get("modelSection", "") or "")))
    for entry in section.get("osdi", []) or []:
        result["osdi"].append(expand(entry))
    return result


def kitCorners(projectDir: Path | None = None) -> list[str]:
    """The process corners the active kit's model files name, typical first."""
    try:
        from revoedaEditor.backend.pdkLoader import _get_pdk_path
        folders = [_get_pdk_path(), projectDir]
    except Exception:
        folders = [projectDir]
    found: list[str] = []
    for folder in folders:
        if folder is None:
            continue
        try:
            data = json.loads(
                (Path(folder) / "modelLibSettings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for entry in (data.get("simulators", {}) if isinstance(data, dict) else {}).values():
            for library in (entry.get("modelLibraries", []) if isinstance(entry, dict) else []):
                for name in (library.get("cornerSections") or {}) if isinstance(library, dict) else {}:
                    if str(name).upper() not in found:
                        found.append(str(name).upper())
    found.sort(key=lambda name: (name != "TT", name))
    return found or ["TT"]


def deckHasSources(deckText: str) -> bool:
    """Whether a netlist holds at least one independent V or I source."""
    return any(el.kind in ("V", "I") for el in BuiltinSpiceEngine(deckText).elements)


def testbenchCellsFor(libraryDict: dict, libName: str, cellName: str) -> list[tuple[str, str]]:
    """Cells whose schematic instantiates ``libName/cellName``.

    Cells of the same library come first, then ones named ``tb_*`` or
    ``*_tb``; the rest follow alphabetically.
    """
    found: list[tuple[str, str]] = []
    for otherLib, libDir in (libraryDict or {}).items():
        try:
            cellDirs = sorted(p for p in Path(libDir).iterdir() if p.is_dir())
        except OSError:
            continue
        for cellDir in cellDirs:
            if (otherLib, cellDir.name) == (libName, cellName):
                continue
            try:
                items = json.loads(
                    (cellDir / "schematic.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if any(isinstance(it, dict) and it.get("type") == "sys"
                   and it.get("lib") == libName and it.get("cell") == cellName
                   for it in items):
                found.append((otherLib, cellDir.name))

    def rank(entry: tuple[str, str]):
        name = entry[1].lower()
        named = name.startswith("tb_") or name.endswith("_tb") or "testbench" in name
        return (entry[0] != libName, not named, entry[1])

    return sorted(found, key=rank)


def startRevoedasimForCell(libraryDict: dict, libName: str, cellName: str) -> SimMainWindow | None:
    """Open the bench of a cell that has no schematic window open yet."""
    libDir = (libraryDict or {}).get(libName)
    if libDir is None:
        return None
    cellDir = Path(libDir) / cellName
    benchFile = cellDir / "revbench.json"
    if not benchFile.is_file():
        benchFile.write_text(
            json.dumps(defaultRevbenchData(libName, cellName, "schematic"), indent=2),
            encoding="utf-8")
    vt = ddef.viewItemTuple(
        libb.libraryItem(Path(libDir)), libb.cellItem(cellDir), libb.viewItem(benchFile))
    return _registerOpenSimWindow(SimMainWindow(viewItemTuple=vt))


def startRevoedasim(schematicEditorWindow) -> SimMainWindow:
    """Launch ``SimMainWindow`` bound to the active ``schematicEditor``."""
    libDir = (getattr(schematicEditorWindow, "libraryDict", {}) or {}).get(
        schematicEditorWindow.libName
    )
    vt = None
    if libDir is not None:
        cellDir = libDir / schematicEditorWindow.cellName
        benchFile = cellDir / "revbench.json"
        if not benchFile.is_file():
            cellDir.mkdir(parents=True, exist_ok=True)
            payload = defaultRevbenchData(
                schematicEditorWindow.libName,
                schematicEditorWindow.cellName,
                schematicEditorWindow.viewItem.viewName,
            )
            benchFile.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        vt = ddef.viewItemTuple(
            libb.libraryItem(libDir),
            libb.cellItem(cellDir),
            libb.viewItem(benchFile),
        )

    win = SimMainWindow(viewItemTuple=vt, schematicWindow=schematicEditorWindow)
    return _registerOpenSimWindow(win)
