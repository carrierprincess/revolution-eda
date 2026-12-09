# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Design rule checking on flattened layout geometry.

The engine works on merged polygons per layer, in integer nanometers, and
knows a small set of measurements: width, spacing, separation between two
layers, enclosure, end-cap enclosure, area, enclosed area, exact size, and "nothing may be here".
A PDK describes its rules in a JSON table (see ``loadRuleTable``); nothing in
this module is specific to one process.

Distances are Euclidean between facing edges, the way sign-off decks measure
them, so a corner-to-corner gap is measured along the diagonal.
"""

from __future__ import annotations

import bisect
import json
from dataclasses import dataclass, field
from pathlib import Path

import gdstk
import numpy as np

_PRECISION = 1e-3  # boolean grid, in nanometers
_EPS = 1e-9


# --------------------------------------------------------------------------
# regions
# --------------------------------------------------------------------------

def _whole(polys: list) -> list:
    """Polygons with every touching pair joined.

    One union pass can hand back pieces that still share an edge, and a piece
    left apart looks like a small island to an area rule and like a neighbor to
    a spacing rule. Union again until the count stops falling."""
    while len(polys) > 1:
        again = gdstk.boolean(polys, [], "or", precision=_PRECISION)
        if len(again) >= len(polys):
            break
        polys = again
    return polys


class Region:
    """Merged polygons of one layer, coordinates in nanometers."""

    __slots__ = ("polys", "_edges", "_boxes", "_flat", "_rects", "_ring", "_pairCache")

    def __init__(self, polys=None, merged: bool = False):
        polys = list(polys or [])
        if polys and not merged:
            polys = _whole(gdstk.boolean(polys, [], "or", precision=_PRECISION))
        self.polys = _clean(polys)
        self._edges = None
        self._boxes = None
        self._flat = None
        self._rects = None
        self._ring = None
        self._pairCache = None

    @classmethod
    def _of(cls, polys: list) -> "Region":
        """A region of polygons taken unchanged from another region."""
        new = cls.__new__(cls)
        new.polys = polys
        new._edges = new._boxes = new._flat = new._rects = new._ring = new._pairCache = None
        return new

    def _rings(self) -> tuple:
        """Outline edges as boxes, the polygon each edge belongs to, and a mask of
        the polygons drawn only with horizontal and vertical edges on whole nanometers."""
        if self._ring is None:
            pts, starts, counts = self._points()
            after = np.arange(len(pts)) + 1
            after[starts + counts - 1] = starts
            nxt = pts[after]
            straight = ((pts[:, 0] == nxt[:, 0]) | (pts[:, 1] == nxt[:, 1])) \
                & (np.rint(pts) == pts).all(axis=1)
            plain = np.logical_and.reduceat(straight, starts) if len(starts) \
                else np.zeros(0, dtype=bool)
            self._ring = (np.hstack([np.minimum(pts, nxt), np.maximum(pts, nxt)]),
                          np.repeat(np.arange(len(starts)), counts), plain)
        return self._ring

    def _points(self) -> tuple:
        """Every vertex in one array, with each polygon's first row and length."""
        if self._flat is None:
            self._flat = _flatten(self.polys)
        return self._flat

    def _rectMask(self) -> np.ndarray:
        """True for each polygon that is an axis-aligned rectangle."""
        if self._rects is None:
            pts, starts, counts = self._points()
            mask = counts == 4
            if mask.any():
                quad = pts[(starts[mask][:, None] + np.arange(4)[None, :]).ravel()].reshape(-1, 4, 2)
                ordered = np.sort(quad, axis=1)
                distinct = 1 + (ordered[:, 1:, :] != ordered[:, :-1, :]).sum(axis=1)
                mask[mask] = (distinct[:, 0] == 2) & (distinct[:, 1] == 2)
            self._rects = mask
        return self._rects

    def __bool__(self) -> bool:
        return bool(self.polys)

    def __len__(self) -> int:
        return len(self.polys)

    # boolean operations ----------------------------------------------------
    def _bool(self, other: "Region", op: str) -> "Region":
        if not self.polys:
            return Region(other.polys if op in ("or", "xor") else [], merged=True)
        if not other.polys:
            return Region(self.polys if op != "and" else [], merged=True)
        return Region(_whole(gdstk.boolean(self.polys, other.polys, op,
                                           precision=_PRECISION)), merged=True)

    def __and__(self, other): return self._bool(other, "and")
    def __or__(self, other): return self._bool(other, "or")
    def __sub__(self, other): return self._bool(other, "not")

    def sized(self, amount: float, join: str = "miter") -> "Region":
        """Grown (or, with a negative amount, shrunk) by ``amount`` nanometers."""
        if not self.polys or amount == 0:
            return Region(self.polys, merged=True)
        return Region(_whole(gdstk.offset(self.polys, amount, join=join, tolerance=4,
                                          precision=_PRECISION, use_union=True)), merged=True)

    # per-polygon selection ---------------------------------------------------
    def boxes(self) -> np.ndarray:
        if self._boxes is None:
            pts, starts, _counts = self._points()
            if len(starts):
                self._boxes = np.hstack([np.minimum.reduceat(pts, starts, axis=0),
                                         np.maximum.reduceat(pts, starts, axis=0)])
            else:
                self._boxes = np.zeros((0, 4))
        return self._boxes

    def _select(self, other: "Region", test, keep: bool) -> "Region":
        """Polygons for which ``test(polygon, nearby polygons of other)`` equals ``keep``."""
        if not self.polys:
            return Region()
        if test not in (_overlaps, _touches, _inside):
            out = []
            ob = other.boxes()
            for poly, box in zip(self.polys, self.boxes()):
                if len(ob):
                    hit = np.nonzero((ob[:, 0] <= box[2] + 1) & (ob[:, 2] >= box[0] - 1)
                                     & (ob[:, 1] <= box[3] + 1) & (ob[:, 3] >= box[1] - 1))[0]
                    near = [other.polys[i] for i in hit]
                else:
                    near = []
                if test(poly, near) == keep:
                    out.append(poly)
            return Region._of(out)
        # All three tests are false with nothing nearby. Rectangle against
        # rectangle is settled by comparing boxes; only what that leaves
        # undecided goes through polygon clipping, one polygon at a time.
        result = np.zeros(len(self.polys), dtype=bool)
        if other.polys:
            mine, theirs = self.boxes(), other.boxes()
            ii, jj = _boxPairs(mine, theirs, pad=1.0)
            both = self._rectMask()[ii] & other._rectMask()[jj]
            a, b = mine[ii], theirs[jj]
            if test is _overlaps:
                sure = both & (b[:, 0] < a[:, 2]) & (b[:, 2] > a[:, 0]) \
                    & (b[:, 1] < a[:, 3]) & (b[:, 3] > a[:, 1])
            elif test is _touches:
                sure = both & (b[:, 0] <= a[:, 2]) & (b[:, 2] >= a[:, 0]) \
                    & (b[:, 1] <= a[:, 3]) & (b[:, 3] >= a[:, 1])
            else:
                sure = both & (b[:, 0] <= a[:, 0]) & (b[:, 2] >= a[:, 2]) \
                    & (b[:, 1] <= a[:, 1]) & (b[:, 3] >= a[:, 3])
            result[ii[sure]] = True
            # a rectangle with only rectangles nearby is settled either way,
            # except for lying inside several of them taken together
            open_ = np.zeros(len(self.polys), dtype=bool)
            if test is _inside:
                open_[ii] = True
            else:
                open_[ii[~both]] = True
            open_ &= ~result
            if open_.any() and test is not _touches:
                self._settleRectangles(other, ii, jj, result, open_, test is _inside)
            if open_.any():
                first = np.searchsorted(ii, np.arange(len(self.polys) + 1))
                theirPolys = other.polys
                for n in np.nonzero(open_)[0].tolist():
                    near = [theirPolys[j] for j in jj[first[n]:first[n + 1]].tolist()]
                    result[n] = test(self.polys[n], near)
        return Region._of([p for p, hit in zip(self.polys, result.tolist()) if hit == keep])

    def _settleRectangles(self, other, ii, jj, result, open_, inside: bool) -> None:
        """Decide sharing area with, or lying inside, ``other`` for the open rectangles.

        ``ii, jj`` are the nearby pairs. A rectangle is settled here when every
        polygon of ``other`` that its box shares area with has only horizontal
        and vertical edges; ``result`` and ``open_`` are updated in place.
        """
        rects = np.nonzero(open_ & self._rectMask())[0]
        if not len(rects):
            return
        mine, theirs = self.boxes(), other.boxes()
        slot = np.full(len(self.polys), -1, dtype=np.int64)
        slot[rects] = np.arange(len(rects))
        a, b = mine[ii], theirs[jj]
        idx = np.nonzero((slot[ii] >= 0) & (b[:, 0] < a[:, 2]) & (b[:, 2] > a[:, 0])
                         & (b[:, 1] < a[:, 3]) & (b[:, 3] > a[:, 1]))[0]
        ri, oj = slot[ii[idx]], jj[idx]
        boxes = mine[rects]
        unsure = np.zeros(len(rects), dtype=bool)
        if not inside:
            verdict = _rectShares(boxes, ri, oj, other)
            yes = np.zeros(len(rects), dtype=bool)
            yes[ri[verdict == 1]] = True
            unsure[ri[verdict < 0]] = True
        else:
            # Inside means no boundary of ``other`` runs through the rectangle
            # and a point of the rectangle lies in ``other``.
            unsure[ri[~other._rings()[2][oj]]] = True
            e = other.edges()
            edgeBoxes = np.stack([np.minimum(e[:, 0], e[:, 2]), np.minimum(e[:, 1], e[:, 3]),
                                  np.maximum(e[:, 0], e[:, 2]), np.maximum(e[:, 1], e[:, 3])], axis=1)
            crossed = np.zeros(len(rects), dtype=bool)
            crossed[_boxPairs(boxes, edgeBoxes, strict=True)[0]] = True
            ask = ~crossed[ri] & ~unsure[ri]
            yes = np.zeros(len(rects), dtype=bool)
            yes[ri[ask][_within(boxes[ri[ask], :2] + 0.5, oj[ask], other)]] = True
        if not inside:
            unsure &= ~yes  # sharing area with one polygon is enough
        result[rects[yes & ~unsure]] = True
        open_[rects[~unsure]] = False

    def overlapping(self, other, keep=True):
        """Polygons sharing area with ``other``."""
        return self._select(other, _overlaps, keep)

    def interacting(self, other, keep=True):
        """Polygons sharing area with or touching ``other``."""
        return self._select(other, _touches, keep)

    def inside(self, other, keep=True):
        """Polygons lying completely within ``other``."""
        return self._select(other, _inside, keep)

    def rectangles(self, square: bool | None = None, side: float | None = None) -> "Region":
        """Axis-aligned rectangles; ``square`` True/False narrows to (non-)squares.

        With ``side`` (nanometers) only squares of exactly that size count as squares.
        """
        out = []
        for poly, isRect in zip(self.polys, self._rectMask().tolist()):
            isSquare = isRect and _isSquare(poly) and (
                side is None or abs(np.ptp(poly.points[:, 0]) - side) < 0.5)
            if square is None:
                if isRect:
                    out.append(poly)
            elif isSquare == square:
                out.append(poly)
        return Region._of(out)

    def nonRectangles(self) -> "Region":
        return Region._of([p for p, rect in zip(self.polys, self._rectMask().tolist())
                           if not rect])

    def holes(self) -> "Region":
        """The enclosed empty areas of the region."""
        if not self.polys:
            return Region()
        b = self.boxes()
        x0, y0, x1, y1 = b[:, 0].min() - 100, b[:, 1].min() - 100, b[:, 2].max() + 100, b[:, 3].max() + 100
        outside = gdstk.boolean([gdstk.rectangle((x0, y0), (x1, y1))], self.polys, "not",
                                precision=_PRECISION)
        return Region([p for p in _clean(outside) if p.points[:, 0].min() > x0 + 1],
                      merged=True)

    # edges -----------------------------------------------------------------
    def edges(self) -> np.ndarray:
        """Boundary edges as rows ``x1, y1, x2, y2`` with the interior on the left."""
        if self._edges is None:
            self._edges = _dropSeams(_ringEdges(*self._points())) if self.polys \
                else np.zeros((0, 4))
        return self._edges


def _flatten(polys: list) -> tuple:
    """Every vertex of ``polys`` in one array, with each polygon's first row and length."""
    if not polys:
        return np.zeros((0, 2)), np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    arrays = [p.points for p in polys]
    counts = np.fromiter((len(a) for a in arrays), dtype=np.int64, count=len(arrays))
    return np.concatenate(arrays).astype(float, copy=False), np.cumsum(counts) - counts, counts


def _clean(polys) -> list:
    """Polygons on whole nanometers, without repeated points or empty outlines.

    A polygon that is already so is kept as it is; the rest are rebuilt."""
    polys = list(polys)
    if not polys:
        return []
    pts, starts, counts = _flatten(polys)
    if counts.min() < 3 or not np.isfinite(pts).all() or np.abs(pts).max() >= 2.0 ** 25:
        return _cleanEach(polys)
    before = np.arange(len(pts)) - 1
    before[starts] = starts + counts - 1
    after = np.arange(len(pts)) + 1
    after[starts + counts - 1] = starts
    rough = (np.rint(pts) != pts).any(axis=1) | (pts == pts[before]).all(axis=1)
    twice = pts[:, 0] * pts[after, 1] - pts[:, 1] * pts[after, 0]
    redo = np.logical_or.reduceat(rough, starts) | (np.add.reduceat(twice, starts) == 0)
    out = []
    for poly, again in zip(polys, redo.tolist()):
        if again or poly.layer or poly.datatype:
            out.extend(_cleanEach([poly]))
        else:
            out.append(poly)
    return out


def _cleanEach(polys) -> list:
    out = []
    for poly in polys:
        pts = np.rint(np.asarray(poly.points, dtype=float))
        if len(pts) < 3:
            continue
        keep = np.any(pts != np.roll(pts, 1, axis=0), axis=1)
        pts = pts[keep]
        if len(pts) < 3:
            continue
        new = gdstk.Polygon(pts)
        if abs(new.area()) > 0:
            out.append(new)
    return out


def _isRect(poly) -> bool:
    pts = poly.points
    if len(pts) != 4:
        return False
    xs, ys = np.unique(pts[:, 0]), np.unique(pts[:, 1])
    return len(xs) == 2 and len(ys) == 2


def _isSquare(poly) -> bool:
    pts = poly.points
    return np.ptp(pts[:, 0]) == np.ptp(pts[:, 1])


def _within(points: np.ndarray, owners: np.ndarray, region: Region) -> np.ndarray:
    """Whether each point lies in the polygon of ``region`` numbered beside it."""
    hit = np.zeros(len(points), dtype=bool)
    order = np.argsort(owners, kind="stable")
    for part in np.split(order, np.nonzero(np.diff(owners[order]))[0] + 1):
        if len(part):
            hit[part] = gdstk.inside(points[part], [region.polys[int(owners[part[0]])]])
    return hit


def _rectShares(boxes: np.ndarray, ri: np.ndarray, oj: np.ndarray, other: Region) -> np.ndarray:
    """Whether rectangle ``boxes[ri]`` shares area with polygon ``oj`` of ``other``.

    For pairs whose boxes share area. Gives 1 for yes, 0 for no, and -1 where
    the polygon has slanted edges and clipping must decide. A polygon edge
    that runs through the rectangle puts part of the polygon in it; with no
    such edge the rectangle is all in or all out, and one point of it tells.
    """
    edgeBoxes, owner, plain = other._rings()
    verdict = np.where(plain[oj], 0, -1).astype(np.int8)
    count = len(other.polys)
    use = plain[owner]
    r, e = _boxPairs(boxes, edgeBoxes[use], strict=True)
    crossed = np.isin(ri * count + oj, r * count + owner[use][e])
    verdict[crossed & (verdict == 0)] = 1
    rest = np.nonzero(verdict == 0)[0]
    if len(rest):
        verdict[rest] = _within(boxes[ri[rest], :2] + 0.5, oj[rest], other)
    return verdict


def _overlaps(poly, near) -> bool:
    return bool(near) and bool(gdstk.boolean([poly], near, "and", precision=_PRECISION))


def _touches(poly, near) -> bool:
    if not near:
        return False
    grown = gdstk.offset([poly], 1, join="miter", tolerance=4, precision=_PRECISION)
    return bool(gdstk.boolean(grown, near, "and", precision=_PRECISION))


def _inside(poly, near) -> bool:
    if not near:
        return False
    return not _clean(gdstk.boolean([poly], near, "not", precision=_PRECISION))


def _boundaryEdges(polys) -> np.ndarray:
    if not polys:
        return np.zeros((0, 4))
    return _dropSeams(_ringEdges(*_flatten(polys)))


def _ringEdges(pts: np.ndarray, starts: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """Edges of every outline, each outline turned to run counterclockwise."""
    if np.abs(pts).max() >= 2.0 ** 25 or np.any(np.rint(pts) != pts):
        # products of such coordinates are not exact; take the outlines one by one
        rows = []
        for start, count in zip(starts.tolist(), counts.tolist()):
            ring = pts[start:start + count]
            x, y = ring[:, 0], ring[:, 1]
            if np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)) < 0:
                ring = ring[::-1]
            rows.append(np.hstack([ring, np.roll(ring, -1, axis=0)]))
        return np.vstack(rows)
    at = np.arange(len(pts))
    after = at + 1
    after[starts + counts - 1] = starts
    twice = np.add.reduceat(pts[:, 0] * pts[after, 1] - pts[:, 1] * pts[after, 0], starts)
    back = np.repeat(twice < 0, counts)
    if back.any():
        # a clockwise outline is read last point first
        first, size = np.repeat(starts, counts), np.repeat(counts, counts)
        at = np.where(back, first + size - 1 - (at - first), at)
        pts = pts[at]
    return np.hstack([pts, pts[after]])


def _dropSeams(edges: np.ndarray) -> np.ndarray:
    """Remove the back-to-back edge pairs that join a hole to its outline.

    Polygon clipping returns a polygon with a hole as one ring that runs in to
    the hole and back out along the same line. Those two runs are not part of
    the boundary, so overlapping stretches of opposite direction on one line
    are cancelled. Edges that continue each other in a straight line are
    joined, so a wall split by such a run is measured as one edge.
    """
    e = edges.astype(np.int64)
    dx, dy = e[:, 2] - e[:, 0], e[:, 3] - e[:, 1]
    g = np.gcd(np.abs(dx), np.abs(dy))
    g[g == 0] = 1
    ux, uy = dx // g, dy // g
    flip = (ux < 0) | ((ux == 0) & (uy < 0))
    ux, uy = np.where(flip, -ux, ux), np.where(flip, -uy, uy)
    c = e[:, 0] * uy - e[:, 1] * ux
    t1 = e[:, 0] * ux + e[:, 1] * uy
    t2 = e[:, 2] * ux + e[:, 3] * uy
    keep = np.ones(len(e), dtype=bool)
    extra = []
    for gx, gy, idx in _seamLines(ux, uy, c, t1, t2, flip):
        fwd = [i for i in idx if not flip[i]]
        back = [i for i in idx if flip[i]]
        fi = _union([(int(t1[i]), int(t2[i])) for i in fwd])
        bi = _union([(int(t2[i]), int(t1[i])) for i in back])
        seam = any(a < d and c0 < b for a, b in fi for c0, d in bi)
        if not seam and len(fi) == len(fwd) and len(bi) == len(back):
            continue  # nothing to cancel and nothing to join
        keep[idx] = False
        ref = e[idx[0], :2]
        tref = int(t1[idx[0]])
        norm = gx * gx + gy * gy

        def point(t, ref=ref, tref=tref, gx=gx, gy=gy, norm=norm):
            k = (t - tref) / norm
            return ref[0] + k * gx, ref[1] + k * gy

        for a, b in _subtract(fi, bi):
            extra.append([*point(a), *point(b)])
        for a, b in _subtract(bi, fi):
            extra.append([*point(b), *point(a)])
    out = edges[keep]
    if extra:
        out = np.vstack([out, np.array(extra, dtype=float)])
    return out


def _seamLines(ux, uy, c, t1, t2, flip) -> list:
    """The lines whose edges may cancel or join, as ``(ux, uy, edge indexes)``.

    Edges are grouped by the line they lie on. A line is left out when no two
    of its edges overlap and no two edges of one direction touch, because then
    there is nothing to cancel and nothing to join. Lines come in the order
    their first edge appears, and each line's edges in rising order.
    """
    n = len(c)
    if n < 2:
        return []
    order = np.lexsort((c, uy, ux))
    new = np.ones(n, dtype=bool)
    new[1:] = (ux[order][1:] != ux[order][:-1]) | (uy[order][1:] != uy[order][:-1]) \
        | (c[order][1:] != c[order][:-1])
    line = np.empty(n, dtype=np.int64)
    line[order] = np.cumsum(new) - 1
    lo, hi = np.minimum(t1, t2), np.maximum(t1, t2)
    base = int(lo.min())
    span = int(hi.max()) - base + 1
    flagged = np.zeros(int(line.max()) + 1, dtype=bool)
    flagged[line[lo == hi]] = True  # an edge without length: let the full pass decide
    if span * (2 * len(flagged) + 2) >= 2 ** 62:
        flagged[:] = True  # too large to sort in one pass: look at every line
    for key, touching in ((line, False), (line * 2 + flip, True)):
        seq = np.lexsort((lo, key))
        low = lo[seq] - base + key[seq] * span
        reach = np.maximum.accumulate(hi[seq] - base + key[seq] * span)
        meet = low[1:] <= reach[:-1] if touching else low[1:] < reach[:-1]
        flagged[line[seq[1:][meet]]] = True
    if not flagged.any():
        return []
    chosen = np.nonzero(flagged[line])[0]
    firstSeen = np.full(len(flagged), n, dtype=np.int64)
    np.minimum.at(firstSeen, line[chosen], chosen)
    chosen = chosen[np.lexsort((chosen, firstSeen[line[chosen]]))]
    cuts = np.nonzero(np.diff(line[chosen]))[0] + 1
    out = []
    for idx in np.split(chosen, cuts):
        if len(idx) >= 2:
            out.append((int(ux[idx[0]]), int(uy[idx[0]]), idx.tolist()))
    return out


def _union(intervals) -> list:
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _subtract(intervals, cuts) -> list:
    out = []
    for a, b in intervals:
        pieces = [(a, b)]
        for c, d in cuts:
            nxt = []
            for p, q in pieces:
                if d <= p or c >= q:
                    nxt.append((p, q))
                    continue
                if c > p:
                    nxt.append((p, c))
                if d < q:
                    nxt.append((d, q))
            pieces = nxt
        out.extend(pieces)
    return out


# --------------------------------------------------------------------------
# edge pair measurements
# --------------------------------------------------------------------------

@dataclass
class Violation:
    rule: str
    text: str
    box: tuple  # x0, y0, x1, y1 in nanometers
    value: float | None = None  # measured, in micrometers (or square micrometers)
    limit: float | None = None
    points: list = field(default_factory=list)  # marker outline in nanometers


def _boxPairs(a: np.ndarray, b: np.ndarray, pad: float = 0.0, strict: bool = False):
    """Index pairs ``(i, j)`` of boxes of ``a`` and ``b`` that meet, in rising order.

    Boxes are rows ``x0, y0, x1, y1``. Boxes of ``a`` are grown by ``pad`` and
    touching counts; with ``strict`` the boxes must share area. Boxes are
    dropped into a grid and only boxes sharing a grid cell are compared, so
    the cost follows the number of neighbors, not the product of the counts.
    """
    n, m = len(a), len(b)
    none = np.zeros(0, dtype=np.int64)
    if not n or not m:
        return none, none
    ax0, ay0, ax1, ay1 = a[:, 0] - pad, a[:, 1] - pad, a[:, 2] + pad, a[:, 3] + pad
    bx0, by0, bx1, by1 = b[:, 0], b[:, 1], b[:, 2], b[:, 3]

    def meet(i, j):
        if strict:
            return (bx0[j] < ax1[i]) & (bx1[j] > ax0[i]) & (by0[j] < ay1[i]) & (by1[j] > ay0[i])
        return (bx0[j] <= ax1[i]) & (bx1[j] >= ax0[i]) & (by0[j] <= ay1[i]) & (by1[j] >= ay0[i])

    if n * m <= 65536:
        ii, jj = np.nonzero(meet(np.arange(n)[:, None], np.arange(m)[None, :]))
        return ii.astype(np.int64), jj.astype(np.int64)

    sizes = np.concatenate([np.maximum(ax1 - ax0, ay1 - ay0), np.maximum(bx1 - bx0, by1 - by0)])
    cell = max(2.0 * float(np.median(sizes)), 1.0)
    ox, oy = min(ax0.min(), bx0.min()), min(ay0.min(), by0.min())
    while True:
        ca = [np.floor((v - o) / cell).astype(np.int64)
              for v, o in ((ax0, ox), (ay0, oy), (ax1, ox), (ay1, oy))]
        cb = [np.floor((v - o) / cell).astype(np.int64)
              for v, o in ((bx0, ox), (by0, oy), (bx1, ox), (by1, oy))]
        na = (ca[2] - ca[0] + 1) * (ca[3] - ca[1] + 1)
        nb = (cb[2] - cb[0] + 1) * (cb[3] - cb[1] + 1)
        # a few boxes that span many cells are compared with everything instead
        bigA, bigB = na > 64, nb > 64
        if bigA.sum() * m > 4_000_000:
            bigA = np.zeros(n, dtype=bool)
        if bigB.sum() * n > 4_000_000:
            bigB = np.zeros(m, dtype=bool)
        if na[~bigA].sum() + nb[~bigB].sum() <= 8 * (n + m) + 100_000:
            break
        cell *= 2.0
    codes = []
    for big, across in ((np.nonzero(bigA)[0], False), (np.nonzero(bigB)[0], True)):
        for k in big.tolist():
            if across:
                hit = np.nonzero(meet(np.arange(n), k) & ~bigA)[0]
                codes.append(hit * m + k)
            else:
                codes.append(k * m + np.nonzero(meet(k, np.arange(m)))[0])
    rows = int(max(ca[3].max(), cb[3].max())) + 1

    def spread(c, count, pick):
        """Each chosen box once for every cell it lies in: box indexes and cell keys."""
        idx = np.nonzero(pick)[0]
        count = count[idx]
        box = np.repeat(idx, count)
        nth = np.arange(len(box)) - np.repeat(np.cumsum(count) - count, count)
        wide = (c[2] - c[0] + 1)[box]
        return box, (c[0][box] + nth % wide) * rows + c[1][box] + nth // wide

    boxA, keyA = spread(ca, na, ~bigA)
    boxB, keyB = spread(cb, nb, ~bigB)
    order = np.argsort(keyB, kind="stable")
    keyB, boxB = keyB[order], boxB[order]
    lo, hi = np.searchsorted(keyB, keyA, "left"), np.searchsorted(keyB, keyA, "right")
    count = hi - lo
    ends = np.cumsum(count)
    start = 0
    while start < len(count):
        stop = int(np.searchsorted(ends, (ends[start - 1] if start else 0) + 4_000_000, "right"))
        stop = min(max(stop, start + 1), len(count))
        part = count[start:stop]
        i = np.repeat(boxA[start:stop], part)
        at = np.arange(len(i)) - np.repeat(np.cumsum(part) - part, part) + np.repeat(lo[start:stop], part)
        j = boxB[at]
        ok = meet(i, j)
        codes.append(i[ok] * m + j[ok])
        start = stop
    if not codes:
        return none, none
    code = np.sort(np.concatenate(codes))
    if len(code) > 1:
        code = code[np.concatenate([[True], code[1:] != code[:-1]])]
    return code // m, code % m


def _candidatePairs(e1: np.ndarray, e2: np.ndarray, reach: float):
    """Index pairs of edges whose bounding boxes come within ``reach``, in rising order."""
    if not len(e1) or not len(e2):
        return np.zeros(0, dtype=int), np.zeros(0, dtype=int)

    def boxes(e):
        return np.stack([np.minimum(e[:, 0], e[:, 2]), np.minimum(e[:, 1], e[:, 3]),
                         np.maximum(e[:, 0], e[:, 2]), np.maximum(e[:, 1], e[:, 3])], axis=1)

    return _boxPairs(boxes(e1), boxes(e2), pad=max(float(reach), 1.0))


def _scanOrder(i: int, found: list, e1: np.ndarray, e2: np.ndarray, reach: float) -> list:
    """Edges ``found`` of ``e2`` near edge ``i`` of ``e1``, in the order a cell-by-cell scan meets them.

    Violations are reported edge by edge, and for one edge in the order its
    neighbors come out of a scan of the grid cells around it. Only an edge
    with several violations needs that order worked out.
    """
    cell = max(4.0 * reach, 1000.0)

    def cells(e, pad):
        x0 = np.floor((np.minimum(e[:, 0], e[:, 2]) - pad) / cell).astype(int)
        x1 = np.floor((np.maximum(e[:, 0], e[:, 2]) + pad) / cell).astype(int)
        y0 = np.floor((np.minimum(e[:, 1], e[:, 3]) - pad) / cell).astype(int)
        y1 = np.floor((np.maximum(e[:, 1], e[:, 3]) + pad) / cell).astype(int)
        return x0, x1, y0, y1

    bx0, bx1, by0, by1 = (int(v[0]) for v in cells(e1[i:i + 1], reach))
    # only edges of e2 in the cells around edge i can be in the scan
    box = np.array([[bx0 * cell, by0 * cell, (bx1 + 1) * cell, (by1 + 1) * cell]])
    span = np.stack([np.minimum(e2[:, 0], e2[:, 2]), np.minimum(e2[:, 1], e2[:, 3]),
                     np.maximum(e2[:, 0], e2[:, 2]), np.maximum(e2[:, 1], e2[:, 3])], axis=1)
    near = _boxPairs(box, span, pad=1.0)[1]
    ax0, ax1, ay0, ay1 = cells(e2[near], 0.0)
    seen = set()
    for ix in range(bx0, bx1 + 1):
        for iy in range(by0, by1 + 1):
            bucket = near[(ax0 <= ix) & (ax1 >= ix) & (ay0 <= iy) & (ay1 >= iy)].tolist()
            if bucket:
                seen.update(bucket)
    rank = {j: k for k, j in enumerate(seen)}
    return sorted(found, key=lambda j: rank.get(j, len(rank)))


def _closest(p1, p2, q1, q2):
    """Closest points between segments p1-p2 and q1-q2 (arrays of shape (n, 2))."""
    def onto(pt, a, b):
        ab = b - a
        den = np.einsum("ij,ij->i", ab, ab)
        den[den == 0] = 1
        t = np.clip(np.einsum("ij,ij->i", pt - a, ab) / den, 0, 1)
        return a + ab * t[:, None]

    options = [(p1, onto(p1, q1, q2)), (p2, onto(p2, q1, q2)),
               (onto(q1, p1, p2), q1), (onto(q2, p1, p2), q2)]
    dist = np.stack([np.hypot(*(b - a).T) for a, b in options])
    best = np.argmin(dist, axis=0)
    a = np.choose(best[:, None], [o[0] for o in options])
    b = np.choose(best[:, None], [o[1] for o in options])
    return a, b, dist.min(axis=0)


def _cross(a, b):
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def _properlyCross(p1, p2, q1, q2):
    d1, d2 = p2 - p1, q2 - q1
    a = _cross(d1, q1 - p1) * _cross(d1, q2 - p1)
    b = _cross(d2, p1 - q1) * _cross(d2, p2 - q1)
    return (a < 0) & (b < 0)


def _covered(points: np.ndarray, *regions: Region) -> np.ndarray:
    """Whether each point lies in a polygon of the regions.

    A point is tested only against the polygons whose box holds it."""
    hit = np.zeros(len(points), dtype=bool)
    spots = np.hstack([points, points])
    for region in regions:
        at, owner = _boxPairs(spots, region.boxes(), pad=1.0)
        if len(at):
            hit[at[_within(points[at], owner, region)]] = True
    return hit


def edgePairs(a: Region, b: Region, limit: float, mode: str,
              projection: bool = False, touching: bool = False, ordered: bool = True) -> list:
    """Edge pairs closer than ``limit`` nanometers.

    ``mode``: ``width`` (opposite edges of one region across its inside),
    ``space`` (facing edges across empty area; ``a`` and ``b`` may be the same
    region or two regions), ``enclosure`` (an edge of ``a`` and the edge of
    ``b`` beyond it, ``a`` inside ``b``). With ``projection`` only edges that
    run alongside each other count, measured at right angles. With ``touching``
    two regions that share a stretch of boundary count as a spacing of zero.

    Returns ``(pointOnA, pointOnB, distance, edgeA, edgeB, marker)`` tuples, by
    edge of ``a``. A caller that does not depend on the order of one edge's
    pairs can pass ``ordered=False`` and save working it out.
    """
    e1, e2 = a.edges(), b.edges()
    same = a is b
    ii, jj = _candidatePairs(e1, e2, limit)
    if not len(ii):
        return []
    if same:
        m = ii < jj
        ii, jj = ii[m], jj[m]
    p1, p2, q1, q2 = e1[ii, :2], e1[ii, 2:], e2[jj, :2], e2[jj, 2:]
    d1, d2 = p2 - p1, q2 - q1
    l1, l2 = np.hypot(*d1.T), np.hypot(*d2.T)
    ok = (l1 > 0) & (l2 > 0)
    n1 = np.stack([d1[:, 1], -d1[:, 0]], axis=1) / np.where(l1 > 0, l1, 1)[:, None]
    n2 = np.stack([d2[:, 1], -d2[:, 0]], axis=1) / np.where(l2 > 0, l2, 1)[:, None]
    dot = np.einsum("ij,ij->i", n1, n2)
    ca, cb, dist = _closest(p1, p2, q1, q2)
    v = cb - ca
    out1 = np.einsum("ij,ij->i", v, n1)   # > 0: b's point lies outside a's edge
    out2 = np.einsum("ij,ij->i", -v, n2)  # > 0: a's point lies outside b's edge
    crossing = _properlyCross(p1, p2, q1, q2)

    # overlap of the two edges when one is projected onto the other
    u1 = d1 / np.where(l1 > 0, l1, 1)[:, None]
    s1 = np.einsum("ij,ij->i", q1 - p1, u1)
    s2 = np.einsum("ij,ij->i", q2 - p1, u1)
    lo, hi = np.maximum(np.minimum(s1, s2), 0), np.minimum(np.maximum(s1, s2), l1)
    run = hi - lo
    perp = np.abs(np.einsum("ij,ij->i", q1 - p1, n1))
    parallel = np.abs(_cross(d1, d2)) < 1e-6 * l1 * l2 + _EPS

    if mode == "width":
        ok &= (dot < -_EPS) & (out1 < 0) & (out2 < 0) & (dist > 0) & ~crossing
    elif mode == "space":
        apart = (out1 > 0) & (out2 > 0) & (dist > 0)
        abut = parallel & (perp < 0.5) & (run > 0.5) if touching and not same else False
        ok &= (dot < -_EPS) & (apart | abut) & ~crossing
        dist = np.where(abut, 0.0, dist)
    elif mode == "enclosure":
        ahead = (out1 > 0) & (out2 < 0)
        flush = parallel & (perp < 0.5) & (run > 0.5)
        ok &= (dot > _EPS) & (ahead | flush) & ~crossing
        dist = np.where(flush, 0.0, dist)
    else:
        raise ValueError(mode)
    if projection:
        ok &= parallel & (run > 0.5)
        dist = np.where(parallel, perp, dist)
    ok &= dist < limit - 1e-6
    idx = np.nonzero(ok)[0]
    if not len(idx):
        return []

    # what lies between the two edges must be the thing being measured
    mid = (ca[idx] + cb[idx]) / 2.0
    par = parallel[idx] & (run[idx] > 0.5)
    along = p1[idx] + u1[idx] * ((lo[idx] + hi[idx]) / 2.0)[:, None]
    sign = np.where(mode == "width", -1.0, 1.0)
    midPar = along + n1[idx] * (sign * perp[idx] / 2.0)[:, None]
    mid = np.where(par[:, None], midPar, mid)
    if mode == "width":
        clear = _covered(mid, a)
    elif mode == "space":
        clear = ~(_covered(mid, a) if same else _covered(mid, a, b)) | (dist[idx] == 0)
    else:
        # The edge of a must run through the inside of b: b on both sides of
        # it. An edge of a that lies on b's boundary is not enclosed by b.
        center = (p1[idx] + p2[idx]) / 2.0
        toward = center - ca[idx]
        reach = np.hypot(*toward.T)
        nudged = ca[idx] + toward / np.where(reach > 0, reach, 1)[:, None] * np.minimum(reach, 0.5)[:, None]
        probe = np.where(par[:, None], along, nudged)
        within = _covered(probe + n1[idx] * 0.5, b) & _covered(probe - n1[idx] * 0.5, b)
        clear = (_covered(mid, b) & within) | (dist[idx] == 0)
    result = []
    for k, good in zip(idx, clear):
        if not good:
            continue
        if parallel[k] and run[k] > 0.5:
            base0 = p1[k] + u1[k] * lo[k]
            base1 = p1[k] + u1[k] * hi[k]
            off = n1[k] * (perp[k] if mode != "width" else -perp[k])
            marker = [tuple(base0), tuple(base1), tuple(base1 + off), tuple(base0 + off)]
        else:
            marker = [tuple(ca[k]), tuple(cb[k])]
        result.append((tuple(ca[k]), tuple(cb[k]), float(dist[k]), int(ii[k]), int(jj[k]), marker))
    start = 0 if ordered else len(result)
    while start < len(result):
        stop = start + 1
        while stop < len(result) and result[stop][3] == result[start][3]:
            stop += 1
        if stop - start > 1:
            rows = {row[4]: row for row in result[start:stop]}
            result[start:stop] = [rows[j] for j in _scanOrder(result[start][3], list(rows),
                                                              e1, e2, limit)]
        start = stop
    return result


def endcapViolations(cuts: Region, metal: Region, limit: float,
                     minimum: float | None = None) -> list:
    """Cuts (contacts, vias) without enough metal past them.

    A rectangular cut may have less than ``limit`` of metal beyond one side,
    or beyond two opposite sides, as long as the other sides have it: a cut at
    the end of a line, or in a line no wider than itself. Less than ``limit``
    on two adjacent sides, or on three or more, is a violation, as is a cut
    that is not a rectangle or is not covered by the metal. With ``minimum``
    any side below that enclosure is a violation too.

    Returns ``(polygon, shortestEnclosure)`` pairs.
    """
    if not cuts:
        return []
    out = []
    sides: dict = {}
    isRect = cuts._rectMask().tolist()
    cutBoxes = cuts.boxes().tolist()
    for n, poly in enumerate(cuts.polys):
        if not isRect[n]:
            out.append((poly, None))
            continue
        x0, y0, x1, y1 = cutBoxes[n]
        sides[(x1, y0, x1, y1)] = (n, "E")
        sides[(x1, y1, x0, y1)] = (n, "N")
        sides[(x0, y1, x0, y0)] = (n, "W")
        sides[(x0, y0, x1, y0)] = (n, "S")
    uncovered = {_boxOf(p.points) for p in cuts.inside(metal, keep=False).polys}
    short: dict = {}
    least: dict = {}
    edges = cuts.edges()
    if metal:
        for _ca, _cb, dist, i, _j, _marker in edgePairs(cuts, metal, limit, "enclosure",
                                                        projection=True, ordered=False):
            hit = sides.get(tuple(float(v) for v in edges[i]))
            if hit is None:
                continue
            short.setdefault(hit[0], set()).add(hit[1])
            least[hit[0]] = min(least.get(hit[0], dist), dist)
    allowed = ({"E"}, {"W"}, {"N"}, {"S"}, {"E", "W"}, {"N", "S"})
    for n, poly in enumerate(cuts.polys):
        if not isRect[n]:
            continue
        if tuple(cutBoxes[n]) in uncovered:
            out.append((poly, 0.0))
        elif n in short and (short[n] not in allowed
                             or (minimum is not None and least[n] < minimum - 1e-6)):
            out.append((poly, least[n]))
    return out


# --------------------------------------------------------------------------
# rule tables
# --------------------------------------------------------------------------

def loadRuleTable(path: Path) -> dict:
    """Read a PDK rule table.

    ``layers`` maps a short name to ``"LayerName.purpose"``; ``derived`` is a
    list of ``[name, operation, operand, ...]``; ``checks`` is a list of
    objects with ``rule``, ``kind``, ``text``, ``value`` and the layers the
    kind needs. ``values`` names a JSON file of rule values beside the table;
    a check's ``value`` is a key in it or a number in micrometers. ``core``
    names the region that marks a memory core; a check with ``"periphery":
    true`` is not reported inside it. ``covers`` on a check lists further
    published rule names the same check settles.

    ``connect`` lists how conductors join (see ``Nets``); the ``connected`` and
    ``not_connected`` operations and the ``antenna`` checks trace nets through
    it. ``antenna`` names the regions and layer order those checks use (see
    ``antennaViolations``). A ``density`` check scans windows (see
    ``densityViolations``).
    """
    path = Path(path)
    table = json.loads(path.read_text(encoding="utf-8"))
    values = {}
    if table.get("values"):
        data = json.loads((path.parent / table["values"]).read_text(encoding="utf-8"))
        values = data.get("drc_rules", data)
    table["_values"] = values
    return table


def _value(table: dict, check: dict, key: str = "value") -> float:
    raw = check.get(key)
    if isinstance(raw, str):
        raw = table["_values"][raw]
    return float(raw)


_OPS = {
    "and": lambda a, b: a & b,
    "or": lambda a, b: a | b,
    "not": lambda a, b: a - b,
    "overlapping": lambda a, b: a.overlapping(b),
    "not_overlapping": lambda a, b: a.overlapping(b, keep=False),
    "interacting": lambda a, b: a.interacting(b),
    "not_interacting": lambda a, b: a.interacting(b, keep=False),
    "inside": lambda a, b: a.inside(b),
    "not_inside": lambda a, b: a.inside(b, keep=False),
    "squares": lambda a: a.rectangles(square=True),
    "non_squares": lambda a: a.rectangles(square=False),
    "holes": lambda a: a.holes(),
    "non_rectangles": lambda a: a.nonRectangles(),
    # everything within a distance (micrometers) of the region
    "within": lambda a, reach: a.sized(reach * 1000.0, join="round"),
    # squares of one exact side length (micrometers), and everything else
    # the parts wide enough to hold a square of this side (micrometers)
    "wide": lambda a, side: a.sized(-side * 500.0).sized(side * 500.0),
    "squares_of": lambda a, side: a.rectangles(square=True, side=side * 1000.0),
    "not_squares_of": lambda a, side: a.rectangles(square=False, side=side * 1000.0),
}


def _pairs(a: Region, b: Region) -> list:
    """Index pairs of polygons of ``a`` and ``b`` that share area."""
    if not a or not b:
        return []
    if a._pairCache is None:
        a._pairCache = {}
    kept = a._pairCache.get(id(b))
    if kept is not None and kept[0] is b:
        return kept[1]
    # two rectangles whose boxes share area share area; the rest are clipped
    ii, jj = _boxPairs(a.boxes(), b.boxes(), strict=True)
    ra, rb = a._rectMask()[ii], b._rectMask()[jj]
    verdict = np.where(ra & rb, 1, -1).astype(np.int8)
    for first, second, fi, si, pick in ((a, b, ii, jj, ra & ~rb), (b, a, jj, ii, rb & ~ra)):
        idx = np.nonzero(pick)[0]
        if len(idx):
            rects = np.unique(fi[idx])
            verdict[idx] = _rectShares(first.boxes()[rects], np.searchsorted(rects, fi[idx]),
                                       si[idx], second)
    out = []
    for i, j, known in zip(ii.tolist(), jj.tolist(), verdict.tolist()):
        if known > 0 or (known < 0 and gdstk.boolean([a.polys[i]], [b.polys[j]], "and",
                                                     precision=_PRECISION)):
            out.append((i, j))
    a._pairCache[id(b)] = (b, out)
    return out


class Nets:
    """Which polygons of a table's conductors are joined, layer by layer.

    The table's ``connect`` list holds ``[cut, lower, upper]`` (a cut joins the
    two conductors it lands on) and ``[a, b]`` (two conductors join where they
    overlap). ``groups(allowed)`` joins through only the named layers, which is
    how a net looks partway through fabrication.
    """

    def __init__(self, table: dict, regions: dict):
        self.regions = regions
        self.links = []  # (layers needed, node, node)
        self.cutNodes = {}  # cut name -> [(cut index, lower conductor node)]
        for rule in table.get("connect", []):
            if len(rule) == 3:
                cut, low, high = rule
                onLow = {}
                for i, j in _pairs(regions[cut], regions[low]):
                    onLow.setdefault(i, []).append(j)
                    self.cutNodes.setdefault(cut, []).append((i, (low, j)))
                for i, j in _pairs(regions[cut], regions[high]):
                    for k in onLow.get(i, []):
                        self.links.append(({cut, low, high}, (low, k), (high, j)))
            else:
                a, b = rule
                for i, j in _pairs(regions[a], regions[b]):
                    self.links.append(({a, b}, (a, i), (b, j)))
        self._cache = {}

    @classmethod
    def of(cls, table: dict, regions: dict) -> "Nets":
        """The nets of a set of regions, traced once and kept with them."""
        if "_nets" not in regions:
            regions["_nets"] = cls(table, regions)
        return regions["_nets"]

    def groups(self, allowed=None):
        """A function giving a node's net, joined through only the ``allowed`` layers."""
        key = None if allowed is None else frozenset(allowed)
        if key not in self._cache:
            parent = {}

            def find(node):
                root = node
                while parent.setdefault(root, root) != root:
                    root = parent[root]
                while parent[node] != root:
                    parent[node], node = root, parent[node]
                return root

            for needs, a, b in self.links:
                if key is None or needs <= key:
                    parent[find(a)] = find(b)
            self._cache[key] = find
        return self._cache[key]

    def connected(self, a: str, b: str) -> Region:
        """Polygons of conductor ``a`` on a net that holds a polygon of ``b``."""
        find = self.groups()
        marked = {find((b, j)) for j in range(len(self.regions[b]))}
        return Region([p for i, p in enumerate(self.regions[a].polys)
                       if find((a, i)) in marked], merged=True)


def buildRegions(table: dict, shapes: dict) -> dict:
    """Named regions for a rule table from ``{"Layer.purpose": [polygons]}``."""
    regions = {}
    for name, source in table.get("layers", {}).items():
        sources = source if isinstance(source, list) else [source]
        polys = [p for s in sources for p in shapes.get(s, [])]
        regions[name] = Region(polys)
    for name, op, *operands in table.get("derived", []):
        if op in ("connected", "not_connected"):
            # polygons of the first conductor on (or off) the nets of the second;
            # every conductor of the table's ``connect`` list must be defined above
            on = Nets.of(table, regions).connected(*operands)
            regions[name] = on if op == "connected" else regions[operands[0]] - on
            continue
        regions[name] = _OPS[op](*[regions[o] if isinstance(o, str) else o
                                   for o in operands])
    return regions


def _perimeter(poly) -> float:
    pts = poly.points
    return float(np.hypot(*(np.roll(pts, -1, axis=0) - pts).T).sum())


def antennaViolations(table: dict, check: dict, regions: dict) -> list:
    """Gates whose net collects too much charge while one layer is etched.

    ``table["antenna"]`` names the gate region, the conductor it sits on, the
    conductor diodes sit on, the diode and short regions, and the layers in the
    order they are made. The check names one of those layers, how its exposed
    area is measured (``perimeter`` times ``thickness``, or ``area``), the
    largest allowed ratio to gate area, and the allowance ``k`` per square
    micrometer of diode plus a flat ``bonus`` when the net has any diode.
    Returns ``(gate polygon, ratio, limit)``.
    """
    spec = table["antenna"]
    nets = Nets.of(table, regions)
    order = spec["order"]
    layer = check["layer"]
    find = nets.groups(order[:order.index(layer) + 1])
    gates, diodes, shorts = (regions[spec[k]] for k in ("gate", "diode", "short"))
    gateArea, firstGate, diodeArea, shorted, exposed = {}, {}, {}, set(), {}
    for i, j in _pairs(gates, regions[spec["gate_on"]]):
        net = find((spec["gate_on"], j))
        gateArea[net] = gateArea.get(net, 0.0) + abs(gates.polys[i].area())
        firstGate.setdefault(net, gates.polys[i])
    if not gateArea:
        return []
    for i, j in _pairs(diodes, regions[spec["diode_on"]]):
        net = find((spec["diode_on"], j))
        diodeArea[net] = diodeArea.get(net, 0.0) + abs(diodes.polys[i].area())
    for i, j in _pairs(shorts, regions[spec["diode_on"]]):
        shorted.add(find((spec["diode_on"], j)))
    if check.get("measure", "perimeter") == "perimeter":
        thickness = float(check["thickness"]) * 1000.0
        for i, poly in enumerate(regions[layer].polys):
            net = find((layer, i))
            exposed[net] = exposed.get(net, 0.0) + _perimeter(poly) * thickness
    else:
        cuts, seen = regions[layer], set()
        for i, node in nets.cutNodes.get(layer, []):
            net = find(node)
            if (i, net) not in seen:
                seen.add((i, net))
                exposed[net] = exposed.get(net, 0.0) + abs(cuts.polys[i].area())
    limit, out = _value(table, check), []
    for net, area in gateArea.items():
        if net in shorted or area <= 0:
            continue
        ratio = exposed.get(net, 0.0) / area
        diode = diodeArea.get(net, 0.0)
        if diode > 0 and check.get("k") is not None:
            ratio -= float(check["k"]) * diode / 1e6 + float(check.get("bonus", 0))
        if ratio > limit + 1e-6:
            out.append((firstGate[net], ratio, limit))
    return out


def densityViolations(table: dict, check: dict, regions: dict) -> list:
    """Windows where a layer covers too little or too much of the area.

    A square ``window`` (micrometers) moves over the layout's extent in ``step``
    micrometers. A layout smaller than one window is not checked. Returns
    ``(window box, density, limit)``.
    """
    window, step = float(check["window"]) * 1000.0, float(check["step"]) * 1000.0
    boxes = [regions[n].boxes() for n in table.get("layers", {}) if regions[n]]
    if not boxes:
        return []
    every = np.vstack(boxes)
    x0, y0, x1, y1 = every[:, 0].min(), every[:, 1].min(), every[:, 2].max(), every[:, 3].max()
    if x1 - x0 < window or y1 - y0 < window:
        return []

    def starts(low, high):
        at = list(np.arange(low, high - window + 0.5, step))
        if high - window - at[-1] > 0.5:
            at.append(high - window)  # the last window ends on the far edge
        return at

    xs, ys = starts(x0, x1), starts(y0, y1)
    # Cut the layer once along every edge of every window, so that each
    # window is a whole number of cells, and add the cells up. Cutting the
    # layer again for each window took time that grew with their number.
    xcuts = sorted({float(v) for at in xs for v in (at, at + window)})
    ycuts = sorted({float(v) for at in ys for v in (at, at + window)})
    polys = regions[check["layer"]].polys
    area = np.zeros((len(xcuts) + 1, len(ycuts) + 1))
    if polys:
        for i, strip in enumerate(gdstk.slice(polys, xcuts, "x", precision=_PRECISION)):
            if not strip:
                continue
            for j, piece in enumerate(gdstk.slice(strip, ycuts, "y", precision=_PRECISION)):
                if piece:
                    area[i, j] = sum(abs(p.area()) for p in piece)
    total = np.zeros((area.shape[0] + 1, area.shape[1] + 1))
    total[1:, 1:] = area.cumsum(0).cumsum(1)

    def cell(cuts, at):
        return bisect.bisect_left(cuts, float(at)) + 1  # strip k lies between cut k-1 and cut k

    out, lo, hi = [], check.get("min"), check.get("max")
    for wx in xs:
        i0, i1 = cell(xcuts, wx), cell(xcuts, wx + window)
        for wy in ys:
            j0, j1 = cell(ycuts, wy), cell(ycuts, wy + window)
            inside = total[i1, j1] - total[i0, j1] - total[i1, j0] + total[i0, j0]
            density = inside / (window * window)
            box = [(wx, wy), (wx + window, wy), (wx + window, wy + window), (wx, wy + window)]
            if lo is not None and density < float(lo) - 1e-9:
                out.append((box, density, float(lo)))
            elif hi is not None and density > float(hi) + 1e-9:
                out.append((box, density, float(hi)))
    return out


def _boxOf(points) -> tuple:
    arr = np.asarray(points, dtype=float)
    return (float(arr[:, 0].min()), float(arr[:, 1].min()),
            float(arr[:, 0].max()), float(arr[:, 1].max()))


def runCheck(table: dict, check: dict, regions: dict) -> list:
    """Violations of one check."""
    kind, rule, text = check["kind"], check["rule"], check.get("text", "")
    out = []

    def add(points, value=None, limit=None):
        out.append(Violation(rule, text, _boxOf(points), value, limit,
                             [tuple(map(float, p)) for p in points]))

    if kind in ("width", "space", "separation", "enclosure"):
        limit = _value(table, check)
        a = regions[check["layer"]]
        if kind == "width":
            b, mode = a, "width"
        elif kind == "space":
            b, mode = a, "space"
        elif kind == "separation":
            b, mode = regions[check["to"]], "space"
        else:
            b, mode = regions[check["by"]], "enclosure"
        if not a or not b:
            return out
        for _ca, _cb, dist, _i, _j, marker in edgePairs(
                a, b, limit * 1000.0, mode, projection=bool(check.get("projection")),
                touching=bool(check.get("touching"))):
            if "exempt_run" in check:
                # leave out edges that face each other over no more than this length,
                # such as the short ends of two slots; another check covers those
                x0, y0, x1, y1 = _boxOf(marker)
                spans = sorted((x1 - x0, y1 - y0), key=lambda span: abs(span - dist))
                if spans[1] <= _value(table, check, "exempt_run") * 1000.0 + 0.5:
                    continue
            add(marker, dist / 1000.0, limit)
        if kind == "enclosure" and check.get("outside_is_error"):
            for poly in (a.overlapping(b) - b).polys:
                add(poly.points, 0.0, limit)
    elif kind == "area":
        limit = _value(table, check)
        for poly in regions[check["layer"]].polys:
            area = abs(poly.area()) / 1e6
            if area < limit - 1e-9:
                add(poly.points, area, limit)
    elif kind == "size":
        limit = _value(table, check) * 1000.0
        # "length" makes it a rectangle of value x length, lying either way
        other = _value(table, check, "length") * 1000.0 if "length" in check else limit
        sized = regions[check["layer"]]
        for poly, isRect in zip(sized.polys, sized._rectMask().tolist()):
            w, h = sorted((np.ptp(poly.points[:, 0]), np.ptp(poly.points[:, 1])))
            if not isRect or abs(w - min(limit, other)) > 0.5 \
                    or abs(h - max(limit, other)) > 0.5:
                add(poly.points, w / 1000.0, limit / 1000.0)
    elif kind == "endcap":
        for poly, value in endcapViolations(
                regions[check["layer"]], regions[check["by"]], _value(table, check) * 1000.0,
                _value(table, check, "min") * 1000.0 if "min" in check else None):
            add(poly.points, None if value is None else value / 1000.0, _value(table, check))
    elif kind == "max_width":
        half = _value(table, check) * 500.0
        for poly in regions[check["layer"]].sized(-half).sized(half).polys:
            add(poly.points, None, _value(table, check))
    elif kind == "empty":
        for poly in regions[check["layer"]].polys:
            add(poly.points)
    elif kind == "channel":
        # a gate's width (along its diffusion edges) or length (between them)
        limit = _value(table, check)
        gates, diffs = regions[check["layer"]], regions[check["diff"]]
        ends = diffs.polys
        # only diffusion whose box reaches the gate's can touch it, and a
        # rectangle touches a rectangle when their boxes meet
        gi, di = _boxPairs(gates.boxes(), diffs.boxes(), pad=1.0)
        both = gates._rectMask()[gi] & diffs._rectMask()[di]
        g, d = gates.boxes()[gi], diffs.boxes()[di]
        meet = (d[:, 0] <= g[:, 2]) & (d[:, 2] >= g[:, 0]) & (d[:, 1] <= g[:, 3]) & (d[:, 3] >= g[:, 1])
        touching: dict = {}
        for n, j, rects, met in zip(gi.tolist(), di.tolist(), both.tolist(), meet.tolist()):
            if met if rects else _touches(gates.polys[n], [ends[j]]):
                touching.setdefault(n, []).append(ends[j])
        for n, gate in enumerate(gates.polys):
            near = touching.get(n)
            if not near:
                continue
            grown = gdstk.offset(near, 1, join="miter", tolerance=4, precision=_PRECISION)
            strips = gdstk.boolean(grown, [gate], "and", precision=_PRECISION)
            if not strips or len(strips) != check.get("ends", len(strips)):
                continue
            width = sum(abs(p.area()) for p in strips) / len(strips)
            measured = width if check.get("measure", "width") == "width" \
                else abs(gate.area()) / width
            if "allowed" in check:
                # the size must be one of a list of exact values
                if min(abs(measured - a * 1000.0) for a in check["allowed"]) > 0.5:
                    add(gate.points, measured / 1000.0, limit)
            elif measured < limit * 1000.0 - 0.5:
                add(gate.points, measured / 1000.0, limit)
    elif kind == "antenna":
        for gate, ratio, limit in antennaViolations(table, check, regions):
            add(gate.points, ratio, limit)
    elif kind == "density":
        for box, density, limit in densityViolations(table, check, regions):
            add(box, density, limit)
    elif kind == "angles":
        # edges must run at multiples of ``value`` degrees: 90 or 45
        step = _value(table, check)
        for poly in regions[check["layer"]].polys:
            delta = np.abs(np.roll(poly.points, -1, axis=0) - poly.points)
            slanted = (delta[:, 0] > 0.5) & (delta[:, 1] > 0.5)
            if step < 90:
                slanted &= np.abs(delta[:, 0] - delta[:, 1]) > 0.5
            if slanted.any():
                add(poly.points, None, step)
    elif kind == "grid":
        grid = _value(table, check) * 1000.0
        for poly in regions[check["layer"]].polys:
            off = np.abs(poly.points / grid - np.round(poly.points / grid)) * grid
            if (off > 0.01).any():
                add(poly.points, None, grid / 1000.0)
    else:
        raise ValueError(f"unknown check kind: {kind}")
    return out


def runTable(table: dict, shapes: dict, only: set | None = None) -> tuple[list, list]:
    """Run every check of a table.

    Returns ``(violations, checkedRuleNames)``.
    """
    regions = buildRegions(table, shapes)
    violations, checked = [], []
    for check in table.get("checks", []):
        if only is not None and check["rule"] not in only:
            continue
        found = runCheck(table, check, regions)
        core = regions.get(table.get("core", ""))
        if found and check.get("periphery") and core:
            # a periphery-only rule is not checked inside the memory core marker
            centers = [((v.box[0] + v.box[2]) / 2.0, (v.box[1] + v.box[3]) / 2.0) for v in found]
            inside = gdstk.inside(centers, core.polys)
            found = [v for v, hit in zip(found, inside) if not hit]
        violations.extend(found)
        if check["rule"] not in checked:
            checked.append(check["rule"])
    return violations, checked


def shapesFromLibrary(lib: gdstk.Library, layerNames: dict, top: str | None = None) -> dict:
    """Flattened polygons of a GDS library keyed by ``"Layer.purpose"``.

    ``layerNames`` maps ``(gdsLayer, datatype)`` to that key. Coordinates are
    converted to nanometers.
    """
    tops = lib.top_level()
    cell = next((c for c in tops if c.name == top), tops[0]) if tops else None
    shapes: dict = {}
    if cell is None:
        return shapes
    scale = lib.unit / 1e-9
    for poly in cell.get_polygons(apply_repetitions=True, include_paths=True, depth=None):
        key = layerNames.get((poly.layer, poly.datatype))
        if key is None:
            continue
        pts = np.asarray(poly.points, dtype=float) * scale
        shapes.setdefault(key, []).append(gdstk.Polygon(pts))
    return shapes
