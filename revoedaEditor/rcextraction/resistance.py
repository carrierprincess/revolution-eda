# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Resistance of one piece of wiring between the places current enters it.

``sheetNetwork`` lays a rectangular mesh over a Manhattan polygon, treats it as
a sheet of uniform resistance per square and reduces the mesh exactly to
resistors between its terminals (Kron reduction). A straight wire comes out as
``sheet * length / width``; bends and width changes get the resistance the
mesh resolves.
"""

from __future__ import annotations

import math

import gdstk
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

MAX_NODES = 400_000
_LARGE = 1e9  # ohms; weaker couplings are dropped


def _grid(values: list, step: float) -> np.ndarray:
    """Sorted grid lines through ``values`` with no interval longer than ``step``."""
    lines = sorted(set(round(float(v), 3) for v in values))
    out = [lines[0]]
    for a, b in zip(lines, lines[1:]):
        pieces = max(1, math.ceil((b - a) / step - 1e-9))
        out.extend(a + (b - a) * k / pieces for k in range(1, pieces + 1))
    return np.array(out)


def _mesh(points, boxes, step):
    xs0 = [p[0] for p in points]
    ys0 = [p[1] for p in points]
    lowX, highX, lowY, highY = min(xs0), max(xs0), min(ys0), max(ys0)
    for x0, y0, x1, y1 in boxes:
        xs0 += [min(max(x0, lowX), highX), min(max(x1, lowX), highX)]
        ys0 += [min(max(y0, lowY), highY), min(max(y1, lowY), highY)]
    return _grid(xs0, step), _grid(ys0, step)


def sheetNetwork(points, terminals: list, sheet: float, maxNodes: int = MAX_NODES):
    """Resistors between the terminals of one polygon of sheet resistance ``sheet``.

    ``points``: polygon corners in nanometers. ``terminals``: boxes
    ``(x0, y0, x1, y1)``; everything a box covers is held at one potential, and
    a box of zero size is a point. Returns ``(resistors, shorted)``:
    ``(i, j, ohms)`` between terminal indexes, and pairs of terminals that
    overlap and are therefore the same node.
    """
    if len(terminals) < 2 or sheet <= 0:
        return [], []
    points = [(float(x), float(y)) for x, y in points]
    xsAll = sorted({round(x, 3) for x, _y in points})
    ysAll = sorted({round(y, 3) for _x, y in points})
    gaps = [b - a for a, b in zip(xsAll, xsAll[1:])] + [b - a for a, b in zip(ysAll, ysAll[1:])]
    step = max(min(gaps) / 4.0, 1.0)
    while True:
        xs, ys = _mesh(points, terminals, step)
        if len(xs) * len(ys) <= maxNodes:
            break
        step *= 1.5
    nx, ny = len(xs) - 1, len(ys) - 1
    dx, dy = np.diff(xs), np.diff(ys)
    centers = [((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)
               for i in range(nx) for j in range(ny)]
    inside = np.array(gdstk.inside(centers, [gdstk.Polygon(points)]),
                      dtype=bool).reshape(nx, ny) if centers else np.zeros((nx, ny), bool)

    def vertex(i, j):
        return i * (ny + 1) + j

    edges = []  # (vertex, vertex, siemens)
    for i in range(nx):  # edges along x
        for j in range(ny + 1):
            width = (dy[j - 1] / 2 if j > 0 and inside[i, j - 1] else 0.0) + \
                    (dy[j] / 2 if j < ny and inside[i, j] else 0.0)
            if width > 0:
                edges.append((vertex(i, j), vertex(i + 1, j), width / (sheet * dx[i])))
    for i in range(nx + 1):  # edges along y
        for j in range(ny):
            width = (dx[i - 1] / 2 if i > 0 and inside[i - 1, j] else 0.0) + \
                    (dx[i] / 2 if i < nx and inside[i, j] else 0.0)
            if width > 0:
                edges.append((vertex(i, j), vertex(i, j + 1), width / (sheet * dy[j])))
    if not edges:
        return [], []
    active = sorted({v for a, b, _g in edges for v in (a, b)})
    activeSet = set(active)

    parent = {v: v for v in active}

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    # a terminal holds every mesh vertex it covers at one potential
    heads = []
    for index, (x0, y0, x1, y1) in enumerate(terminals):
        ii = [i for i in range(nx + 1) if x0 - 1e-6 <= xs[i] <= x1 + 1e-6]
        jj = [j for j in range(ny + 1) if y0 - 1e-6 <= ys[j] <= y1 + 1e-6]
        covered = [vertex(i, j) for i in ii for j in jj if vertex(i, j) in activeSet]
        if not covered:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            covered = [min(active, key=lambda v: (xs[v // (ny + 1)] - cx) ** 2
                           + (ys[v % (ny + 1)] - cy) ** 2)]
        head = covered[0]
        for v in covered:
            parent[find(v)] = find(head)
        heads.append(head)
    groups: dict = {}  # mesh node -> the terminals that share it
    for index, head in enumerate(heads):
        groups.setdefault(find(head), []).append(index)
    shorted = [(members[0], other) for members in groups.values() for other in members[1:]]
    terminalRoots = list(groups)

    # keep only the part of the mesh that reaches a terminal
    reach = {v: v for v in {find(v) for v in active}}

    def top(v):
        while reach[v] != v:
            reach[v] = reach[reach[v]]
            v = reach[v]
        return v

    for a, b, _g in edges:
        ra, rb = top(find(a)), top(find(b))
        if ra != rb:
            reach[ra] = rb
    live = {top(r) for r in terminalRoots}
    nodes = sorted({find(v) for v in active if top(find(v)) in live})
    order = terminalRoots + [v for v in nodes if v not in groups]
    position = {v: k for k, v in enumerate(order)}
    size, count = len(order), len(terminalRoots)
    rows, cols, values = [], [], []
    for a, b, g in edges:
        ra, rb = find(a), find(b)
        if ra == rb or ra not in position or rb not in position:
            continue
        pa, pb = position[ra], position[rb]
        rows += [pa, pb, pa, pb]
        cols += [pa, pb, pb, pa]
        values += [g, g, -g, -g]
    matrix = coo_matrix((values, (rows, cols)), shape=(size, size)).tocsc()
    reduced = matrix[:count, :count].toarray()
    if size > count:
        cross = matrix[count:, :count]
        solved = splu(matrix[count:, count:]).solve(cross.toarray())
        reduced = reduced - cross.T @ solved
    resistors = []
    for a in range(count):
        for b in range(a + 1, count):
            g = -reduced[a, b]
            if g > 1.0 / _LARGE:
                resistors.append((groups[terminalRoots[a]][0], groups[terminalRoots[b]][0], 1.0 / g))
    return resistors, shorted
