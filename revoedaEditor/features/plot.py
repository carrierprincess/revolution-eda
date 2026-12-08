# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Clean-room native Waveform Viewer, Signal Calculator, and Back-Annotator.

Provides:
- ``SimulationDataset`` + ``loadSimulationFile()``: fast reader for SPICE/Xyce
  binary & ASCII ``.raw`` files, Xyce ``.prn``/``.FD.prn`` tables, and CSV/TSV
  outputs (with multi-step parameter sweep support and ``polars.DataFrame``
  conversion).
- ``SignalCalculator``: vector & scalar waveform math engine supporting
  ``v()``, ``i()``, ``db20()``, ``db10()``, ``mag()``, ``phase()``, ``real()``,
  ``imag()``, ``deriv()``, ``integ()``, ``rms()``, ``avg()``, ``ymax()``,
  ``ymin()``, ``pk2pk()``, ``value()``, ``cross()``, ``delay()``, and ``freq()``.
- ``WaveformPlotWindow``: PyQtGraph multi-tab interactive plotter with clickable
  legend curve highlighting & visibility toggling, dual measurement cursors
  (``C1``/``C2``), stacked vs combined subplot modes, light/dark themes, and
  PNG/SVG/CSV export.
- ``backAnnotateSchematic()`` / ``clearSchematicAnnotations()``: overlays DC
  operating-point node voltages onto open ``schematicEditor`` scenes without
  polluting saved schematic files or connectivity caches.
"""

from __future__ import annotations

import csv
import html
import math
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pyqtgraph as pg
import pyqtgraph.exporters
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QPalette, QPen
from PySide6.QtWidgets import (
    QSizePolicy,
    QMenu,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGraphicsItemGroup,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabBar,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from quantiphy import Quantity

import revoedaEditor.common.shapes as shp
import revoedaEditor.connectivity as conn
from revoedaEditor.gui import iconButtons

FEATURE_NAME = "plot"
FEATURE_CONFIG: dict = {
    "plugin_name": "NativePlot",
    "plugin_version": "2.0.0",
    "plugin_api": 2,
    "min_app_version": "2.0.0",
    "license": "MPL-2.0",
    "license_required": False,
    "provides": ["plot"],
    "menu_items": [
        {
            "location": "menuBar",
            "menu": "Tools",
            "action": "OpenWaveformViewer",
            "text": "Waveform Viewer...",
            "callback": "openStandalonePlotter",
            "shortcut": "Ctrl+Shift+W",
            "read_only_safe": True,
            "apply": ["MainWindow"],
        },
        {
            "location": "menuBar",
            "menu": "Results",
            "action": "plotResultsAction",
            "text": "Plot Results...",
            "callback": "plotResults",
            "read_only_safe": True,
            "apply": ["SimMainWindow"],
        },
        {
            "location": "menuBar",
            "menu": "Results",
            "action": "backAnnotateAction",
            "text": "Back Annotate",
            "callback": "backAnnotate",
            "read_only_safe": True,
            "apply": ["SimMainWindow"],
        },
        {
            "location": "menuBar",
            "menu": "Results",
            "action": "clearAnnotationAction",
            "text": "Clear Annotations",
            "callback": "clearAnnotations",
            "read_only_safe": True,
            "apply": ["SimMainWindow"],
        },
    ],
}

TRACE_PALETTE_DARK: tuple[str, ...] = (
    "#38bdf8",
    "#4ade80",
    "#facc15",
    "#fb7185",
    "#c084fc",
    "#fb923c",
    "#2dd4bf",
    "#f472b6",
)

TRACE_PALETTE_LIGHT: tuple[str, ...] = (
    "#0284c7",
    "#16a34a",
    "#ca8a04",
    "#dc2626",
    "#7c3aed",
    "#ea580c",
    "#0d9488",
    "#db2777",
)


# ---------------------------------------------------------------------------
# Simulation Dataset & Universal Raw / PRN / CSV File Reader
# ---------------------------------------------------------------------------


@dataclass
class SweepRun:
    """Single simulation sweep step holding 1D real or complex numpy vectors."""

    label: str = ""
    indepName: str = "time"
    indepUnit: str = "s"
    vectors: dict[str, np.ndarray] = field(default_factory=dict)
    plotName: str = ""  # the analysis this step came from, when the file says

    @property
    def x(self) -> np.ndarray:
        if self.indepName in self.vectors:
            return np.real(self.vectors[self.indepName])
        if self.vectors:
            first = next(iter(self.vectors.values()))
            return np.arange(len(first), dtype=float)
        return np.zeros(0, dtype=float)

    def toPolars(self) -> pl.DataFrame:
        cols: dict[str, Any] = {}
        for k, arr in self.vectors.items():
            if np.iscomplexobj(arr):
                cols[f"{k}_re"] = np.real(arr)
                cols[f"{k}_im"] = np.imag(arr)
            else:
                cols[k] = np.asarray(arr, dtype=float)
        return pl.DataFrame(cols) if cols else pl.DataFrame()


@dataclass
class SimulationDataset:
    """Container for one or more analysis/sweep runs plus DC operating point."""

    title: str = "Simulation Results"
    plotName: str = "Transient Analysis"
    isComplex: bool = False
    runs: list[SweepRun] = field(default_factory=list)
    dcOpVoltages: dict[str, float] = field(default_factory=dict)
    dcOpCurrents: dict[str, float] = field(default_factory=dict)
    # per device at the operating point: {"m.x1.xmn1": {"id": 1e-4, "gm": ...}}
    dcOpDevices: dict[str, dict[str, float]] = field(default_factory=dict)
    sourcePath: Path | None = None

    @property
    def primaryRun(self) -> SweepRun | None:
        return self.runs[0] if self.runs else None

    def signalNames(self) -> list[str]:
        run = self.primaryRun
        if run is None:
            return sorted(self.dcOpVoltages.keys())
        return [k for k in run.vectors.keys() if k != run.indepName]


def _guessAxisUnit(varName: str, varType: str = "") -> str:
    low = f"{varName} {varType}".lower()
    if "freq" in low or "hertz" in low:
        return "Hz"
    if "time" in low:
        return "s"
    if "volt" in low or low.startswith("v("):
        return "V"
    if "curr" in low or low.startswith("i("):
        return "A"
    return ""


def _parseSpiceRawBytes(data: bytes, sourcePath: Path | None = None) -> SimulationDataset:
    """Parse binary or ASCII SPICE / Ngspice / Xyce ``.raw`` files (multi-plot aware)."""
    ds = SimulationDataset(sourcePath=sourcePath)
    pos = 0
    n = len(data)
    stepIndex = 0

    while pos < n:
        # Locate either Binary: or Values: marker
        mBin = re.search(rb"\r?\nBinary:\r?\n", data[pos:])
        mVal = re.search(rb"\r?\nValues:\r?\n", data[pos:])
        candidates = [
            (m.start(), m.end(), kind)
            for m, kind in ((mBin, "binary"), (mVal, "ascii"))
            if m is not None
        ]
        if not candidates:
            break
        candidates.sort(key=lambda item: item[0])
        hdrEndRel, payloadStartRel, mode = candidates[0]
        headerText = data[pos : pos + hdrEndRel].decode("utf-8", errors="replace")
        posPayload = pos + payloadStartRel

        meta: dict[str, str] = {}
        varSpecs: list[tuple[str, str]] = []
        inVars = False
        for rawLine in headerText.splitlines():
            line = rawLine.strip()
            if not line:
                continue
            if line.lower().startswith("variables:"):
                inVars = True
                continue
            if inVars:
                parts = line.split()
                if len(parts) >= 3 and parts[0].isdigit():
                    name, kind = parts[1], parts[2]
                    # a node voltage is v(node) whatever wrote the file: some
                    # simulators give the bare node name. Not the sweep
                    # variable, which comes first, nor a result that already
                    # reads as one (v(out), S_1_1, a branch current)
                    bare = re.fullmatch(r"[A-Za-z_][\w.:#$\[\]<>!+-]*", name) is not None
                    if (varSpecs and kind.lower() == "voltage" and bare
                            and "#" not in name and not re.match(r"(?i)[szyh]_\d+_\d+$", name)
                            and name.lower() not in ("nf", "nfmin", "sopt", "rn")):
                        name = f"v({name})"
                    varSpecs.append((name, kind))
                    continue
                inVars = False
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.strip()

        if not varSpecs:
            break

        if stepIndex == 0:
            ds.title = meta.get("title", ds.title)
            ds.plotName = meta.get("plotname", ds.plotName)
        flags = meta.get("flags", "").lower()
        isComplex = "complex" in flags
        ds.isComplex = ds.isComplex or isComplex
        numVars = int(meta.get("no. variables", len(varSpecs)))
        numPts = int(meta.get("no. points", "0") or 0)
        varSpecs = varSpecs[:numVars]

        if mode == "binary":
            valsPerPt = numVars * (2 if isComplex else 1)
            byteCount = numPts * valsPerPt * 8
            chunk = data[posPayload : posPayload + byteCount]
            if len(chunk) < byteCount or numPts <= 0:
                break
            arr = np.frombuffer(chunk, dtype="<f8").reshape(numPts, valsPerPt)
            vectors: dict[str, np.ndarray] = {}
            for idx, (vname, _vtype) in enumerate(varSpecs):
                if isComplex:
                    vectors[vname] = arr[:, 2 * idx] + 1j * arr[:, 2 * idx + 1]
                else:
                    vectors[vname] = arr[:, idx].copy()
            pos = posPayload + byteCount
            while pos < n and data[pos : pos + 1] in (b"\r", b"\n", b" ", b"\t"):
                pos += 1
        else:
            # ASCII Values: block
            nextTitle = re.search(rb"\r?\nTitle:", data[posPayload:])
            endPos = (posPayload + nextTitle.start()) if nextTitle else n
            bodyText = data[posPayload:endPos].decode("utf-8", errors="replace")
            tokens = bodyText.split()
            rows: list[list[complex | float]] = []
            tokIdx = 0
            totalToks = len(tokens)
            for _pt in range(max(numPts, 1)):
                if tokIdx >= totalToks:
                    break
                # First token is point index ("0", "1", ...) followed by value0
                firstTok = tokens[tokIdx]
                if firstTok.isdigit() and tokIdx + 1 < totalToks:
                    tokIdx += 1
                rowVals: list[complex | float] = []
                for _v in range(numVars):
                    if tokIdx >= totalToks:
                        break
                    valTok = tokens[tokIdx]
                    tokIdx += 1
                    if "," in valTok:
                        reStr, imStr = valTok.split(",", 1)
                        rowVals.append(complex(float(reStr), float(imStr)))
                    else:
                        rowVals.append(float(valTok))
                if len(rowVals) == numVars:
                    rows.append(rowVals)
                if numPts == 0 and tokIdx >= totalToks:
                    break
            if not rows:
                break
            mat = np.asarray(rows, dtype=complex if isComplex else float)
            vectors = {
                vname: mat[:, idx].copy()
                for idx, (vname, _vtype) in enumerate(varSpecs)
            }
            pos = endPos

        indepName, indepType = varSpecs[0]
        run = SweepRun(
            label=f"Step {stepIndex + 1}" if stepIndex > 0 else "",
            indepName=indepName,
            indepUnit=_guessAxisUnit(indepName, indepType),
            vectors=vectors,
            plotName=meta.get("plotname", ""),
        )
        ds.runs.append(run)
        if stepIndex == 0 and len(run.x) >= 1:
            _populateDcFromRun(ds, run)
        stepIndex += 1

    return ds


def _populateDcFromRun(ds: SimulationDataset, run: SweepRun) -> None:
    """Populate DC operating point voltages/currents from initial sample when absent."""
    # an operating point has no sweep: its first variable is a result too
    solved = not run.indepName or "operating point" in (run.plotName or "").lower()
    for name, vec in run.vectors.items():
        if (name == run.indepName and not solved) or len(vec) == 0:
            continue
        val0 = float(np.real(vec[0]))
        low = name.lower()
        device = _DEVICE_VALUE.match(low)
        if device:
            if solved:
                ds.dcOpDevices.setdefault(device.group(1), {})[device.group(2)] = val0
            continue
        if low.startswith("i(") or low.endswith("#branch"):
            ds.dcOpCurrents.setdefault(name, val0)
        else:
            clean = _canonicalNetName(name)
            ds.dcOpVoltages.setdefault(clean, val0)


_DEVICE_VALUE = re.compile(r"^(?:v\()?@([^\[\]]+)\[([a-z0-9_]+)\]\)?$")


def _canonicalNetName(sigName: str) -> str:
    m = re.match(r"^[vV]\((.+)\)$", sigName.strip())
    return m.group(1).strip() if m else sigName.strip()


def _parseTableFile(path: Path) -> SimulationDataset:
    """Parse Xyce ``.prn``/``.FD.prn`` whitespace tables and ``.csv``/``.tsv`` files."""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip()
        and not ln.strip().startswith("*")
        and not ln.strip().lower().startswith("end of ")
    ]
    ds = SimulationDataset(title=path.name, sourcePath=path)
    if not lines:
        return ds

    isCsv = "," in lines[0]
    if isCsv:
        reader = list(csv.reader(lines))
        headers = [h.strip() for h in reader[0] if h.strip()]
        rawRows = reader[1:]
    else:
        headers = lines[0].split()
        rawRows = [ln.split() for ln in lines[1:]]

    hasIndexCol = bool(headers and headers[0].lower() == "index")
    colNames = headers[1:] if hasIndexCol else headers
    if not colNames:
        return ds

    # Split into multiple SweepRuns whenever Xyce's Index resets to 0
    stepBuckets: list[list[list[float]]] = []
    currentBucket: list[list[float]] = []
    for row in rawRows:
        if len(row) < len(headers):
            continue
        if hasIndexCol:
            try:
                idxVal = int(float(row[0]))
            except ValueError:
                continue
            if idxVal == 0 and currentBucket:
                stepBuckets.append(currentBucket)
                currentBucket = []
            vals = row[1 : 1 + len(colNames)]
        else:
            vals = row[: len(colNames)]
        try:
            currentBucket.append([float(v) for v in vals])
        except ValueError:
            continue
    if currentBucket:
        stepBuckets.append(currentBucket)

    # Detect Re()/Im() paired columns from Xyce .FD.prn frequency-domain output
    indepName = colNames[0]
    for stepIdx, bucket in enumerate(stepBuckets):
        mat = np.asarray(bucket, dtype=float)
        rawCols = {colNames[i]: mat[:, i] for i in range(len(colNames))}
        vectors: dict[str, np.ndarray] = {}
        consumed: set[str] = set()
        for cname, arr in rawCols.items():
            if cname in consumed:
                continue
            mRe = re.match(r"^Re\((.+)\)$", cname, flags=re.IGNORECASE)
            if mRe:
                inner = mRe.group(1)
                imKey = next(
                    (k for k in rawCols if k.lower() == f"im({inner.lower()})"),
                    None,
                )
                if imKey is not None:
                    vectors[inner] = arr + 1j * rawCols[imKey]
                    consumed.add(cname)
                    consumed.add(imKey)
                    ds.isComplex = True
                    continue
            vectors[cname] = arr

        run = SweepRun(
            label=f"Step {stepIdx + 1}" if len(stepBuckets) > 1 else "",
            indepName=indepName,
            indepUnit=_guessAxisUnit(indepName),
            vectors=vectors,
        )
        ds.runs.append(run)
        if stepIdx == 0:
            _populateDcFromRun(ds, run)
    return ds


def loadSimulationFile(path: str | Path) -> SimulationDataset:
    """Load any supported SPICE/Xyce ``.raw``, ``.prn``, or ``.csv`` simulation file."""
    filePath = Path(path)
    rawBytes = filePath.read_bytes()
    head = rawBytes[:2048]
    if b"Variables:" in head and (b"Binary:" in rawBytes or b"Values:" in rawBytes):
        return _parseSpiceRawBytes(rawBytes, sourcePath=filePath)
    return _parseTableFile(filePath)


def byAnalysis(dataset: SimulationDataset) -> list[SimulationDataset]:
    """One result for each analysis in a loaded file.

    A simulator run with several analyses writes them one after another
    into the same file. Steps of the same analysis stay together; a
    transient, an AC sweep and an operating point are results of their own."""
    groups: dict[tuple[str, str], SimulationDataset] = {}
    for run in dataset.runs:
        key = (run.plotName, run.indepName)
        made = groups.get(key)
        if made is None:
            made = groups[key] = SimulationDataset(
                title=dataset.title, plotName=run.plotName or dataset.plotName,
                sourcePath=dataset.sourcePath)
        run.label = f"Step {len(made.runs) + 1}" if made.runs else ""
        made.runs.append(run)
    if len(groups) <= 1:
        return [dataset]
    for made in groups.values():
        first = made.runs[0]
        made.isComplex = any(
            np.iscomplexobj(vec) and bool(np.any(np.imag(vec) != 0))
            for name, vec in first.vectors.items() if name != first.indepName)
        if len(first.x) == 1:
            # an operating point: every value counts, the first one included
            _populateDcFromRun(made, SweepRun(indepName="", vectors=first.vectors))
        elif len(first.x) > 1:
            _populateDcFromRun(made, first)
    return list(groups.values())


def loadSimulationResults(path: str | Path) -> list[SimulationDataset]:
    """Every analysis in a results file, each as a result of its own."""
    return byAnalysis(loadSimulationFile(path))


# ---------------------------------------------------------------------------
# Clean-Room Signal Expression & Measurement Calculator
# ---------------------------------------------------------------------------


class SignalCalculator:
    """Evaluate waveform & scalar IC design expressions over a ``SweepRun``."""

    FUNCTIONS: tuple[str, ...] = (
        "v",
        "i",
        "db20",
        "db10",
        "mag",
        "phase",
        "real",
        "imag",
        "deriv",
        "integ",
        "rms",
        "avg",
        "ymax",
        "ymin",
        "pk2pk",
        "value",
        "cross",
        "delay",
        "freq",
    )

    def __init__(self, run: SweepRun):
        self.run = run
        self._lookup = self._buildLookup(run)

    @staticmethod
    def _buildLookup(run: SweepRun) -> dict[str, np.ndarray]:
        table: dict[str, np.ndarray] = {}
        for k, vec in run.vectors.items():
            table[k] = vec
            table[k.lower()] = vec
            canon = _canonicalNetName(k)
            table.setdefault(canon, vec)
            table.setdefault(canon.lower(), vec)
            if canon.startswith("/"):
                stripped = canon.lstrip("/")
                table.setdefault(stripped, vec)
                table.setdefault(stripped.lower(), vec)
        return table

    def resolveSignal(self, name: str) -> np.ndarray:
        key = str(name).strip().strip("\"'")
        for candidate in (
            key,
            key.lower(),
            key.lstrip("/"),
            key.lstrip("/").lower(),
            f"v({key})".lower(),
            f"i({key})".lower(),
        ):
            if candidate in self._lookup:
                return self._lookup[candidate]
        if key in ("0", "gnd", "gnd!", "vss!"):
            return np.zeros_like(self.run.x, dtype=float)
        raise KeyError(f"Signal {name!r} not found in simulation dataset")

    def evaluate(self, expression: str) -> np.ndarray | float:
        expr = expression.strip()
        if not expr:
            raise ValueError("Empty signal expression")

        # Direct signal name shortcut (e.g. "V(out)" or "out")
        if expr in self._lookup or expr.lower() in self._lookup:
            return self.resolveSignal(expr)

        # Rewrite bare v(net) / v(p, n) / i(src) tokens with unquoted identifiers
        rewritten = re.sub(
            r"\b([vViI])\(\s*([A-Za-z0-9_./!<>:+-]+)\s*(?:,\s*([A-Za-z0-9_./!<>:+-]+)\s*)?\)",
            lambda m: (
                f"{m.group(1).lower()}({m.group(2)!r}, {m.group(3)!r})"
                if m.group(3)
                else f"{m.group(1).lower()}({m.group(2)!r})"
            ),
            expr,
        )

        x = self.run.x

        def v(pos: str, neg: str | None = None) -> np.ndarray:
            vp = self.resolveSignal(pos)
            return vp if neg is None else (vp - self.resolveSignal(neg))

        def i(branch: str) -> np.ndarray:
            for cand in (f"i({branch})", f"{branch}#branch", branch):
                try:
                    return self.resolveSignal(cand)
                except KeyError:
                    continue
            raise KeyError(f"Current {branch!r} not found")

        def mag(sig) -> np.ndarray:
            return np.abs(np.asarray(sig))

        def db20(sig) -> np.ndarray:
            return 20.0 * np.log10(np.maximum(np.abs(np.asarray(sig)), 1e-30))

        def db10(sig) -> np.ndarray:
            return 10.0 * np.log10(np.maximum(np.abs(np.asarray(sig)), 1e-30))

        def phase(sig) -> np.ndarray:
            return np.rad2deg(np.unwrap(np.angle(np.asarray(sig))))

        def deriv(sig) -> np.ndarray:
            y = np.real(np.asarray(sig, dtype=complex))
            if len(x) < 2:
                return np.zeros_like(y)
            return np.gradient(y, x)

        def integ(sig) -> np.ndarray:
            y = np.real(np.asarray(sig, dtype=complex))
            if len(x) < 2:
                return np.zeros_like(y)
            dx = np.diff(x)
            trap = 0.5 * (y[:-1] + y[1:]) * dx
            return np.concatenate(([0.0], np.cumsum(trap)))

        def rms(sig) -> float:
            y = np.real(np.asarray(sig))
            if len(x) >= 2 and (x[-1] - x[0]) > 0:
                area = float(np.trapezoid(y * y, x))
                return math.sqrt(max(0.0, area / float(x[-1] - x[0])))
            return float(np.sqrt(np.mean(y * y))) if len(y) else 0.0

        def avg(sig) -> float:
            y = np.real(np.asarray(sig))
            if len(x) >= 2 and (x[-1] - x[0]) > 0:
                return float(np.trapezoid(y, x) / float(x[-1] - x[0]))
            return float(np.mean(y)) if len(y) else 0.0

        def ymax(sig) -> float:
            return float(np.max(np.real(np.asarray(sig))))

        def ymin(sig) -> float:
            return float(np.min(np.real(np.asarray(sig))))

        def pk2pk(sig) -> float:
            y = np.real(np.asarray(sig))
            return float(np.max(y) - np.min(y))

        def value(sig, at_x: float) -> float:
            y = np.real(np.asarray(sig))
            return float(np.interp(float(at_x), x, y))

        def cross(sig, thresh: float, edge: int = 1) -> float:
            y = np.real(np.asarray(sig)) - float(thresh)
            crossings: list[float] = []
            for k in range(len(y) - 1):
                if (y[k] <= 0.0 < y[k + 1]) or (y[k] >= 0.0 > y[k + 1]):
                    dy = y[k + 1] - y[k]
                    frac = -y[k] / dy if abs(dy) > 1e-30 else 0.0
                    crossings.append(float(x[k] + frac * (x[k + 1] - x[k])))
            if not crossings:
                return float("nan")
            idx = max(0, abs(int(edge)) - 1)
            return crossings[min(idx, len(crossings) - 1)]

        def delay(sig1, sig2, thresh: float | None = None) -> float:
            y1 = np.real(np.asarray(sig1))
            y2 = np.real(np.asarray(sig2))
            if thresh is None:
                thresh = 0.5 * (float(np.max(y1)) + float(np.min(y1)))
            return cross(y2, thresh, 1) - cross(y1, thresh, 1)

        def freq(sig) -> float:
            y = np.real(np.asarray(sig))
            mid = 0.5 * (float(np.max(y)) + float(np.min(y)))
            yc = y - mid
            rising: list[float] = []
            for k in range(len(yc) - 1):
                if yc[k] <= 0.0 < yc[k + 1]:
                    dy = yc[k + 1] - yc[k]
                    rising.append(float(x[k] + (-yc[k] / dy) * (x[k + 1] - x[k])))
            if len(rising) < 2:
                return 0.0
            periods = np.diff(rising)
            meanPer = float(np.mean(periods))
            return (1.0 / meanPer) if meanPer > 0 else 0.0

        env: dict[str, Any] = {
            "__builtins__": {},
            "x": x,
            "time": x,
            "v": v,
            "i": i,
            "mag": mag,
            "db20": db20,
            "db10": db10,
            "phase": phase,
            "real": lambda s: np.real(np.asarray(s)),
            "imag": lambda s: np.imag(np.asarray(s)),
            "abs": lambda s: np.abs(np.asarray(s)),
            "sqrt": lambda s: np.sqrt(np.asarray(s)),
            "sin": np.sin,
            "cos": np.cos,
            "exp": np.exp,
            "log10": np.log10,
            "pi": math.pi,
            "deriv": deriv,
            "integ": integ,
            "rms": rms,
            "avg": avg,
            "mean": avg,
            "ymax": ymax,
            "ymin": ymin,
            "pk2pk": pk2pk,
            "value": value,
            "cross": cross,
            "delay": delay,
            "freq": freq,
        }
        return eval(rewritten, env, {})  # noqa: S307 - restricted empty builtins


# ---------------------------------------------------------------------------
# Interactive PyQtGraph Tab & Waveform Viewer Window
# ---------------------------------------------------------------------------


def _eng(value: float, unit: str = "") -> str:
    """A number with an engineering prefix: 1.5e-9 s -> ``1.5 ns``."""
    if value == 0 or not np.isfinite(value):
        return f"{value:g} {unit}".strip()
    for scale, prefix in ((1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"), (1, ""),
                          (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")):
        if abs(value) >= scale * 0.99995:  # 999.99 MHz reads as 1 GHz, not 1000 MHz
            return f"{value / scale:.4g} {prefix}{unit}".strip()
    return f"{value:.4g} {unit}".strip()


def _crossing(x: np.ndarray, y: np.ndarray, level: float) -> float | None:
    """Where ``y`` first passes ``level`` going down, between samples."""
    for k in range(len(y) - 1):
        if y[k] >= level > y[k + 1]:
            return float(x[k] + (y[k] - level) / (y[k] - y[k + 1]) * (x[k + 1] - x[k]))
    return None


def _passes(x: np.ndarray, y: np.ndarray, level: float) -> list[tuple[float, bool]]:
    """Every time ``y`` passes ``level``, with whether it was going up."""
    found = []
    for k in range(len(y) - 1):
        a, b = y[k] - level, y[k + 1] - level
        if (a < 0 <= b) or (a >= 0 > b):
            found.append((float(x[k] + (0 - a) * (x[k + 1] - x[k]) / (b - a)), bool(b > a)))
    return found


def _edgeTime(x: np.ndarray, y: np.ndarray, rising: bool) -> float | None:
    """10% to 90% time of the first full edge in one direction."""
    low, high = float(np.min(y)), float(np.max(y))
    if high - low <= 0:
        return None
    first, last = low + 0.1 * (high - low), low + 0.9 * (high - low)
    starts = [t for t, up in _passes(x, y, first if rising else last) if up == rising]
    ends = [t for t, up in _passes(x, y, last if rising else first) if up == rising]
    for start in starts:
        after = [t for t in ends if t > start]
        if after:
            return after[0] - start
    return None


def waveRows(x: np.ndarray, signals: list[tuple[str, np.ndarray]]) -> list[tuple[str, str]]:
    """What a transient found: swing and edges of the output, its frequency,
    and the delay from the first signal to the last."""
    rows: list[tuple[str, str]] = []
    if not signals or len(x) < 3:
        return rows
    name, y = signals[-1]
    y = np.real(y)
    rows.append((f"Swing of {name}", f"{_eng(float(np.min(y)), 'V')} to {_eng(float(np.max(y)), 'V')}"))
    middle = 0.5 * (float(np.max(y)) + float(np.min(y)))
    ups = [t for t, up in _passes(x, y, middle) if up]
    if len(ups) >= 2:
        rows.append((f"Frequency of {name}", _eng(1.0 / float(np.mean(np.diff(ups))), "Hz")))
    for label, rising in (("Rise", True), ("Fall", False)):
        took = _edgeTime(x, y, rising)
        if took is not None:
            rows.append((f"{label} time of {name} (10% to 90%)", _eng(took, "s")))
    if len(signals) >= 2:
        source, u = signals[0]
        u = np.real(u)
        if float(np.max(u) - np.min(u)) > 0:
            half = 0.5 * (float(np.max(u)) + float(np.min(u)))
            outs = [t for t, _up in _passes(x, y, middle)]
            delays = []
            for t, _up in _passes(x, u, half):
                later = [o for o in outs if o >= t]
                if later:
                    delays.append(later[0] - t)
            if delays:
                rows.append((f"Delay, {source} to {name}", _eng(float(np.mean(delays)), "s")))
    return rows


def transferRows(x: np.ndarray, signals: list[tuple[str, np.ndarray]],
                 swept: str = "the input") -> list[tuple[str, str]]:
    """What a DC sweep found: where the output equals the input, and the
    steepest gain along the way."""
    rows: list[tuple[str, str]] = []
    if not signals or len(x) < 3:
        return rows
    name, y = signals[-1]
    y = np.real(y)
    same = _passes(x, y - x, 0.0)
    if same:
        rows.append((f"Switching threshold ({name} equals {swept})", _eng(same[0][0], "V")))
    slope = np.gradient(y, x)
    peak = int(np.argmax(np.abs(slope)))
    rows.append((f"Peak gain of {name}", f"{slope[peak]:.3g} V/V at {_eng(float(x[peak]), 'V')}"))
    return rows


def leadingValue(text: str) -> float | None:
    """The first number in a figure as it is shown, prefix applied:
    ``69.5 ps`` -> 6.95e-11. None when it does not start with a number."""
    found = re.match(r"\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*([TGMkmunpf]?)(?=[A-Za-z/%]|\s|$)", text)
    if not found:
        return None
    scale = {"T": 1e12, "G": 1e9, "M": 1e6, "k": 1e3, "": 1.0, "m": 1e-3, "u": 1e-6,
             "n": 1e-9, "p": 1e-12, "f": 1e-15}[found.group(2)]
    return float(found.group(1)) * scale


def figureUnit(text: str) -> str:
    """The unit a shown figure is in, its prefix taken off: ``69.5 ps`` -> ``s``."""
    found = re.match(r"\s*-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*([TGMkmunpf]?)(?=[A-Za-z/%]|\s|$)"
                     r"([A-Za-z/%]*)", text)
    return found.group(2) if found else ""


def summarize(title: str, dataset: "SimulationDataset",
              exprs: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """The figures an analysis is run for, under the name of the analysis.
    ``title`` is the tab the result belongs in. A figure that cannot be
    worked out is left out, not guessed."""
    run = dataset.runs[0]
    calc = SignalCalculator(run)
    signals = []
    for expr in exprs:
        try:
            value = np.asarray(calc.evaluate(expr))
        except Exception:
            continue
        if value.ndim == 1 and len(value) == len(run.x):
            signals.append((expr, value))
    try:
        if title == "Waves":
            return "Transient", waveRows(run.x, signals)
        if title == "DC":
            return "DC sweep", transferRows(run.x, signals, run.indepName)
        if title == "Noise":
            return "Noise", noiseRows(run)
        if title == "Spectrum":
            return "Harmonics", harmonicRows(run.x, signals)
        if title == "Bode" and _named(run, "loopgain") is not None:
            return "Stability", stabilityRows(run.x, _named(run, "loopgain"))
        if title == "Bode":
            rows = []
            for name, value in signals[:4]:
                rows += readoutRows(name, measureBode(run.x, value))
            return "Frequency response", rows
        if title == "S-Params":
            rows = []
            for line in measureSParams(run):
                rows += readoutRows("", line)
            return "S-parameters", rows
    except Exception:
        pass
    return "", []


def defaultSignals(dataset: "SimulationDataset", most: int = 4) -> list[str]:
    """The signals to show when none were asked for: the design's own nodes
    that move, inputs before outputs. Supplies that sit still and nodes
    inside devices are left in the list at the side."""
    names = dataset.signalNames()
    volts = [n for n in names
             if not n.lower().startswith("i(") and not n.lower().endswith("#branch")]
    run = dataset.primaryRun
    own = [n for n in volts if "." not in n and "#" not in n]

    def moves(name: str) -> bool:
        try:
            values = np.abs(np.asarray(run.vectors[name]))
            return bool(np.ptp(values) > 1e-9 * max(float(np.max(values)), 1e-30))
        except Exception:
            return True

    moving = [n for n in own if run is None or n not in run.vectors or moves(n)]
    chosen = moving or own or volts or names

    def rank(name: str) -> int:
        inner = name.lower().split("(")[-1].rstrip(")")
        if re.search(r"(^|_)(v?in|inp|inn|a|b|clk|d)\d*($|_)", inner):
            return 0
        if re.search(r"(^|_)(v?out|outp|outn|y|z|q)\d*($|_)", inner):
            return 2
        return 1

    return sorted(chosen, key=rank)[:most]


def readoutRows(subject: str, text: str) -> list[tuple[str, str]]:
    """The parts of a readout line as rows: ``gain=20 dB  -3dB=1 MHz``."""
    names = {"gain": "Low-frequency gain", "-3dB": "-3 dB bandwidth",
             "unity": "Unity-gain frequency", "PM": "Phase margin", "GM": "Gain margin"}
    rows = []
    for part in re.split(r"\s{2,}", text.strip()):
        if "=" in part:
            label, value = part.split("=", 1)
            label = names.get(label.strip(), label.strip())
            rows.append((f"{label} of {subject}" if subject else label, value.strip()))
    return rows


def supplyRows(deck: str, run: "SweepRun") -> list[tuple[str, str]]:
    """Current and power drawn from each DC supply named in the netlist,
    averaged over the run."""
    rows: list[tuple[str, str]] = []
    vectors = {name.lower(): vec for name, vec in run.vectors.items()}

    def volts(node: str):
        if node.lower() in ("0", "gnd", "gnd!"):
            return 0.0
        return vectors.get(f"v({node.lower()})")

    for line in deck.splitlines():
        words = line.split()
        if len(words) < 4 or not words[0].upper().startswith("V"):
            continue
        rest = " ".join(words[3:]).upper()
        if re.search(r"\b(PULSE|SIN|PWL|EXP|SFFM|PORTNUM)\b", rest):
            continue  # a signal, not a supply
        current = vectors.get(f"i({words[0].lower()})")
        if current is None:
            current = vectors.get(f"{words[0].lower()}#branch")
        high, low = volts(words[1]), volts(words[2])
        if current is None or high is None or low is None:
            continue
        drawn = -np.real(current)  # a source delivering power has current flowing out
        power = float(np.mean((np.real(high) - np.real(low)) * drawn))
        if abs(power) <= 0 or abs(float(np.mean(drawn))) < 1e-12:
            continue  # a source that only holds a gate draws nothing worth listing
        rows.append((f"Current from {words[0]}", _eng(float(np.mean(drawn)), "A")))
        rows.append((f"Power from {words[0]}", _eng(power, "W")))
    return rows


def measureWave(x: np.ndarray, y: np.ndarray) -> str:
    """Peak to peak, mean and frequency of a signal against time."""
    if len(y) < 2:
        return ""
    swing, mean = float(np.max(y) - np.min(y)), float(np.mean(y))
    if abs(mean) < 1e-9 * max(swing, 1e-30):
        mean = 0.0  # rounding dust around a signal centered on zero
    parts = [f"pk-pk={_eng(swing, 'V')}", f"avg={_eng(mean, 'V')}"]
    middle = y - 0.5 * (float(np.max(y)) + float(np.min(y)))
    rising = [x[k] - middle[k] * (x[k + 1] - x[k]) / (middle[k + 1] - middle[k])
              for k in range(len(middle) - 1) if middle[k] <= 0.0 < middle[k + 1]]
    if len(rising) >= 2:
        period = float(np.mean(np.diff(rising)))
        if period > 0:
            parts += [f"f={_eng(1.0 / period, 'Hz')}", f"T={_eng(period, 's')}"]
    return "  ".join(parts)


def measureBode(f: np.ndarray, response: np.ndarray) -> str:
    """Low-frequency gain, -3 dB bandwidth, unity-gain frequency and phase
    margin of a complex response."""
    keep = f > 0
    f, response = f[keep], response[keep]
    if len(f) < 2:
        return ""
    gain = 20.0 * np.log10(np.maximum(np.abs(response), 1e-30))
    phase = np.rad2deg(np.unwrap(np.angle(response)))
    parts = [f"gain={gain[0] + 0.0:.2f} dB".replace("=-0.00", "=0.00")]
    edge = _crossing(np.log10(f), gain, gain[0] - 3.0)
    if edge is not None:
        parts.append(f"-3dB={_eng(10 ** edge, 'Hz')}")
    unity = _crossing(np.log10(f), gain, 0.0) if gain[0] > 0 else None
    if unity is not None:
        at = float(np.interp(unity, np.log10(f), phase))
        # the margin is how far the phase lag is from a half turn past where it started
        margin = 180.0 - abs(at - round(phase[0] / 180.0) * 180.0)
        parts += [f"UGF={_eng(10 ** unity, 'Hz')}", f"PM={margin:.1f} deg"]
    return "  ".join(parts)


def stabilityMargins(f: np.ndarray, loopGain: np.ndarray) -> dict:
    """What a loop gain says of the loop it was taken around: ``dcGain`` in
    dB, ``unity`` (the frequency it falls through 0 dB at), ``phaseMargin``
    in degrees, ``gainMargin`` in dB and ``phaseCross`` (the frequency the
    phase reaches a half turn of lag at). One that does not exist in the
    sweep is None. The loop gain is taken as given, positive at DC for
    negative feedback."""
    keep = f > 0
    f, loopGain = np.asarray(f)[keep], np.asarray(loopGain, dtype=complex)[keep]
    found = {"dcGain": None, "unity": None, "phaseMargin": None, "gainMargin": None,
             "phaseCross": None}
    if len(f) < 2:
        return found
    gain = 20.0 * np.log10(np.maximum(np.abs(loopGain), 1e-30))
    phase = np.rad2deg(np.unwrap(np.angle(loopGain)))
    found["dcGain"] = float(gain[0])
    unity = _crossing(np.log10(f), gain, 0.0)
    if unity is not None:
        found["unity"] = 10.0 ** unity
        found["phaseMargin"] = 180.0 + float(np.interp(unity, np.log10(f), phase))
    turn = _crossing(np.log10(f), phase, -180.0)
    if turn is not None:
        found["phaseCross"] = 10.0 ** turn
        found["gainMargin"] = -float(np.interp(turn, np.log10(f), gain))
    return found


def stabilityRows(f: np.ndarray, loopGain: np.ndarray) -> list[tuple[str, str]]:
    """The margins of a loop as Summary rows."""
    found = stabilityMargins(f, loopGain)
    if found["dcGain"] is None:
        return []
    none = "none in the swept range"
    rows = [("DC loop gain", f"{found['dcGain']:.2f} dB")]
    if found["unity"] is None:
        rows += [("Unity-gain frequency", none), ("Phase margin", none)]
    else:
        rows += [("Unity-gain frequency", _eng(found["unity"], "Hz")),
                 ("Phase margin", f"{found['phaseMargin']:.1f} deg")]
    if found["gainMargin"] is None:
        rows.append(("Gain margin", none))
    else:
        rows.append(("Gain margin", f"{found['gainMargin']:.1f} dB at "
                                    f"{_eng(found['phaseCross'], 'Hz')}"))
    return rows


def isNoiseResult(run: "SweepRun") -> bool:
    """Whether a result is of a noise analysis: its densities or its totals."""
    return any(_named(run, name) is not None for name in (
        "onoise_spectrum", "inoise_spectrum", "onoise_total", "inoise_total"))


def isHarmonicResult(dataset: "SimulationDataset") -> bool:
    """Whether a result holds one amplitude for each harmonic, as harmonic
    balance and the spectrum of a periodic steady state do."""
    run = dataset.primaryRun
    name = ((run.plotName if run is not None else "") or dataset.plotName or "").lower()
    return "harmonic balance" in name or "pss spectrum" in name


def integratedNoise(f: np.ndarray, density: np.ndarray) -> float:
    """The RMS noise a density (per root hertz) adds up to over its sweep.
    Between points the density is taken as a straight line on log axes,
    which is what a sweep by decades samples well."""
    keep = (f > 0) & (density > 0)
    f, power = f[keep], density[keep] ** 2
    total = 0.0
    for k in range(len(f) - 1):
        slope = math.log(power[k + 1] / power[k]) / math.log(f[k + 1] / f[k])
        if abs(slope + 1.0) < 1e-9:
            total += power[k] * f[k] * math.log(f[k + 1] / f[k])
        else:
            total += power[k] * f[k] * ((f[k + 1] / f[k]) ** (slope + 1.0) - 1.0) / (slope + 1.0)
    return math.sqrt(total)


def noiseRows(run: "SweepRun") -> list[tuple[str, str]]:
    """Integrated and spot noise of a noise analysis as Summary rows. The
    spot frequency is the decade nearest the middle of the sweep."""
    f = run.x
    rows = []
    if len(f) < 2 or f[0] <= 0:
        return rows
    span = f"{_eng(float(f[0]), 'Hz')} to {_eng(float(f[-1]), 'Hz')}"
    spot = 10.0 ** round(0.5 * (math.log10(f[0]) + math.log10(f[-1])))
    spot = min(max(spot, float(f[0])), float(f[-1]))
    found = [(label, np.abs(vec)) for label, vec in (
        ("output", _named(run, "onoise_spectrum")),
        ("input-referred", _named(run, "inoise_spectrum"))) if vec is not None]
    for label, density in found:
        rows.append((f"Integrated {label} noise, {span}",
                     _eng(integratedNoise(f, density), "V") + " rms"))
    for label, density in found:
        at = float(np.interp(math.log10(spot), np.log10(f), density))
        rows.append((f"{label.capitalize()} noise density at {_eng(spot, 'Hz')}",
                     _eng(at, "V/rtHz")))
    return rows


def measureHarmonics(f: np.ndarray, amplitude: np.ndarray) -> dict:
    """The strongest tone of a result with one amplitude for each harmonic,
    and the distortion the tones at its multiples add up to: ``fundamental``
    (Hz), ``amplitude`` and ``thd`` (a ratio, None with no harmonics)."""
    amplitude = np.abs(amplitude)
    tones = [k for k in range(len(f)) if f[k] > 0]
    if not tones or max(amplitude[k] for k in tones) <= 0:
        return {}
    peak = max(tones, key=lambda k: amplitude[k])
    harmonics = []
    for k in tones:
        order = f[k] / f[peak]
        if order > 1.5 and abs(order - round(order)) < 1e-6 * order:
            harmonics.append(float(amplitude[k]))
    thd = math.sqrt(sum(h * h for h in harmonics)) / float(amplitude[peak]) if harmonics else None
    return {"fundamental": float(f[peak]), "amplitude": float(amplitude[peak]), "thd": thd}


def _thdText(thd: float) -> str:
    return f"{100.0 * thd:.3g} % ({20.0 * math.log10(max(thd, 1e-30)):.1f} dBc)"


def outputSignal(names: list[str]) -> str:
    """The signal of a bench that is its output: the one named so, or the
    last, since inputs are listed first."""
    for name in names:
        if re.search(r"(^|_)v?out[pn]?\d*($|_)", name.lower().split("(")[-1].strip(")'\"")):
            return name
    return names[-1] if names else ""


def harmonicRows(f: np.ndarray, signals: list) -> list[tuple[str, str]]:
    """Fundamental and total harmonic distortion of the output signal."""
    chosen = outputSignal([name for name, _value in signals])
    for name, value in signals:
        if name != chosen:
            continue
        found = measureHarmonics(f, value)
        if not found:
            return []
        rows = [(f"Fundamental of {name}", _eng(found["fundamental"], "Hz")),
                (f"Fundamental amplitude of {name}", _eng(found["amplitude"], "V"))]
        if found["thd"] is not None:
            rows.append((f"Total harmonic distortion of {name}", _thdText(found["thd"])))
        return rows
    return []


def spectrumOf(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Frequencies and amplitudes of a signal against time: put on an even
    time step, windowed, and scaled so a sine reads its own amplitude."""
    count = len(x)
    if count < 8 or x[-1] <= x[0]:
        return np.zeros(0), np.zeros(0)
    even = np.linspace(x[0], x[-1], count)
    values = np.interp(even, x, np.real(y))
    window = np.hanning(count)
    amplitude = np.abs(np.fft.rfft((values - np.mean(values)) * window)) / (np.sum(window) / 2)
    return np.fft.rfftfreq(count, (even[-1] - even[0]) / (count - 1)), amplitude


def _twoToneText(f: np.ndarray, amplitude: np.ndarray) -> str:
    """Third-order intermodulation, when the spectrum is of two close tones
    of about the same size: the products beside them, and the output level
    at which they would catch the tones up."""
    tops = [k for k in range(2, len(amplitude) - 2)
            if amplitude[k] > amplitude[k - 1] and amplitude[k] >= amplitude[k + 1]]
    tops.sort(key=lambda k: -amplitude[k])
    if len(tops) < 2:
        return ""
    low, high = sorted(tops[:2])
    gap = high - low
    # two tones of a test sit close together; a tone and its harmonic do not
    if amplitude[tops[1]] < 0.5 * amplitude[tops[0]] or gap < 4 or gap > 0.25 * low:
        return ""
    below, above = low - gap, high + gap
    if below < 2 or above + 2 >= len(amplitude):
        return ""
    product = max(float(np.max(amplitude[below - 1:below + 2])),
                  float(np.max(amplitude[above - 1:above + 2])))
    tone = float(min(amplitude[low], amplitude[high]))
    im3 = 20.0 * math.log10(max(product, 1e-30) / tone)
    level = 20.0 * math.log10(tone)
    return (f"tones={_eng(float(f[low]), 'Hz')} and {_eng(float(f[high]), 'Hz')}  "
            f"each={level:.2f} dBV  IM3={im3:.1f} dBc at {_eng(float(f[below]), 'Hz')} "
            f"and {_eng(float(f[above]), 'Hz')}  output IP3={level - im3 / 2.0:.2f} dBV")


def measureSpectrum(f: np.ndarray, amplitude: np.ndarray) -> str:
    """The strongest tone, and the distortion its harmonics add up to."""
    if len(f) < 4 or float(np.max(amplitude[1:], initial=0.0)) <= 0:
        return ""
    twoTone = _twoToneText(f, amplitude)
    if twoTone:
        return twoTone
    peak = 1 + int(np.argmax(amplitude[1:]))
    parts = [f"fundamental={_eng(float(f[peak]), 'Hz')}",
             f"amplitude={_eng(float(amplitude[peak]), 'V')}"]
    harmonics = []
    for order in range(2, 10):
        at = peak * order
        if at + 1 >= len(amplitude):
            break
        harmonics.append(float(np.max(amplitude[at - 1:at + 2])))  # the tone may sit between bins
    if harmonics:
        thd = math.sqrt(sum(h * h for h in harmonics)) / float(amplitude[peak])
        parts.append(f"THD={100 * thd:.3g}% ({20 * math.log10(max(thd, 1e-12)):.1f} dB)")
    return "  ".join(parts)


def sParameters(run: "SweepRun") -> dict[tuple[int, int], np.ndarray]:
    """The S-parameters in a result, by (to port, from port)."""
    found = {}
    for name, vec in run.vectors.items():
        match = re.fullmatch(r"s_(\d+)_(\d+)", name.lower())
        if match:
            found[(int(match.group(1)), int(match.group(2)))] = np.asarray(vec, dtype=complex)
    return found


def _named(run: "SweepRun", wanted: str) -> np.ndarray | None:
    # a results file may hand a voltage back as v(name)
    for name, vec in run.vectors.items():
        if name.lower() in (wanted, f"v({wanted})"):
            return np.asarray(vec)
    return None


def stabilityFactor(s: dict[tuple[int, int], np.ndarray]) -> np.ndarray | None:
    """Rollett's K of a two-port: above one, with a determinant inside the
    unit circle, no passive load or source can make it oscillate."""
    if not all(key in s for key in ((1, 1), (1, 2), (2, 1), (2, 2))):
        return None
    delta = s[(1, 1)] * s[(2, 2)] - s[(1, 2)] * s[(2, 1)]
    through = np.maximum(2.0 * np.abs(s[(1, 2)] * s[(2, 1)]), 1e-30)
    return (1.0 - np.abs(s[(1, 1)]) ** 2 - np.abs(s[(2, 2)]) ** 2 + np.abs(delta) ** 2) / through


def measureSParams(run: "SweepRun") -> list[str]:
    """Gain, match, noise figure and stability of a swept two-port."""
    s, f = sParameters(run), run.x

    def db(vec):
        return 20.0 * np.log10(np.maximum(np.abs(vec), 1e-30))

    def at(index):
        return _eng(float(f[index]), "Hz")

    lines, parts = [], []
    if (2, 1) in s:
        gain = db(s[(2, 1)])
        top = int(np.argmax(gain))
        parts.append(f"S21 max={gain[top]:.2f} dB at {at(top)}")
    for key, name in (((1, 1), "S11"), ((2, 2), "S22")):
        if key in s:
            match = db(s[key])
            best = int(np.argmin(match))
            parts.append(f"{name} min={match[best]:.2f} dB at {at(best)}")
    if parts:
        lines.append("  ".join(parts))
    parts = []
    for wanted, name in (("nf", "NF"), ("nfmin", "NFmin")):
        vec = _named(run, wanted)
        if vec is not None and len(vec) == len(f):
            values = np.real(vec)
            best = int(np.argmin(values))
            parts.append(f"{name} min={values[best]:.2f} dB at {at(best)}")
    k = stabilityFactor(s)
    if k is not None and len(k):
        delta = np.abs(s[(1, 1)] * s[(2, 2)] - s[(1, 2)] * s[(2, 1)])
        worst = int(np.argmin(k))
        stable = bool(np.all(k > 1.0) and np.all(delta < 1.0))
        parts.append(f"K min={k[worst]:.3g} at {at(worst)} "
                     + ("(unconditionally stable over the sweep)" if stable
                        else "(can oscillate with some load or source)"))
    if parts:
        lines.append("  ".join(parts))
    return lines


SMITH_VALUES = (0.2, 0.5, 1.0, 2.0, 5.0)
NOISE_STEPS = (0.5, 1.0, 2.0)  # dB above the minimum noise figure


def noiseCircles(gammaOpt: complex, nfMinDb: float, rnOhm: float,
                 steps=NOISE_STEPS, z0: float = 50.0) -> list[tuple[float, complex, float]]:
    """The source reflections that cost a given amount of noise figure:
    for each step above the minimum, the step, and the center and radius
    of its circle on the Smith chart."""
    fMin = 10.0 ** (nfMinDb / 10.0)
    rn = rnOhm / z0
    circles = []
    if rn <= 0.0:
        return circles
    for step in steps:
        f = 10.0 ** ((nfMinDb + step) / 10.0)
        n = (f - fMin) / (4.0 * rn) * abs(1.0 + gammaOpt) ** 2
        inside = n * (n + 1.0 - abs(gammaOpt) ** 2)
        if inside < 0.0:
            continue
        circles.append((step, gammaOpt / (1.0 + n), math.sqrt(inside) / (1.0 + n)))
    return circles


def noiseParameters(run: "SweepRun", index: int, z0: float = 50.0):
    """The optimum source reflection, minimum noise figure in dB and noise
    resistance in ohms at one point of a sweep, or None without noise data."""
    opt, low = _named(run, "sopt"), _named(run, "nfmin")
    if opt is None or low is None or len(opt) <= index or len(low) <= index:
        return None
    gammaOpt, nfMin = complex(opt[index]), float(np.real(low[index]))
    rn = _named(run, "rn")
    if rn is not None and len(rn) > index:
        return gammaOpt, nfMin, float(np.real(rn[index]))
    # no noise resistance in the results: it follows from the noise figure
    # with a matched source, when the optimum is not the match itself
    nf = _named(run, "nf")
    if nf is None or len(nf) <= index or abs(gammaOpt) < 1e-6:
        return None
    excess = 10.0 ** (float(np.real(nf[index])) / 10.0) - 10.0 ** (nfMin / 10.0)
    return gammaOpt, nfMin, z0 * excess * abs(1.0 + gammaOpt) ** 2 / (4.0 * abs(gammaOpt) ** 2)


def smithGrid() -> list[tuple[np.ndarray, np.ndarray]]:
    """The lines of a Smith chart in the reflection plane: the rim, the
    real axis, circles of constant resistance and arcs of constant reactance."""
    turn = np.linspace(0.0, 2.0 * math.pi, 361)
    lines = [(np.cos(turn), np.sin(turn)), (np.array([-1.0, 1.0]), np.array([0.0, 0.0]))]
    for r in SMITH_VALUES:
        radius = 1.0 / (1.0 + r)
        lines.append((r / (1.0 + r) + radius * np.cos(turn), radius * np.sin(turn)))
    for x in SMITH_VALUES:
        for sign in (1.0, -1.0):
            px = 1.0 + np.cos(turn) / x
            py = sign * (1.0 / x + np.sin(turn) / x)
            inside = px * px + py * py <= 1.0 + 1e-9
            lines.append((np.where(inside, px, np.nan), np.where(inside, py, np.nan)))
    return lines


def impedanceText(gamma: complex, z0: float = 50.0) -> str:
    """The impedance a reflection coefficient stands for."""
    if abs(1.0 - gamma) < 1e-12:
        return "open"
    z = z0 * (1.0 + gamma) / (1.0 - gamma)
    return f"{z.real:.4g} {'+' if z.imag >= 0 else '-'} j{abs(z.imag):.4g} ohm"


def spectrumDataset(dataset: "SimulationDataset", expressions: list[str]) -> "SimulationDataset":
    """The spectra of some signals of a transient result, as a result of its own."""
    made = SimulationDataset(title=dataset.title, plotName="Spectrum")
    for run in dataset.runs:
        calc = SignalCalculator(run)
        vectors: dict[str, np.ndarray] = {}
        for expr in expressions:
            try:
                values = calc.evaluate(expr)
            except Exception:
                continue
            if np.ndim(values) == 0 or len(values) != len(run.x):
                continue
            f, amplitude = spectrumOf(run.x, np.asarray(values))
            if len(f):
                vectors["frequency"] = f
                vectors[expr] = amplitude
        if len(vectors) > 1:
            made.runs.append(SweepRun(label=run.label, indepName="frequency",
                                      indepUnit="Hz", vectors=vectors))
    return made


def readoutHtml(lines: list[str], colors: dict[str, str] | None = None) -> str:
    """Measurement lines as tables: a line reads ``name:  key=value  key=value``
    and lines with the same keys share a table, one row each, the name in
    the color of its trace. Any other line is a note under the tables."""
    colors = colors or {}
    tables: list[tuple[tuple[str, ...], list[tuple[str, list[str]]]]] = []
    notes: list[str] = []
    for line in lines:
        name, mark, rest = line.partition(":  ")
        pairs = [part.partition("=") for part in re.split(r"\s{2,}", rest.strip()) if part]
        if not mark or not pairs or any(not eq for _k, eq, _v in pairs):
            notes.append(line)
            continue
        keys = tuple(key for key, _eq, _value in pairs)
        if not tables or tables[-1][0] != keys:
            tables.append((keys, []))
        tables[-1][1].append((name, [value for _key, _eq, value in pairs]))

    def cell(text, style=""):
        return f'<td style="padding:2px 14px 2px 0;{style}">{html.escape(text)}</td>'

    out = []
    for keys, rows in tables:
        out.append('<table cellspacing="0" style="margin-bottom:4px">')
        out.append("<tr>" + cell("") + "".join(
            cell(key, "color:#8b98a9;font-size:small") for key in keys) + "</tr>")
        for name, values in rows:
            color = next((c for trace, c in colors.items() if name.startswith(trace)), "")
            dot = f'<span style="color:{color}">&#9679;</span> ' if color else ""
            out.append(f'<tr><td style="padding:2px 14px 2px 0;font-weight:600">{dot}'
                       f"{html.escape(name)}</td>"
                       + "".join(cell(value, "font-family:monospace") for value in values)
                       + "</tr>")
        out.append("</table>")
    for note in notes:
        out.append(f'<div style="color:#8b98a9">{html.escape(note)}</div>')
    return "".join(out)


class _Readout(QLabel):
    """The measurements over a plot. Given plain lines, it shows them as
    colored tables; ``text()`` still gives the lines, to copy or to test."""

    def __init__(self):
        super().__init__("")
        self._plain = ""
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        self.setStyleSheet("padding: 4px 6px;")
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def setText(self, text: str, colors: dict[str, str] | None = None) -> None:
        self._plain = text
        super().setText(readoutHtml(text.split("\n") if text else [], colors))

    def text(self) -> str:
        return self._plain


def smoothed(points: np.ndarray, along: np.ndarray, factor: int = 12) -> np.ndarray:
    """A swept complex result drawn through its points as a curve rather
    than as straight pieces: the points stay on it, more are put between."""
    points = np.asarray(points, dtype=complex)
    along = np.asarray(np.real(along), dtype=float)
    if len(points) < 4 or len(points) > 400 or np.any(np.diff(along) <= 0):
        return points
    from scipy.interpolate import PchipInterpolator
    axis = np.log10(along) if along[0] > 0 else along
    fine = np.linspace(axis[0], axis[-1], (len(points) - 1) * factor + 1)
    return (PchipInterpolator(axis, points.real)(fine)
            + 1j * PchipInterpolator(axis, points.imag)(fine))


def _tracePen(color, width: float):
    """The pen a trace is drawn with: round joins and ends, so a steep edge
    is one smooth stroke instead of a stair of segments."""
    pen = pg.mkPen(color=color, width=width)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


class _PlotTab(QWidget):
    """Single tab inside ``WaveformPlotWindow`` with interactive legend & cursors.

    ``kind`` says what the tab shows and so how it is drawn and measured:
    ``wave`` (against time), ``bode`` (gain over phase, from a complex
    response), ``spectrum`` (amplitudes in dB against frequency), ``noise``
    (noise densities against frequency, both on log axes) or
    ``sparam`` (S-parameters in dB over noise figure), ``smith``
    (reflections on a Smith chart) or ``sweep`` (anything else)."""

    def __init__(self, dataset: SimulationDataset, darkTheme: bool = True,
                 stackedMode: bool = False, parent=None, kind: str = "sweep"):
        super().__init__(parent)
        self.dataset = dataset
        self.darkTheme = darkTheme
        self.stackedMode = stackedMode
        self.kind = kind
        self.curves: list[tuple[str, pg.PlotDataItem, QColor]] = []
        self.highlightedIndex: int | None = None
        self.cursorsVisible: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        # what the first trace measures to, read off above the plot
        self.readout = _Readout()
        layout.addWidget(self.readout)
        self.graphicsWidget = pg.GraphicsLayoutWidget()
        self.graphicsWidget.setAntialiasing(True)  # smooth edges on every trace
        self.graphicsWidget.setMinimumHeight(320)  # two stacked plots stay readable
        layout.addWidget(self.graphicsWidget, 1)

        self.cursorReadout = QLabel("Cursors are off. The crosshair button puts two markers on the plot to read differences.")
        self.cursorReadout.setStyleSheet("font-family: monospace; padding: 3px;")
        # a long line of text must not set how narrow the window may be
        self.cursorReadout.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.cursorReadout)

        self.primaryPlot: pg.PlotItem | None = None
        self.cursor1: pg.InfiniteLine | None = None
        self.cursor2: pg.InfiniteLine | None = None
        self.applyTheme(darkTheme)

    def applyTheme(self, dark: bool) -> None:
        self.darkTheme = dark
        self.graphicsWidget.setBackground("#0b101b" if dark else "#ffffff")

    def plotExpressions(self, expressions: list[str], logX: bool = False,
                        logY: bool = False, showGrid: bool = True) -> None:
        self.graphicsWidget.clear()
        self.curves.clear()
        self.highlightedIndex = None
        if not self.dataset.runs or not expressions:
            return

        palette = TRACE_PALETTE_DARK if self.darkTheme else TRACE_PALETTE_LIGHT
        fgColor = "#e2e8f0" if self.darkTheme else "#1e293b"
        indepLabel = self.dataset.runs[0].indepName
        indepUnit = self.dataset.runs[0].indepUnit
        if self.kind == "smith":
            self._plotSmith(expressions, palette, fgColor)
            return

        def decibels(vec):
            return 20.0 * np.log10(np.maximum(np.abs(vec), 1e-30))

        def plain(vec, expr=""):
            # a complex result is shown as its size in dB unless it asks for phase
            if np.iscomplexobj(vec) and "phase" not in expr.lower():
                return decibels(vec)
            return np.real(vec)

        # each panel is one plot: its axis label, how a result becomes a
        # height, and the expressions drawn in it
        if self.kind == "bode":
            logX = True
            panels = [("Gain (dB)", lambda vec, expr="": decibels(vec), expressions),
                      ("Phase (deg)", lambda vec, expr="": np.rad2deg(np.unwrap(np.angle(vec))),
                       expressions)]
        elif self.kind == "sparam":
            logX = True
            panels = [("|S| (dB)", lambda vec, expr="": decibels(vec), expressions)]
            noise = [name for name in self.dataset.runs[0].vectors
                     if name.lower() in ("nf", "nfmin")]
            if noise:
                panels.append(("Noise figure (dB)", lambda vec, expr="": np.real(vec), noise))
        elif self.kind == "spectrum":
            logX = False  # harmonics sit at even steps
            panels = [("Amplitude (dBV)", lambda vec, expr="": decibels(vec), expressions)]
        elif self.kind == "noise":
            logX = logY = True  # densities fall across decades both ways
            panels = [("Noise density (V/rtHz)", lambda vec, expr="": np.abs(vec), expressions)]
        elif self.stackedMode:
            panels = [("", plain, [expr]) for expr in expressions]
        else:
            panels = [("", plain, expressions)]

        harmonic = self.kind == "spectrum" and isHarmonicResult(self.dataset)
        plotItem: pg.PlotItem | None = None
        traceCounter = 0
        self.primaryPlot = None
        measured: list[str] = []  # a line for each of the first few traces

        for row, (axisLabel, height, shown) in enumerate(panels):
            if row > 0:
                self.graphicsWidget.nextRow()
            # the legend has a row of its own above the plot, so it is never on a trace
            legend = pg.LegendItem(colCount=6, horSpacing=18, verSpacing=-2)
            self.graphicsWidget.addItem(legend)
            self.graphicsWidget.nextRow()
            p = self.graphicsWidget.addPlot()
            p.showGrid(x=showGrid, y=showGrid, alpha=0.13)  # behind the traces, not over them
            p.setLogMode(x=logX, y=logY)
            for side in ("bottom", "left"):
                p.getAxis(side).setPen(fgColor)
                p.getAxis(side).setTextPen(fgColor)
            if logX:  # decades read better in the plain unit than with a prefix
                p.getAxis("bottom").enableAutoSIPrefix(False)
                p.setLabel("bottom", f"{indepLabel} ({indepUnit})" if indepUnit else indepLabel)
            else:
                p.setLabel("bottom", indepLabel, units=indepUnit)
            if axisLabel:
                p.setLabel("left", axisLabel)
            if plotItem is not None:
                p.setXLink(plotItem)
            plotItem = p
            if self.primaryPlot is None:
                self.primaryPlot = p
            if row > 0 and self.kind == "bode":
                traceCounter = 0  # a trace keeps its color from gain to phase

            for expr in shown:
                for run in self.dataset.runs:
                    calc = SignalCalculator(run)
                    try:
                        res = calc.evaluate(expr)
                    except Exception:
                        continue
                    if np.ndim(res) == 0:
                        continue
                    vec = np.asarray(res)
                    x = run.x
                    if len(x) != len(vec) or len(x) == 0:
                        continue
                    # every signal once: stacked plots hold one each, the panels
                    # of a frequency response repeat the same ones
                    if (row == 0 or self.kind == "wave") and len(measured) < 4:
                        found = ""
                        if self.kind == "bode":
                            found = measureBode(x, vec.astype(complex))
                        elif self.kind == "spectrum" and harmonic:
                            tone = measureHarmonics(x, vec)
                            if tone:
                                found = (f"fundamental={_eng(tone['fundamental'], 'Hz')}  "
                                         f"amplitude={_eng(tone['amplitude'], 'V')}")
                                if tone["thd"] is not None:
                                    found += f"  THD={_thdText(tone['thd'])}"
                        elif self.kind == "spectrum":
                            found = measureSpectrum(x, np.abs(vec))
                        elif self.kind == "wave":
                            found = measureWave(x, np.real(vec))
                        if found:
                            name = f"{expr} [{run.label}]" if run.label else expr
                            measured.append(f"{name}:  {found}")
                    y = height(vec, expr)
                    if logX:
                        mask = x > 0
                        x, y = x[mask], y[mask]
                    if logY:
                        mask = y > 0
                        x, y = x[mask], y[mask]
                    color = QColor(palette[traceCounter % len(palette)])
                    pen = _tracePen(color, 2.4)
                    traceName = f"{expr} [{run.label}]" if run.label else expr
                    # a harmonic is a point, not a stretch of a curve
                    marks = dict(symbol="o", symbolSize=7, symbolBrush=color,
                                 symbolPen=color) if harmonic else {}
                    curve = plotItem.plot(x, y, pen=pen, name=traceName, antialias=True, **marks)
                    legend.addItem(curve, traceName)
                    idx = len(self.curves)
                    self.curves.append((traceName, curve, color))
                    self._bindLegendClick(legend, curve, idx)
                    traceCounter += 1

        if self.kind == "spectrum" and self.curves and self.primaryPlot is not None:
            # the numerical floor far below the tones is of no interest
            top = max(float(np.max(curve.yData)) for _n, curve, _c in self.curves)
            self.primaryPlot.setYRange(top - 140.0, top + 5.0, padding=0)
        if self.kind == "sparam":
            measured = measureSParams(self.dataset.runs[0])
        self.readout.setText("\n".join(measured),
                             {name: color.name() for name, _curve, color in self.curves})
        self.readout.setVisible(bool(measured))

        self._limitToData()
        if self.cursorsVisible:
            self._installCursors()

    def _limitToData(self) -> None:
        """Zooming and panning stop at the data: there is nothing to see past it."""
        for item in self.graphicsWidget.ci.items:
            if not isinstance(item, pg.PlotItem):
                continue
            spans = []
            for axis in (0, 1):
                low = high = None
                for curve in item.listDataItems():
                    bounds = curve.dataBounds(axis)
                    if bounds is None or bounds[0] is None or bounds[1] is None:
                        continue
                    if not (math.isfinite(bounds[0]) and math.isfinite(bounds[1])):
                        continue
                    low = bounds[0] if low is None else min(low, bounds[0])
                    high = bounds[1] if high is None else max(high, bounds[1])
                spans.append((low, high))
            (xLow, xHigh), (yLow, yHigh) = spans
            if xLow is None or yLow is None:
                continue
            xPad = (xHigh - xLow) * 0.02
            yPad = (yHigh - yLow) * 0.08 or max(abs(yHigh) * 0.1, 1e-12)  # a flat trace still gets room
            item.getViewBox().setLimits(xMin=xLow - xPad, xMax=xHigh + xPad,
                                        yMin=yLow - yPad, yMax=yHigh + yPad)

    def _plotSmith(self, expressions: list[str], palette, fgColor: str) -> None:
        """Reflection coefficients on a Smith chart, read out as impedances
        where the sweep is half way through."""
        p = self.graphicsWidget.addPlot()
        self.primaryPlot = p
        p.setAspectLocked(True)
        p.hideAxis("bottom")
        p.hideAxis("left")
        p.setMouseEnabled(x=True, y=True)
        gridPen = pg.mkPen(color=fgColor, width=1)
        gridPen.setColor(QColor(fgColor))
        faint = QColor(fgColor)
        faint.setAlpha(70)
        for index, (gx, gy) in enumerate(smithGrid()):
            pen = pg.mkPen(color=QColor(fgColor) if index == 0 else faint, width=1)
            p.plot(gx, gy, pen=pen, connect="finite")
        for r in (0.0,) + SMITH_VALUES:
            label = pg.TextItem(f"{r:g}", color=faint, anchor=(0.5, 0.0))
            label.setPos((r - 1.0) / (r + 1.0), 0.0)
            p.addItem(label)
        legend = p.addLegend(offset=(12, 12))
        measured: list[str] = []
        counter = 0
        for expr in expressions:
            for run in self.dataset.runs:
                try:
                    res = SignalCalculator(run).evaluate(expr)
                except Exception:
                    continue
                if np.ndim(res) == 0 or len(res) != len(run.x) or len(res) == 0:
                    continue
                gamma = np.asarray(res, dtype=complex)
                color = QColor(palette[counter % len(palette)])
                traceName = f"{expr} [{run.label}]" if run.label else expr
                drawn = smoothed(gamma, run.x)
                curve = p.plot(np.real(drawn), np.imag(drawn), pen=_tracePen(color, 2.6),
                               antialias=True, name=traceName)
                middle = len(gamma) // 2
                dot = pg.ScatterPlotItem([gamma[middle].real], [gamma[middle].imag], size=9,
                                         brush=pg.mkBrush(color), pen=pg.mkPen(None))
                p.addItem(dot)
                idx = len(self.curves)
                self.curves.append((traceName, curve, color))
                self._bindLegendClick(legend, curve, idx)
                counter += 1
                if len(measured) < 4:
                    measured.append(
                        f"{traceName}:  at={_eng(float(run.x[middle]), 'Hz')}"
                        f"  |G|={abs(gamma[middle]):.3f}"
                        f"  angle={math.degrees(np.angle(gamma[middle])):.1f} deg"
                        f"  Z={impedanceText(complex(gamma[middle]))}")
        self.noiseCircles = []
        if self.dataset.runs and len(self.dataset.runs[0].x):
            run = self.dataset.runs[0]
            middle = len(run.x) // 2
            noise = noiseParameters(run, middle)
            if noise is not None:
                gammaOpt, nfMin, rn = noise
                amber = QColor("#fbbf24")
                dashed = pg.mkPen(color=amber, width=1.4, style=Qt.PenStyle.DashLine)
                turn = np.linspace(0.0, 2.0 * np.pi, 181)
                self.noiseCircles = noiseCircles(gammaOpt, nfMin, rn)
                for step, center, radius in self.noiseCircles:
                    ring = center + radius * np.exp(1j * turn)
                    # only the part a passive source can reach
                    ring = np.where(np.abs(ring) <= 1.0, ring, np.nan + 0j)
                    p.plot(np.real(ring), np.imag(ring), pen=dashed, connect="finite",
                           antialias=True)
                    tag = pg.TextItem(f"+{step:g} dB", color=amber, anchor=(0.5, 1.0))
                    top = center + 1j * radius
                    if abs(top) <= 1.0:
                        tag.setPos(top.real, top.imag)
                        p.addItem(tag)
                best = pg.ScatterPlotItem([gammaOpt.real], [gammaOpt.imag], size=11,
                                          brush=pg.mkBrush(None), pen=pg.mkPen(amber, width=2))
                p.addItem(best)
                measured.append(
                    f"Noise:  at={_eng(float(run.x[middle]), 'Hz')}  NFmin={nfMin:.2f} dB"
                    f"  Rn/50={rn / 50.0:.2f}  |Gopt|={abs(gammaOpt):.2f}"
                    f"  best source Z={impedanceText(gammaOpt)}")
                measured.append("The ring is the source that gives the least noise; each "
                                "dashed circle is the sources that cost that much more.")
        p.setRange(xRange=(-1.08, 1.08), yRange=(-1.08, 1.08), padding=0)
        p.getViewBox().setLimits(xMin=-1.3, xMax=1.3, yMin=-1.3, yMax=1.3)  # the chart is the whole plane
        if measured:
            measured.append("Impedances are for 50 ohm ports. The dot on each trace is the frequency read out.")
        self.readout.setText("\n".join(measured),
                             {name: color.name() for name, _curve, color in self.curves})
        self.readout.setVisible(bool(measured))

    def _bindLegendClick(self, legend: pg.LegendItem,
                         curve: pg.PlotDataItem, curveIdx: int) -> None:
        if not legend.items:
            return
        sample, labelItem = legend.items[-1]
        origLabelClick = labelItem.mousePressEvent
        origSampleClick = sample.mousePressEvent

        def onLabelPress(ev):
            if ev.button() == Qt.MouseButton.LeftButton:
                self.toggleHighlightCurve(curveIdx)
                ev.accept()
                return
            origLabelClick(ev)

        def onSamplePress(ev):
            if ev.button() == Qt.MouseButton.LeftButton:
                curve.setVisible(not curve.isVisible())
                ev.accept()
                return
            origSampleClick(ev)

        labelItem.mousePressEvent = onLabelPress
        sample.mousePressEvent = onSamplePress

    def toggleHighlightCurve(self, idx: int) -> None:
        if self.highlightedIndex == idx:
            self.highlightedIndex = None
        else:
            self.highlightedIndex = idx
        for i, (_name, curve, col) in enumerate(self.curves):
            if self.highlightedIndex is None:
                curve.setPen(_tracePen(col, 2.4))
            elif i == self.highlightedIndex:
                curve.setPen(_tracePen(col, 3.6))
            else:
                dim = QColor(col)
                dim.setAlpha(70)
                curve.setPen(pg.mkPen(color=dim, width=1.2))

    def setCursorsVisible(self, show: bool) -> None:
        self.cursorsVisible = show
        if not show:
            if self.primaryPlot and self.cursor1:
                self.primaryPlot.removeItem(self.cursor1)
            if self.primaryPlot and self.cursor2:
                self.primaryPlot.removeItem(self.cursor2)
            self.cursor1 = None
            self.cursor2 = None
            self.cursorReadout.setText(
                "Cursors are off. The crosshair button puts two markers on the plot to read differences."
            )
            return
        self._installCursors()

    def _installCursors(self) -> None:
        if self.primaryPlot is None or not self.dataset.runs:
            return
        x = self.dataset.runs[0].x
        if len(x) < 2:
            return
        x1 = float(x[0] + 0.25 * (x[-1] - x[0]))
        x2 = float(x[0] + 0.75 * (x[-1] - x[0]))
        self.cursor1 = pg.InfiniteLine(
            pos=x1, angle=90, movable=True,
            pen=pg.mkPen("#facc15", width=1.6, style=Qt.PenStyle.DashLine),
            label="C1",
        )
        self.cursor2 = pg.InfiniteLine(
            pos=x2, angle=90, movable=True,
            pen=pg.mkPen("#f472b6", width=1.6, style=Qt.PenStyle.DashLine),
            label="C2",
        )
        self.primaryPlot.addItem(self.cursor1)
        self.primaryPlot.addItem(self.cursor2)
        self.cursor1.sigPositionChanged.connect(self._updateCursorReadout)
        self.cursor2.sigPositionChanged.connect(self._updateCursorReadout)
        self._updateCursorReadout()

    def _updateCursorReadout(self) -> None:
        if not (self.cursor1 and self.cursor2 and self.curves):
            return
        x1 = float(self.cursor1.value())
        x2 = float(self.cursor2.value())
        dx = x2 - x1
        activeIdx = self.highlightedIndex if self.highlightedIndex is not None else 0
        tName, curve, _ = self.curves[min(activeIdx, len(self.curves) - 1)]
        cx, cy = curve.getData()
        if cx is None or cy is None or len(cx) == 0:
            return
        y1 = float(np.interp(x1, cx, cy))
        y2 = float(np.interp(x2, cx, cy))
        dy = y2 - y1
        invDx = f"{1.0 / abs(dx):.4g}" if abs(dx) > 1e-30 else "inf"
        slope = f"{dy / dx:.4g}" if abs(dx) > 1e-30 else "inf"
        self.cursorReadout.setText(
            f"[{tName}]  C1=({x1:.4g}, {y1:.4g})  C2=({x2:.4g}, {y2:.4g})  |  "
            f"ΔX={dx:.4g}  ΔY={dy:.4g}  1/|ΔX|={invDx}  ΔY/ΔX={slope}"
        )


class SignalCalculatorDialog(QDialog):
    """Interactive waveform calculator dialog for evaluating & plotting expressions."""

    def __init__(self, dataset: SimulationDataset, plotWindow: "WaveformPlotWindow | None" = None,
                 parent=None):
        super().__init__(parent)
        self.dataset = dataset
        self.plotWindow = plotWindow
        self.setWindowTitle("Signal Calculator — RevoEDA")
        self.resize(620, 400)

        root = QVBoxLayout(self)
        topSplit = QSplitter(Qt.Orientation.Horizontal)

        sigBox = QWidget()
        sigLay = QVBoxLayout(sigBox)
        sigLay.setContentsMargins(0, 0, 0, 0)
        sigLay.addWidget(QLabel("Available Signals (double-click to insert):"))
        self.sigList = QListWidget()
        for sname in dataset.signalNames():
            self.sigList.addItem(sname)
        sigLay.addWidget(self.sigList)
        topSplit.addWidget(sigBox)

        fnBox = QWidget()
        fnLay = QVBoxLayout(fnBox)
        fnLay.setContentsMargins(0, 0, 0, 0)
        fnLay.addWidget(QLabel("Functions (double-click to wrap/insert):"))
        self.fnList = QListWidget()
        for fn in SignalCalculator.FUNCTIONS:
            self.fnList.addItem(f"{fn}()")
        fnLay.addWidget(self.fnList)
        topSplit.addWidget(fnBox)
        root.addWidget(topSplit, 1)

        exprRow = QHBoxLayout()
        exprRow.addWidget(QLabel("Expression:"))
        self.exprEdit = QLineEdit()
        self.exprEdit.setPlaceholderText("e.g. db20(v('out')) or delay(v('in'), v('out'))")
        exprRow.addWidget(self.exprEdit, 1)
        root.addLayout(exprRow)

        self.resultLabel = QLabel("Result: —")
        self.resultLabel.setStyleSheet("font-family: monospace; font-weight: bold; padding: 4px;")
        root.addWidget(self.resultLabel)

        btnRow = QHBoxLayout()
        evalBtn = QPushButton("Evaluate")
        plotBtn = QPushButton("Plot in Viewer")
        closeBtn = QPushButton("Close")
        btnRow.addWidget(evalBtn)
        btnRow.addWidget(plotBtn)
        btnRow.addStretch()
        btnRow.addWidget(closeBtn)
        root.addLayout(btnRow)

        self.sigList.itemDoubleClicked.connect(self._insertSignal)
        self.fnList.itemDoubleClicked.connect(self._insertFunction)
        evalBtn.clicked.connect(self.evaluateCurrent)
        plotBtn.clicked.connect(self.plotCurrent)
        closeBtn.clicked.connect(self.accept)

    def _insertSignal(self, item: QListWidgetItem) -> None:
        txt = item.text()
        token = txt if txt.lower().startswith(("v(", "i(")) else f"v('{txt}')"
        self.exprEdit.insert(token)

    def _insertFunction(self, item: QListWidgetItem) -> None:
        fn = item.text()[:-2]
        cur = self.exprEdit.selectedText() or self.exprEdit.text().strip()
        if cur and not self.exprEdit.selectedText():
            self.exprEdit.setText(f"{fn}({cur})")
        else:
            self.exprEdit.insert(f"{fn}({cur})")

    def evaluateCurrent(self) -> None:
        run = self.dataset.primaryRun
        if run is None:
            self.resultLabel.setText("Result: no waveform run loaded")
            return
        expr = self.exprEdit.text().strip()
        try:
            res = SignalCalculator(run).evaluate(expr)
        except Exception as exc:
            self.resultLabel.setText(f"Error: {exc}")
            return
        if np.ndim(res) == 0:
            val = float(res)
            self.resultLabel.setText(f"Scalar Result = {val:.6g}")
        else:
            arr = np.asarray(res)
            self.resultLabel.setText(
                f"Vector [{len(arr)} pts]: min={np.min(np.real(arr)):.4g}, "
                f"max={np.max(np.real(arr)):.4g}"
            )

    def plotCurrent(self) -> None:
        expr = self.exprEdit.text().strip()
        if not expr:
            return
        if self.plotWindow is not None:
            self.plotWindow.addCustomExpression(expr)


class WaveformPlotWindow(QMainWindow):
    """High-speed multi-tab waveform viewer for RevoEDA."""

    NARROWEST = 860  # the same on every system, whatever its fonts ask for

    def minimumSizeHint(self) -> QSize:
        asked = super().minimumSizeHint()
        return QSize(min(asked.width(), self.NARROWEST), asked.height())

    def __init__(self, dataset: SimulationDataset | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("RevoEDA — Waveform Viewer")
        self.resize(1080, 680)
        self.setMinimumWidth(640)  # stated, so the contents' own wishes do not decide it
        self.dataset = dataset or SimulationDataset()
        self.darkTheme = True

        self._buildToolbarAndMenus()

        central = QWidget()
        self.setCentralWidget(central)
        mainSplit = QSplitter(Qt.Orientation.Horizontal)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(mainSplit, 1)
        lay.addLayout(self._buildCalcStrip())

        # Left signal/expression browser panel
        leftPanel = QWidget()
        leftLay = QVBoxLayout(leftPanel)
        leftLay.setContentsMargins(2, 2, 2, 2)
        leftLay.addWidget(QLabel("Signals"))
        self.signalList = QListWidget()
        self.signalList.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        leftLay.addWidget(self.signalList, 1)

        exprRow = QHBoxLayout()
        self.exprInput = QLineEdit()
        self.exprInput.setPlaceholderText("Expression to add")
        addExprBtn = iconButtons.iconButton("plus", "Add this expression to the plot", size=26)
        plotSelBtn = iconButtons.iconButton(
            "chart-line", "Plot the selected signals (or double-click one)", size=26)
        newTabBtn = iconButtons.iconButton(
            "square-plus", "Plot the selected signals in a tab of their own", size=26)
        exprRow.addWidget(self.exprInput, 1)
        exprRow.addWidget(addExprBtn)
        leftLay.addLayout(exprRow)
        selRow = QHBoxLayout()
        selRow.addStretch()
        selRow.addWidget(plotSelBtn)
        selRow.addWidget(newTabBtn)
        leftLay.addLayout(selRow)
        leftPanel.setMinimumWidth(180)  # room for a signal name and the expression field
        mainSplit.addWidget(leftPanel)

        # Right tabbed plot area
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._closeTab)
        mainSplit.addWidget(self.tabs)
        self._opSolved = False
        self._buildFixedTabs()
        self.tabs.currentChanged.connect(self._onTabChanged)
        mainSplit.setStretchFactor(0, 1)
        mainSplit.setStretchFactor(1, 4)

        addExprBtn.clicked.connect(self._onAddExprClicked)
        self.exprInput.returnPressed.connect(self._onAddExprClicked)
        plotSelBtn.clicked.connect(lambda: self.plotSelectedSignals(newTab=False))
        newTabBtn.clicked.connect(lambda: self.plotSelectedSignals(newTab=True))
        self.signalList.itemDoubleClicked.connect(
            lambda _it: self.plotSelectedSignals(newTab=False)
        )

        if dataset is not None and dataset.runs:
            self.setDataset(dataset)

    # The tabs every window has, in the order a design is usually looked at:
    # title, kind, and what to run to fill it.
    FIXED_TABS = (
        ("Waves", "wave", "Run a transient analysis to see signals against time here."),
        ("Spectrum", "spectrum",
         "Run a transient or harmonic balance analysis: the spectrum and distortion of "
         "its signals show here."),
        ("DC", "sweep", "Run a DC sweep to see transfer curves here."),
        ("Bode", "bode",
         "Run an AC analysis, or a stability analysis of a loop, to see gain and phase, "
         "bandwidth and phase margin here."),
        ("Noise", "noise",
         "Run a noise analysis to see output and input-referred noise density against "
         "frequency here."),
        ("S-Params", "sparam",
         "Run an S-parameter analysis to see gain, match, noise figure and stability here."),
        ("Smith", "smith",
         "Run an S-parameter analysis to see the port reflections on a Smith chart here."),
    )

    def _buildFixedTabs(self) -> None:
        self.fixedTabs: dict[str, _PlotTab] = {}
        # what the run found, as figures: first, and only once there are some
        self.summaryTable = QTableWidget(0, 2)
        self.summaryTable.setHorizontalHeaderLabels(["Result", "Value"])
        self.summaryTable.horizontalHeader().setStretchLastSection(True)
        self.summaryTable.verticalHeader().setVisible(False)
        self.summaryTable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._summary: dict[str, list[tuple[str, str]]] = {}
        self._keepOpen(self.tabs.addTab(self.summaryTable, "Summary"))
        # the same figures at every corner, side by side; shown after a corner run
        self.cornerTable = QTableWidget(0, 0)
        self.cornerTable.verticalHeader().setVisible(False)
        self.cornerTable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._corners: list = []
        self._keepOpen(self.tabs.addTab(self.cornerTable, "Corners"))
        self.monteCarloTable = QTableWidget(0, 0)
        self.monteCarloTable.verticalHeader().setVisible(False)
        self.monteCarloTable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._keepOpen(self.tabs.addTab(self.monteCarloTable, "Monte Carlo"))
        for title, kind, hint in self.FIXED_TABS:
            tab = _PlotTab(SimulationDataset(), darkTheme=self.darkTheme, parent=self, kind=kind)
            tab.hint = hint
            tab.readout.setText(hint)
            tab._activeExpressions = []
            self.fixedTabs[title] = tab
            self._keepOpen(self.tabs.addTab(tab, title))
        self.opTable = QTableWidget(0, 2)
        self.opTable.setHorizontalHeaderLabels(["Node or branch", "Value"])
        self.opTable.horizontalHeader().setStretchLastSection(True)
        self.opTable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._keepOpen(self.tabs.addTab(self.opTable, "Op Point"))
        self._showFilledTabs()

    def _keepOpen(self, index: int) -> None:
        """A tab that is always there has no close button."""
        for side in (QTabBar.ButtonPosition.RightSide, QTabBar.ButtonPosition.LeftSide):
            self.tabs.tabBar().setTabButton(index, side, None)

    @staticmethod
    def kindOf(dataset: SimulationDataset) -> str:
        """Which fixed tab a result belongs in."""
        run = dataset.primaryRun
        if run is not None and isNoiseResult(run):
            return "Noise"  # the totals are one point, and still noise
        if run is None or len(run.x) <= 1:
            return "Op Point"  # a single point is not a curve
        if sParameters(run):
            return "S-Params"
        name = run.indepName.lower()
        if "time" in name:
            return "Waves"
        if isHarmonicResult(dataset):
            return "Spectrum"
        if dataset.isComplex or "freq" in name:
            return "Bode"
        return "DC"

    def setSummary(self, section: str, rows: list[tuple[str, str]]) -> None:
        """Put the figures of one analysis in the Summary tab, under its name."""
        if rows:
            self._summary[section] = list(rows)
        else:
            self._summary.pop(section, None)
        table = self.summaryTable
        table.clearSpans()
        table.setRowCount(sum(len(found) + 1 for found in self._summary.values()))
        row = 0
        for name, found in self._summary.items():
            head = QTableWidgetItem(name)
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            table.setItem(row, 0, head)
            table.setSpan(row, 0, 1, 2)
            row += 1
            for label, value in found:
                table.setItem(row, 0, QTableWidgetItem("   " + label))
                table.setItem(row, 1, QTableWidgetItem(value))
                row += 1
        table.resizeColumnToContents(0)
        if hasattr(self, "opTable"):
            self._showFilledTabs()

    def summaryRows(self) -> dict[str, list[tuple[str, str]]]:
        return {name: list(found) for name, found in self._summary.items()}

    def _summarize(self, title: str, dataset: SimulationDataset, exprs: list[str]) -> None:
        """Work out the figures an analysis is run for."""
        section, rows = summarize(title, dataset, exprs)
        if section:
            self.setSummary(section, rows)

    def setCornerResults(self, points: list[tuple[str, dict]]) -> None:
        """Lay the figures of every corner side by side: a row for each
        figure, a column for each corner, and the spread across them.
        ``points`` holds (label, {section: [(figure, value), ...]}), the
        nominal corner first."""
        self._corners = list(points)
        table = self.cornerTable
        table.clear()
        figures: list[tuple[str, str]] = []
        for _label, found in points:
            for section, rows in found.items():
                for name, _value in rows:
                    if (section, name) not in figures:
                        figures.append((section, name))
        table.setColumnCount(len(points) + 2)
        # the spread is what a corner run is for, so it sits beside the name
        table.setHorizontalHeaderLabels(["Result", "Spread"] + [label for label, _f in points])
        table.setRowCount(len(figures))
        for row, (section, name) in enumerate(figures):
            table.setItem(row, 0, QTableWidgetItem(name))
            numbers = []
            for column, (label, found) in enumerate(points, start=2):
                value = dict(found.get(section, [])).get(name, "")
                table.setItem(row, column, QTableWidgetItem(value))
                number = leadingValue(value)
                if number is not None:
                    numbers.append((number, label, value))
            if len(numbers) >= 2:
                low, high = min(numbers), max(numbers)
                spread = ("the same everywhere" if low[0] == high[0] else
                          f"{low[2].split(' to ')[0].split(' at ')[0]} ({low[1]}) to "
                          f"{high[2].split(' to ')[0].split(' at ')[0]} ({high[1]})")
                table.setItem(row, 1, QTableWidgetItem(spread))
        table.resizeColumnsToContents()
        if hasattr(self, "opTable"):
            self._showFilledTabs()
        if points:
            self.tabs.setCurrentWidget(table)

    def setMonteCarloResults(self, nominal: dict, samples: list[dict]) -> None:
        """How far each figure moves when the process is drawn at random:
        its value as designed, then the mean, the standard deviation and the
        ends of what the samples gave. ``nominal`` and each sample hold
        {section: [(figure, value), ...]}."""
        table = self.monteCarloTable
        table.clear()
        columns = ["Result", "As designed", "Mean", "Std deviation", "Lowest", "Highest", "Samples"]
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels(columns)
        rows = []
        for section, figures in nominal.items():
            for name, shown in figures:
                values = [leadingValue(dict(sample.get(section, [])).get(name, ""))
                          for sample in samples]
                values = [v for v in values if v is not None]
                if leadingValue(shown) is None or not values:
                    continue
                unit = figureUnit(shown)
                spread = float(np.std(values, ddof=1)) if len(values) > 1 else 0.0
                rows.append([name, shown.split(" to ")[0].split(" at ")[0],
                             _eng(float(np.mean(values)), unit), _eng(spread, unit),
                             _eng(min(values), unit), _eng(max(values), unit), str(len(values))])
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                table.setItem(r, c, QTableWidgetItem(text))
        table.resizeColumnsToContents()
        if hasattr(self, "opTable"):
            self._showFilledTabs()
        if rows:
            self.tabs.setCurrentWidget(table)

    def monteCarloRows(self) -> list[list[str]]:
        table = self.monteCarloTable
        return [[table.item(r, c).text() if table.item(r, c) else ""
                 for c in range(table.columnCount())] for r in range(table.rowCount())]

    def cornerRows(self) -> list[list[str]]:
        table = self.cornerTable
        return [[table.item(r, c).text() if table.item(r, c) else ""
                 for c in range(table.columnCount())] for r in range(table.rowCount())]

    EMPTY_TABLES = (
        ("summaryTable", "Run the testbench to see what it found here, as figures."),
        ("cornerTable", "Tick \"and every other corner\", or add temperatures, to compare "
                        "the results across them here."),
        ("monteCarloTable", "Set Monte Carlo to a number of samples to see the spread of "
                            "each result here."),
        ("opTable", "Run an operating point to see every node voltage and branch "
                    "current here."),
    )

    def _showFilledTabs(self) -> None:
        """Every kind of result has its tab from the start, so what the
        window can show is in view before anything has run. A tab with
        nothing in it yet is dimmed and says how to fill it."""
        dim = self.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
        lit = self.palette().color(QPalette.ColorRole.Text)
        bar = self.tabs.tabBar()
        for tab in self.fixedTabs.values():
            index = self.tabs.indexOf(tab)
            bar.setTabTextColor(index, lit if tab.curves else dim)
            bar.setTabToolTip(index, "" if tab.curves else tab.hint)
        for name, hint in self.EMPTY_TABLES:
            table = getattr(self, name)
            if not hasattr(table, "emptyHint"):
                table.emptyHint = QLabel(hint, table.viewport())
                table.emptyHint.setWordWrap(True)
                table.emptyHint.setAlignment(Qt.AlignmentFlag.AlignCenter)
                table.emptyHint.setEnabled(False)
                holder = QVBoxLayout(table.viewport())
                holder.addWidget(table.emptyHint)
            filled = table.rowCount() > 0
            table.emptyHint.setVisible(not filled)
            index = self.tabs.indexOf(table)
            bar.setTabTextColor(index, lit if filled else dim)
            bar.setTabToolTip(index, "" if filled else hint)

    def _fillOpPoint(self, dataset: SimulationDataset) -> None:
        rows = [(name, value, "V") for name, value in sorted(dataset.dcOpVoltages.items())] \
            + [(name, value, "A") for name, value in sorted(dataset.dcOpCurrents.items())]
        self.opTable.setRowCount(len(rows))
        for row, (name, value, unit) in enumerate(rows):
            self.opTable.setItem(row, 0, QTableWidgetItem(name))
            self.opTable.setItem(row, 1, QTableWidgetItem(_eng(float(value), unit)))
        self._showFilledTabs()

    # the calculator's quick buttons: label, and the function the text is wrapped in
    CALC_BUTTONS = (("dB20", "db20"), ("Phase", "phase"), ("Mag", "mag"), ("Max", "ymax"),
                    ("Min", "ymin"), ("Avg", "avg"), ("RMS", "rms"), ("Pk-Pk", "pk2pk"),
                    ("Freq", "freq"))

    def _buildCalcStrip(self) -> QHBoxLayout:
        """The calculator, along the bottom of the window: an expression, a
        few functions to wrap it in, and its value at the right."""
        row = QHBoxLayout()
        self.calcEdit = QLineEdit()
        self.calcEdit.setPlaceholderText("Calculate, e.g. db20(v('out')): Enter for the value")
        self.calcEdit.returnPressed.connect(self.evaluateCalc)
        self.calcEdit.setMinimumWidth(200)  # room to type in when the window is narrow
        row.addWidget(self.calcEdit, 2)
        # one button holds the functions, so the strip fits a narrow window
        # and nothing is pushed out of sight
        menu = QMenu(self)
        known = set(SignalCalculator.FUNCTIONS)
        for label, function in self.CALC_BUTTONS:
            if function in known:
                menu.addAction(label).triggered.connect(
                    lambda _=False, name=function: self._wrapCalc(name))
        self.measureButton = iconButtons.iconButton(
            "ruler", "Measure: work a figure out for the selected signal, or for the "
            "expression typed here", menu=menu, size=28)
        row.addWidget(self.measureButton)
        plotButton = iconButtons.iconButton(
            "chart-line", "Add the expression to the plot", self.plotCalc, size=28)
        row.addWidget(plotButton)
        self.calcResult = QLabel("")
        self.calcResult.setMinimumWidth(120)
        self.calcResult.setStyleSheet("font-family: monospace; font-weight: bold;")
        self.calcResult.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.calcResult, 1)
        return row

    def _wrapCalc(self, function: str) -> None:
        text = self.calcEdit.text().strip()
        if not text:
            chosen = self.signalList.selectedItems() or (
                [self.signalList.item(0)] if self.signalList.count() else [])
            text = chosen[0].text() if chosen else ""
            if text and not text.lower().startswith(("v(", "i(")) and "(" not in text:
                text = f"v('{text}')"
        if not text:
            return
        self.calcEdit.setText(f"{function}({text})")
        self.evaluateCalc()

    def evaluateCalc(self) -> str:
        """Work the calculator's expression out and show the value. Returns
        the text shown."""
        expr = self.calcEdit.text().strip()
        run = self.dataset.primaryRun if self.dataset is not None else None
        if not expr:
            shown = ""
        elif run is None:
            shown = "no results loaded"
        else:
            try:
                result = SignalCalculator(run).evaluate(expr)
            except Exception as error:
                shown = f"error: {error}"
            else:
                if np.ndim(result) == 0:
                    shown = f"=> {float(np.real(result)):.6g}"
                else:
                    values = np.real(np.asarray(result))
                    shown = (f"=> {len(values)} points, {np.min(values):.4g} "
                             f"to {np.max(values):.4g}")
        self.calcResult.setText(shown)
        return shown

    def plotCalc(self) -> None:
        expr = self.calcEdit.text().strip()
        if expr:
            self.evaluateCalc()
            self.addCustomExpression(expr)

    def showText(self, title: str, text: str) -> None:
        """Show text (a log, a netlist) in a tab of its own, replacing the
        tab of that title if there is one."""
        for index in range(self.tabs.count()):
            page = self.tabs.widget(index)
            if isinstance(page, QPlainTextEdit) and self.tabs.tabText(index) == title:
                page.setPlainText(text)
                self.tabs.setCurrentIndex(index)
                return
        page = QPlainTextEdit(text)
        page.setReadOnly(True)
        page.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        page.setStyleSheet("font-family: monospace;")
        self.tabs.addTab(page, title)
        self.tabs.setCurrentWidget(page)

    def _buildToolbarAndMenus(self) -> None:
        mb = self.menuBar()
        fileMenu = mb.addMenu("&File")
        openAct = QAction("Open Simulation File...", self)
        openAct.setShortcut("Ctrl+O")
        openAct.triggered.connect(self.openDataFileDialog)
        fileMenu.addAction(openAct)

        expPngAct = QAction("Export PNG...", self)
        expPngAct.triggered.connect(lambda: self.exportCurrentPlot("png"))
        fileMenu.addAction(expPngAct)

        expSvgAct = QAction("Export SVG...", self)
        expSvgAct.triggered.connect(lambda: self.exportCurrentPlot("svg"))
        fileMenu.addAction(expSvgAct)

        expCsvAct = QAction("Export Data CSV...", self)
        expCsvAct.triggered.connect(lambda: self.exportCurrentPlot("csv"))
        fileMenu.addAction(expCsvAct)

        toolsMenu = mb.addMenu("&Tools")
        calcAct = QAction("Signal Calculator", self)
        calcAct.triggered.connect(self.openCalculatorDialog)
        toolsMenu.addAction(calcAct)

        tb = QToolBar("Plot Controls", self)
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addWidget(iconButtons.iconButton(
            "folder-open", "Open a simulation results file (Ctrl+O)", self.openDataFileDialog))
        exportMenu = QMenu(self)
        for action in (expPngAct, expSvgAct, expCsvAct):
            exportMenu.addAction(action)
        tb.addWidget(iconButtons.iconButton(
            "image-down", "Export the plot as a picture or its data as a table",
            menu=exportMenu))
        tb.addSeparator()

        # two choices: one button, down for a plot to each signal
        self.modeCombo = QComboBox(self)
        self.modeCombo.addItems(["Combined Plot", "Stacked Subplots"])
        self.modeCombo.hide()
        self.modeCombo.currentIndexChanged.connect(lambda _: self._replotActiveTab())
        self.stackButton = iconButtons.iconButton(
            "rows-3", "Give each signal a plot of its own, stacked, instead of one plot for all",
            lambda on: self.modeCombo.setCurrentIndex(1 if on else 0), checkable=True)
        self.modeCombo.currentIndexChanged.connect(
            lambda index: self.stackButton.setChecked(index == 1))
        tb.addWidget(self.stackButton)

        # the switches themselves; the toolbar shows them as icons and a menu
        self.logXCheck = QCheckBox("Log X", self)
        self.logYCheck = QCheckBox("Log Y", self)
        self.gridCheck = QCheckBox("Grid", self)
        self.gridCheck.setChecked(True)
        self.cursorsCheck = QCheckBox("Cursors", self)
        self.darkCheck = QCheckBox("Dark Theme", self)
        # dark plots unless the application was put on a light theme
        self.darkCheck.setChecked(self.palette().window().color().lightness() < 128)
        for chk in (self.logXCheck, self.logYCheck, self.gridCheck, self.cursorsCheck,
                    self.darkCheck):
            chk.hide()

        axesMenu = QMenu(self)
        for chk, label in ((self.logXCheck, "Logarithmic X axis"),
                           (self.logYCheck, "Logarithmic Y axis"), (self.gridCheck, "Grid")):
            chk.toggled.connect(lambda _: self._replotActiveTab())
            action = axesMenu.addAction(label)
            action.setCheckable(True)
            action.setChecked(chk.isChecked())
            action.toggled.connect(chk.setChecked)
            chk.toggled.connect(action.setChecked)
        tb.addWidget(iconButtons.iconButton(
            "settings-2", "Axes: logarithmic scales and the grid", menu=axesMenu))

        self.cursorsCheck.toggled.connect(self._toggleCursors)
        self.cursorButton = iconButtons.iconButton(
            "crosshair", "Cursors: two markers to read values and differences",
            self.cursorsCheck.setChecked, checkable=True)
        self.cursorsCheck.toggled.connect(self.cursorButton.setChecked)
        tb.addWidget(self.cursorButton)
        self.darkCheck.toggled.connect(self._toggleTheme)
        # the plots follow Options > Theme; no second switch here

        tb.addWidget(iconButtons.iconButton(
            "maximize", "Fit the plot to its data", self._autoFitActiveTab))

    def setEmbedded(self, embedded: bool) -> None:
        """Shown as a pane of another window: its menu bar would be a second
        one inside that window, and everything in it is on the toolbar."""
        self.menuBar().setVisible(not embedded)

    def setDataset(self, dataset: SimulationDataset,
                   initialExpressions: list[str] | None = None) -> None:
        """Show a result: it goes to the tab for its kind of analysis, and
        that tab comes to the front. The other tabs keep what they had."""
        self._useDataset(dataset)
        title = self.kindOf(dataset)
        # an operating point that was solved for beats the first sample of a sweep
        solved = title == "Op Point"
        # noise and harmonic amplitudes are not voltages a node sits at
        if (dataset.dcOpVoltages or dataset.dcOpCurrents) and (solved or not self._opSolved) \
                and title not in ("Noise", "Spectrum"):
            self._fillOpPoint(dataset)
            self._opSolved = solved
        if solved:
            self.tabs.setCurrentWidget(self.opTable)
            return
        exprs = list(initialExpressions or [])
        if title == "S-Params":
            ports = sorted(sParameters(dataset.runs[0]))
            names = {(int(a), int(b)): name for name in dataset.runs[0].vectors
                     for a, b in re.findall(r"^s_(\d+)_(\d+)$", name.lower())}
            exprs = exprs or [names[key] for key in ports]
            smith = self.fixedTabs["Smith"]
            smith.dataset = smith.source = dataset
            smith._activeExpressions = [names[key] for key in ports if key[0] == key[1]] + [
                name for name in dataset.runs[0].vectors if name.lower() == "sopt"]
            self._draw(smith)
        if title == "Noise":
            if len(dataset.runs[0].x) <= 1:
                return  # the totals; the Summary works them out from the densities
            exprs = [name for name in dataset.runs[0].vectors
                     if "onoise_spectrum" in name.lower() or "inoise_spectrum" in name.lower()]
        if title == "Bode" and _named(dataset.runs[0], "loopgain") is not None:
            exprs = [name for name in dataset.runs[0].vectors if name.lower() == "loopgain"]
        if not exprs:
            # voltages first: a current on the same axis flattens them
            exprs = defaultSignals(dataset)
        for ex in exprs:
            if not self.signalList.findItems(ex, Qt.MatchFlag.MatchExactly):
                self.signalList.addItem(ex)
        if not exprs:
            return
        if title == "Spectrum":
            self._harmonicsShown = True
        # harmonics the simulator solved for are not replaced by a transform
        if title == "Waves" and not getattr(self, "_harmonicsShown", False):
            spectrum = self.fixedTabs["Spectrum"]
            spectrum.dataset = spectrumDataset(dataset, exprs)
            spectrum.source = dataset
            spectrum._activeExpressions = list(exprs)
            self._draw(spectrum)
        tab = self.fixedTabs[title]
        tab.dataset = tab.source = dataset
        tab._activeExpressions = list(exprs)
        self._draw(tab)  # the tab appears once it has something in it
        self._summarize(title, dataset, list(exprs))
        self.tabs.setCurrentWidget(tab)

    def beginResults(self) -> None:
        """A new simulation is about to deliver its results."""
        self._opSolved = False
        self._harmonicsShown = False
        self._summary.clear()
        self.setSummary("", [])
        self.cornerTable.setRowCount(0)
        self.monteCarloTable.setRowCount(0)

    def _useDataset(self, dataset: SimulationDataset) -> None:
        """Make a result the one the signal list and the calculator work on."""
        self.dataset = dataset
        # the name of the results file, not the folders it is in
        name = Path(str(dataset.title or "").strip()).name
        self.setWindowTitle("RevoEDA — Waveform Viewer" + (f" — {name}" if name else ""))
        self.signalList.clear()
        for sig in dataset.signalNames():
            self.signalList.addItem(sig)

    def _onTabChanged(self, index: int) -> None:
        """The signals and the calculator follow the tab in front."""
        source = getattr(self.tabs.widget(index), "source", None)
        if source is not None and source is not self.dataset and source.runs:
            self._useDataset(source)

    def _draw(self, tab: _PlotTab) -> None:
        tab.stackedMode = self.modeCombo.currentIndex() == 1
        tab.cursorsVisible = self.cursorsCheck.isChecked()
        tab.plotExpressions(
            tab._activeExpressions,
            logX=self.logXCheck.isChecked(),
            logY=self.logYCheck.isChecked(),
            showGrid=self.gridCheck.isChecked(),
        )
        if not tab.curves and getattr(tab, "hint", ""):
            tab.readout.setText(tab.hint)
            tab.readout.setVisible(True)
        if hasattr(self, "opTable"):
            self._showFilledTabs()

    def _onAddExprClicked(self) -> None:
        expr = self.exprInput.text().strip()
        if not expr:
            return
        self.exprInput.clear()
        self.addCustomExpression(expr)

    def addCustomExpression(self, expr: str) -> None:
        if not self.signalList.findItems(expr, Qt.MatchFlag.MatchExactly):
            self.signalList.addItem(expr)
        self.plotExpressionsInTab([expr], title=expr, newTab=False, append=True)

    def plotSelectedSignals(self, newTab: bool = False) -> None:
        selected = [it.text() for it in self.signalList.selectedItems()]
        if not selected:
            return
        self.plotExpressionsInTab(selected, title=", ".join(selected[:2]), newTab=newTab)

    def plotExpressionsInTab(self, expressions: list[str], title: str = "Plot",
                             newTab: bool = False, append: bool = False) -> None:
        """Plot expressions of the loaded result: in a tab of their own, or
        in the tab in front when it shows this result, else in the fixed
        tab for this kind of result."""
        home = self.fixedTabs.get(self.kindOf(self.dataset))
        tab = None if newTab else self.currentPlotTab()
        if tab is not None and tab.dataset is not self.dataset:
            tab = home if home is not None and home.dataset is self.dataset else None
        if tab is None and not newTab and home is not None:
            tab = home
            tab.dataset = self.dataset
            tab._activeExpressions = []
        if tab is None:
            tab = _PlotTab(
                self.dataset,
                darkTheme=self.darkCheck.isChecked(),
                stackedMode=(self.modeCombo.currentIndex() == 1),
                parent=self,
                kind=home.kind if home is not None else "sweep",
            )
            tab._activeExpressions = list(expressions)
            self.tabs.addTab(tab, title[:28])
        else:
            existing = getattr(tab, "_activeExpressions", [])
            tab._activeExpressions = (
                existing + [e for e in expressions if e not in existing]
                if append
                else list(expressions)
            )
            if tab not in self.fixedTabs.values():
                self.tabs.setTabText(self.tabs.indexOf(tab), title[:28])
        self.tabs.setCurrentWidget(tab)
        self._draw(tab)
        if tab is self.fixedTabs.get("Waves"):
            spectrum = self.fixedTabs["Spectrum"]
            spectrum.dataset = spectrumDataset(self.dataset, tab._activeExpressions)
            spectrum.source = self.dataset
            spectrum._activeExpressions = list(tab._activeExpressions)
            self._draw(spectrum)

    def currentPlotTab(self) -> _PlotTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, _PlotTab) else None

    def _replotActiveTab(self) -> None:
        tab = self.currentPlotTab()
        if tab is None:
            return
        if getattr(tab, "_activeExpressions", []):
            self._draw(tab)

    def _toggleCursors(self, checked: bool) -> None:
        tab = self.currentPlotTab()
        if tab is not None:
            tab.setCursorsVisible(checked)

    def _toggleTheme(self, dark: bool) -> None:
        self.darkTheme = dark
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, _PlotTab):
                w.applyTheme(dark)
        self._replotActiveTab()

    def _autoFitActiveTab(self) -> None:
        tab = self.currentPlotTab()
        if tab and tab.primaryPlot:
            tab.primaryPlot.enableAutoRange()

    def _closeTab(self, idx: int) -> None:
        w = self.tabs.widget(idx)
        if (w in (self.opTable, self.summaryTable, self.cornerTable, self.monteCarloTable)
                or w in self.fixedTabs.values()):
            return
        self.tabs.removeTab(idx)
        if w is not None:
            w.deleteLater()

    def openDataFileDialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Simulation Output",
            str(Path.cwd()),
            "Simulation Files (*.raw *.prn *.FD.prn *.csv *.txt);;All Files (*)",
        )
        if not path:
            return
        try:
            results = loadSimulationResults(path)
        except Exception as exc:
            QMessageBox.critical(self, "Load Error", f"Could not read {path}:\n{exc}")
            return
        self.beginResults()
        for ds in reversed(results):  # the file's first analysis ends up in front
            self.setDataset(ds)

    def openCalculatorDialog(self) -> None:
        """The calculator is the strip along the bottom: go to it."""
        self.calcEdit.setFocus()
        self.calcEdit.selectAll()

    def exportCurrentPlot(self, fmt: str) -> None:
        tab = self.currentPlotTab()
        if tab is None:
            return
        extMap = {
            "png": "PNG Image (*.png)",
            "svg": "SVG Vector (*.svg)",
            "csv": "CSV Table (*.csv)",
        }
        outPath, _ = QFileDialog.getSaveFileName(
            self, f"Export {fmt.upper()}", f"waveform.{fmt}", extMap[fmt]
        )
        if not outPath:
            return
        try:
            if fmt == "png":
                exporter = pg.exporters.ImageExporter(tab.graphicsWidget.scene())
                exporter.export(outPath)
            elif fmt == "svg":
                exporter = pg.exporters.SVGExporter(tab.graphicsWidget.scene())
                exporter.export(outPath)
            elif fmt == "csv" and self.dataset.primaryRun is not None:
                self.dataset.primaryRun.toPolars().write_csv(outPath)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", f"Export failed:\n{exc}")


# ---------------------------------------------------------------------------
# Schematic DC Operating-Point Back-Annotation
# ---------------------------------------------------------------------------


def clearSchematicAnnotations(schematicEditorWindow) -> int:
    """Remove non-persistent DC annotation overlays from a schematic scene."""
    if schematicEditorWindow is None or not hasattr(schematicEditorWindow, "centralW"):
        return 0
    scene = schematicEditorWindow.centralW.scene
    existing = getattr(scene, "_dcAnnotationItems", None) or []
    removed = 0
    for item in list(existing):
        if item.scene() is scene:
            scene.removeItem(item)
            removed += 1
    scene._dcAnnotationItems = []
    return removed


def dimSchematicAnnotations(schematicEditorWindow) -> int:
    """Gray the figures on a drawing that was edited after they were solved,
    so an old figure is not read as the present one."""
    if schematicEditorWindow is None or not hasattr(schematicEditorWindow, "centralW"):
        return 0
    scene = schematicEditorWindow.centralW.scene
    items = [item for item in getattr(scene, "_dcAnnotationItems", None) or []
             if item.scene() is scene]
    for item in items:
        item.setOpacity(STALE_OPACITY)
        item.setToolTip("From before the last edit. Run again to bring it up to date.")
    scene._dcAnnotationsStale = bool(items)
    return len(items)


STALE_OPACITY = 0.3


def _clearOf(taken: list[QRectF], anchor: QPointF, size: QRectF) -> QPointF:
    """Where a label of ``size`` goes near ``anchor`` without covering one
    already placed: beside the anchor first, then further out."""
    w, h = size.width() + 6.0, size.height() + 3.0
    for ring in range(4):
        reach = ring * (h + 2.0)
        for dx, dy in ((4.0, -h - 4.0 - reach), (4.0, 4.0 + reach),
                       (-w - 4.0, -h - 4.0 - reach), (-w - 4.0, 4.0 + reach)):
            spot = QRectF(anchor.x() + dx, anchor.y() + dy, w, h)
            if not any(spot.intersects(other) for other in taken):
                taken.append(spot)
                return spot.topLeft()
    spot = QRectF(anchor.x() + 4.0, anchor.y() - h - 4.0, w, h)
    taken.append(spot)
    return spot.topLeft()


REGION_COLORS = {"SAT": "#4ade80", "LIN": "#fbbf24", "SUB": "#94a3b8", "OFF": "#94a3b8"}


def deviceRegion(values: dict[str, float]) -> str:
    """Where a transistor sits at its operating point: OFF, SUB (below
    threshold), LIN (triode) or SAT. Empty when the simulator did not give
    the threshold and saturation voltages it takes to tell."""
    needed = ("vgs", "vds", "vth", "vdsat")
    if any(name not in values for name in needed):
        return ""
    # a p-channel device has its drain below its source; models differ on
    # whether they give its threshold a sign, so the sign is not relied on
    pChannel = values["vds"] < -1e-9 or (abs(values["vds"]) <= 1e-9 and values["vth"] < 0)
    drive = (-values["vgs"] if pChannel else values["vgs"]) - abs(values["vth"])
    if drive < -0.06:
        return "OFF"
    if drive < 0.02:
        return "SUB"
    return "SAT" if abs(values["vds"]) >= 0.92 * abs(values["vdsat"]) else "LIN"


def _devicePath(path: str) -> list[str]:
    parts = path.split(".")
    if len(parts) > 1 and parts[0] in ("m", "x", "n"):
        parts = parts[1:]  # a letter some simulators put before the path
    return parts


def deviceOfInstance(instanceName: str, devices: dict[str, dict[str, float]],
                     inside: tuple[str, ...] = ()):
    """The solved values of the transistor a schematic instance netlists as,
    or None. The simulator names it by the instance, with the letter the
    netlist puts in front and the kit's inner device behind. ``inside`` is
    the block the schematic is drawn for, as ``blocksHolding`` gives it; the
    bench's own schematic is inside nothing."""
    wanted = instanceName.lower()
    depth = len(inside)
    for path, values in devices.items():
        parts = _devicePath(path)
        if tuple(parts[:depth]) != inside or not 1 <= len(parts) - depth <= 2:
            continue
        if parts[depth] in (wanted, "x" + wanted, "m" + wanted):
            return values
    return None


def blocksHolding(instanceNames, devices: dict[str, dict[str, float]]) -> list[tuple[str, ...]]:
    """The blocks of the simulated circuit whose transistors are the ones a
    schematic draws: () for the bench's own schematic, ("x1", "x3") for a
    cell placed as X3 inside X1. In name order; a cell placed many times
    gives one entry for each place."""
    wanted = {name.lower() for name in instanceNames}
    found: dict[tuple[str, ...], set[str]] = {}
    strangers: set[tuple[str, ...]] = set()  # blocks with a transistor the schematic lacks
    for path in devices:
        parts = _devicePath(path)
        for depth in range(len(parts)):
            if not 1 <= len(parts) - depth <= 2:
                continue
            name = parts[depth]
            plain = next((form for form in (name, name[1:] if name[:1] in ("x", "m") else "")
                          if form in wanted), None)
            if plain is None:
                strangers.add(tuple(parts[:depth]))
            else:
                found.setdefault(tuple(parts[:depth]), set()).add(plain)
    most = max((len(names) for block, names in found.items() if block not in strangers),
               default=0)
    return sorted(block for block, names in found.items()
                  if block not in strangers and len(names) == most)


def backAnnotateSchematic(schematicEditorWindow,
                          dcVoltages: dict[str, float],
                          devices: dict[str, dict[str, float]] | None = None,
                          inside: tuple[str, ...] = ()) -> int:
    """Overlay the solved DC point on a schematic: the voltage of each net,
    and beside each transistor its region and drain current. ``inside``
    names the block a cell's schematic stands for in the simulated circuit;
    its nets are then that block's own."""
    if schematicEditorWindow is None or not dcVoltages:
        return 0
    if inside:
        lead = ".".join(inside) + "."
        dcVoltages = {name[len(lead):]: value for name, value in dcVoltages.items()
                      if name.lower().startswith(lead)}
    clearSchematicAnnotations(schematicEditorWindow)
    scene = schematicEditorWindow.centralW.scene
    scene._dcAnnotationsStale = False
    taken: list[QRectF] = []

    normVoltages: dict[str, float] = {}
    for k, v in dcVoltages.items():
        canon = _canonicalNetName(k)
        normVoltages[canon] = float(v)
        normVoltages[canon.lower()] = float(v)

    connRes = scene.connectivity
    wires = scene._connectivitySegById

    # the longest wire of each net carries the net's one label
    bestSegForNet: dict[str, tuple[float, tuple[float, float]]] = {}
    for segId, (netName, _strength) in connRes.segName.items():
        wire = wires.get(segId)
        if not netName or wire is None:
            continue
        box = wire.sceneBoundingRect()
        length = math.hypot(box.width(), box.height())
        mid = (box.center().x(), box.center().y())
        prev = bestSegForNet.get(netName)
        if prev is None or length > prev[0]:
            bestSegForNet[netName] = (length, mid)

    placedItems: list[QGraphicsItemGroup] = []
    font = QFont("Monospace", 10)
    font.setBold(True)

    for netName, (_length, (mx, my)) in bestSegForNet.items():
        val = normVoltages.get(netName)
        if val is None:
            val = normVoltages.get(netName.lower())
        if val is None:
            continue
        try:
            txt = Quantity(val, "V").render(prec=3)
        except Exception:
            txt = f"{val:.3g} V"

        group = QGraphicsItemGroup()
        label = QGraphicsSimpleTextItem(f"{netName}: {txt}")
        label.setFont(font)
        label.setBrush(QBrush(QColor("#fef08a")))
        br = label.boundingRect()

        bg = QGraphicsRectItem(
            br.adjusted(-3.0, -1.5, 3.0, 1.5)
        )
        bg.setBrush(QBrush(QColor(15, 23, 42, 215)))
        bg.setPen(QPen(QColor("#38bdf8"), 0.8))

        group.addToGroup(bg)
        group.addToGroup(label)
        group.setPos(_clearOf(taken, QPointF(mx, my), br) + QPointF(3.0, 1.5))
        group.setZValue(950.0)
        scene.addItem(group)
        placedItems.append(group)

    for item in scene.items() if devices else ():
        if not isinstance(item, shp.schematicSymbol):
            continue
        values = deviceOfInstance(item.instanceName, devices, inside)
        if values is None or "id" not in values:
            continue
        region = deviceRegion(values)
        try:
            current = Quantity(abs(values["id"]), "A").render(prec=3)
        except Exception:
            current = f"{abs(values['id']):.3g} A"
        group = QGraphicsItemGroup()
        label = QGraphicsSimpleTextItem(f"{region} {current}".strip())
        label.setFont(font)
        label.setBrush(QBrush(QColor(REGION_COLORS.get(region, "#e2e8f0"))))
        br = label.boundingRect()
        bg = QGraphicsRectItem(br.adjusted(-3.0, -1.5, 3.0, 1.5))
        bg.setBrush(QBrush(QColor(15, 23, 42, 215)))
        bg.setPen(QPen(QColor(REGION_COLORS.get(region, "#64748b")), 0.8))
        group.addToGroup(bg)
        group.addToGroup(label)
        box = item.sceneBoundingRect()
        group.setPos(_clearOf(taken, QPointF(box.right(), box.center().y()), br)
                     + QPointF(3.0, 1.5))
        group.setZValue(950.0)
        group.setToolTip("  ".join(f"{name}={value:.4g}" for name, value in sorted(values.items())))
        scene.addItem(group)
        placedItems.append(group)

    scene._dcAnnotationItems = placedItems
    return len(placedItems)


# ---------------------------------------------------------------------------
# Menu Callbacks
# ---------------------------------------------------------------------------


def openStandalonePlotter(mainWindow) -> WaveformPlotWindow:
    """The waveform window for results files, from ``MainWindow -> Tools``:
    one window, shown again when it is already open."""
    import shiboken6

    kept = [w for w in getattr(mainWindow, "_plotWindows", []) if shiboken6.isValid(w)]
    win = kept[-1] if kept else WaveformPlotWindow(parent=None)
    mainWindow._plotWindows = kept if kept else [win]
    host = getattr(mainWindow, "registerWorkspaceWindow", None)
    if callable(host):
        host(win)
    else:
        win.show()
        win.raise_()
    return win


def plotResults(simWindow) -> WaveformPlotWindow | None:
    """Plot the active dataset or output expressions from ``SimMainWindow``."""
    if hasattr(simWindow, "plotLastResults"):
        return simWindow.plotLastResults()
    if hasattr(simWindow, "openWaveformPlotter"):
        return simWindow.openWaveformPlotter()
    return None


def backAnnotate(simWindow) -> int:
    """Back-annotate solved DC operating point voltages onto the schematic."""
    if hasattr(simWindow, "backAnnotateToSchematic"):
        return simWindow.backAnnotateToSchematic()
    return 0


def clearAnnotations(simWindow) -> int:
    """Clear DC operating point annotations from the linked schematic."""
    if hasattr(simWindow, "clearSchematicBackAnnotations"):
        return simWindow.clearSchematicBackAnnotations()
    return 0
