# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""A point-to-net wire router over a stack of wire layers.

The search runs on a grid of points in three dimensions: across the layout and
up and down the layer stack. A point is closed on a layer when a wire centered
there would come nearer to another net's metal than the layer's spacing allows;
a change of layer is closed where the via's landing on either layer would. The
cheapest open way from the start to the target net is found with A*.

Nothing here knows about the editor or a PDK: the caller gives the layers, the
vias, the metal of other nets, the metal of the net being routed and the
start. All lengths are in one unit of the caller's choosing (the editor uses
its database units).
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

Box = tuple  # (x1, y1, x2, y2) with x1 <= x2 and y1 <= y2


@dataclass
class Layer:
    name: str
    width: float      # width of a wire drawn on this layer
    space: float      # smallest distance to other metal on this layer
    area: float = 0.0  # smallest area of a piece of metal on this layer
    direction: str = ""  # "h" or "v" when the layer has a preferred direction


@dataclass
class Via:
    name: str
    cut: float       # side of the cut
    lowerPad: float  # side of the metal the via needs on the layer below
    upperPad: float  # ... and on the layer above
    columns: int = 1  # cuts side by side; the sizes above then span them all


@dataclass
class Options:
    pitch: float = 0.0      # 0: half the tightest width plus spacing
    margin: float = 0.0     # search this far around start and target; 0: 30 pitches
    snap: float = 5.0       # every coordinate is a multiple of this
    viaCost: float = 6.0    # in pitches
    bendCost: float = 1.0   # in pitches
    wrongWay: float = 1.6   # length multiplier against a layer's direction
    limit: int = 3_000_000  # most states to open before giving up
    topLayer: str = ""      # route no higher than this layer; "": use them all
    ripUps: int = 4         # routed nets to try moving for each net that is blocked
    widen: float = 1.0      # draw every wire this many times its layer's width
    supplyWiden: float = 2.0  # Route All tries this on supply nets before plain width
    doubleCuts: bool = False  # two cuts side by side in every via


@dataclass
class Result:
    ok: bool = False
    message: str = ""
    # (layer name, x1, y1, x2, y2, width): centerlines, drawn with square ends
    segments: list = field(default_factory=list)
    # (via name, x, y): cut centers
    vias: list = field(default_factory=list)
    # (layer name, x1, y1, x2, y2): metal a via needs beyond its own pad
    landings: list = field(default_factory=list)
    end: tuple = ()  # (layer name, x, y) where the route stops
    opened: int = 0
    length: float = 0.0


def landing(layer: Layer, pad: float, snap: float) -> float:
    """Side of the square of metal a via gets on a layer: its pad, or more
    where the pad alone would be smaller than the layer's smallest area."""
    side = max(pad, math.sqrt(layer.area) if layer.area > 0 else 0.0)
    return math.ceil(side / (2 * snap) - 1e-9) * 2 * snap


def _lines(lo: float, hi: float, anchor: float, pitch: float, extra, snap: float) -> np.ndarray:
    first = anchor - math.floor((anchor - lo) / pitch) * pitch
    count = int(math.floor((hi - first) / pitch)) + 1
    values = {round((first + i * pitch) / snap) * snap for i in range(max(count, 1))}
    values.update(round(v / snap) * snap for v in extra if lo <= v <= hi)
    values.add(round(anchor / snap) * snap)
    return np.array(sorted(values), dtype=float)


def _mark(grid: np.ndarray, xs: np.ndarray, ys: np.ndarray, box: Box, grow: float,
          value: bool, inclusive: bool) -> None:
    """Set the points inside ``box`` grown by ``grow`` (shrunk when negative)."""
    x1, y1, x2, y2 = box[0] - grow, box[1] - grow, box[2] + grow, box[3] + grow
    if x1 > x2 or y1 > y2:
        return
    near, far = ("left", "right") if inclusive else ("right", "left")
    eps = 1e-6 if inclusive else 0.0
    i1, i2 = np.searchsorted(xs, x1 - eps, near), np.searchsorted(xs, x2 + eps, far)
    j1, j2 = np.searchsorted(ys, y1 - eps, near), np.searchsorted(ys, y2 + eps, far)
    if i1 < i2 and j1 < j2:
        grid[j1:j2, i1:i2] = value


def route(layers: list, vias: list, foreign: dict, own: dict, start: tuple,
          targets: dict, options: Options | None = None, cuts: dict | None = None) -> Result:
    """Route from ``start`` to the target metal.

    ``cuts`` maps a via name to the boxes of cuts already there, each grown
    by that via's cut spacing: no new cut of that via touches one, whatever
    net it is on, so two cuts never merge into one of the wrong size.

    ``layers`` run from the lowest up; ``vias[i]`` joins ``layers[i]`` and
    ``layers[i + 1]``. ``foreign`` and ``own`` map a layer name to the boxes of
    other nets' metal and of the routed net's metal (start and target sides
    both). ``start`` is ``(x, y, layer name)``; ``targets`` maps a layer name
    to the boxes the wire may end on.
    """
    opt = options or Options()
    result = Result()
    names = [layer.name for layer in layers]
    sx, sy, startName = start
    if startName not in names:
        result.message = f"{startName} is not a wire layer"
        return result
    if len(vias) != len(layers) - 1:
        result.message = "Each pair of neighboring layers needs one via"
        return result
    goalBoxes = [(names.index(name), box) for name, boxes in targets.items()
                 if name in names for box in boxes]
    if not goalBoxes:
        result.message = "The target has no metal on a wire layer"
        return result

    snap = opt.snap
    pitch = opt.pitch or min(layer.width + layer.space for layer in layers) / 2
    pitch = max(snap, round(pitch / snap) * snap)
    margin = opt.margin or 30 * pitch
    gx1 = min([sx] + [box[0] for _l, box in goalBoxes]) - margin
    gy1 = min([sy] + [box[1] for _l, box in goalBoxes]) - margin
    gx2 = max([sx] + [box[2] for _l, box in goalBoxes]) + margin
    gy2 = max([sy] + [box[3] for _l, box in goalBoxes]) + margin
    xs = _lines(gx1, gx2, sx, pitch, [(b[0] + b[2]) / 2 for _l, b in goalBoxes], snap)
    ys = _lines(gy1, gy2, sy, pitch, [(b[1] + b[3]) / 2 for _l, b in goalBoxes], snap)
    nx, ny, nl = len(xs), len(ys), len(layers)
    si, sj, sl = int(np.searchsorted(xs, round(sx / snap) * snap)), \
        int(np.searchsorted(ys, round(sy / snap) * snap)), names.index(startName)

    def tooNear(index: int, size: float) -> np.ndarray:
        """Points where a square of metal of this size would break spacing."""
        layer = layers[index]
        grid = np.zeros((ny, nx), dtype=bool)
        for box in foreign.get(layer.name, ()):
            _mark(grid, xs, ys, box, size / 2 + layer.space, True, inclusive=False)
        return grid

    def covered(index: int, size: float) -> np.ndarray:
        """Points where a square of this size lies wholly inside the net's own
        metal: it adds nothing new there, and what it joins is large enough."""
        grid = np.zeros((ny, nx), dtype=bool)
        for box in own.get(layers[index].name, ()):
            _mark(grid, xs, ys, box, -size / 2, True, inclusive=True)
        return grid

    def notch(index: int, along: int) -> np.ndarray:
        """Points where a wire running along x (1) or y (2) would lie beside
        the net's own metal closer than the spacing without touching it: a
        notch, which the spacing rule counts like any other gap. Leaving that
        metal at a right angle crosses the same points and is fine."""
        layer = layers[index]
        half, space = layer.width / 2, layer.space
        grid = np.zeros((ny, nx), dtype=bool)
        boxes = own.get(layer.name, ())
        for x1, y1, x2, y2 in boxes:
            if along == 2:
                strips = ((x2 + half, y1 - half, x2 + half + space, y2 + half),
                          (x1 - half - space, y1 - half, x1 - half, y2 + half))
            else:
                strips = ((x1 - half, y2 + half, x2 + half, y2 + half + space),
                          (x1 - half, y1 - half - space, x2 + half, y1 - half))
            for strip in strips:
                _mark(grid, xs, ys, strip, 0.0, True, inclusive=False)
        for box in boxes:  # touching or overlapping another piece of the net is no notch
            _mark(grid, xs, ys, box, half, False, inclusive=True)
        return grid

    wireClosed = [tooNear(i, layers[i].width) & ~covered(i, layers[i].width) for i in range(nl)]
    notches = [(None, notch(i, 1), notch(i, 2)) for i in range(nl)]
    sides = [(landing(layers[i], vias[i].lowerPad, snap),
              landing(layers[i + 1], vias[i].upperPad, snap)) for i in range(nl - 1)]
    # on the net's own metal a via needs only its pad; in the open it also
    # needs enough metal around it to meet the layer's smallest area
    onOwn = [(covered(i, vias[i].lowerPad), covered(i + 1, vias[i].upperPad))
             for i in range(nl - 1)]
    def beside(index: int, size: float) -> np.ndarray:
        """Points where a square of this size would stand off the net's own
        metal by less than the spacing without touching it: a notch."""
        layer = layers[index]
        grid = np.zeros((ny, nx), dtype=bool)
        boxes = own.get(layer.name, ())
        for box in boxes:
            _mark(grid, xs, ys, box, size / 2 + layer.space, True, inclusive=False)
        for box in boxes:
            _mark(grid, xs, ys, box, size / 2, False, inclusive=True)
        return grid

    viaClosed = [((tooNear(i, sides[i][0]) | beside(i, sides[i][0])) & ~onOwn[i][0])
                 | ((tooNear(i + 1, sides[i][1]) | beside(i + 1, sides[i][1])) & ~onOwn[i][1])
                 for i in range(nl - 1)]
    for index, via in enumerate(vias):
        for box in (cuts or {}).get(via.name, ()):
            _mark(viaClosed[index], xs, ys, box, via.cut / 2, True, inclusive=False)
    wireClosed[sl][sj, si] = False

    def goals(inset: bool) -> np.ndarray:
        """The points a route may end on. Inset, the wire's end lies wholly
        on the target (or on its center line where the target is narrower
        than the wire), so the two never meet by a sliver."""
        grid = np.zeros((nl, ny, nx), dtype=bool)
        for index, box in goalBoxes:
            if inset:
                half = layers[index].width / 2
                dx = min(half, (box[2] - box[0]) / 2)
                dy = min(half, (box[3] - box[1]) / 2)
                box = (box[0] + dx, box[1] + dy, box[2] - dx, box[3] - dy)
            _mark(grid[index], xs, ys, box, 0.0, True, inclusive=True)
        for index in range(nl):
            grid[index] &= ~wireClosed[index]
        return grid

    goal = goals(True)
    if not goal.any():
        goal = goals(False)
    if not goal.any():
        result.message = "No open point on the target"
        return result
    tx1 = min(box[0] for _l, box in goalBoxes)
    ty1 = min(box[1] for _l, box in goalBoxes)
    tx2 = max(box[2] for _l, box in goalBoxes)
    ty2 = max(box[3] for _l, box in goalBoxes)

    def ahead(i: int, j: int) -> float:
        x, y = xs[i], ys[j]
        return max(tx1 - x, 0.0, x - tx2) + max(ty1 - y, 0.0, y - ty2)

    viaCost, bendCost = opt.viaCost * pitch, opt.bendCost * pitch
    # a state is (layer, heading, row, column); heading 0 is "just arrived by via"
    size = nl * 3 * ny * nx
    best = np.full(size, np.inf)
    parent = np.full(size, -1, dtype=np.int64)

    def key(layer: int, heading: int, j: int, i: int) -> int:
        return ((layer * 3 + heading) * ny + j) * nx + i

    origin = key(sl, 0, sj, si)
    best[origin] = 0.0
    heap = [(ahead(si, sj), 0.0, origin)]
    found = -1
    opened = 0
    while heap:
        _estimate, cost, state = heapq.heappop(heap)
        if cost > best[state]:
            continue
        i = state % nx
        j = (state // nx) % ny
        heading = (state // (nx * ny)) % 3
        layer = state // (nx * ny * 3)
        if goal[layer, j, i]:
            found = state
            break
        opened += 1
        if opened > opt.limit:
            break
        direction = layers[layer].direction
        blocked = wireClosed[layer]
        for di, dj, way in ((1, 0, 1), (-1, 0, 1), (0, 1, 2), (0, -1, 2)):
            ni, nj = i + di, j + dj
            if not (0 <= ni < nx and 0 <= nj < ny) or blocked[nj, ni] \
                    or notches[layer][way][nj, ni]:
                continue
            step = abs(xs[ni] - xs[i]) + abs(ys[nj] - ys[j])
            against = direction and (direction == "h") != (way == 1)
            total = cost + step * (opt.wrongWay if against else 1.0)
            if heading and heading != way:
                total += bendCost
            nxt = key(layer, way, nj, ni)
            if total < best[nxt]:
                best[nxt] = total
                parent[nxt] = state
                heapq.heappush(heap, (total + ahead(ni, nj), total, nxt))
        for other, viaIndex in ((layer + 1, layer), (layer - 1, layer - 1)):
            if not 0 <= other < nl or viaClosed[viaIndex][j, i]:
                continue
            total = cost + viaCost
            nxt = key(other, 0, j, i)
            if total < best[nxt]:
                best[nxt] = total
                parent[nxt] = state
                heapq.heappush(heap, (total + ahead(i, j), total, nxt))
    result.opened = opened
    if found < 0:
        result.message = ("Gave up: the search grew too large" if opened > opt.limit
                          else "No way through that keeps the spacing rules")
        return result

    points = []
    state = found
    while state >= 0:
        points.append((int(state // (nx * ny * 3)), float(xs[state % nx]),
                       float(ys[(state // nx) % ny])))
        state = int(parent[state])
    points.reverse()
    result.end = (layers[points[-1][0]].name, points[-1][1], points[-1][2])

    run = [points[0]]
    for point in points[1:]:
        layer, x, y = point
        if layer != run[-1][0]:
            _flush(result, layers, run)
            if len(run) == 1 and run[0] is not points[0]:
                # two vias stacked on one point: the layer between them gets
                # real metal, so the pair is joined by more than their pads
                middle = run[0][0]
                side = max(sides[middle - 1][1], sides[middle][0]) if 0 < middle < nl - 1 \
                    else landing(layers[middle], 0.0, snap)
                result.landings.append((layers[middle].name, run[0][1] - side / 2,
                                        run[0][2] - side / 2, run[0][1] + side / 2,
                                        run[0][2] + side / 2))
            lower = min(layer, run[-1][0])
            result.vias.append((vias[lower].name, x, y))
            column, row = int(np.searchsorted(xs, x)), int(np.searchsorted(ys, y))
            for which, (index, side) in enumerate(((lower, sides[lower][0]),
                                                   (lower + 1, sides[lower][1]))):
                pad = vias[lower].lowerPad if index == lower else vias[lower].upperPad
                if vias[lower].columns > 1:
                    # cuts side by side reach past a wire: metal under them all
                    side = max(side, pad)
                    result.landings.append((layers[index].name, x - side / 2, y - side / 2,
                                            x + side / 2, y + side / 2))
                elif side > pad + 1e-9 and not onOwn[lower][which][row, column]:
                    result.landings.append((layers[index].name, x - side / 2, y - side / 2,
                                            x + side / 2, y + side / 2))
            run = [point]
        else:
            run.append(point)
    _flush(result, layers, run)

    # two of the route's own pads closer than the spacing leave a notch beside
    # the wire that joins them: fill it
    byName = {via.name: (index, via) for index, via in enumerate(vias)}
    pads: dict = {}
    for name, x, y in result.vias:
        index, via = byName[name]
        for layerIndex, pad in ((index, via.lowerPad), (index + 1, via.upperPad)):
            pads.setdefault(layers[layerIndex].name, []).append(
                (x - pad / 2, y - pad / 2, x + pad / 2, y + pad / 2))
    for name, x1, y1, x2, y2 in result.landings:
        pads.setdefault(name, []).append((x1, y1, x2, y2))
    spaces = {layer.name: layer.space for layer in layers}
    for name, boxes in pads.items():
        for index, a in enumerate(boxes):
            for b in boxes[index + 1:]:
                gapX = max(a[0], b[0]) - min(a[2], b[2])
                gapY = max(a[1], b[1]) - min(a[3], b[3])
                if (0 < gapX < spaces[name] and gapY < 0) or (0 < gapY < spaces[name] and gapX < 0):
                    result.landings.append((name, min(a[0], b[0]), min(a[1], b[1]),
                                            max(a[2], b[2]), max(a[3], b[3])))
    result.ok = True
    result.length = sum(abs(x2 - x1) + abs(y2 - y1) for _n, x1, y1, x2, y2, _w in result.segments)
    result.message = (f"Routed {result.length:g} long on "
                      f"{', '.join(dict.fromkeys(s[0] for s in result.segments)) or names[sl]}"
                      f" with {len(result.vias)} via(s)")
    return result


def _flush(result: Result, layers: list, run: list) -> None:
    """Add the straight pieces of one layer's run of points."""
    if len(run) < 2:
        return
    layer = layers[run[0][0]]
    begin = run[0]
    for before, here, after in zip(run, run[1:], run[2:] + [None]):
        turned = after is None or ((here[1] == before[1]) != (after[1] == here[1]))
        if turned:
            result.segments.append((layer.name, begin[1], begin[2], here[1], here[2], layer.width))
            begin = here
